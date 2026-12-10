"""Stage 6 as a step: score predictions into <stage folder>/<step>/..., skipping a step already there.

The stage folder is 06_score/ inside an experiment, or --output-dir when run with paths.
"""

from pathlib import Path

from scene_graph.core.manifest import MANIFEST_NAME, read_manifest
from scene_graph.core.runner import Step
from scene_graph.core.storage import STAGE_FOLDERS, run_scene_dir, shown_path
from scene_graph.m4_evaluate.s06_score.score import write_scores


def score_step(step, truth_dir, predictions, output_dir, label):
    """predictions: folders or (label, folder) pairs, all scored together."""
    folder = Path(output_dir) / step
    if folder.exists():
        scored = {p for path in folder.glob(f"**/{MANIFEST_NAME}") for p in read_manifest(path.parent)["settings"]["batch"]}
        new = [p for p in predictions if shown_path(p) not in scored]
        if new:
            raise ValueError(f"{folder} was scored without {shown_path(new[0])}; all predictions must be scored "
                             "together, so make a new experiment: --stages s06_08 --reuse <this experiment>")
        return [(f"{label} {step}", "skipped")]
    if not predictions:
        return []
    written = write_scores(step, truth_dir, predictions, output_dir)
    return [(f"{label} {step}", "needs_review" if any(s == "needs_review" for _, _, s in written) else "complete")]


def prediction_dirs(scene_dir, reference_view):
    """single_view: every described view; full: the reference view's description and every merge."""
    folder = Path(scene_dir)
    graphs = lambda pattern: sorted(p.parent for p in folder.glob(pattern)
                                    if (p.parent / MANIFEST_NAME).is_file())
    described = graphs(f"{STAGE_FOLDERS['s04_describe']}/*/v*/graph.json")
    return dict(single_view=described,
                full=[p for p in described if p.name == reference_view]
                + graphs(f"{STAGE_FOLDERS['s05_merge']}/**/graph.json"))


def experiment_step(ctx, scene):
    results = []
    found = prediction_dirs(run_scene_dir(ctx.name, scene, ctx.root), ctx.settings["reference_view"])
    if not any(found.values()):
        raise ValueError(f"No predictions for {scene}; run s04 or s05 first")
    for step, predictions in found.items():
        results += score_step(step, ctx.data_dir(scene, "s03"), predictions, ctx.stage_dir(scene, "s06"), scene)
    return results


STEP = Step("s06", experiment_step)
