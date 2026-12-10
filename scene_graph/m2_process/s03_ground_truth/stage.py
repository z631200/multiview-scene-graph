"""Stage 3 as a step: write 03_ground_truth/ for one scene, skipping it when it already exists."""

from pathlib import Path

from scene_graph.core.runner import Step
from scene_graph.m2_process.s03_ground_truth.build import write_truth


def build_truth_folder(capture_dir, order_dir, output_dir, label):
    if Path(output_dir).exists():
        return [(label, "skipped")]
    _, status = write_truth(capture_dir, order_dir, output_dir)
    return [(label, status)]


def processing_step(ctx, scene):
    return build_truth_folder(ctx.stage_dir(scene, "s01"), ctx.stage_dir(scene, "s02"), ctx.stage_dir(scene, "s03"),
                              scene)


STEP = Step("s03", processing_step)
