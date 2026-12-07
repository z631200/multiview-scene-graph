"""Visible-object truth and full-object truth for one reference view.

Both keep simulator object ids. on / inside are edges; left/right and near/far are stored
as per-object measurements and turned into relations only when scoring.
"""

from scene_graph.core.scene_files import visibility_group
from scene_graph.s03_ground_truth.measurements import hidden_measurement, visible_measurement
from scene_graph.s03_ground_truth.relation_rules import physical_relations


def _graph(kind, scene, view, inputs, nodes, edges, measurements, unscorable, review):
    tasks = [dict(id=f"{view}_r{i}", **task) for i, task in enumerate(review, 1)]
    return dict(schema="scene_graph/v1", graph_kind=kind, scene=scene, reference_view=view, input_views=inputs,
                n=None, method=None, model=None, status="needs_review" if tasks else "complete",
                nodes=nodes, edges=edges, measurements=measurements, unscorable=unscorable, review_tasks=tasks)


def _node(obj, visibility):
    return dict(id=obj["objectId"], category=obj["objectType"], visibility=visibility)


def visible_truth(scene, view, order, objects, stats, bands, rules):
    """Only objects with mask pixels in `view`; both ends of every relation must be visible."""
    inputs = [item["view"] for item in order["views"]]
    ids = set(stats)
    edges, unscorable, review = physical_relations(objects, ids, rules)
    nodes = [_node(objects[i], "reference_view") for i in sorted(ids)]
    measurements = {i: visible_measurement(stats[i], bands[i]) for i in sorted(ids)}
    return _graph("visible_truth", scene, view, inputs, nodes, edges, measurements, unscorable, review)


def full_truth(scene, view, order, objects, stats, bands, rules, camera):
    """Every object that at least one captured view sees. Objects no view saw are left out,
    together with their on / inside edges."""
    inputs = [item["view"] for item in order["views"]]
    ids = {i for i in objects if order["visible_in"].get(i)}
    edges, unscorable, review = physical_relations(objects, ids, rules)
    nodes = [_node(objects[i], visibility_group(order, i, view, inputs)) for i in sorted(ids)]
    measurements = {i: visible_measurement(stats[i], bands[i]) if i in stats else hidden_measurement(objects[i], camera)
                    for i in sorted(ids)}
    return _graph("full_truth", scene, view, inputs, nodes, edges, measurements, unscorable, review)
