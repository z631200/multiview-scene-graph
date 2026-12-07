"""Stage 2 as a step: write 02_view_order/ for one capture, skipping it when it already exists."""

from pathlib import Path

from scene_graph.core.storage import stage_dir
from scene_graph.s02_view_order.greedy_order import write_view_order


def order_views(capture_dir, output_dir, label):
    if Path(output_dir).exists():
        return [(label, "skipped")]
    write_view_order(capture_dir, output_dir)
    return [(label, "complete")]


def experiment_step(ctx, scene):
    return order_views(ctx.capture(scene), stage_dir(ctx.name, scene, "s02_view_order", ctx.root), scene)
