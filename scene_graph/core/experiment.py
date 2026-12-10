"""Capture batches and experiment folders: names, manifests, stage selection and reused outputs.

A capture batch (outputs/ai2thor/<time>-<scope>/) holds the 01_capture of each scene and a
manifest.json listing the scenes actually captured. An experiment folder
(outputs/experiments/<time>-<type>--capture-<batch>/) is made by one run of
`python3 -m scene_graph.run`; its manifest.json keeps the settings, so a run can be resumed.

Stages an experiment needs but does not run are copied from another experiment of the same
capture batch (--reuse). The copies keep their own manifests; the usage records of the copied
calls are copied too, marked with reused_from, so per-condition cost stays complete while the
batch total of this experiment leaves them out.
"""

from dataclasses import dataclass, field
import shutil
from pathlib import Path

from scene_graph.core.config import read_config
from scene_graph.core.object_list import DEFAULT_OBJECT_LIST, OFF, load_object_list
from scene_graph.core.storage import (CAPTURES, EXPERIMENTS, ROOT, STAGE_FOLDERS, capture_batch_dir,
                                      capture_batch_name, check_stamp, experiment_dir, experiment_name,
                                      parse_experiment_name, read_json, run_scene_dir, safe_name, stamp,
                                      taiwan_now, unique_name, usage_log_path, write_json, capture_dir)

BATCH_SCHEMA = "capture_batch/v1"
EXPERIMENT_SCHEMA = "experiment/v1"
MANIFEST = "manifest.json"
SCENE_SETS = ROOT / "configs" / "scene_sets"

STAGES = ("s01", "s02", "s03", "s04", "s05", "s06", "s07", "s08")
STAGE_IDS = {key.split("_")[0]: key for key in STAGE_FOLDERS}  # s02 -> s02_view_order
NOT_IMPLEMENTED = ("s07",)
FULL = ("s02", "s03", "s04", "s05", "s06", "s07", "s08")
# Outputs each stage reads from earlier stages of the same experiment (01_capture comes from the batch).
NEEDS = {"s02": (), "s03": ("s02",), "s04": ("s02",), "s05": ("s02", "s04"),
         "s06": ("s03", "s04", "s05"), "s07": ("s05",), "s08": ("s06",)}


# Scene sets and capture batches

def scene_set(scope):
    """Scenes of a scope: configs/scene_sets/<scope>.yaml (scenes: [...]) or one scene name."""
    path = SCENE_SETS / f"{safe_name(scope)}.yaml"
    if not path.is_file():
        return [scope]
    scenes = read_config(path).get("scenes")
    if not isinstance(scenes, list) or not scenes or not all(isinstance(s, str) and s for s in scenes):
        raise ValueError(f"{path}: scenes must be a non-empty list of scene names")
    if len(set(scenes)) != len(scenes):
        raise ValueError(f"{path}: repeated scene names")
    return scenes


def new_capture_batch(scope, time=None, root=CAPTURES):
    """Pick a free batch name; the folder is made by the first imported scene."""
    root = Path(root)
    return unique_name(root, lambda t: capture_batch_name(scope, t), check_stamp(time) if time else stamp())


def write_batch_manifest(batch, scope, scenes, settings, root=CAPTURES):
    write_json(capture_batch_dir(batch, root) / MANIFEST, dict(
        schema=BATCH_SCHEMA, name=batch, scope=scope, created_at=taiwan_now().isoformat(),
        scenes=list(scenes), settings=settings))


def load_batch(batch, root=CAPTURES):
    path = capture_batch_dir(batch, root) / MANIFEST
    if not path.is_file():
        raise ValueError(f"No capture batch {batch} (missing {path})")
    data = read_json(path)
    if data.get("schema") != BATCH_SCHEMA:
        raise ValueError(f"Unsupported capture batch manifest: {path}")
    return data


# Stage selection

def parse_stages(kind):
    """full | s05 | s03_to_05 | s03_05 (any list of stages joined by _) -> ['s03', 's05']."""
    if kind == "full":
        return list(FULL)
    parts = str(kind).split("_")
    if len(parts) == 3 and parts[1] == "to":
        first, last = parts[0], f"s{parts[2]}"
        if first in STAGES and last in STAGES and first < last:
            return [s for s in STAGES if first <= s <= last]
    else:
        stages = [parts[0]] + [f"s{p}" for p in parts[1:]]
        if all(s in STAGES for s in stages) and stages == sorted(set(stages)):
            return stages
    raise ValueError(f"Stages must be full, s05, s03_to_05 or s03_05: {kind!r}")


def stage_kind(stages):
    stages = sorted(set(stages))
    if stages == list(FULL):
        return "full"
    if len(stages) == 1:
        return stages[0]
    index = [STAGES.index(s) for s in stages]
    if len(stages) > 2 and index == list(range(index[0], index[-1] + 1)):
        return f"{stages[0]}_to_{stages[-1][1:]}"
    return "_".join([stages[0]] + [s[1:] for s in stages[1:]])


def reused_stages(stages):
    """Earlier-stage outputs this run reads but does not make."""
    needed = {need for stage in stages for need in NEEDS.get(stage, ())}
    return sorted(needed - set(stages))


# Experiment folders

def create_experiment(stages, batch, scenes, settings, *, time=None, root=EXPERIMENTS):
    kind = stage_kind(stages)
    name = unique_name(Path(root), lambda t: experiment_name(kind, batch, t), check_stamp(time) if time else stamp())
    folder = experiment_dir(name, root)
    folder.mkdir(parents=True)
    manifest = dict(schema=EXPERIMENT_SCHEMA, name=name, kind=kind, stages=list(stages), capture_batch=batch,
                    scenes=list(scenes), created_at=taiwan_now().isoformat(), settings=settings, reused={},
                    runs=[], status="running")
    write_json(folder / MANIFEST, manifest)
    return name


