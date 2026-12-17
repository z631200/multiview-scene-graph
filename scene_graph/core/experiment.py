"""Experiment folders: stage selection, settings, model list and reused predictions.

An experiment (outputs/experiments/<time>-<stages>[-<name>]/) runs stages of m3_generate and m4_evaluate on
one processed folder (outputs/processed/), for one or more model settings. Its manifest.json keeps a full
copy of every setting, so a run can be resumed even when the config files change later. The model list is
fixed when the experiment is made: all its models are scored together and share one left/right and near/far
scope. To add a model, make a new experiment with --reuse.

--reuse copies predictions (s04, s05) of earlier experiments that were made from the same photos with the
same settings and prompts. Their usage records are copied too, marked with reused_from, so the cost of a
condition stays complete while the total of this experiment leaves them out.
"""

from dataclasses import dataclass, field
import hashlib
import json
import shutil
from pathlib import Path

from scene_graph.core import scene_files
from scene_graph.core.manifest import read_manifest
from scene_graph.core.model_configs import model_entries, same_setting
from scene_graph.core.object_list import DEFAULT_OBJECT_LIST, load_object_list, setting as object_list_setting
from scene_graph.core.processed import load_processed, scene_names, scene_set
from scene_graph.core.storage import (EXPERIMENTS, PROCESSED, check_stamp, check_view, condition_dir, experiment_dir,
                                      experiment_name, folder_name, processed_stage_dir, read_json, run_scene_dir,
                                      sha256_file, stage_dir, stage_folder, stamp, taiwan_now, unique_name,
                                      usage_log_path, write_json)

EXPERIMENT_SCHEMA = "experiment/v2"
MANIFEST = "manifest.json"

STAGES = ("s00", "s01", "s02", "s03", "s04", "s05", "s06", "s08")  # s07_questions is not implemented yet
PROCESS_STAGES = ("s00", "s01", "s02", "s03")
GENERATE_STAGES = ("s04", "s05")
EVALUATE_STAGES = ("s06", "s08")

DEFAULT_SETTINGS = dict(think="on", camera="on", reference_view="order1", merge=["text_basic:2,3,4", "image_direct:4"],
                        object_list=DEFAULT_OBJECT_LIST)


# Stage selection

def parse_stages(kind):
    """full | s05 | s04_to_08 | s04_06 (any list of stages joined by _) -> ['s04', 's06']. s07 does not exist yet."""
    if kind == "full":
        return list(STAGES)
    parts = str(kind).split("_")
    if len(parts) == 3 and parts[1] == "to":
        first, last = parts[0], f"s{parts[2]}"
        if first in STAGES and last in STAGES and first < last:
            return [s for s in STAGES if first <= s <= last]
    else:
        stages = [parts[0]] + [f"s{p}" for p in parts[1:]]
        if "s07" in stages:
            raise ValueError("s07_questions is not implemented yet")
        if all(s in STAGES for s in stages) and stages == sorted(set(stages)):
            return stages
    raise ValueError(f"Stages must be full, s05, s04_to_08 or s04_06: {kind!r}")


def stage_kind(stages):
    """The stages part of an experiment folder name."""
    stages = sorted(set(stages))
    if len(stages) == 1:
        return stages[0]
    index = [STAGES.index(s) for s in stages]
    if len(stages) > 2 and index == list(range(index[0], index[-1] + 1)):
        return f"{stages[0]}_to_{stages[-1][1:]}"
    return "_".join([stages[0]] + [s[1:] for s in stages[1:]])


def merge_conditions(specs):
    """['text_basic:2,3,4', 'image_direct:4'] -> [('text_basic', 2), ..., ('image_direct', 4)]."""
    conditions = []
    for spec in specs:
        method, colon, numbers = str(spec).partition(":")
        if not colon or not method or not all(n.strip().isdigit() for n in numbers.split(",")):
            raise ValueError(f"Merge condition must look like text_basic:2,3,4: {spec!r}")
        conditions += [(method, int(n)) for n in numbers.split(",")]
    return list(dict.fromkeys(conditions))


# Experiment folders

def load_experiment(name, root=EXPERIMENTS):
    path = experiment_dir(folder_name(name), root) / MANIFEST
    if not path.is_file():
        raise ValueError(f"No experiment {folder_name(name)} (missing {path})")
    data = read_json(path)
    if data.get("schema") != EXPERIMENT_SCHEMA:
        raise ValueError(f"{data.get('name')} was made by an older version ({data.get('schema')}) and cannot be "
                         "continued or reused; its graphs can still be scored with "
                         "m4_evaluate.s06_score --predictions <label>=<folder>")
    return data


