"""Describe one view: description.json (shared format) and graph.json (single-view prediction)."""

from pathlib import Path
import struct

from scene_graph.core import scene_files
from scene_graph.core.manifest import build_manifest, write_manifest
from scene_graph.core.schemas import SchemaError, validate
from scene_graph.core.storage import new_output_dir, write_json
from scene_graph.models.json_call import ModelError, ModelOutputError, ask_json
from scene_graph.s04_describe.prompts import OUTPUT_FORMAT, describe_prompt

METHOD = "describe"


def to_description(answer, scene, view, model, width, height):
    return dict(schema="description/v1", scene=scene, view=view,
                model=dict(name=model.name, version=model.version, settings=model.settings.get("options", {})),
                input_size=dict(width=width, height=height),
                objects=answer.get("objects", []), relations=answer.get("relations", []))


def description_graph(description, model_name):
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
                reference_view=view, input_views=[view], n=1, method=METHOD, model=model_name,
                status="complete", nodes=nodes, edges=edges)


def empty_graph(scene, view, model_name):
    return dict(schema="scene_graph/v1", graph_kind="visible_prediction", scene=scene, reference_view=view,
                input_views=[view], n=1, method=METHOD, model=model_name, status="failed", nodes=[], edges=[])


def _png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Expected a PNG image")
    return struct.unpack(">II", data[16:24])


def describe_view(*, capture_dir, order_dir, view, model, output_dir, usage_log, retries=2, think="auto"):
    """Return 'complete' or 'failed'. A failed view still gets a folder with an empty graph."""
    capture = scene_files.load_capture(capture_dir)
    order = scene_files.load_view_order(order_dir)
    record = scene_files.capture_view(capture, scene_files.capture_view_name(order, view))
    image_path = scene_files.capture_path(capture_dir, record["image"])
    image = image_path.read_bytes()
    width, height = _png_size(image)
    scene = capture["scene"]

    def check(answer):
        try:
            description = validate("description", to_description(answer, scene, view, model, width, height))
            validate("scene_graph", description_graph(description, model.name))
        except SchemaError as exc:
            return exc.errors
        return []

    status, error = "complete", None
    with new_output_dir(output_dir) as folder:
        try:
            answer = ask_json(model, describe_prompt(view), schema=OUTPUT_FORMAT, check=check, images=[image],
                              usage_log=usage_log, records_dir=folder / "records", name="describe",
                              retries=retries, think=think,
                              usage=dict(stage="s04_describe", scene=scene, task="describe", method=METHOD,
                                         condition=dict(view=view)))
            description = to_description(answer, scene, view, model, width, height)
            write_json(folder / scene_files.DESCRIPTION_FILE, description)
            graph = description_graph(description, model.name)
        except (ModelOutputError, ModelError) as exc:
            status, error = "failed", str(exc)
            graph = empty_graph(scene, view, model.name)
        write_json(folder / scene_files.GRAPH_FILE, validate("scene_graph", graph))
        write_manifest(folder, build_manifest(
            "s04_describe", method=METHOD, status=status, error=error,
            inputs={"image": image_path, "capture.json": Path(capture_dir) / scene_files.CAPTURE_FILE,
                    "view_order.json": Path(order_dir) / scene_files.VIEW_ORDER_FILE},
            outputs=[scene_files.GRAPH_FILE] + ([scene_files.DESCRIPTION_FILE] if status == "complete" else []),
            settings=dict(view=view, capture_view=record["name"], model=model.describe(),
                          options=model.settings.get("options", {}), think=think, retries=retries, camera=False)))
    return status
