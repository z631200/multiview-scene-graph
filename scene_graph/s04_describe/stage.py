"""Stage 4 as a step: describe views into <stage folder>/<model>/<v>/, skipping views already there.

The stage folder is 04_describe/ inside an experiment, or --output-dir when run with paths.
"""

from pathlib import Path

from scene_graph.core import scene_files
from scene_graph.core.storage import safe_name, stage_dir
from scene_graph.s04_describe.describe import describe_view


def describe_views(*, capture_dir, order_dir, model, output_dir, usage_log, think="on", views=None, object_list=None):
    """output_dir: the stage folder; each view goes to <output_dir>/<model>/<view>/."""
    order = scene_files.load_view_order(order_dir)
    scene = order["scene"]
    results = []
    for view in views or [item["view"] for item in order["views"]]:
        output = Path(output_dir) / safe_name(model.folder_name) / view
        if output.exists():
            results.append((f"{scene} {view}", "skipped"))
            continue
        status = describe_view(capture_dir=capture_dir, order_dir=order_dir, view=view, model=model,
                               output_dir=output, usage_log=usage_log, think=think,
                               object_list=object_list)
        results.append((f"{scene} {view}", status))
    return results


def experiment_step(ctx, scene, views=None):
    return describe_views(capture_dir=ctx.capture(scene), order_dir=stage_dir(ctx.name, scene, "s02_view_order", ctx.root),
                          model=ctx.model("describe_model"), usage_log=ctx.log, think=ctx.settings["think"],
                          output_dir=stage_dir(ctx.name, scene, "s04_describe", ctx.root), views=views,
                          object_list=ctx.object_list)
