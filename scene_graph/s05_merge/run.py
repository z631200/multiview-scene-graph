"""Run one merge method for one condition and write graph.json, records/ and manifest.json.

A failed build still writes its folder: an empty graph with status failed, scored as empty.
"""

from pathlib import Path

from scene_graph.core import registry, scene_files
from scene_graph.core.manifest import build_manifest, write_manifest
from scene_graph.core.schemas import SchemaError, validate
from scene_graph.core.storage import new_output_dir, write_json
from scene_graph.models.json_call import ModelError, ModelOutputError
from scene_graph.s05_merge import methods  # noqa: F401
from scene_graph.s05_merge.base import MergeContext, full_graph


def run_merge(method_name, output_dir, **context_args):
    method = registry.get("merge", method_name)()
    order = context_args["order"]
    with new_output_dir(output_dir) as folder:
        context = MergeContext(method=method.name, records_dir=folder / "records", **context_args)
        context.records_dir.mkdir()
        status, error = "complete", None
        try:
            nodes, edges = method.run(context)
            graph = validate("scene_graph", full_graph(context, nodes, edges))
        except (ModelOutputError, ModelError, SchemaError) as exc:
            status, error = "failed", str(exc)
            graph = validate("scene_graph", full_graph(context, [], [], status="failed"))
        write_json(folder / scene_files.GRAPH_FILE, graph)
        write_json(context.records_dir / "repairs.json", context.repairs)
        inputs = {f"image/{v}": context.image_path(v) for v in context.inputs}
        if method.uses_descriptions:
            inputs.update({f"description/{v}": Path(context.describe_dir) / v / scene_files.DESCRIPTION_FILE
                           for v in context.inputs})
        if method.uses_object_lists:
            inputs.update({f"object_list/{v}": Path(context.truth_dir) / "object_lists" / f"{v}.json"
                           for v in context.inputs})
        write_manifest(folder, build_manifest(
            "s05_merge", method=method.name, status=status, error=error, inputs=inputs,
            outputs=[scene_files.GRAPH_FILE, "records/"],
            repairs=sum(len(r["fixes"]) for r in context.repairs),
            settings=dict(scene=context.scene, n=context.n, reference_view=context.reference_view,
                          input_views=list(context.inputs), camera=context.camera, model=context.model.describe(),
                          options=context.model.settings.get("options", {}), think=context.think,
                          retries=context.retries, view_order=order["method"],
                          describe_dir=str(context.describe_dir) if method.uses_descriptions else None,
                          truth_dir=str(context.truth_dir) if method.uses_object_lists else None)))
    return status, graph
