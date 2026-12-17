"""Data locations built from experiment conditions, plus write-once file helpers.

Layout (folder times are Taiwan time, YYMMDD_HHmm):

    scene_graph/m1_ai2thor/scenes/<scene>/<capture time>/   raw scenes downloaded from Colab; only read
    outputs/processed/<time>-<scope>-<rules>/               scenes prepared by m2_process
        manifest.json                                       source scenes and processing rules
        <scene>/00_raw_objects/                              observations and annotated views
        <scene>/01_special_objects/                         capture.json, objects.json, changes.json, masks/
        <scene>/02_view_order/
        <scene>/03_ground_truth/visible/<v>.json, full/<v>.json
    outputs/experiments/<time>-<stages>[-<name>]/           one experiment of m3_generate and m4_evaluate
        manifest.json, run_summary.md, usage.jsonl          shared by all scenes and models
        08_report/<time>/                                   tables over all scenes
        <scene>/04_describe/<model label>/<v>/
        <scene>/05_merge/<method>/<model label>/camera-<on|off>/n<k>_ref-<view>/
        <scene>/06_score/<single_view|full>/<same parts as 05_merge>/

<stages> names the stages an experiment was made for: s04, s04_to_08 or s04_06.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[2]
OUTPUTS = ROOT / "outputs"
SCENES = ROOT / "scene_graph" / "m1_ai2thor" / "scenes"
PROCESSED = OUTPUTS / "processed"
EXPERIMENTS = OUTPUTS / "experiments"
TAIWAN = timezone(timedelta(hours=8), "Asia/Taipei")

STAGE_FOLDERS = {
    "s00_raw_objects": "00_raw_objects",
    "s01_special_objects": "01_special_objects",
    "s02_view_order": "02_view_order",
    "s03_ground_truth": "03_ground_truth",
    "s04_describe": "04_describe",
    "s05_merge": "05_merge",
    "s06_score": "06_score",
    "s07_questions": "07_questions",
    "s08_report": "08_report",
}

STAGE_IDS = {key.split("_")[0]: key for key in STAGE_FOLDERS}  # s02 -> s02_view_order

COMPARISON_FILE = "comparison.md"  # in 08_report/<time>/, shown in run_summary.md

# Ordered views are order1, order2, ...; the photos of the raw scene are view_01, view_02, ... in capture order.
# Data made before 261211 calls the ordered views v1, v2, ...; it can still be read.
VIEW_PATTERN = re.compile(r"(order|v)[1-8]")
STAMP_PATTERN = re.compile(r"\d{6}_\d{4}(?:_\d{2})?")


class OutputExistsError(FileExistsError):
    """A finished output already exists; outputs are never overwritten."""


def safe_name(value):
    """Turn an identifier (scene, model, method) into one safe folder name."""
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value)).strip("._")
    if not name:
        raise ValueError(f"Empty identifier: {value!r}")
    return name


def check_view(view):
    if not isinstance(view, str) or not VIEW_PATTERN.fullmatch(view):
        raise ValueError(f"View must be order1..order8: {view!r}")
    return view


def check_n(n):
    if type(n) is not int or not 1 <= n <= 8:
        raise ValueError(f"n must be an integer from 1 to 8: {n!r}")
    return n


# Names

def taiwan_now():
    return datetime.now(TAIWAN)


def stamp(moment=None):
    """Folder time in Taiwan time: 261206_1530."""
    return (moment or taiwan_now()).astimezone(TAIWAN).strftime("%y%m%d_%H%M")


def check_stamp(value):
    if not STAMP_PATTERN.fullmatch(str(value)):
        raise ValueError(f"Time must look like 261206_1530 (optionally _02): {value!r}")
    return value


def processed_name(scope, rules, time):
    return f"{check_stamp(time)}-{safe_name(scope)}-{safe_name(rules)}"


def experiment_name(kind, time, name=None):
    return f"{check_stamp(time)}-{safe_name(kind)}" + (f"-{safe_name(name)}" if name else "")


def folder_name(value):
    """The name of an experiment or processed folder given as a name or as a path to it."""
    return Path(str(value)).name


def unique_name(parent, make, time):
    """make(time) with _02, _03 ... added to the time while that folder already exists."""
    candidate, number = time, 1
    while (Path(parent) / make(candidate)).exists():
        number += 1
        candidate = f"{time}_{number:02d}"
    return make(candidate)


# Processed scenes (shared by every experiment)

def processed_dir(name, root=PROCESSED):
    return Path(root) / safe_name(name)


def stage_folder(stage):
    """02_view_order for s02 or s02_view_order."""
    return STAGE_FOLDERS[STAGE_IDS.get(stage, stage)]


def processed_stage_dir(name, scene, stage, root=PROCESSED):
    """A scene's folder for s00 through s03, e.g. stage s02 -> <scene>/02_view_order."""
    return processed_dir(name, root) / safe_name(scene) / stage_folder(stage)


