"""One row per score: object and relation scores plus the cost of building that graph.

Cost of a condition = model calls that produced it, retries included:
- describe (single view): the description of that view;
- text methods: descriptions of the input views plus the merge requests;
- image methods: the merge request only.
Descriptions are shared by several conditions, so the batch total counts each once.
"""

import csv
import io

from scene_graph.core.schemas import validate
from scene_graph.core.storage import STAGE_FOLDERS, read_json, run_scene_dir

TEXT_METHODS = ("text_basic", "text_anchor")
RELATION_COLUMNS = ("on", "inside", "image_left_of", "closer_to_camera")


def load_scores(experiment, scene, root):
    folder = run_scene_dir(experiment, scene, root) / STAGE_FOLDERS["s06_score"]
    scores = []
    for path in sorted(folder.glob("**/score.json")):
        # The score folder name carries the camera setting: .../camera-on/n4_ref-v1/score.json
        scores.append((validate("score", read_json(path)), "camera-on" in path.parts))
    return scores


def _records_for(score, camera, usage):
    prediction = score["prediction"]
    reference = score["truth"]["reference_view"]
    uses_descriptions = prediction["method"] == "describe" or prediction["method"] in TEXT_METHODS
    describe_views = set(prediction["input_views"]) if uses_descriptions else set()
    chosen = []
    for record in usage:
        condition = record["condition"]
        if record["stage"] == "s04_describe":
            if condition.get("view") in describe_views and (record["model"] or {}).get("name") == prediction["model"]:
                chosen.append(record)
        elif record["stage"] == "s05_merge" and record["method"] == prediction["method"]:
            if (condition.get("n") == prediction["n"] and condition.get("reference_view") == reference
                    and condition.get("camera") == camera):
                chosen.append(record)
    return chosen


def _total(records, key):
    values = [r[key] for r in records if r[key] is not None]
    return sum(values) if values else None


def build_rows(scores, usage):
    rows = []
    for score, camera in scores:
        prediction = score["prediction"]
        records = _records_for(score, camera, usage)
        confirmed = score["relations"]["confirmed"]
        rows.append(dict(
            step=score["step"], method=prediction["method"], model=prediction["model"], n=prediction["n"],
            reference_view=score["truth"]["reference_view"], camera=camera,
            input_views=" ".join(prediction["input_views"]),
            object_precision=score["objects"]["precision"], object_recall=score["objects"]["recall"],
            object_f1=score["objects"]["f1"],
            **{f"{r}_f1": confirmed[r]["f1"] for r in RELATION_COLUMNS},
            relation_mean_f1=confirmed["mean_f1"],
            relation_mean_f1_conditional=score["relations"]["confirmed_conditional"]["mean_f1"],
            relation_mean_f1_with_tentative=score["relations"]["all"]["mean_f1"],
            review_tasks=len(score["review_tasks"]),
            seconds=_total(records, "wall_seconds"), calls=len(records),
            failed_attempts=sum(r["status"] == "failed" for r in records),
            repairs=sum(r.get("repairs", 0) for r in records),
            input_tokens=_total(records, "input_tokens"), output_tokens=_total(records, "output_tokens"),
        ))
    order = {"single_view": 0, "full": 1}
    rows.sort(key=lambda r: (order[r["step"]], r["n"], r["method"], r["reference_view"]))
    return rows


def batch_totals(usage):
    return dict(calls=len(usage), seconds=_total(usage, "wall_seconds"),
                input_tokens=_total(usage, "input_tokens"), output_tokens=_total(usage, "output_tokens"),
                failed_attempts=sum(r["status"] == "failed" for r in usage),
                repairs=sum(r.get("repairs", 0) for r in usage))


def to_csv(rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]) if rows else ["step"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def _fmt(value, digits=3):
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def to_markdown(rows, totals, scene, experiment):
    head = ("| step | method | N | ref | camera | object P | object R | object F1 | on | inside | left | closer "
            "| relation F1 | review | seconds | calls | failed | repairs | tokens in | tokens out |")
    lines = [f"# {experiment} / {scene}", "",
             "Relation scores use confirmed edges only. Each row's cost includes the descriptions it used, "
             "so rows that share descriptions count them more than once. failed: answers that could not be "
             "used and were asked again; repairs: fixes applied by rule to an answer instead of asking again.",
             "", head,
             "|" + "|".join(["---"] * (head.count("|") - 1)) + "|"]
    for r in rows:
        lines.append("| " + " | ".join([
            r["step"], r["method"], str(r["n"]), r["reference_view"], "on" if r["camera"] else "off",
            _fmt(r["object_precision"]), _fmt(r["object_recall"]), _fmt(r["object_f1"]),
            *(_fmt(r[f"{c}_f1"]) for c in RELATION_COLUMNS), _fmt(r["relation_mean_f1"]),
            str(r["review_tasks"]), _fmt(r["seconds"], 1), str(r["calls"]), str(r["failed_attempts"]),
            str(r["repairs"]),
            _fmt(r["input_tokens"]), _fmt(r["output_tokens"])]) + " |")
    lines += ["", f"Batch total (each call once): {totals['calls']} calls, {_fmt(totals['seconds'], 1)} s, "
                  f"{_fmt(totals['input_tokens'])} input tokens, {_fmt(totals['output_tokens'])} output tokens, "
                  f"{totals['failed_attempts']} failed attempts, {totals['repairs']} repairs.", ""]
    return "\n".join(lines)
