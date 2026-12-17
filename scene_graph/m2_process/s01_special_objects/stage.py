"""Stage 1 as a step: write 01_special_objects/ for one raw scene, skipping it when it already exists."""

from pathlib import Path

from scene_graph.core.runner import Step
from scene_graph.m2_process.s01_special_objects.special_objects import write_special_objects


def special_objects_folder(raw_dir, output_dir, rules, label, rules_path=None):
    if Path(output_dir).exists():
        return [(label, "skipped")]
    write_special_objects(raw_dir, output_dir, rules, rules_path)
    return [(label, "complete")]


def processing_step(ctx, scene):
    return special_objects_folder(ctx.stage_dir(scene, "s00"), ctx.stage_dir(scene, "s01"), ctx.rules, scene)


STEP = Step("s01", processing_step)