def load_experiment(name, root=EXPERIMENTS):
    path = experiment_dir(name, root) / MANIFEST
    if not path.is_file():
        raise ValueError(f"No experiment {name} (missing {path})")
    data = read_json(path)
    if data.get("schema") != EXPERIMENT_SCHEMA:
        raise ValueError(f"Unsupported experiment manifest: {path}")
    return data


def save_experiment(manifest, root=EXPERIMENTS):
    write_json(experiment_dir(manifest["name"], root) / MANIFEST, manifest)


def check_reuse(source, capture_batch, settings, stages, root=EXPERIMENTS):
    """Raise ValueError when experiment `source` cannot supply `stages` for an experiment with these settings:
    another capture batch, or s04/s05 outputs made with another object list."""
    if not stages or not (experiment_dir(source, root) / MANIFEST).is_file():
        return
    source_manifest = load_experiment(source, root)
    if source_manifest["capture_batch"] != capture_batch:
        raise ValueError(f"{source} uses capture batch {source_manifest['capture_batch']}, not {capture_batch}")
    if {"s04", "s05"} & set(stages):
        theirs = effective_settings(source_manifest["settings"])["object_list"]
        ours = effective_settings(settings)["object_list"]
        if str(theirs) != str(ours):
            raise ValueError(f"{source} described objects with --object-list {theirs}, this experiment uses "
                             f"{ours}; give --object-list {theirs} to reuse its outputs")


def copy_reused(manifest, source, stages, *, root=EXPERIMENTS, note=None):
    """Copy the stage folders of `stages` for every scene from experiment `source`, with their usage records."""
    from scene_graph.core.usage_log import UsageLog

    if not stages:
        return {}
    check_reuse(source, manifest["capture_batch"], manifest["settings"], stages, root)
    name, copied = manifest["name"], {}
    for stage in stages:
        folder = STAGE_FOLDERS[STAGE_IDS[stage]]
        for scene in manifest["scenes"]:
            src = run_scene_dir(source, scene, root) / folder
            if not src.is_dir():
                raise ValueError(f"{source} has no {folder} for {scene} to reuse")
            dst = run_scene_dir(name, scene, root) / folder
            if dst.exists():
                raise ValueError(f"{dst} already exists; reused outputs are never overwritten")
            shutil.copytree(src, dst)
        copied[stage] = dict(source=source, folder=folder, note=note)
    stage_names = {STAGE_IDS[s] for s in stages}
    log = UsageLog(usage_log_path(name, root))
    for record in UsageLog(usage_log_path(source, root)).read():
        if record["stage"] in stage_names and record["scene"] in manifest["scenes"]:
            record = dict(record)
            record["reused_from"] = record.get("reused_from") or source
            log.append(record)
    manifest["reused"].update(copied)
    save_experiment(manifest, root)
    return copied


def capture_dir_for(manifest, scene, root=CAPTURES):
    from scene_graph.core.storage import capture_dir

    return capture_dir(manifest["capture_batch"], scene, root)


__all__ = ["BATCH_SCHEMA", "EXPERIMENT_SCHEMA", "FULL", "NEEDS", "NOT_IMPLEMENTED", "STAGES", "STAGE_IDS",
           "capture_dir_for", "check_reuse", "copy_reused", "create_experiment", "load_batch", "load_experiment",
           "new_capture_batch", "parse_experiment_name", "parse_stages", "reused_stages", "save_experiment",
           "scene_set", "stage_kind", "write_batch_manifest"]


# Running stages inside an experiment

DEFAULT_SETTINGS = dict(model="qwen3_8_27b", describe_model=None, think="on", camera=True, reference_view="v1",
                        merge=["text_basic:2,3,4", "image_direct:4"], object_list=DEFAULT_OBJECT_LIST)


def effective_settings(settings):
    """Stored settings over the defaults. Experiments made before --object-list existed ran without a list."""
    merged = {**DEFAULT_SETTINGS, **settings}
    if "object_list" not in settings:
        merged["object_list"] = OFF
    return merged


@dataclass
class RunContext:
    """What a stage needs to run inside an experiment: its manifest, folders, settings and models.

    Each stage's experiment_step(ctx, scene, ...) turns this into the stage's own input and output paths.
    """
    manifest: dict
    root: Path = EXPERIMENTS
    captures: Path = CAPTURES
    model_loader: object = None
    _models: dict = field(default_factory=dict)
    _object_lists: dict = field(default_factory=dict)

    @property
    def name(self):
        return self.manifest["name"]

    @property
    def settings(self):
        return effective_settings(self.manifest["settings"])

    @property
    def object_list(self):
        """The ObjectList of the experiment's object_list setting, or None when it is off."""
        value = self.settings["object_list"]
        if value not in self._object_lists:
            self._object_lists[value] = load_object_list(value)
        return self._object_lists[value]

    @property
    def log(self):
        from scene_graph.core.usage_log import UsageLog

        return UsageLog(usage_log_path(self.name, self.root))

    def capture(self, scene):
        return capture_dir(self.manifest["capture_batch"], scene, self.captures)

    def model(self, key, prepare=True):
        """key: 'model' (merge model) or 'describe_model' (defaults to the merge model)."""
        config = self.settings[key] or self.settings["model"]
        if config not in self._models:
            loader = self.model_loader
            if loader is None:
                from scene_graph.models import load_model as loader
            self._models[config] = [loader(config), False]
        model, ready = self._models[config]
        if prepare and not ready:
            model.prepare()
            self._models[config][1] = True
        return model