# Experiment-level data

def experiment_dir(experiment, root=EXPERIMENTS):
    return Path(root) / safe_name(experiment)


def run_scene_dir(experiment, scene, root=EXPERIMENTS):
    return experiment_dir(experiment, root) / safe_name(scene)


def stage_dir(experiment, scene, stage, root=EXPERIMENTS):
    """A scene's folder for one stage, e.g. stage s05 -> <scene>/05_merge."""
    return run_scene_dir(experiment, scene, root) / stage_folder(stage)


def condition_dir(base, method, model, camera, n, reference_view):
    """<base>/<method>/<model>/camera-<on|off>/n<k>_ref-<view>, as in 05_merge and 06_score/<step>."""
    return Path(base).joinpath(*condition_parts(method, model, camera, n, reference_view))


def describe_dir(experiment, scene, model, root=EXPERIMENTS):
    return run_scene_dir(experiment, scene, root) / STAGE_FOLDERS["s04_describe"] / safe_name(model)


def condition_parts(method, model, camera, n, reference_view):
    """Folder parts shared by 05_merge and 06_score for one experimental condition."""
    if type(camera) is not bool:
        raise ValueError("camera must be true or false")
    return (safe_name(method), safe_name(model), "camera-on" if camera else "camera-off",
            f"n{check_n(n)}_ref-{check_view(reference_view)}")


def merge_dir(experiment, scene, method, model, camera, n, reference_view, root=EXPERIMENTS):
    return run_scene_dir(experiment, scene, root).joinpath(
        STAGE_FOLDERS["s05_merge"], *condition_parts(method, model, camera, n, reference_view))


SCORE_STEPS = ("single_view", "full")


def score_dir(experiment, scene, step, method, model, camera, n, reference_view, root=EXPERIMENTS):
    """step: single_view (against visible truth) or full (against full truth)."""
    if step not in SCORE_STEPS:
        raise ValueError(f"step must be one of {SCORE_STEPS}")
    return run_scene_dir(experiment, scene, root).joinpath(
        STAGE_FOLDERS["s06_score"], step, *condition_parts(method, model, camera, n, reference_view))


def report_dir(experiment, root=EXPERIMENTS):
    return experiment_dir(experiment, root) / STAGE_FOLDERS["s08_report"]


def usage_log_path(experiment, root=EXPERIMENTS):
    return experiment_dir(experiment, root) / "usage.jsonl"


def shown_path(path):
    """Paths inside the project are stored relative to it, with forward slashes."""
    path = Path(path).resolve()
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)


# File helpers

def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value):
    """Write one JSON file atomically (temporary file, then rename)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


@contextmanager
def new_output_dir(target):
    """Yield an empty temporary folder; publish it as `target` only if the block succeeds.

    Raises OutputExistsError when `target` already exists, so finished outputs are never
    overwritten and a failed run never leaves a half-written folder at `target`.
    """
    target = Path(target).resolve()
    if target.exists():
        raise OutputExistsError(f"Output already exists; choose a new folder: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=f".{target.name}.", dir=target.parent))
    try:
        yield temporary
        if target.exists():
            raise OutputExistsError(f"Output appeared while writing: {target}")
        temporary.rename(target)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
