"""Stage 8 as a step: one report over every scene and model of the experiment, in 08_report/<time>/."""

from scene_graph.core.runner import Step
from scene_graph.core.storage import report_dir, stamp, unique_name, usage_log_path
from scene_graph.m4_evaluate.s08_report.report import write_report


def experiment_step(ctx):
    folder = report_dir(ctx.name, ctx.root)
    output = folder / unique_name(folder, lambda time: time, stamp())
    write_report([ctx.stage_dir(scene, "s06") for scene in ctx.scenes], [usage_log_path(ctx.name, ctx.root)],
                 output, ctx.name)
    return [(output.name, "complete")]


STEP = Step("s08", experiment_step, per="experiment")
