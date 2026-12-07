"""Data locations built from experiment conditions, plus write-once file helpers.

Layout (folder times are Taiwan time, YYMMDD_HHmm):

    outputs/ai2thor/<time>-<scope>/                         capture batch
        manifest.json                                       scenes actually captured, settings
        <scene>/01_capture/
    outputs/experiments/<time>-<type>--capture-<batch>/     one experiment
        manifest.json, run_summary.md, usage.jsonl          shared by all scenes
        08_report/<time>/                                   tables over all scenes
        <scene>/02_view_order/
        <scene>/03_ground_truth/visible/<v>.json, full/<v>.json
        <scene>/04_describe/<model>/<v>/
        <scene>/05_merge/<method>/<model>/camera-<on|off>/n<k>_ref-v<r>/
        <scene>/06_score/<single_view|full>/<same parts as 05_merge>/
        <scene>/07_questions/<method>/<model>/n<k>/

<type> names the stages one run executed: full (s02 to s08), s05 (one stage),
s03_to_05 (s03, s04, s05) or s03_05 (s03 and s05 only).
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
CAPTURES = OUTPUTS / "ai2thor"
EXPERIMENTS = OUTPUTS / "experiments"
TAIWAN = timezone(timedelta(hours=8), "Asia/Taipei")

STAGE_FOLDERS = {
    "s01_capture": "01_capture",
    "s02_view_order": "02_view_order",
    "s03_ground_truth": "03_ground_truth",
    "s04_describe": "04_describe",
    "s05_merge": "05_merge",
    "s06_score": "06_score",
    "s07_questions": "07_questions",
    "s08_report": "08_report",
}

VIEW_PATTERN = re.compile(r"v[1-8]")
STAMP_PATTERN = re.compile(r"\d{6}_\d{4}(?:_\d{2})?")
CAPTURE_MARK = "--capture-"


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
        raise ValueError(f"View must be v1..v8: {view!r}")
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


def capture_batch_name(scope, time):
    return f"{check_stamp(time)}-{safe_name(scope)}"


def experiment_name(kind, batch, time):
    return f"{check_stamp(time)}-{safe_name(kind)}{CAPTURE_MARK}{batch}"


def parse_experiment_name(name):
    """'261206_1700-s03_05--capture-261206_1430-FloorPlan1' -> (time, kind, batch)."""
    head, mark, batch = str(name).partition(CAPTURE_MARK)
    time, dash, kind = head.partition("-")
    if not (mark and dash and batch and kind) or not STAMP_PATTERN.fullmatch(time):
        raise ValueError(f"Not an experiment folder name: {name!r}")
    return time, kind, batch


def unique_name(parent, make, time):
    """make(time) with _02, _03 ... added to the time while that folder already exists."""
    candidate, number = time, 1
    while (Path(parent) / make(candidate)).exists():
        number += 1
        candidate = f"{time}_{number:02d}"
    return make(candidate)


# Capture batches (shared by every experiment)

def capture_batch_dir(batch, root=CAPTURES):
    return Path(root) / safe_name(batch)


def capture_dir(batch, scene, root=CAPTURES):
    return capture_batch_dir(batch, root) / safe_name(scene) / STAGE_FOLDERS["s01_capture"]


# Experiment-level data

def experiment_dir(experiment, root=EXPERIMENTS):
    return Path(root) / safe_name(experiment)


def run_scene_dir(experiment, scene, root=EXPERIMENTS):
    return experiment_dir(experiment, root) / safe_name(scene)


def stage_dir(experiment, scene, stage, root=EXPERIMENTS):
    """A scene's folder for one stage, e.g. stage s05_merge -> <scene>/05_merge."""
    return run_scene_dir(experiment, scene, root) / STAGE_FOLDERS[stage]


def condition_dir(base, method, model, camera, n, reference_view):
    """<base>/<method>/<model>/camera-<on|off>/n<k>_ref-v<r>, as in 05_merge and 06_score/<step>."""
    return Path(base).joinpath(*condition_parts(method, model, camera, n, reference_view))


def view_order_dir(experiment, scene, root=EXPERIMENTS):
    return run_scene_dir(experiment, scene, root) / STAGE_FOLDERS["s02_view_order"]


def ground_truth_dir(experiment, scene, root=EXPERIMENTS):
    return run_scene_dir(experiment, scene, root) / STAGE_FOLDERS["s03_ground_truth"]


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


def questions_dir(experiment, scene, method, model, n, root=EXPERIMENTS):
    return run_scene_dir(experiment, scene, root).joinpath(
        STAGE_FOLDERS["s07_questions"], safe_name(method), safe_name(model), f"n{check_n(n)}")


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
