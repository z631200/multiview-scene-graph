"""Describe one view in two requests: description.json (shared format) and graph.json (single-view prediction).

Request 1 lists the objects, request 2 writes the relations between them. Each is asked once.
If either cannot be stored (cut off, not JSON, wrong format), the view is a build failure:
an empty graph, no description, and the cost is still logged.
"""

from pathlib import Path
import struct

from scene_graph.core import scene_files
from scene_graph.core import object_list as object_lists
from scene_graph.core.manifest import build_manifest, source_version, write_manifest
from scene_graph.core.schemas import SchemaError, validate
from scene_graph.core.storage import new_output_dir, write_json
from scene_graph.models.json_call import ModelError, ModelOutputError, ask_json
from scene_graph.m3_generate.s04_describe import prompts
from scene_graph.m3_generate.s04_describe.prompts import RELATIONS_FORMAT, objects_format, objects_prompt, relations_prompt

METHOD = "describe"


def prompt_version(method=METHOD):
    return source_version(prompts)


def number_objects(view, objects):
    """Ids <view>_o1, <view>_o2, ... in the order the model listed the objects."""
    return [dict(id=f"{view}_o{index}", **{k: o[k] for k in ("category", "color", "parts", "horizontal",
                                                                 "distance", "occlusion", "description")})
            for index, o in enumerate(objects, 1)]


def number_relations(view, relations):
    return [dict(id=f"{view}_r{index}", **{k: r[k] for k in ("subject", "relation", "object", "certainty",
                                                                 "evidence")})
            for index, r in enumerate(relations, 1)]


def to_description(objects, relations, scene, view, model, width, height):
    return dict(schema="description/v1", scene=scene, view=view,
                model=dict(name=model.name, version=model.version, settings=model.settings.get("options", {})),
                input_size=dict(width=width, height=height), objects=objects, relations=relations)


def description_graph(description, label):
    """Single-view prediction graph for scoring (n = 1, reference view = this view)."""
    view = description["view"]
    nodes = [dict(id=o["id"], category=o["category"], sources=[o["id"]],
                  attributes=dict(color=o["color"], parts=o["parts"], description=o["description"]),
                  observations=[dict(view=view, horizontal=o["horizontal"], distance=o["distance"])])
             for o in description["objects"]]
    edges = [dict(id=r["id"], relation=r["relation"], source=r["subject"], target=r["object"],
                  certainty=r["certainty"], basis="observed", evidence=r["evidence"], sources=[r["id"]])
             for r in description["relations"]]
    return dict(schema="scene_graph/v1", graph_kind="visible_prediction", scene=description["scene"],
                reference_view=view, input_views=[view], n=1, method=METHOD, model=label,
                status="complete", nodes=nodes, edges=edges)


def empty_graph(scene, view, label):
    return dict(schema="scene_graph/v1", graph_kind="visible_prediction", scene=scene, reference_view=view,
                input_views=[view], n=1, method=METHOD, model=label, status="failed", nodes=[], edges=[])


def _png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Expected a PNG image")
    return struct.unpack(">II", data[16:24])


def describe_view(*, capture_dir, order_dir, view, model, label, output_dir, usage_log, think="on", object_list=None):
    """Return 'complete' or 'failed'. A failed view still gets a folder with an empty graph.

    capture_dir: 01_special_objects/; order_dir: 02_view_order/; label: name of the model setting.
    object_list: an ObjectList whose names the categories must come from, or None (free naming)."""
    capture = scene_files.load_capture(capture_dir)
    order = scene_files.load_view_order(order_dir)
    record = scene_files.capture_view(capture, scene_files.capture_view_name(order, view))
    image = scene_files.read_image(record)
    width, height = _png_size(image)
    scene = capture["scene"]

    status, error = "complete", None
    with new_output_dir(output_dir) as folder:
        usage = lambda task: dict(stage="s04_describe", scene=scene, task=task, method=METHOD,
                                  condition=dict(view=view))
        try:
            listed = ask_json(model, objects_prompt(view, object_list), schema=objects_format(object_list),
                              images=[image],
                              usage_log=usage_log, records_dir=folder / "records", name="describe_objects",
                              think=think, usage=usage("describe_objects"), label=label)
            objects = number_objects(view, listed["objects"])
            related = ask_json(model, relations_prompt(view, objects), schema=RELATIONS_FORMAT, images=[image],
                               usage_log=usage_log, records_dir=folder / "records", name="describe_relations",
                               think=think, usage=usage("describe_relations"), label=label)
            description = validate("description", to_description(
                objects, number_relations(view, related["relations"]), scene, view, model, width, height))
            graph = validate("scene_graph", description_graph(description, label))
            write_json(folder / scene_files.DESCRIPTION_FILE, description)
        except (ModelOutputError, ModelError, SchemaError) as exc:
            status, error = "failed", str(exc)
            graph = empty_graph(scene, view, label)
        write_json(folder / scene_files.GRAPH_FILE, validate("scene_graph", graph))
        write_manifest(folder, build_manifest(
            "s04_describe", method=METHOD, status=status, error=error,
            inputs={"image": scene_files.raw_path(record, "image"), "capture.json": Path(capture_dir) / scene_files.CAPTURE_FILE,
                    "view_order.json": Path(order_dir) / scene_files.VIEW_ORDER_FILE,
                    **({"object_list": object_list.path} if object_list else {})},
            outputs=[scene_files.GRAPH_FILE] + ([scene_files.DESCRIPTION_FILE] if status == "complete" else []),
            settings=dict(view=view, capture_view=record["name"], model=dict(model.describe(), label=label),
                          prompt_version=prompt_version(),
                          options=model.settings.get("options", {}), think=think, camera=False,
                          object_list=object_lists.setting(object_list))))
    return status
