"""Run one merge method for one condition and write graph.json, records/ and manifest.json.

A failed build still writes its folder: an empty graph with status failed, scored as empty.
"""

from pathlib import Path
import sys

from scene_graph.core import object_list as object_lists, registry, relations, scene_files
from scene_graph.core.manifest import build_manifest, source_version, write_manifest
from scene_graph.core.schemas import SchemaError, validate
from scene_graph.core.storage import new_output_dir, shown_path, write_json
from scene_graph.models.json_call import ModelError, ModelOutputError
from scene_graph.m3_generate.s05_merge import methods  # noqa: F401
from scene_graph.m3_generate.s05_merge import base
from scene_graph.m3_generate.s05_merge.base import MergeContext, full_graph


def prompt_version(method):
    return source_version(base, relations, sys.modules[registry.get("merge", method).__module__])


def run_merge(method_name, output_dir, **context_args):
    """context_args: the fields of MergeContext, except method and records_dir."""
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
        inputs = {f"image/{v}": context.image_path(v) for v in context.inputs}
        object_list = context.object_list if method.uses_object_list else None
        if object_list:
            inputs["object_list"] = object_list.path
        if method.uses_descriptions:
            paths = {v: Path(context.describe_dir) / v / scene_files.DESCRIPTION_FILE for v in context.inputs}
            inputs.update({f"description/{v}": path for v, path in paths.items() if path.is_file()})
        write_manifest(folder, build_manifest(
            "s05_merge", method=method.name, status=status, error=error, inputs=inputs,
            outputs=[scene_files.GRAPH_FILE, "records/"],
            settings=dict(scene=context.scene, n=context.n, reference_view=context.reference_view,
                          input_views=list(context.inputs), camera=context.camera, model=dict(context.model.describe(), label=context.label),
                          options=context.model.settings.get("options", {}), think=context.think,
                          view_order=order["method"],
                          object_list=object_lists.setting(object_list) if method.uses_object_list else None,
                          describer=Path(context.describe_dir).name if method.uses_descriptions else None,
                          describe_dir=shown_path(context.describe_dir) if method.uses_descriptions else None,
                          prompt_version=prompt_version(method.name))))
    return status, graph
