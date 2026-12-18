"""Check the boxes of object_grounding runs against the truth masks of the same photos.

    python3 -m grounding_check outputs/grounding/<run> [more runs] [--name test]

Every run is read as it is (its records/manifest.json names the processed data and the scene). The photo of each
view is checked against the data before anything is counted. The result goes to outputs/grounding_check/<time>/:
objects.csv (one row per object and box answer), views.csv and summary.md (per model, all views together).
object_grounding itself never reads the truth; this check is separate and only reads its files.
"""

import csv
from pathlib import Path

from scene_graph.core import scene_files, stage_cli
from scene_graph.core.config import read_config
from scene_graph.core.manifest import now
from scene_graph.core.storage import (OUTPUTS, PROCESSED, ROOT, processed_stage_dir, read_json, safe_name,
                                      shown_path, stamp, unique_name, write_json)

from grounding_check.check import IOU_HIT, check_view, summarize, truth_objects

CHECKS = OUTPUTS / "grounding_check"
SYNONYMS_FILE = ROOT / "configs" / "stages" / "s06_score.yaml"
OBJECT_FIELDS = ["run", "scene", "source", "view", "answer", "id", "category", "truth_type", "boxes", "valid_boxes",
                 "same_type_truth", "several", "best_iou", "center_on_type", "matched_truth", "matched_iou", "hit",
                 "stated_region", "box_region"]
SUMMARY_FIELDS = ["objects", "exactly_one_box", "no_valid_box", "checked", "mean_best_iou", "best_iou_hit",
                  "center_on_type", "one_to_one_hit", "several_checked", "several_one_to_one_hit", "region_agrees"]


def build_parser():
    parser = stage_cli.new_parser("python3 -m grounding_check", __doc__)
    parser.add_argument("runs", nargs="+", help="Folders in outputs/grounding/")
    parser.add_argument("--name", help="Added to the folder name")
    return parser


def run_rows(folder, processed, synonyms):
    """All object rows of one grounding run."""
    folder = Path(folder)
    manifest = read_json(folder / "records" / "manifest.json")
    scene = manifest["scene"]
    capture_dir = processed_stage_dir(manifest["data"], scene, "s01", processed)
    order = scene_files.load_view_order(processed_stage_dir(manifest["data"], scene, "s02", processed))
    capture = scene_files.load_capture(capture_dir)
    types = {o["objectId"]: o["objectType"] for o in scene_files.load_objects(capture_dir, capture).values()}
    truth, rows = {}, []
    for answer_path in sorted((folder / "records").glob("*/*/boxes*.json")):
        answer = read_json(answer_path)
        view = answer["view"]
        record = scene_files.capture_view(capture, scene_files.capture_view_name(order, view))
        if answer["scene"] != scene or answer["image"] != record["image"]:
            raise ValueError(f"{answer_path} is not about the photo of {scene} {view} in {manifest['data']}")
        if view not in truth:
            truth[view] = truth_objects(scene_files.load_masks(capture_dir, record), types)
        place = dict(run=folder.name, scene=scene, source=answer_path.parent.parent.name, view=view,
                     answer=answer_path.stem)
        rows += [dict(place, **row) for row in check_view(answer, truth[view], synonyms)]
    return rows


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def groups(rows, keys):
    found = {}
    for row in rows:
        found.setdefault(tuple(row[k] for k in keys), []).append(row)
    return found


def summary_text(runs, by_source):
    lines = ["# Box check", "", f"Runs: {', '.join(runs)}", "",
             f"Hit: IoU >= {IOU_HIT} with the bounding box of a truth mask of the same type. "
             "`checked` counts objects with a valid box and a truth type that is visible in the view.", "",
             "| model | " + " | ".join(SUMMARY_FIELDS) + " |", "|---" * (len(SUMMARY_FIELDS) + 1) + "|"]
    for (source,), rows in sorted(by_source.items()):
        values = summarize(rows)
        lines.append(f"| {source} | " + " | ".join("-" if values[k] is None else str(values[k])
                                                  for k in SUMMARY_FIELDS) + " |")
    return "\n".join(lines) + "\n"


def main(argv=None, root=CHECKS, processed=PROCESSED, out=print):
    args = build_parser().parse_args(argv)
    try:
        synonyms = read_config(SYNONYMS_FILE).get("synonyms") or {}
        rows = [row for folder in args.runs for row in run_rows(folder, processed, synonyms)]
        if not rows:
            raise ValueError("No boxes*.json in the given runs")
        make = lambda time: f"{time}-{safe_name(args.name)}" if args.name else time
        folder = Path(root) / unique_name(root, make, stamp())
        folder.mkdir(parents=True)
        write_csv(folder / "objects.csv", rows, OBJECT_FIELDS)
        views = [dict(dict(zip(("source", "scene", "view", "answer"), key)), **summarize(items))
                 for key, items in sorted(groups(rows, ("source", "scene", "view", "answer")).items())]
        write_csv(folder / "views.csv", views, ["source", "scene", "view", "answer"] + SUMMARY_FIELDS)
        runs = [shown_path(Path(r)) for r in args.runs]
        (folder / "summary.md").write_text(summary_text(runs, groups(rows, ("source",))), encoding="utf-8")
        write_json(folder / "manifest.json", dict(schema="grounding_check/v1", created_at=now(), runs=runs,
                                                  iou_hit=IOU_HIT, synonyms=shown_path(SYNONYMS_FILE)))
        out(f"Output: {shown_path(folder)}")
        return 0
    except (ValueError, OSError, KeyError) as exc:
        out(f"Error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
