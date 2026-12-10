"""Stage 5 as a step: run merge conditions into <stage folder>/<method>/<model>/camera-<on|off>/n<k>_ref-v<r>/,
skipping conditions already there.

The stage folder is 05_merge/ inside an experiment, or --output-dir when run with paths.
"""

from scene_graph.core import scene_files
from scene_graph.core.storage import condition_dir, stage_dir
from scene_graph.s05_merge.run import run_merge


def merge_conditions(specs):
    """['text_basic:2,3,4', 'image_direct:4'] -> [('text_basic', 2), ..., ('image_direct', 4)]."""
    conditions = []
    for spec in specs:
        method, colon, numbers = str(spec).partition(":")
        if not colon or not method:
            raise ValueError(f"Merge condition must look like text_basic:2,3,4: {spec!r}")
        conditions += [(method, int(n)) for n in numbers.split(",")]
    return conditions


def merge_views(*, capture_dir, order_dir, conditions, model, output_dir, usage_log, describe_dir=None,
                model_part=None, reference_view="v1", camera=True, think="on", prepare=None, object_list=None):
    """model_part: the model folder name (default: the model's); prepare: called before the first request;
    object_list: ObjectList for methods that name objects from photos (image_direct), or None."""
    order = scene_files.load_view_order(order_dir)
    scene = order["scene"]
    results, ready = [], False
    for method, n in conditions:
        output = condition_dir(output_dir, method, model_part or model.folder_name, camera, n, reference_view)
        label = f"{scene} {method} n={n}"
        if output.exists():
            results.append((label, "skipped"))
            continue
        inputs = scene_files.input_views(order, n)
        if reference_view not in inputs:
            raise ValueError(f"Reference view {reference_view} is not among the input views {inputs}")
        if not ready:
            (prepare or model.prepare)()
            ready = True
        status, _ = run_merge(method, output, scene=scene, n=n, reference_view=reference_view, inputs=inputs,
                              camera=camera, model=model, think=think, usage_log=usage_log,
                              capture_dir=capture_dir, order=order, describe_dir=describe_dir,
                              object_list=object_list)
        results.append((label, status))
    return results


def experiment_step(ctx, scene, conditions=None):
    settings = ctx.settings
    model = ctx.model("model", prepare=False)
    describer = ctx.model("describe_model", prepare=False)
    part = model.folder_name if describer.name == model.name else f"{describer.folder_name}__{model.folder_name}"
    return merge_views(
        capture_dir=ctx.capture(scene), order_dir=stage_dir(ctx.name, scene, "s02_view_order", ctx.root),
        conditions=conditions or merge_conditions(settings["merge"]), model=model, model_part=part,
        output_dir=stage_dir(ctx.name, scene, "s05_merge", ctx.root), usage_log=ctx.log,
        describe_dir=stage_dir(ctx.name, scene, "s04_describe", ctx.root) / describer.folder_name,
        reference_view=settings["reference_view"], camera=settings["camera"], think=settings["think"],
        prepare=lambda: ctx.model("model"), object_list=ctx.object_list)