def save_experiment(manifest, root=EXPERIMENTS):
    write_json(experiment_dir(manifest["name"], root) / MANIFEST, manifest)


def photos_fingerprint(capture_dir, order_dir):
    """Hash of what a model is given: the photos, their cameras and their order. Object rules do not change it,
    so predictions can be scored against truths made with other rules."""
    capture = scene_files.load_capture(capture_dir)
    order = scene_files.load_view_order(order_dir)
    used = [(item["view"], (view := scene_files.capture_view(capture, item["capture_view"]))["image_sha256"],
             view["camera"]) for item in order["views"]]
    return hashlib.sha256(json.dumps(used, sort_keys=True).encode("utf-8")).hexdigest()


def _scenes(requested, available):
    if not requested:
        return list(available)
    scenes = [scene for item in requested for scene in scene_set(item)]
    missing = [s for s in scenes if s not in available]
    if missing:
        raise ValueError(f"Not in the processed data: {', '.join(missing)}")
    return list(dict.fromkeys(scenes))


def _data_record(data, scenes, stages, root):
    """Check that the processed folder holds what the stages need and record which files are used."""
    record = {}
    for scene in scenes:
        folder = lambda stage: processed_stage_dir(data["name"], scene, stage, root)
        needed = ["s01", "s02"] + (["s03"] if "s06" in stages else [])
        missing = [s for s in needed if not (folder(s) / MANIFEST).is_file()]
        if missing:
            raise ValueError(f"{data['name']} has no {', '.join(stage_folder(s) for s in missing)} for {scene}; "
                             f"run python3 -m scene_graph.m2_process --data {data['name']}")
        record[scene] = dict(photos=photos_fingerprint(folder("s01"), folder("s02")),
                             **{s: sha256_file(folder(s) / MANIFEST) for s in ("s01", "s02", "s03")
                                if (folder(s) / MANIFEST).is_file()})
    return record


def _joined_models(sources):
    """Models of every reused experiment, in order; a name used twice must mean the same setting."""
    models, configs = [], {}
    for source in sources:
        for model in source["models"]:
            for label in (model["config"], model["describer"]):
                config = source["model_configs"][label]
                if not same_setting(configs.setdefault(label, config), config):
                    raise ValueError(f"{label} has different settings in the reused experiments")
            known = next((m for m in models if m["name"] == model["name"]), None)
            if known is None:
                models.append(dict(model))
            elif known != model:
                raise ValueError(f"{model['name']} is a different model entry in the reused experiments")
    return models, configs


def start_experiment(stages, data, *, models=None, name=None, scenes=None, reuse=(), think=None, camera=None,
                     reference_view=None, merge=None, object_list=None, time=None, steps=None, root=EXPERIMENTS,
                     processed_root=PROCESSED):
    """Check everything, make the experiment folder, copy reused predictions and return the manifest.

    Nothing is written when a check fails. With reuse, settings that are not given come from the first
    reused experiment, and models from all of them. steps: stage -> runner.Step of the caller.
    """
    stages, steps = sorted(set(stages)), steps or {}
    if not stages or set(stages) - {*GENERATE_STAGES, *EVALUATE_STAGES}:
        raise ValueError("An experiment runs stages s04, s05, s06 and s08")
    sources = [load_experiment(s, root) for s in reuse or ()]
    processed = load_processed(data, processed_root)
    given = dict(think=think, camera=camera, reference_view=reference_view, merge=merge, object_list=object_list)
    defaults = sources[0]["settings"] if sources else DEFAULT_SETTINGS
    settings = {key: defaults[key] if value is None else value for key, value in given.items()}
    settings["object_list"] = str(settings["object_list"])
    if settings["camera"] not in ("on", "off"):
        raise ValueError("camera must be on or off")
    load_object_list(settings["object_list"])
    conditions = merge_conditions(settings["merge"])
    if models:
        entries, configs = model_entries(models, settings["think"])
    elif sources:
        entries, configs = _joined_models(sources)
    else:
        raise ValueError("--models is required: one or more names in configs/models/ (or reuse an experiment)")
    chosen = _scenes(scenes, scene_names(processed))
    manifest = dict(schema=EXPERIMENT_SCHEMA, name=None, kind=stage_kind(stages), title=name, stages=stages,
                    data=dict(name=processed["name"], rules=processed["rules"]["name"],
                              scenes=_data_record(processed, chosen, stages, processed_root)),
                    scenes=chosen, created_at=None, settings=settings, models=entries, model_configs=configs,
                    reused=[], runs=[], status="running")
    if reference_view is None and not sources:  # the first view: order1, or v1 in data made before the rename
        order = scene_files.load_view_order(processed_stage_dir(processed["name"], chosen[0], "s02", processed_root))
        settings["reference_view"] = order["views"][0]["view"]
    check_view(settings["reference_view"])
    if "s05" in stages:
        if "s05" in steps and steps["s05"].check:
            steps["s05"].check(settings)
        for scene in chosen:
            order = scene_files.load_view_order(processed_stage_dir(processed["name"], scene, "s02", processed_root))
            for method, n in conditions:
                if settings["reference_view"] not in scene_files.input_views(order, n):
                    raise ValueError(f"{method}:{n} does not include the reference view {settings['reference_view']}")
    copies = plan_reuse(manifest, sources, steps, root, processed_root)
    manifest["name"] = unique_name(Path(root), lambda t: experiment_name(manifest["kind"], t, name),
                                   check_stamp(time) if time else stamp())
    manifest["created_at"] = taiwan_now().isoformat()
    experiment_dir(manifest["name"], root).mkdir(parents=True)
    save_experiment(manifest, root)
    copy_predictions(manifest, copies, root)
    return manifest


