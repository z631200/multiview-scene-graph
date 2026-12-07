"""Greedy coverage order (實驗步驟 §1).

V1 is the view that sees the most objects alone. Each next view adds the most objects
not seen yet. Ties: more objects seen alone first, then the capture's own view order.
A view that adds nothing is still added.
"""

from pathlib import Path

from scene_graph.core.manifest import build_manifest, write_manifest
from scene_graph.core.scene_files import VIEW_ORDER_FILE, capture_path, load_capture, load_masks
from scene_graph.core.schemas import validate
from scene_graph.core.storage import new_output_dir, write_json

METHOD = "greedy_coverage"


def greedy_order(visible_sets):
    """visible_sets: [(capture_view_name, set_of_object_ids)] in capture order -> ordered names."""
    remaining = list(range(len(visible_sets)))
    seen, order = set(), []
    while remaining:
        best = min(remaining, key=lambda i: (-len(visible_sets[i][1] - seen), -len(visible_sets[i][1]), i))
        order.append(visible_sets[best][0])
        seen |= visible_sets[best][1]
        remaining.remove(best)
    return order


def build_view_order(capture_dir):
    capture = load_capture(capture_dir)
    visible_sets = [(view["name"], set(load_masks(capture_dir, view))) for view in capture["views"]]
    by_name = dict(visible_sets)
    total = set().union(*by_name.values())
    names = greedy_order(visible_sets)
    views, seen, visible_in = [], set(), {}
    for index, name in enumerate(names, 1):
        objects = by_name[name]
        added = objects - seen
        seen |= objects
        view = f"v{index}"
        for object_id in objects:
            visible_in.setdefault(object_id, []).append(view)
        views.append(dict(view=view, capture_view=name, alone_count=len(objects), added_count=len(added),
                          cumulative_count=len(seen), coverage=len(seen) / len(total) if total else 1.0))
    order = dict(schema="view_order/v1", scene=capture["scene"], method=METHOD, views=views,
                 total_visible_count=len(total), visible_in=dict(sorted(visible_in.items())))
    return validate("view_order", order)


def write_view_order(capture_dir, output_dir):
    capture = load_capture(capture_dir)
    order = build_view_order(capture_dir)
    inputs = {"capture.json": Path(capture_dir) / "capture.json"}
    inputs.update({f"masks/{v['name']}": capture_path(capture_dir, v["masks"]) for v in capture["views"]})
    with new_output_dir(output_dir) as folder:
        write_json(folder / VIEW_ORDER_FILE, order)
        write_manifest(folder, build_manifest("s02_view_order", method=METHOD, inputs=inputs,
                                              outputs=[VIEW_ORDER_FILE]))
    return order
