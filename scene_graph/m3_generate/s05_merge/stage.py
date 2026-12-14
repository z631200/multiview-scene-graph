"""Stage 5 as a step: run merge conditions into <stage folder>/<method>/<model>/camera-<on|off>/n<k>_ref-<view>/,
skipping conditions already there.

The stage folder is 05_merge/ inside an experiment, or --output-dir when run with paths. <model> is the name of
the experiment's model entry: the config label, or <describer>__<label> when another model describes the photos.
"""

from scene_graph.core import registry, scene_files
from scene_graph.core.experiment import merge_conditions
from scene_graph.core.runner import Step
from scene_graph.core.storage import condition_dir
from scene_graph.m3_generate.s05_merge.run import prompt_version, run_merge


def merge_method(name):
    try:
        return registry.get("merge", name)
    except KeyError as exc:
        raise ValueError(exc.args[0]) from None


def check_settings(settings):
    """Raise ValueError for unknown methods, before any folder is made."""
    for method, _ in merge_conditions(settings["merge"]):
        merge_method(method)


def needed_stages(settings):
    """['s04'] when a method reads the descriptions."""
    return ["s04"] if any(merge_method(m).uses_descriptions for m, _ in merge_conditions(settings["merge"])) else []


def merge_views(*, capture_dir, order_dir, conditions, model, label, output_dir, usage_log, describe_dir=None,
                reference_view=None, camera=True, think="on", prepare=None, object_list=None):
    """label: the model folder name; reference_view: default the first ordered view;
    prepare: called before the first request (default: model.prepare); object_list: ObjectList for methods that name objects from photos (image_direct), or None."""
    order = scene_files.load_view_order(order_dir)
    scene = order["scene"]
    reference_view = reference_view or order["views"][0]["view"]
    results, ready = [], False
    for method, n in conditions:
        output = condition_dir(output_dir, method, label, camera, n, reference_view)
        name = f"{scene} {label} {method} n={n}"
        if output.exists():
            results.append((name, "skipped"))
            continue
        inputs = scene_files.input_views(order, n)
        if reference_view not in inputs:
            raise ValueError(f"Reference view {reference_view} is not among the input views {inputs}")
        if merge_method(method).uses_descriptions and describe_dir is None:
            raise ValueError(f"{method} needs the s04 descriptions (--describe-dir)")
        if not ready:
            (prepare or model.prepare)()
            ready = True
        status, _ = run_merge(method, output, scene=scene, n=n, reference_view=reference_view, inputs=inputs,
                              camera=camera, model=model, label=label, think=think, usage_log=usage_log,
                              capture_dir=capture_dir, order=order, describe_dir=describe_dir,
                              object_list=object_list)
        results.append((name, status))
    return results


def experiment_step(ctx, scene, entry):
    """entry: a model entry of the experiment, {name, config, describer}."""
    settings, label = ctx.settings, entry["config"]
    return merge_views(
        capture_dir=ctx.data_dir(scene, "s01"), order_dir=ctx.data_dir(scene, "s02"),
        conditions=merge_conditions(settings["merge"]), model=ctx.model(label), label=entry["name"],
        output_dir=ctx.stage_dir(scene, "s05"), usage_log=ctx.log,
        describe_dir=ctx.stage_dir(scene, "s04") / entry["describer"],
        reference_view=settings["reference_view"], camera=ctx.camera, think=ctx.think(label),
        prepare=lambda: ctx.prepare(label), object_list=ctx.object_list)


STEP = Step("s05", experiment_step, per="model", check=check_settings, needs=needed_stages, version=prompt_version)