# Reused predictions

def _needs_descriptions(manifest, steps):
    step = steps.get("s05")
    return "s05" in manifest["stages"] and bool(step and step.needs and "s04" in step.needs(manifest["settings"]))


def _check_source(manifest, source, labels, scene):
    for label in labels:
        if not same_setting(manifest["model_configs"][label], source["model_configs"][label]):
            raise ValueError(f"{source['name']} used other settings for {label}; its outputs cannot be reused")
    ours, theirs = (object_list_setting(load_object_list(m["settings"]["object_list"])) for m in (manifest, source))
    if ours != theirs:
        raise ValueError(f"{source['name']} used --object-list {source['settings']['object_list']}, this experiment "
                         f"uses {manifest['settings']['object_list']}; its outputs cannot be reused")
    if manifest["data"]["scenes"][scene]["photos"] != source["data"]["scenes"][scene]["photos"]:
        raise ValueError(f"{source['name']} used other photos or another view order for {scene}; "
                         "its outputs cannot be reused")


def _check_version(folder, step, method, source, versions):
    """All outputs of one method must come from the same prompts: the current ones when the stage also runs
    here (step), otherwise the ones of the first copied output."""
    made_with = read_manifest(folder)["settings"].get("prompt_version")
    wanted = step.version(method) if step and step.version else versions.setdefault(method, made_with)
    if made_with != wanted:
        raise ValueError(f"{source['name']}: {method} was made with another prompt version ({made_with}, "
                         f"not {wanted}); its outputs cannot be reused")


def plan_reuse(manifest, sources, steps, root=EXPERIMENTS, processed_root=PROCESSED):
    """[dict(source, stage, scene, label, folder, target)]: finished outputs to copy, target relative to the
    experiment. Raises ValueError when a source does not fit or a needed output is missing."""
    copies, missing, versions = [], [], {}
    stages, settings = manifest["stages"], manifest["settings"]
    if "s08" in stages and "s06" not in stages:
        return _plan_score_copy(manifest, sources, root)
    for scene in manifest["scenes"]:
        order = scene_files.load_view_order(processed_stage_dir(manifest["data"]["name"], scene, "s02", processed_root))
        views = [item["view"] for item in order["views"]]

        def copy(stage, labels, label, relative, method):
            """Plan one folder from the first source that has it; False when none has."""
            relative = Path(stage_folder(stage)) / relative
            for source in sources:
                if scene not in source["scenes"] or any(x not in source["model_configs"] for x in labels):
                    continue
                folder = run_scene_dir(source["name"], scene, root) / relative
                if not (folder / MANIFEST).is_file():
                    continue
                _check_source(manifest, source, labels, scene)
                _check_version(folder, steps.get(stage) if stage in stages else None, method, source, versions)
                copies.append(dict(source=source["name"], stage=stage, scene=scene, label=label, folder=folder,
                                   target=Path(scene) / relative))
                return True
            return False

        for label in dict.fromkeys(m["describer"] for m in manifest["models"]):
            found = [v for v in views if copy("s04", [label], label, Path(label) / v, "describe")]
            if "s04" not in stages and len(found) < len(views) and _needs_descriptions(manifest, steps):
                missing.append(f"s04 descriptions of {label} for {scene}")
        for model in manifest["models"] if "s05" in stages or not set(stages) & set(GENERATE_STAGES) else []:
            for method, n in merge_conditions(settings["merge"]):
                copy("s05", [model["config"], model["describer"]], model["name"],
                     condition_dir("", method, model["name"], settings["camera"] == "on", n,
                                   settings["reference_view"]), method)
    if missing:
        raise ValueError(f"Missing {'; '.join(missing)}. Run s04 too, or give --reuse <experiment>")
    if not set(stages) & set(GENERATE_STAGES) and not copies:
        raise ValueError("Nothing to score: give --reuse <experiment>, or run the stage inside it with --experiment")
    if not set(stages) & set(GENERATE_STAGES):
        _check_equal_coverage(manifest, copies)
    return copies


