"""Check predicted relations against truth (實驗步驟 §6 step 1 and step 3).

- Edge ends are first replaced by matched truth ids; an edge touching an unmatched object
  is a false positive. Repeated edges count once.
- on / inside: compared with the truth's direct-parent edges.
- image_left_of / closer_to_camera: truth directions come from stored measurements, only for
  object pairs in the shared scope (pairs any compared prediction mentions). A wrong direction
  is one false positive plus one false negative. Pairs the truth cannot decide are unscorable.
- An edge touching an ignored prediction (an object the truth excludes) is unscorable.
- Overall scores count every truth item; conditional scores keep only truth items whose two
  objects this prediction matched (and ignore edges touching unmatched objects).
- Variant "confirmed" uses confirmed edges only (main result); "all" adds tentative edges.
"""

from scene_graph.core.metrics import RELATIONS, counts, relation_table

PHYSICAL = ("on", "inside")
MEASURED = {"image_left_of": "horizontal_position", "closer_to_camera": "distance"}


def mapped_edges(prediction, matches, ignored=()):
    """Unique predicted edges as (relation, truth_source, truth_target, edge, certainty, touches_ignored);
    ends are None when unmatched. ignored: prediction ids of objects that the truth excludes."""
    mapping = {m["prediction"]: m["truth"] for m in matches}
    seen, result = set(), []
    order = {"confirmed": 0, "tentative": 1}
    for edge in sorted(prediction["edges"], key=lambda e: order[e["certainty"]]):
        source, target = mapping.get(edge["source"]), mapping.get(edge["target"])
        key = (edge["relation"], edge["source"], edge["target"])
        if key in seen:
            continue
        seen.add(key)
        result.append((edge["relation"], source, target, edge["id"], edge["certainty"],
                       edge["source"] in ignored or edge["target"] in ignored))
    return result


def truth_direction(truth, relation, a, b, min_gap):
    """(source, target) for the true direction, or (None, reason) when unscorable."""
    field = MEASURED[relation]
    values = truth["measurements"]
    va, vb = values[a][field], values[b][field]
    if va is None or vb is None:
        reason = "behind the camera or on its plane" if relation == "image_left_of" else "no valid depth"
        return None, reason
    if va == vb:
        return None, "equal values"
    if relation == "image_left_of" and abs(va - vb) < min_gap:
        return None, f"horizontal gap below {min_gap:.0%} of image width"
    return ((a, b) if va < vb else (b, a)), None


def scope_pairs(edge_lists):
    """Shared left/right and near/far scope: unordered truth pairs mentioned by any prediction."""
    scope = {relation: set() for relation in MEASURED}
    for edges in edge_lists:
        for relation, source, target, *_ in edges:
            if relation in MEASURED and source and target and source != target:
                scope[relation].add(frozenset((source, target)))
    return scope


def check_relations(truth, edges, matched_truth, scope, min_gap):
    """Return (relations table per variant, records for the 'all' variant)."""
    physical_truth = {(e["relation"], e["source"], e["target"]) for e in truth["edges"]}
    results, records = {}, []
    for variant in ("confirmed", "all"):
        use = [e for e in edges if variant == "all" or e[4] == "confirmed"]
        overall, conditional = {}, {}
        for relation in RELATIONS:
            hits, fp, fp_matched, unscorable, hit_keys, wrong_keys = 0, 0, 0, 0, set(), set()
            for rel, source, target, edge_id, certainty, touches_ignored in use:
                if rel != relation:
                    continue
                result, reason, key = None, None, None
                matched_ends = source is not None and target is not None and source != target
                if touches_ignored:
                    result, reason = "unscorable", "an end object is excluded from the truth"
                elif not matched_ends:
                    result, reason = "false_positive", "end object not matched"
                elif relation in PHYSICAL:
                    if (relation, source, target) in physical_truth:
                        result, key = "hit", (relation, source, target)
                    else:
                        result, reason = "false_positive", "no such parent relation"
                else:
                    key = frozenset((source, target))
                    direction, why = truth_direction(truth, relation, source, target, min_gap)
                    if direction is None:
                        result, reason, key = "unscorable", why, None
                    elif direction == (source, target):
                        result = "hit"
                    else:
                        result, reason = "false_positive", "wrong direction"
                        wrong_keys.add(key)
                if result == "hit":
                    if key in hit_keys:
                        continue
                    hit_keys.add(key)
                    hits += 1
                elif result == "unscorable":
                    unscorable += 1
                else:
                    fp += 1
                    fp_matched += matched_ends
                if variant == "all":
                    records.append(dict(relation=relation, result=result, prediction_edge=edge_id,
                                        truth_source=source, truth_target=target, certainty=certainty,
                                        reason=reason))
            # False negatives: scorable truth items not hit.
            if relation in PHYSICAL:
                truth_items = [((r, s, t), (s, t)) for r, s, t in sorted(physical_truth) if r == relation]
            else:
                truth_items = []
                for a, b in sorted(sorted(pair) for pair in scope[relation]):
                    direction, _ = truth_direction(truth, relation, a, b, min_gap)
                    if direction is not None:
                        truth_items.append((frozenset((a, b)), direction))
            fn = fn_matched = 0
            for key, (s, t) in truth_items:
                if key in hit_keys:
                    continue
                fn += 1
                both_matched = s in matched_truth and t in matched_truth
                fn_matched += both_matched
                if variant == "all":
                    records.append(dict(relation=relation, result="false_negative", prediction_edge=None,
                                        truth_source=s, truth_target=t, certainty=None,
                                        reason="wrong direction" if key in wrong_keys else
                                        "objects matched but relation missing" if both_matched else
                                        "an object was not matched"))
            overall[relation] = counts(hits, fp, fn, unscorable)
            conditional[relation] = counts(hits, fp_matched, fn_matched, unscorable)
        results[variant] = relation_table(overall)
        results[f"{variant}_conditional"] = relation_table(conditional)
    return results, records
