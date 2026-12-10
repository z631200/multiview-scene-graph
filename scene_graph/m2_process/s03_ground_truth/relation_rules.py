"""on / inside from each object's direct parent (parentReceptacles) and the parent's type.

The type -> relation table is parent_relations of the processing rules (configs/processing/)."""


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
