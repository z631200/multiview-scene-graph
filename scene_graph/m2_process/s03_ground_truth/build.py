"""Write 03_ground_truth/: visible/<v>.json and full/<v>.json."""

from pathlib import Path

from scene_graph.core import scene_files
from scene_graph.core.manifest import build_manifest, write_manifest
from scene_graph.core.schemas import validate
from scene_graph.core.storage import new_output_dir, write_json
from scene_graph.m2_process.s03_ground_truth.measurements import distance_bands, mask_stats
from scene_graph.m2_process.s03_ground_truth.truth_graphs import full_truth, visible_truth


def _excluded(items):
    return [dict(id=i["id"], category=i["category"], reason=i["reason"]) for i in sorted(items, key=lambda i: i["id"])]


def build_truth(capture_dir, order_dir, views=None, full_views=None):
    """Return {relative path: data}; graphs are validated against the shared format."""
    capture = scene_files.load_capture(capture_dir)
    order = scene_files.load_view_order(order_dir)
    if order["scene"] != capture["scene"]:
        raise ValueError("View order and prepared objects belong to different scenes")
    objects = scene_files.load_objects(capture_dir, capture)
    changes = scene_files.load_changes(capture_dir)
    rules = changes["rules"]["parent_relations"]
    merged = [dict(m, reason="merged") for m in changes["merged"] if m["seen_in"]]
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
        if set(record["visible"]) != expected or not expected <= set(masks):
            raise ValueError(f"{view}: visible objects differ from the view order")
        stats = mask_stats(masks, scene_files.load_depth(record), capture["image_width"], capture["image_height"])
        bands = distance_bands({i: s for i, s in stats.items() if i in expected})
        if view in views:
            shown = [e for e in changes["excluded"] if e["reason"] == "background" and record["name"] in e["seen_in"]]
            shown += [m for m in merged if record["name"] in m["seen_in"]]
            shown += [dict(id=i, category=objects[i]["objectType"], reason="too_small") for i in record["too_small"]]
            files[f"visible/{view}.json"] = validate("scene_graph", visible_truth(
                capture["scene"], view, order, objects, stats, bands, rules, _excluded(shown)))
        if view in full_views:
            files[f"full/{view}.json"] = validate("scene_graph", full_truth(
                capture["scene"], view, order, objects, stats, bands, rules, scene_files.camera(capture, record),
                _excluded(changes["excluded"] + merged)))
    return files


def write_truth(capture_dir, order_dir, output_dir, views=None, full_views=None):
    files = build_truth(capture_dir, order_dir, views, full_views)
    review = sum(len(data.get("review_tasks", [])) for data in files.values())
    capture = scene_files.load_capture(capture_dir)
    rules = scene_files.load_changes(capture_dir)["rules"]
    inputs = {name: Path(capture_dir) / name
              for name in (scene_files.CAPTURE_FILE, scene_files.OBJECTS_FILE, scene_files.CHANGES_FILE)}
    inputs["view_order.json"] = Path(order_dir) / scene_files.VIEW_ORDER_FILE
    for view in capture["views"]:
        inputs[f"masks/{view['name']}"] = scene_files.mask_path(capture_dir, view)
        inputs[f"depth/{view['name']}"] = scene_files.raw_path(view, "depth")
    status = "needs_review" if review else "complete"
    with new_output_dir(output_dir) as folder:
        for name, data in files.items():
            write_json(folder / name, data)
        write_manifest(folder, build_manifest(
            "s03_ground_truth", inputs=inputs, status=status, review_tasks=review, outputs=list(files),
            settings=dict(rules=rules["name"], parent_relations=rules["parent_relations"], views=views,
                          full_views=full_views)))
    return files, status
