"""Precision, recall and F1 from hit / false positive / false negative counts.

Precision = TP / (TP + FP), recall = TP / (TP + FN), F1 = 2PR / (P + R) (實驗步驟 §6: the
harmonic mean). A value whose denominator is 0 is undefined (None), and so is F1 when
precision or recall is undefined; F1 is 0 when both are 0. Each relation is reported on its
own; no averages are taken.
"""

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
    """per_relation: relation -> counts(...), one entry per relation type."""
    return {relation: per_relation[relation] for relation in RELATIONS}
