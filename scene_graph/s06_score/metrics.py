"""Precision, recall and F1 from hit / false positive / false negative counts."""

RELATIONS = ("on", "inside", "image_left_of", "closer_to_camera")


def counts(hits=0, false_positives=0, false_negatives=0, unscorable=0):
    precision = hits / (hits + false_positives) if hits + false_positives else None
    recall = hits / (hits + false_negatives) if hits + false_negatives else None
    # F1 = 2TP / (2TP + FP + FN): 0 when truth items exist but nothing was predicted, so a method
    # cannot raise its mean by leaving a relation type out. Undefined only with no items at all.
    total = 2 * hits + false_positives + false_negatives
    f1 = 2 * hits / total if total else None
    return dict(hits=hits, false_positives=false_positives, false_negatives=false_negatives,
                unscorable=unscorable, precision=precision, recall=recall, f1=f1)


def relation_table(per_relation):
    """per_relation: relation -> counts(...). Adds the equal-weight mean of defined F1 values."""
    table = {relation: per_relation[relation] for relation in RELATIONS}
    values = [table[r]["f1"] for r in RELATIONS if table[r]["f1"] is not None]
    table["mean_f1"] = sum(values) / len(values) if values else None
    return table