def _check_equal_coverage(manifest, copies):
    """Every model must have the same predictions, or the comparison and the shared scope would be uneven."""
    made = {}
    for model in manifest["models"]:
        made[model["name"]] = {(c["scene"], c["stage"], c["folder"].name if c["stage"] == "s04" else
                                c["folder"].relative_to(c["folder"].parents[3]).parts[0] + "/" + c["folder"].name)
                               for c in copies if c["label"] == (model["describer"] if c["stage"] == "s04" else model["name"])}
    every = set().union(*made.values())
    for name, found in made.items():
        if every - found:
            scene, stage, what = sorted(every - found)[0]
            raise ValueError(f"{name} has no {stage} {what} for {scene}, but other models do; "
                             "finish it first, or choose --models or --merge that all have")


def _plan_score_copy(manifest, sources, root):
    """s08 alone: scores belong to one set of models, so one experiment's scores are copied unchanged."""
    if len(sources) != 1:
        raise ValueError("s08 alone needs the scores of one experiment: --reuse <experiment>, or run it inside "
                         "that experiment with --experiment; to combine experiments, run s06 too")
    source = sources[0]
    if (source["models"] != manifest["models"] or source["settings"] != manifest["settings"]
            or source["data"]["name"] != manifest["data"]["name"]):
        raise ValueError("s08 alone reports scores as they are; models, settings and data must be those of "
                         f"{source['name']}. Run s06 too to score a different set")
    copies = []
    for scene in manifest["scenes"]:
        for stage in ("s04", "s05", "s06"):
            folder = stage_dir(source["name"], scene, stage, root)
            if folder.is_dir():
                copies.append(dict(source=source["name"], stage=stage, scene=scene, label=None, folder=folder,
                                   target=Path(scene) / stage_folder(stage)))
            elif stage == "s06":
                raise ValueError(f"{source['name']} has no scores for {scene}; run s06 first")
    return copies


def _condition_key(record):
    c = record["condition"]
    return (c.get("n"), c.get("reference_view"), c.get("camera"))


def copy_predictions(manifest, copies, root=EXPERIMENTS):
    """Copy planned outputs and the usage records of the calls that made them."""
    from scene_graph.core.usage_log import UsageLog

    log = UsageLog(usage_log_path(manifest["name"], root))
    usage = {}
    for item in copies:
        shutil.copytree(item["folder"], experiment_dir(manifest["name"], root) / item["target"])
        if item["source"] not in usage:
            usage[item["source"]] = UsageLog(usage_log_path(item["source"], root)).read()
        folder = item["folder"].name
        for record in usage[item["source"]]:
            label = (record["model"] or {}).get("label")
            if not record["stage"].startswith(item["stage"]) or record["scene"] != item["scene"]:
                continue
            if item["label"] is not None:
                if label != item["label"]:
                    continue
                if item["stage"] == "s04" and record["condition"].get("view") != folder:
                    continue
                if item["stage"] == "s05":
                    made = read_manifest(item["folder"])
                    s = made["settings"]
                    if (record["method"] != made["method"]
                            or _condition_key(record) != (s["n"], s["reference_view"], s["camera"])):
                        continue
            log.append(dict(record, reused_from=record.get("reused_from") or item["source"]))
    summary = {}
    for item in copies:
        key = (item["stage"], item["source"])
        entry = summary.setdefault(key, dict(stage=item["stage"], source=item["source"], models=[], folders=0))
        entry["folders"] += 1
        if item["label"] and item["label"] not in entry["models"]:
            entry["models"].append(item["label"])
    manifest["reused"] = list(summary.values())
    save_experiment(manifest, root)


