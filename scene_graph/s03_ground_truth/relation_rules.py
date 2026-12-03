"""on / inside from each object's direct parent (parentReceptacles) and the parent's type."""

from pathlib import Path

from scene_graph.core.config import read_config
from scene_graph.core.storage import ROOT

RULES_FILE = ROOT / "configs" / "stages" / "s03_ground_truth.yaml"
RELATIONS = ("on", "inside")


def load_rules(path=RULES_FILE):
    rules = read_config(Path(path)).get("parent_relations")
    if not isinstance(rules, dict) or not rules:
        raise ValueError(f"{path}: parent_relations must be a non-empty mapping")
    bad = {k: v for k, v in rules.items() if v not in RELATIONS}
    if bad:
        raise ValueError(f"{path}: relations must be on or inside: {bad}")
    return dict(rules)


def physical_relations(objects, node_ids, rules):
    """Return (edges, unscorable, review_tasks) for objects in `node_ids` whose parent is also a node."""
    edges, unscorable, review = [], [], []
    for object_id in sorted(node_ids):
        parents = objects[object_id].get("parentReceptacles") or []
        if len(parents) > 1:
            review.append(dict(objects=[object_id, *parents], reason="several parents recorded; direct parent unclear"))
            continue
        for parent in parents:
            if parent not in objects:
                unscorable.append(dict(relation="on", objects=[object_id], reason=f"parent {parent} has no record"))
                continue
            if parent not in node_ids:
                continue
            parent_type = objects[parent]["objectType"]
            relation = rules.get(parent_type)
            if relation is None:
                review.append(dict(objects=[object_id, parent], reason=f"parent type {parent_type} has no rule"))
                continue
            edges.append(dict(id=f"e{len(edges) + 1}", relation=relation, source=object_id, target=parent,
                              certainty="confirmed", basis="simulator", evidence=f"direct parent is {parent_type}"))
    return edges, unscorable, review
