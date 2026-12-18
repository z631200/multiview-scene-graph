"""The questions and the picture, one view at a time. The truth is never read.

1. first answer: s04's own object question (same prompt, format and ids), or the stored result of an s04 run.
2. second answer: a new request with only the photo and the complete first answer; the model returns boxes per id.
3. picture: the boxes drawn on the photo exactly as answered.

With single=True there is one question instead of 1 and 2: s04's object question with a boxes field per object.
Either way every run also writes boxes[_run<n>].json: the objects with their boxes as answered and in pixels.

A source is what answers: a model config (both questions) or an s04 model folder (second question only, with the
model, options and think setting recorded in its manifest).
"""

from dataclasses import dataclass, field
import copy
import json
from pathlib import Path
import re

from scene_graph.core import scene_files
from scene_graph.core.manifest import read_manifest, source_version
from scene_graph.core.model_configs import read_model_config
from scene_graph.core.storage import safe_name, shown_path, write_json
from scene_graph.core.usage_log import UsageLog
from scene_graph.m3_generate.s04_describe import prompts as s04_prompts
from scene_graph.m3_generate.s04_describe.describe import number_objects
from scene_graph.models.json_call import ModelError, ModelOutputError, ask_json

from object_grounding import prompts
from object_grounding.coordinates import load_format, to_pixels
from object_grounding.draw import draw_boxes

RECORDS = "records"


class CallLog(UsageLog):
    """usage.jsonl of this flow. The shared usage format only knows the stages s01-s08, so it has its own name."""

    def append(self, record):
        record = dict(record, schema="grounding_usage/v1")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
        return record


@dataclass
class Source:
    name: str
    settings: dict  # provider, name, options, ... as in a model config
    think: str
    origin: dict  # for the manifest: the config or the s04 folder
    folder: Path | None = None  # s04 model folder whose answers are reused
    version: str | None = None  # model version that gave the first answer
    descriptions: dict = field(default_factory=dict)  # view -> stored description


def prompt_versions():
    return dict(first=source_version(s04_prompts), second=source_version(prompts))


def select_views(order, wanted):
    """--views values -> view names; unknown and repeated names are refused."""
    known = [item["view"] for item in order["views"]]
    if list(wanted) == ["all"]:
        return known
    unknown = [v for v in wanted if v not in known]
    if unknown:
        raise ValueError(f"Unknown view {', '.join(unknown)}; this scene has {', '.join(known)} (or use all alone)")
    if len(set(wanted)) != len(wanted):
        raise ValueError(f"A view is given twice: {' '.join(wanted)}")
    return list(wanted)


def model_source(value, think="on"):
    config = read_model_config(value, think)
    return Source(config["label"], config["settings"], config["think"],
                  dict(kind="new", config=config["path"], sha256=config["sha256"]))


def folder_name(folder):
    """261209_1806-gemma4_e4b for .../261209_1806-s04--.../FloorPlan1/04_describe/gemma4_e4b."""
    times = [m.group(0) for part in folder.resolve().parts if (m := re.match(r"\d{6}_\d{4}(_\d{2,})?(?=-)", part))]
    return safe_name(f"{times[-1]}-{folder.name}" if times else folder.name)


def stored_source(folder, views, scene, records, name=None):
    """An s04 model folder as a source. Everything is checked here, before any model is called.

    records: view -> capture record of the photo that will be shown in the second question."""
    folder = Path(folder)
    found, descriptions = None, {}
    for view in views:
        place = folder / view
        if not (place / scene_files.DESCRIPTION_FILE).is_file():
            raise ValueError(f"{folder} has no finished description of {view}")
        description, manifest = scene_files.load_description(place), read_manifest(place)
        if description["scene"] != scene or description["view"] != view:
            raise ValueError(f"{place} describes {description['scene']} {description['view']}, not {scene} {view}")
        if manifest["inputs"]["image"]["sha256"] != records[view]["image_sha256"]:
            raise ValueError(f"{place} was made from another photo than {view} of the given data")
        model = manifest["settings"]["model"]
        setting = dict(name=model["name"], version=model.get("version"),
                       options=manifest["settings"].get("options") or {}, think=manifest["settings"]["think"])
        if found is not None and setting != found:
            raise ValueError(f"{folder}: its views were made with different model settings")
        found, descriptions[view] = setting, description
    settings = dict(provider="ollama", name=found["name"], timeout=1800, options=found["options"])
    return Source(safe_name(name) if name else folder_name(folder), settings, found["think"],
                  dict(kind="stored", folder=shown_path(folder)), folder, found["version"], descriptions)


def run_settings(settings, repeat):
    """The settings of each second question: the seed goes up by one per run; greedy decoding is asked once."""
    options = settings.get("options") or {}
    if options.get("temperature") == 0:
        repeat = 1
    result = []
    for index in range(repeat):
        item = copy.deepcopy(settings)
        if index:
            item["options"] = dict(options, seed=options.get("seed", 0) + index)
        result.append(item)
    return result


def pixel_boxes(answer, box_format, width, height):
    """[(object id, [pixel boxes])] in the order of the answer, whatever ids and corners it has."""
    return [(item["id"], [to_pixels(box[box_format.key], box_format, width, height) for box in item["boxes"]])
            for item in answer["objects"]]


