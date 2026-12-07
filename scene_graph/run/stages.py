"""The runner's view of the stages: which step function runs each stage inside an experiment.

The steps live in each stage's own package (sNN_<name>/stage.py); the runner only decides the
order. Every step returns a list of (label, status) pairs; status is complete, needs_review,
failed (a build failure, results still written) or skipped (output already there).
"""

from scene_graph.core.experiment import STAGE_IDS
from scene_graph.s02_view_order.stage import experiment_step as s02
from scene_graph.s03_ground_truth.stage import experiment_step as s03
from scene_graph.s04_describe.stage import experiment_step as s04
from scene_graph.s05_merge.stage import experiment_step as s05
from scene_graph.s06_score.stage import experiment_step as s06
from scene_graph.s08_report.stage import experiment_step as s08

SCENE_STEPS = {"s02": s02, "s03": s03, "s04": s04, "s05": s05, "s06": s06}
EXPERIMENT_STEPS = {"s08": s08}


def run_stage(ctx, stage, scenes=None):
    if stage in EXPERIMENT_STEPS:
        return EXPERIMENT_STEPS[stage](ctx)
    if stage not in SCENE_STEPS:
        raise ValueError(f"{STAGE_IDS.get(stage, stage)} cannot run inside an experiment")
    results = []
    for scene in scenes or ctx.manifest["scenes"]:
        results += SCENE_STEPS[stage](ctx, scene)
    return results
