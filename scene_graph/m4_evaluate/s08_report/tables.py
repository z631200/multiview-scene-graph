"""One row per score: object scores, each relation's scores on its own, and the cost of the graph.

No averages are taken across relations. Markdown shows one table for objects, one per relation
(confirmed edges, the main result) and one for cost; the CSV also has the tentative-included
and conditional variants.

Cost of a condition = model calls that produced it:
- describe (single view): both requests of that view's description;
- text methods: descriptions of the input views plus the merge requests;
- image methods: the merge request only.
Descriptions are shared by several conditions, so the batch total counts each once. Calls copied
from another experiment (reused_from) count in the rows that use them but not in the batch total.
Calls are matched by model setting (label), so two settings of one model keep separate costs.
"""

import csv
import io

from pathlib import Path

from scene_graph.core.schemas import validate
from scene_graph.core.storage import read_json, safe_name

TEXT_METHODS = ("text_basic", "text_anchor")
RELATION_COLUMNS = ("on", "inside", "image_left_of", "closer_to_camera")
COUNT_KEYS = ("precision", "recall", "f1", "hits", "false_positives", "false_negatives", "unscorable")
VARIANTS = ("confirmed", "all", "confirmed_conditional", "all_conditional")


def load_scores(folders):
    """Every score.json under the given folders (06_score/ folders, or s06 --output-dir folders)."""
    scores = []
    for path in sorted({p for folder in folders for p in Path(folder).glob("**/score.json")}):
        # The score folder name carries the camera setting: .../camera-on/n4_ref-order1/score.json
        scores.append((validate("score", read_json(path)), "camera-on" in path.parts))
    return scores


def _call_label(record):
    """The model setting of a call; older logs only have the model name."""
    model = record["model"] or {}
    return safe_name(model.get("label") or model.get("name") or "-")


def _records_for(score, camera, usage):
    prediction = score["prediction"]
    calls = prediction.get("calls") or dict(model=prediction["model"], describer=None)
    model = safe_name(calls["model"])
    describer = model if prediction["method"] == "describe" else safe_name(calls["describer"] or calls["model"])
    reference = score["truth"]["reference_view"]
    uses_descriptions = prediction["method"] == "describe" or prediction["method"] in TEXT_METHODS
    describe_views = set(prediction["input_views"]) if uses_descriptions else set()
    chosen = []
    for record in usage:
        if record["scene"] != score["scene"] or record.get("_only") not in (None, prediction["model"]):
            continue
        condition = record["condition"]
        if record["stage"] == "s04_describe":
            if condition.get("view") in describe_views and _call_label(record) == describer:
                chosen.append(record)
        elif (record["stage"] == "s05_merge" and record["method"] == prediction["method"]
              and _call_label(record) == model):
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
        row = dict(scene=score["scene"], step=score["step"], method=prediction["method"], model=prediction["model"],
                   n=prediction["n"], status=prediction.get("status"), reference_view=score["truth"]["reference_view"], camera=camera,
                   input_views=" ".join(prediction["input_views"]),
                   **{f"object_{k}": score["objects"][k] for k in COUNT_KEYS if k != "unscorable"},
                   ignored=len(score.get("ignored_predictions", [])), review_tasks=len(score["review_tasks"]))
        for variant in VARIANTS:
            for relation in RELATION_COLUMNS:
                counts = score["relations"][variant][relation]
                keys = COUNT_KEYS if variant == "confirmed" else ("f1",)
                prefix = relation if variant == "confirmed" else f"{relation}_{variant}"
                row.update({f"{prefix}_{k}": counts[k] for k in keys})
        row.update(seconds=_total(records, "wall_seconds"), calls=len(records),
                   failed_calls=sum(r["status"] == "failed" for r in records),
                   input_tokens=_total(records, "input_tokens"), output_tokens=_total(records, "output_tokens"),
                   thinking_tokens=_total(records, "thinking_tokens"))
        rows.append(row)
    order = {"single_view": 0, "full": 1}
    rows.sort(key=lambda r: (r["scene"], order[r["step"]], r["n"], r["method"], r["reference_view"], r["model"]))
    return rows


def batch_totals(usage):
    """Calls made in this experiment, each once; calls copied from another experiment are counted apart."""
    own = [r for r in usage if not r.get("reused_from")]
    return dict(calls=len(own), seconds=_total(own, "wall_seconds"),
                input_tokens=_total(own, "input_tokens"), output_tokens=_total(own, "output_tokens"),
                failed_calls=sum(r["status"] == "failed" for r in own), reused_calls=len(usage) - len(own))


def to_csv(rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]) if rows else ["step"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def _fmt(value, digits=3):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _table(title, columns, rows, cells):
    head = ["scene", "step", "method", "model", "N", "ref", "camera"] + columns
    lines = [f"## {title}", "", "| " + " | ".join(head) + " |", "|" + "|".join(["---"] * len(head)) + "|"]
    for r in rows:
        key = [r["scene"], r["step"], r["method"], r["model"], str(r["n"]), r["reference_view"], "on" if r["camera"] else "off"]
        lines.append("| " + " | ".join(key + cells(r)) + " |")
    return lines + [""]


def to_markdown(rows, totals, experiment):
    lines = [f"# {experiment}", "",
             "P = TP / (TP + FP), R = TP / (TP + FN), F1 = 2PR / (P + R). — means undefined (a zero "
             "denominator). Relation tables use confirmed edges only; each relation is scored on its own. "
             "Comparison of the model settings: comparison.md.", ""]
    lines += _table("Objects", ["P", "R", "F1", "hits", "FP", "FN", "ignored", "review"], rows, lambda r: [
        _fmt(r["object_precision"]), _fmt(r["object_recall"]), _fmt(r["object_f1"]), str(r["object_hits"]),
        str(r["object_false_positives"]), str(r["object_false_negatives"]), str(r["ignored"]),
        str(r["review_tasks"])])
    for relation in RELATION_COLUMNS:
        lines += _table(relation, ["P", "R", "F1", "hits", "FP", "FN", "unscorable"], rows, lambda r, x=relation: [
            _fmt(r[f"{x}_precision"]), _fmt(r[f"{x}_recall"]), _fmt(r[f"{x}_f1"]), str(r[f"{x}_hits"]),
            str(r[f"{x}_false_positives"]), str(r[f"{x}_false_negatives"]), str(r[f"{x}_unscorable"])])
    lines += _table("Cost", ["seconds", "calls", "failed calls", "tokens in", "tokens out"], rows, lambda r: [
        _fmt(r["seconds"], 1), str(r["calls"]), str(r["failed_calls"]), _fmt(r["input_tokens"]),
        _fmt(r["output_tokens"])])
    lines += ["Each row's cost includes the descriptions it used, so rows that share descriptions count them "
              "more than once. A failed call is a build failure (the condition is scored as an empty graph).", "",
              f"Batch total (each call once): {totals['calls']} calls, {_fmt(totals['seconds'], 1)} s, "
              f"{_fmt(totals['input_tokens'])} input tokens, {_fmt(totals['output_tokens'])} output tokens, "
              f"{totals['failed_calls']} failed calls."
              + (f" {totals['reused_calls']} calls copied from other experiments are left out of this total."
                 if totals.get("reused_calls") else ""), ""]
    return "\n".join(lines)
