"""Stage 6 as a step: score predictions into <stage folder>/<step>/..., skipping a step already there.

The stage folder is 06_score/ inside an experiment, or --output-dir when run with paths.
"""

from pathlib import Path

from scene_graph.core.storage import STAGE_FOLDERS, run_scene_dir, stage_dir
from scene_graph.s06_score.score import write_scores


def score_step(step, truth_dir, predictions, output_dir, label):
    if (Path(output_dir) / step).exists():
        return [(f"{label} {step}", "skipped")]
    if not predictions:
        return []
    written = write_scores(step, truth_dir, predictions, output_dir)
    return [(f"{label} {step}", "needs_review" if any(s == "needs_review" for _, _, s in written) else "complete")]


def prediction_dirs(scene_dir, reference_view):
    """single_view: every described view; full: the reference view's description and every merge."""
    folder = Path(scene_dir)
    graphs = lambda pattern: sorted(p.parent for p in folder.glob(pattern)
                                    if (p.parent / "manifest.json").is_file())
    described = graphs(f"{STAGE_FOLDERS['s04_describe']}/*/v*/graph.json")
    return dict(single_view=described,
                full=[p for p in described if p.name == reference_view]
                + graphs(f"{STAGE_FOLDERS['s05_merge']}/**/graph.json"))


def experiment_step(ctx, scene):
    truth = stage_dir(ctx.name, scene, "s03_ground_truth", ctx.root)
    output = stage_dir(ctx.name, scene, "s06_score", ctx.root)
    results = []
    found = prediction_dirs(run_scene_dir(ctx.name, scene, ctx.root), ctx.settings["reference_view"])
    for step, predictions in found.items():
        results += score_step(step, truth, predictions, output, scene)
    return results
