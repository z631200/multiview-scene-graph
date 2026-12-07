"""Stage 3 as a step: write 03_ground_truth/ for one capture, skipping it when it already exists."""

from pathlib import Path

from scene_graph.core.storage import stage_dir
from scene_graph.s03_ground_truth.build import write_truth


def build_truth_folder(capture_dir, order_dir, output_dir, label):
    if Path(output_dir).exists():
        return [(label, "skipped")]
    _, status = write_truth(capture_dir, order_dir, output_dir)
    return [(label, status)]


def experiment_step(ctx, scene):
    return build_truth_folder(ctx.capture(scene), stage_dir(ctx.name, scene, "s02_view_order", ctx.root),
                              stage_dir(ctx.name, scene, "s03_ground_truth", ctx.root), scene)
