"""Stage 4 as a step: describe views into <stage folder>/<model label>/<v>/, skipping views already there.

The stage folder is 04_describe/ inside an experiment, or --output-dir when run with paths.
"""

from pathlib import Path

from scene_graph.core import scene_files
from scene_graph.core.runner import Step
from scene_graph.core.storage import safe_name
from scene_graph.m3_generate.s04_describe.describe import describe_view, prompt_version


def describe_views(*, capture_dir, order_dir, model, label, output_dir, usage_log, think="on", views=None,
                   object_list=None, prepare=None):
    """output_dir: the stage folder; each view goes to <output_dir>/<label>/<view>/.
    prepare: called before the first request (default: model.prepare)."""
    order = scene_files.load_view_order(order_dir)
    scene, known = order["scene"], [item["view"] for item in order["views"]]
    unknown = [v for v in views or () if v not in known]
    if unknown:
        raise ValueError(f"{scene} has no view {', '.join(unknown)}; it has {', '.join(known)}")
    results, ready = [], False
    for view in views or known:
        output = Path(output_dir) / safe_name(label) / view
        if output.exists():
            results.append((f"{scene} {label} {view}", "skipped"))
            continue
        if not ready:
            (prepare or model.prepare)()
            ready = True
        status = describe_view(capture_dir=capture_dir, order_dir=order_dir, view=view, model=model, label=label,
                               output_dir=output, usage_log=usage_log, think=think, object_list=object_list)
        results.append((f"{scene} {label} {view}", status))
    return results


def experiment_step(ctx, scene, label, views=None):
    """label: the config label of a model that describes photos."""
    return describe_views(capture_dir=ctx.data_dir(scene, "s01"), order_dir=ctx.data_dir(scene, "s02"),
                          model=ctx.model(label), label=label, usage_log=ctx.log, think=ctx.think(label),
                          output_dir=ctx.stage_dir(scene, "s04"), views=views, object_list=ctx.object_list,
                          prepare=lambda: ctx.prepare(label))


STEP = Step("s04", experiment_step, per="describer", version=prompt_version)
