"""manifest.json: what an output folder was made from, with which settings and code.

Every stage writes one manifest into each output folder. Downstream stages and the
pipeline runner read only manifests and declared files, never another stage's code.
"""

from datetime import datetime, timezone
from pathlib import Path
import subprocess

from scene_graph.core.storage import ROOT, read_json, sha256_file, shown_path, write_json

MANIFEST_NAME = "manifest.json"
MANIFEST_SCHEMA = "manifest/v1"

# complete: finished; needs_review: results written but manual tasks remain; failed: unusable.
STATUSES = ("complete", "needs_review", "failed")
EXIT_CODES = {"complete": 0, "needs_review": 2, "failed": 1}


def now():
    return datetime.now(timezone.utc).isoformat()


def code_version():
    """Git commit of the code that produced the output, and whether the tree had edits."""
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "scene_graph"], cwd=ROOT,
                                    capture_output=True, text=True, check=True).stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        return dict(commit=None, uncommitted_changes=None)
    return dict(commit=commit, uncommitted_changes=dirty)


def describe_inputs(inputs):
    """{name: path} -> {name: {path, sha256}}; paths inside the project are stored relative."""
    result = {}
    for name, path in sorted(inputs.items()):
        result[name] = dict(path=shown_path(path), sha256=sha256_file(path))
    return result


def source_version(*modules):
    """Short hash of the source files holding prompts and answer formats, used as a prompt version."""
    import hashlib

    digest = hashlib.sha256()
    for module in modules:
        digest.update(Path(module.__file__).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:8]


def build_manifest(stage, *, inputs=None, settings=None, method=None, status="complete",
                   outputs=None, review_tasks=0, error=None):
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    return dict(
        schema=MANIFEST_SCHEMA, stage=stage, method=method, status=status,
        created_at=now(), code=code_version(),
        inputs=describe_inputs(inputs or {}), settings=settings or {},
        outputs=sorted(outputs or []), review_tasks=review_tasks, error=error,
    )


def write_manifest(folder, manifest):
    write_json(Path(folder) / MANIFEST_NAME, manifest)


def read_manifest(folder):
    manifest = read_json(Path(folder) / MANIFEST_NAME)
    if manifest.get("schema") != MANIFEST_SCHEMA:
        raise ValueError(f"Unsupported manifest in {folder}")
    return manifest


def is_usable(folder):
    """True when the folder has a manifest whose results can be used downstream."""
    path = Path(folder) / MANIFEST_NAME
    return path.is_file() and read_manifest(folder)["status"] in ("complete", "needs_review")


def exit_code(status):
    return EXIT_CODES[status]