# Running stages inside an experiment

@dataclass
class RunContext:
    """What a stage needs to run inside an experiment: its manifest, folders, settings and models.

    Each stage's step (scene_graph.core.runner.Step) turns this into the stage's own input and output paths.
    """
    manifest: dict
    root: Path = EXPERIMENTS
    processed_root: Path = PROCESSED
    model_loader: object = None
    _models: dict = field(default_factory=dict)
    _object_list: object = field(default=False, repr=False)

    @property
    def name(self):
        return self.manifest["name"]

    @property
    def settings(self):
        return self.manifest["settings"]

    @property
    def scenes(self):
        return self.manifest["scenes"]

    @property
    def entries(self):
        """[{name, config, describer}]: the models of the experiment."""
        return self.manifest["models"]

    @property
    def camera(self):
        return self.settings["camera"] == "on"

    @property
    def object_list(self):
        """The ObjectList of the experiment's object_list setting, or None when it is off."""
        if self._object_list is False:
            self._object_list = load_object_list(self.settings["object_list"])
        return self._object_list

    @property
    def log(self):
        from scene_graph.core.usage_log import UsageLog

        return UsageLog(usage_log_path(self.name, self.root))

    def data_dir(self, scene, stage):
        """Processed input: s01 (prepared objects and photos), s02 (view order) or s03 (truth)."""
        return processed_stage_dir(self.manifest["data"]["name"], scene, stage, self.processed_root)

    def stage_dir(self, scene, stage):
        return stage_dir(self.name, scene, stage, self.root)

    def views(self, scene):
        return [item["view"] for item in scene_files.load_view_order(self.data_dir(scene, "s02"))["views"]]

    def think(self, label):
        return self.manifest["model_configs"][label]["think"]

    def model(self, label):
        """The model of one config label, from the copy stored in the manifest. Not contacted yet: see prepare."""
        if label not in self._models:
            loader = self.model_loader
            if loader is None:
                from scene_graph.models import load_model as loader
            model = loader(self.manifest["model_configs"][label]["settings"])
            model.label = label
            self._models[label] = [model, False]
        return self._models[label][0]

    def prepare(self, label):
        """Check once that the model can be reached. Raises ModelError."""
        model = self.model(label)
        if not self._models[label][1]:
            model.prepare()
            self._models[label][1] = True
        return model


def check_data(ctx):
    """Refuse to continue when the processed data changed after the experiment was made."""
    for scene, record in ctx.manifest["data"]["scenes"].items():
        for stage in ("s01", "s02", "s03"):
            path = ctx.data_dir(scene, stage) / MANIFEST
            if stage in record and (not path.is_file() or sha256_file(path) != record[stage]):
                raise ValueError(f"{path} is missing or changed after {ctx.name} was made")
            if stage not in record and path.is_file():  # truth added after the experiment was made
                record[stage] = sha256_file(path)


def missing_predictions(ctx, scenes=None):
    """Predictions the experiment should have but does not, as readable texts."""
    stages, missing = ctx.manifest["stages"], []
    for scene in scenes or ctx.scenes:
        if "s04" in stages:
            for label in dict.fromkeys(m["describer"] for m in ctx.entries):
                missing += [f"s04 {scene} {label} {view}" for view in ctx.views(scene)
                            if not (ctx.stage_dir(scene, "s04") / label / view / MANIFEST).is_file()]
        if "s05" in stages:
            for model in ctx.entries:
                missing += [f"s05 {scene} {model['name']} {method} n={n}"
                            for method, n in merge_conditions(ctx.settings["merge"])
                            if not (condition_dir(ctx.stage_dir(scene, "s05"), method, model["name"], ctx.camera, n,
                                                  ctx.settings["reference_view"]) / MANIFEST).is_file()]
    return missing


__all__ = ["DEFAULT_SETTINGS", "EVALUATE_STAGES", "GENERATE_STAGES", "PROCESS_STAGES", "RunContext", "STAGES", "check_data",
           "load_experiment", "merge_conditions", "missing_predictions", "parse_stages", "photos_fingerprint",
           "save_experiment", "stage_kind", "start_experiment"]
