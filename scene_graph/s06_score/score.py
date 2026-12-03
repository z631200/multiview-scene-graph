"""Score a batch of prediction graphs. Predictions scored against the same truth file share
one left/right and near/far scope, so their relation recalls use the same denominator."""

from pathlib import Path

from scene_graph.core import scene_files
from scene_graph.core.config import read_config
from scene_graph.core.manifest import build_manifest, read_manifest, write_manifest
from scene_graph.core.schemas import validate
from scene_graph.core.storage import ROOT, RUNS, new_output_dir, score_dir, write_json
from scene_graph.s06_score.metrics import counts
from scene_graph.s06_score.object_match import match_by_sources, match_objects
from scene_graph.s06_score.relation_check import check_relations, mapped_edges, scope_pairs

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
    """view -> {object id: left/center/right} from every visible truth graph in the folder."""
    regions = {}
    for path in sorted((Path(truth_dir) / "visible").glob("v*.json")):
        graph = scene_files.load_graph(path)
        regions[graph["reference_view"]] = {i: m["image_region"] for i, m in graph["measurements"].items()}
    return regions


def oracle_sources(folder, input_views):
    """local id -> simulator id when the prediction was built from true object lists, else None."""
    truth_dir = read_manifest(folder).get("settings", {}).get("truth_dir")
    if not truth_dir:
        return None
    truth_dir = Path(truth_dir) if Path(truth_dir).is_absolute() else ROOT / truth_dir
    return {o["local_id"]: o["object_id"] for view in input_views
            for o in scene_files.load_object_list(truth_dir, view)["objects"]}


def score_batch(step, truth_dir, prediction_dirs, rules):
    """Return [(prediction_dir, truth_path, score)]."""
    regions = view_regions(truth_dir)
    items = []
    for folder in prediction_dirs:
        prediction = scene_files.load_graph(folder)
        if prediction["graph_kind"] not in ("visible_prediction", "full_prediction"):
            raise ValueError(f"Not a prediction graph: {folder}")
        truth_path = scene_files.truth_graph_path(truth_dir, TRUTH_KIND[step], prediction["reference_view"])
        truth = scene_files.load_graph(truth_path)
        if truth["scene"] != prediction["scene"]:
            raise ValueError(f"{folder}: scene differs from truth")
        sources = oracle_sources(folder, prediction["input_views"])
        if sources is not None:
            matches, review = match_by_sources(prediction["nodes"], {n["id"] for n in truth["nodes"]}, sources)
        else:
            matches, review = match_objects(prediction["nodes"], truth["nodes"], regions, rules["synonyms"])
        items.append(dict(folder=Path(folder), truth_path=truth_path, truth=truth, prediction=prediction,
                          matches=matches, review=review, edges=mapped_edges(prediction, matches)))
    groups = {}
    for item in items:
        groups.setdefault(item["truth_path"], []).append(item)
    scope = {path: scope_pairs([item["edges"] for item in group]) for path, group in groups.items()}
    results = []
    for item in items:
        truth, prediction, matches = item["truth"], item["prediction"], item["matches"]
        matched_truth = {m["truth"] for m in matches}
        matched_prediction = {m["prediction"] for m in matches}
        relations, records = check_relations(truth, item["edges"], matched_truth, scope[item["truth_path"]],
                                             rules["min_horizontal_gap"])
        unmatched_predictions = sorted(n["id"] for n in prediction["nodes"] if n["id"] not in matched_prediction)
        unmatched_truth = sorted(n["id"] for n in truth["nodes"] if n["id"] not in matched_truth)
        score = dict(
            schema="score/v1", scene=prediction["scene"], step=step,
            truth=dict(path=_shown(item["truth_path"]), graph_kind=truth["graph_kind"],
                       reference_view=truth["reference_view"]),
            prediction=dict(path=_shown(item["folder"]), graph_kind=prediction["graph_kind"],
                            method=prediction["method"], model=prediction["model"], n=prediction["n"],
                            input_views=prediction["input_views"]),
            object_matches=matches, unmatched_predictions=unmatched_predictions, unmatched_truth=unmatched_truth,
            review_tasks=[dict(id=f"m{i}", **task) for i, task in enumerate(item["review"], 1)],
            objects=counts(len(matches), len(unmatched_predictions), len(unmatched_truth)),
            relations=relations, relation_records=records)
        results.append((item["folder"], item["truth_path"], validate("score", score)))
    return results


def _shown(path):
    path = Path(path).resolve()
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)


def write_scores(step, experiment, truth_dir, prediction_dirs, rules_path=CONFIG_FILE, root=RUNS):
    rules = load_rules(rules_path)
    written = []
    for folder, truth_path, score in score_batch(step, truth_dir, prediction_dirs, rules):
        settings = read_manifest(folder).get("settings", {})
        prediction = score["prediction"]
        output = score_dir(experiment, score["scene"], step, prediction["method"], prediction["model"],
                           bool(settings.get("camera", False)), prediction["n"],
                           score["truth"]["reference_view"], root=root)
        status = "needs_review" if score["review_tasks"] else "complete"
        with new_output_dir(output) as target:
            write_json(target / SCORE_FILE, score)
            write_manifest(target, build_manifest(
                "s06_score", method=prediction["method"], status=status,
                review_tasks=len(score["review_tasks"]), outputs=[SCORE_FILE],
                inputs={"prediction": Path(folder) / scene_files.GRAPH_FILE, "truth": truth_path,
                        "rules": rules_path},
                settings=dict(step=step, rules=rules, batch=[_shown(p) for p in prediction_dirs])))
        written.append((output, score, status))
    return written
