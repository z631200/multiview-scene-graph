"""Score a batch of prediction graphs. Predictions scored against the same truth file share
one left/right and near/far scope, so their relation recalls use the same denominator: that is why all
models of an experiment are scored in one batch (docs/scoring.md)."""

from pathlib import Path

from scene_graph.core import scene_files
from scene_graph.core.config import read_config
from scene_graph.core.manifest import build_manifest, read_manifest, write_manifest
from scene_graph.core.schemas import validate
from scene_graph.core.storage import ROOT, SCORE_STEPS, condition_dir, new_output_dir, safe_name, shown_path, write_json
from scene_graph.core.metrics import counts
from scene_graph.m4_evaluate.s06_score.object_match import ignored_predictions, match_objects
from scene_graph.m4_evaluate.s06_score.relation_check import check_relations, mapped_edges, scope_pairs

CONFIG_FILE = ROOT / "configs" / "stages" / "s06_score.yaml"
SCORE_FILE = "score.json"
TRUTH_KIND = {"single_view": "visible", "full": "full"}


def load_rules(path=CONFIG_FILE):
    config = read_config(path)
    gap = config.get("min_horizontal_gap")
    if not isinstance(gap, (int, float)) or not 0 <= gap < 1:
        raise ValueError(f"{path}: min_horizontal_gap must be a number from 0 to 1")
    return dict(min_horizontal_gap=float(gap), synonyms=config.get("synonyms") or {})


def view_regions(truth_dir):
    """view -> {object id: left/center/right} from every visible truth graph in the folder; None for objects
    the view shows with too few pixels to count."""
    regions = {}
    for path in sorted((Path(truth_dir) / "visible").glob("*.json")):
        graph = scene_files.load_graph(path)
        regions[graph["reference_view"]] = {
            **{e["id"]: None for e in graph.get("excluded", []) if e["reason"] == "too_small"},
            **{i: m["image_region"] for i, m in graph["measurements"].items()}}
    return regions


def read_predictions(folders):
    """[(label or None, folder)] -> [dict(folder, label, graph, camera, calls)].

    label replaces the model name in the scores, so graphs of several old experiments can be told apart."""
    items, seen = [], {}
    for label, folder in folders:
        graph, settings = scene_files.load_graph(folder), read_manifest(folder).get("settings", {})
        if graph["graph_kind"] not in ("visible_prediction", "full_prediction"):
            raise ValueError(f"Not a prediction graph: {folder}")
        describer = settings.get("describer")
        if not describer and settings.get("describe_dir"):  # made before the describer was recorded
            describer = Path(settings["describe_dir"]).name
        item = dict(folder=Path(folder), label=safe_name(label or graph["model"]), graph=graph,
                    camera=bool(settings.get("camera", False)),
                    calls=dict(model=(settings.get("model") or {}).get("label") or graph["model"],
                               describer=describer))
        key = (graph["scene"], graph["method"], item["label"], item["camera"], graph["n"], graph["reference_view"])
        if key in seen:
            raise ValueError(f"{folder} and {seen[key]} would both be scored as {item['label']}; "
                             "name them with --predictions <name>=<folder>")
        seen[key] = folder
        items.append(item)
    return items


