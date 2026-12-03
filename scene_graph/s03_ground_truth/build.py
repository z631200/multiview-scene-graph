"""Write 03_ground_truth/<truth_id>/: visible/<v>.json, full/<v>.json, object_lists/<v>.json."""

from pathlib import Path

from scene_graph.core import scene_files
from scene_graph.core.manifest import build_manifest, write_manifest
from scene_graph.core.schemas import validate
from scene_graph.core.storage import new_output_dir, write_json
from scene_graph.s03_ground_truth.measurements import distance_bands, mask_stats
from scene_graph.s03_ground_truth.oracle_inputs import object_list
from scene_graph.s03_ground_truth.relation_rules import RULES_FILE, load_rules
from scene_graph.s03_ground_truth.truth_graphs import full_truth, visible_truth


def build_truth(capture_dir, order_dir, rules, views=None, full_views=None):
    """Return {relative path: data}; graphs are validated against the shared format."""
    capture = scene_files.load_capture(capture_dir)
    order = scene_files.load_view_order(order_dir)
    if order["scene"] != capture["scene"]:
        raise ValueError("View order and capture belong to different scenes")
    objects = scene_files.load_objects(capture_dir, capture)
    all_views = [item["view"] for item in order["views"]]
    views = list(views or all_views)
    full_views = list(full_views or all_views)
    unknown = (set(views) | set(full_views)) - set(all_views)
    if unknown:
        raise ValueError(f"Unknown views: {sorted(unknown)}")
    files = {}
    for view in sorted(set(views) | set(full_views)):
        record = scene_files.capture_view(capture, scene_files.capture_view_name(order, view))
        masks = scene_files.load_masks(capture_dir, record)
        missing = set(masks) - set(objects)
        if missing:
            raise ValueError(f"{view}: masks for unknown objects {sorted(missing)[:5]}")
        expected = {i for i, seen in order["visible_in"].items() if view in seen}
        if set(masks) != expected:
            raise ValueError(f"{view}: masks differ from the view order's visibility")
        stats = mask_stats(masks, scene_files.load_depth(capture_dir, record),
                           capture["image_width"], capture["image_height"])
        bands = distance_bands(stats)
        if view in views:
            files[f"visible/{view}.json"] = validate(
                "scene_graph", visible_truth(capture["scene"], view, order, objects, stats, bands, rules))
            files[f"object_lists/{view}.json"] = validate(
                "object_list", object_list(capture["scene"], view, objects, stats, bands))
        if view in full_views:
            camera = scene_files.camera(capture, record)
            files[f"full/{view}.json"] = validate(
                "scene_graph", full_truth(capture["scene"], view, order, objects, stats, bands, rules, camera))
    return files


def write_truth(capture_dir, order_dir, output_dir, rules_path=RULES_FILE, views=None, full_views=None):
    rules = load_rules(rules_path)
    files = build_truth(capture_dir, order_dir, rules, views, full_views)
    review = sum(len(data.get("review_tasks", [])) for data in files.values())
    capture = scene_files.load_capture(capture_dir)
    inputs = {"capture.json": Path(capture_dir) / "capture.json",
              "objects.json": scene_files.capture_path(capture_dir, capture["objects"]),
              "view_order.json": Path(order_dir) / scene_files.VIEW_ORDER_FILE,
              "rules": rules_path}
    for view in capture["views"]:
        inputs[f"masks/{view['name']}"] = scene_files.capture_path(capture_dir, view["masks"])
        inputs[f"depth/{view['name']}"] = scene_files.capture_path(capture_dir, view["depth"])
    status = "needs_review" if review else "complete"
    with new_output_dir(output_dir) as folder:
        for name, data in files.items():
            write_json(folder / name, data)
        write_manifest(folder, build_manifest(
            "s03_ground_truth", inputs=inputs, status=status, review_tasks=review, outputs=list(files),
            settings=dict(parent_relations=rules, views=views, full_views=full_views)))
    return files, status
