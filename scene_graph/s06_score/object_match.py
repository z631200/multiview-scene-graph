"""One-to-one matching of predicted objects to truth objects (實驗步驟 §6 step 1).

1. Categories are unified with the synonym table.
2. Same category, one prediction and one truth object, no contradiction: match.
3. Otherwise each candidate pair scores 1 point when a view the prediction was seen in puts
   the truth object in the same image region (left / center / right). Appearance cannot be
   checked automatically and scores 0. A pair is excluded when a view contradicts it (other
   region, or the truth object is not visible in that view).
4. Keep pairs with at least 1 point; take the matchings with the most pairs, then the highest
   score. Pairs that differ between equally good matchings stay unmatched and become review
   tasks for a person who does not know the method.

Predictions built from the true object lists (oracle conditions) are matched instead through
their members' simulator ids (match_by_sources): no categories, positions or review tasks.
"""

from collections import Counter
import re

_MAX_MATCHINGS = 5000


def normalize(name):
    """'Counter Top', 'countertops', 'counter-top' -> 'countertop'."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(name)).lower()
    text = re.sub(r"[^a-z]", "", text)
    return text[:-1] if len(text) > 3 and text.endswith("s") and not text.endswith("ss") else text


def category_lookup(types, synonyms):
    """normalized name -> simulator type, for the types present in the truth graph."""
    lookup = {}
    for object_type in types:
        lookup[normalize(object_type)] = object_type
    for object_type, names in (synonyms or {}).items():
        if object_type not in lookup.values():
            continue  # not in this truth graph: such predictions stay unmatched
        for name in names:
            key = normalize(name)
            if key in lookup and lookup[key] != object_type:
                continue  # a type's own name wins over another type's synonym
            lookup.setdefault(key, object_type)
    return lookup


def resolve_category(category, lookup):
    """Try the whole name, then drop leading words ('white ceramic plate' -> 'plate')."""
    words = str(category).split()
    for start in range(len(words)):
        key = normalize(" ".join(words[start:]))
        if key in lookup:
            return lookup[key]
    return None


def pair_evidence(observations, truth_id, regions):
    """Return (score, contradicted). regions: view -> {truth id: region} for visible objects."""
    agree = contradicted = False
    for item in observations:
        view, horizontal = item["view"], item.get("horizontal")
        if view not in regions or horizontal is None:
            continue
        actual = regions[view].get(truth_id)
        if actual is None or actual != horizontal:
            contradicted = True
        else:
            agree = True
    return int(agree), contradicted


def _all_best(pairs, scores):
    """All matchings with the most pairs, then highest score. pairs: {pred: [truth...]}."""
    predictions = sorted(pairs)
    best, results, count = (-1, -1), [], [0]

    def walk(index, used, chosen, total):
        if count[0] > _MAX_MATCHINGS:
            return
        nonlocal best, results
        if index == len(predictions):
            count[0] += 1
            key = (len(chosen), total)
            if key > best:
                best, results = key, [dict(chosen)]
            elif key == best:
                results.append(dict(chosen))
            return
        remaining = len(predictions) - index
        if (len(chosen) + remaining, 0) < (best[0], 0):
            return
        prediction = predictions[index]
        for truth in pairs[prediction]:
            if truth not in used:
                chosen[prediction] = truth
                walk(index + 1, used | {truth}, chosen, total + scores[prediction, truth])
                del chosen[prediction]
        walk(index + 1, used, chosen, total)

    walk(0, frozenset(), {}, 0)
    return results, count[0] > _MAX_MATCHINGS


def match_by_sources(prediction_nodes, truth_ids, local_to_truth):
    """Oracle predictions built from true object lists: each object takes the truth id most of its
    member local ids came from. A tie inside an object, or two objects claiming one truth id with
    the same number of members, leaves them unmatched. Returns (matches, review_tasks=[])."""
    claims = {}
    for node in prediction_nodes:
        votes = Counter(local_to_truth[m] for m in node.get("sources", []) if m in local_to_truth)
        ranked = votes.most_common(2)
        if not ranked or (len(ranked) > 1 and ranked[0][1] == ranked[1][1]) or ranked[0][0] not in truth_ids:
            continue
        claims.setdefault(ranked[0][0], []).append((ranked[0][1], node["id"]))
    matches = []
    for truth_id, claimants in sorted(claims.items()):
        claimants.sort(reverse=True)
        if len(claimants) > 1 and claimants[0][0] == claimants[1][0]:
            continue
        matches.append(dict(prediction=claimants[0][1], truth=truth_id, rule="oracle_sources",
                            score=claimants[0][0]))
    return matches, []


def match_objects(prediction_nodes, truth_nodes, regions, synonyms):
    """Return (matches, review_tasks). matches: [{prediction, truth, rule, score}]."""
    lookup = category_lookup({node["category"] for node in truth_nodes}, synonyms)
    truth_by_type = {}
    for node in truth_nodes:
        truth_by_type.setdefault(node["category"], []).append(node["id"])
    predictions_by_type = {}
    for node in prediction_nodes:
        object_type = resolve_category(node["category"], lookup)
        if object_type is not None:
            predictions_by_type.setdefault(object_type, []).append(node)
    matches, review = [], []
    for object_type, predictions in sorted(predictions_by_type.items()):
        truths = sorted(truth_by_type[object_type])
        evidence = {(p["id"], t): pair_evidence(p.get("observations", []), t, regions)
                    for p in predictions for t in truths}
        if len(predictions) == 1 and len(truths) == 1:
            score, contradicted = evidence[predictions[0]["id"], truths[0]]
            if not contradicted:
                matches.append(dict(prediction=predictions[0]["id"], truth=truths[0],
                                    rule="single_candidate", score=score))
            continue
        pairs = {p["id"]: [t for t in truths if evidence[p["id"], t][0] >= 1 and not evidence[p["id"], t][1]]
                 for p in predictions}
        pairs = {p: ts for p, ts in pairs.items() if ts}
        if not pairs:
            continue
        scores = {(p, t): evidence[p, t][0] for p, ts in pairs.items() for t in ts}
        best, too_many = _all_best(pairs, scores)
        agreed = {} if too_many else {p: t for p, t in best[0].items() if all(m.get(p) == t for m in best)}
        for prediction, truth in sorted(agreed.items()):
            matches.append(dict(prediction=prediction, truth=truth, rule="position_score",
                                score=scores[prediction, truth]))
        contested = sorted(p for p in pairs if p not in agreed)
        if contested:
            candidates = sorted({t for p in contested for t in pairs[p]})
            review.append(dict(objects=contested + candidates,
                               reason=f"{object_type}: equally good matches; check appearance in the original images"))
    return matches, review