def write_boxes(path, *, scene, view, record, box_format, size, objects, answered):
    """objects: numbered objects; answered: [(object id, [boxes as the model wrote them])] in the answer's order."""
    write_json(path, dict(scene=scene, view=view, image=record["image"], image_size=list(size),
                          box_format=dict(key=box_format.key, order=box_format.order, scale=box_format.scale),
                          objects=objects,
                          boxes=[dict(id=i, answered=items, pixels=[list(to_pixels(b, box_format, *size)) for b in items])
                                 for i, items in answered]))


def ask_view(*, source, model_loader, scene, view, record, size, folder, usage_log, object_list, repeat, out=print,
             single=False):
    """The questions for one view; one picture per box answer -> [{view, run, picture, error}].

    Pictures go to <folder>/<source>_<view>[_run<n>].png, everything else to <folder>/records/<source>/<view>/."""
    records = folder / RECORDS / source.name / view
    image = scene_files.read_image(record)
    usage = lambda task, run=None: dict(stage="object_grounding", scene=scene, task=task, method=None,
                                        condition=dict(view=view, **({"run": run} if run else {})))
    if single:
        return _ask_single(source=source, model_loader=model_loader, scene=scene, view=view, record=record,
                           image=image, size=size, folder=folder, records=records, usage_log=usage_log,
                           usage=usage, object_list=object_list, repeat=repeat, out=out)
    if source.folder is not None:
        objects = source.descriptions[view]["objects"]
    else:
        try:
            model = model_loader(source.settings)
            model.prepare()
            listed = ask_json(model, s04_prompts.objects_prompt(view, object_list),
                              schema=s04_prompts.objects_format(object_list), images=[image], usage_log=usage_log,
                              records_dir=records, name="first_question", think=source.think,
                              usage=usage("first_question"), label=source.name)
            objects = number_objects(view, listed["objects"])
        except (ModelOutputError, ModelError) as exc:
            out(f"  {source.name} {view}: failed: {exc}")
            return [dict(view=view, run=None, picture=None, error=str(exc))]
    write_json(records / "first_answer.json", dict(scene=scene, view=view, image=record["image"], objects=objects))

    box_format, results = load_format(source.settings["name"]), []
    runs = run_settings(source.settings, repeat)
    for number, settings in enumerate(runs, 1):
        suffix = f"_run{number}" if len(runs) > 1 else ""
        picture, error = f"{source.name}_{view}{suffix}.png", None
        try:
            model = model_loader(settings)
            model.prepare()
            answer = ask_json(model, prompts.boxes_prompt(view, objects, box_format),
                              schema=prompts.boxes_schema(box_format), images=[image], usage_log=usage_log,
                              records_dir=records, name=f"second_question{suffix}", think=source.think,
                              usage=usage("second_question", number), label=source.name)
            answered = [(item["id"], [box[box_format.key] for box in item["boxes"]]) for item in answer["objects"]]
            write_boxes(records / f"boxes{suffix}.json", scene=scene, view=view, record=record,
                        box_format=box_format, size=size, objects=objects, answered=answered)
            draw_boxes(image, objects, pixel_boxes(answer, box_format, *size)).save(folder / picture)
        except (ModelOutputError, ModelError) as exc:
            picture, error = None, str(exc)
        results.append(dict(view=view, run=number, picture=picture, error=error))
        out(f"  {picture}" if picture else f"  {source.name} {view}{suffix}: failed: {error}")
    return results


def _ask_single(*, source, model_loader, scene, view, record, image, size, folder, records, usage_log, usage,
                object_list, repeat, out):
    """One question per run: s04's object list with a boxes field; the boxes keep the ids s04 would give."""
    box_format, results = load_format(source.settings["name"]), []
    runs = run_settings(source.settings, repeat)
    for number, settings in enumerate(runs, 1):
        suffix = f"_run{number}" if len(runs) > 1 else ""
        picture, error = f"{source.name}_{view}{suffix}.png", None
        try:
            model = model_loader(settings)
            model.prepare()
            listed = ask_json(model, prompts.single_prompt(view, box_format, object_list),
                              schema=prompts.single_schema(box_format, object_list), images=[image],
                              usage_log=usage_log, records_dir=records, name=f"single_question{suffix}",
                              think=source.think, usage=usage("single_question", number), label=source.name)
            objects = number_objects(view, listed["objects"])
            answered = [(o["id"], [box[box_format.key] for box in item["boxes"]])
                        for o, item in zip(objects, listed["objects"])]
            write_boxes(records / f"boxes{suffix}.json", scene=scene, view=view, record=record,
                        box_format=box_format, size=size, objects=objects, answered=answered)
            pixels = [(i, [to_pixels(b, box_format, *size) for b in items]) for i, items in answered]
            draw_boxes(image, objects, pixels).save(folder / picture)
        except (ModelOutputError, ModelError) as exc:
            picture, error = None, str(exc)
        results.append(dict(view=view, run=number, picture=picture, error=error))
        out(f"  {picture}" if picture else f"  {source.name} {view}{suffix}: failed: {error}")
    return results


def check_models(sources, model_loader):
    """Before the first question: every model is reachable, has a box format and is the version of its first answer."""
    for source in sources:
        load_format(source.settings["name"])
        model = model_loader(source.settings)
        model.prepare()
        if source.version and model.version != source.version:
            raise ValueError(f"{source.name}: {source.settings['name']} is now version {model.version}, "
                             f"but its first answer came from {source.version}")
