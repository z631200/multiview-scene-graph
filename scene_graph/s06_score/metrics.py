"""Precision, recall and F1 from hit / false positive / false negative counts."""

RELATIONS = ("on", "inside", "image_left_of", "closer_to_camera")


def counts(hits=0, false_positives=0, false_negatives=0, unscorable=0):
    precision = hits / (hits + false_positives) if hits + false_positives else None
    recall = hits / (hits + false_negatives) if hits + false_negatives else None
    f1 = None
    if precision is not None and recall is not None:
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return dict(hits=hits, false_positives=false_positives, false_negatives=false_negatives,
                unscorable=unscorable, precision=precision, recall=recall, f1=f1)


def relation_table(per_relation):
    """per_relation: relation -> counts(...). Adds the equal-weight mean of defined F1 values."""
    table = {relation: per_relation[relation] for relation in RELATIONS}
    values = [table[r]["f1"] for r in RELATIONS if table[r]["f1"] is not None]
    table["mean_f1"] = sum(values) / len(values) if values else None
    return table
