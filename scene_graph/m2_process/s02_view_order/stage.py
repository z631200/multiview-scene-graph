"""Stage 2 as a step: write 02_view_order/ for one scene, skipping it when it already exists."""

from pathlib import Path

from scene_graph.core.runner import Step
from scene_graph.m2_process.s02_view_order.greedy_order import write_view_order


def order_views(capture_dir, output_dir, label):
    if Path(output_dir).exists():
        return [(label, "skipped")]
    write_view_order(capture_dir, output_dir)
    return [(label, "complete")]


def processing_step(ctx, scene):
    return order_views(ctx.stage_dir(scene, "s01"), ctx.stage_dir(scene, "s02"), scene)


STEP = Step("s02", processing_step)
