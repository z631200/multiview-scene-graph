"""Stage 8 as a step: one report over every scene of the experiment, in 08_report/<time>/."""

from pathlib import Path

from scene_graph.core.storage import report_dir, stage_dir, stamp, usage_log_path
from scene_graph.s08_report.report import write_report


def experiment_step(ctx):
    output = report_dir(ctx.name, ctx.root) / stamp()
    write_report([stage_dir(ctx.name, scene, "s06_score", ctx.root) for scene in ctx.manifest["scenes"]],
                 [Path(usage_log_path(ctx.name, ctx.root))], output, ctx.name)
    return [(output.name, "complete")]