def score_batch(step, truth_dir, predictions, rules):
    """predictions: read_predictions(...). Return [(prediction item, truth_path, score)]."""
    regions = view_regions(truth_dir)
    items = []
    for item in predictions:
        prediction = item["graph"]
        truth_path = scene_files.truth_graph_path(truth_dir, TRUTH_KIND[step], prediction["reference_view"])
        truth = scene_files.load_graph(truth_path)
        if truth["scene"] != prediction["scene"]:
            raise ValueError(f"{item['folder']}: scene differs from truth")
        matches, review = match_objects(prediction["nodes"], truth["nodes"], regions, rules["synonyms"])
        ignored = ignored_predictions(prediction["nodes"], matches, review, truth, rules["synonyms"])
        items.append(dict(source=item, truth_path=truth_path, truth=truth, prediction=prediction, matches=matches,
                          review=review, ignored=ignored,
                          edges=mapped_edges(prediction, matches, {i["prediction"] for i in ignored})))
    groups = {}
    for item in items:
        groups.setdefault(item["truth_path"], []).append(item)
    scope = {path: scope_pairs([item["edges"] for item in group]) for path, group in groups.items()}
    results = []
    for item in items:
        truth, prediction, matches = item["truth"], item["prediction"], item["matches"]
        matched_truth = {m["truth"] for m in matches}
        settled = {m["prediction"] for m in matches} | {i["prediction"] for i in item["ignored"]}
        relations, records = check_relations(truth, item["edges"], matched_truth, scope[item["truth_path"]],
                                             rules["min_horizontal_gap"])
        unmatched_predictions = sorted(n["id"] for n in prediction["nodes"] if n["id"] not in settled)
        unmatched_truth = sorted(n["id"] for n in truth["nodes"] if n["id"] not in matched_truth)
        score = dict(
            schema="score/v1", scene=prediction["scene"], step=step,
            truth=dict(path=shown_path(item["truth_path"]), graph_kind=truth["graph_kind"],
                       reference_view=truth["reference_view"]),
            prediction=dict(path=shown_path(item["source"]["folder"]), graph_kind=prediction["graph_kind"],
                            method=prediction["method"], model=item["source"]["label"], n=prediction["n"],
                            input_views=prediction["input_views"], status=prediction["status"],
                            calls=item["source"]["calls"]),
            object_matches=matches, unmatched_predictions=unmatched_predictions, unmatched_truth=unmatched_truth,
            ignored_predictions=item["ignored"],
            review_tasks=[dict(id=f"m{i}", **task) for i, task in enumerate(item["review"], 1)],
            objects=counts(len(matches), len(unmatched_predictions), len(unmatched_truth)),
            relations=relations, relation_records=records)
        results.append((item["source"], item["truth_path"], validate("score", score)))
    return results


def write_scores(step, truth_dir, prediction_dirs, output_dir, rules_path=CONFIG_FILE):
    """Score into <output_dir>/<step>/<method>/<model>/camera-<on|off>/n<k>_ref-<view>/score.json.

    output_dir is the stage folder: 06_score/ inside an experiment, or --output-dir with paths.
    prediction_dirs: folders, or (label, folder) pairs. The whole <step>/ folder appears at once, so a
    stopped run never leaves part of a batch.
    """
    if step not in SCORE_STEPS:
        raise ValueError(f"step must be one of {SCORE_STEPS}")
    rules = load_rules(rules_path)
    predictions = read_predictions([p if isinstance(p, tuple) else (None, p) for p in prediction_dirs])
    batch = [shown_path(p["folder"]) for p in predictions]
    models = sorted({p["label"] for p in predictions})
    scored = score_batch(step, truth_dir, predictions, rules)
    written = []
    with new_output_dir(Path(output_dir) / step) as step_folder:
        for source, truth_path, score in scored:
            prediction = score["prediction"]
            place = (prediction["method"], prediction["model"], source["camera"], prediction["n"],
                     score["truth"]["reference_view"])
            target = condition_dir(step_folder, *place)
            status = "needs_review" if score["review_tasks"] else "complete"
            write_json(target / SCORE_FILE, score)
            write_manifest(target, build_manifest(
                "s06_score", method=prediction["method"], status=status,
                review_tasks=len(score["review_tasks"]), outputs=[SCORE_FILE],
                inputs={"prediction": source["folder"] / scene_files.GRAPH_FILE, "truth": truth_path,
                        "rules": rules_path},
                settings=dict(step=step, rules=rules, models=models, batch=batch)))
            written.append((condition_dir(Path(output_dir) / step, *place), score, status))
    return written
