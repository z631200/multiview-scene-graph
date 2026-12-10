"""One-to-one matching of predicted objects to truth objects (實驗步驟 §6 step 1).

1. Categories are unified with the synonym table.
2. Same category, one prediction and one truth object, no contradiction: match.
3. Otherwise each candidate pair scores 1 point when a view the prediction was seen in puts
   the truth object in the same image region (left / center / right). Appearance cannot be
   checked automatically and scores 0. A pair is excluded when a view contradicts it (other
   region, or the truth object is not visible in that view). An object that the view shows with too few
   pixels to count says nothing either way.
4. Keep pairs with at least 1 point; take the matchings with the most pairs, then the highest
   score. Pairs that differ between equally good matchings stay unmatched and become review
   tasks for a person who does not know the method.
5. A prediction left unmatched is ignored (neither hit nor false positive) when it names an object that
   the truth excludes: room structure, too few pixels, or a part merged into another object. Each
   excluded object excuses one prediction.
"""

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
    """Return (score, contradicted). regions: view -> {truth id: region} for visible objects;
    the region is None for objects with too few pixels in that view."""
    agree = contradicted = False
    for item in observations:
        view, horizontal = item["view"], item.get("horizontal")
        if view not in regions or horizontal is None:
            continue
        if truth_id in regions[view] and regions[view][truth_id] is None:
            continue
        if regions[view].get(truth_id) != horizontal:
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


def ignored_predictions(prediction_nodes, matches, review, truth, synonyms):
    """[{prediction, excluded}] for unmatched predictions of objects in truth["excluded"].

    Predictions waiting for review are left alone: they may still be matched by a person."""
    excluded = truth.get("excluded") or []
    if not excluded:
        return []
    available = {}
    for item in excluded:
        available.setdefault(item["category"], []).append(item["id"])
    lookup = category_lookup({n["category"] for n in truth["nodes"]} | set(available), synonyms)
    settled = {m["prediction"] for m in matches} | {i for task in review for i in task["objects"]}
    result = []
    for node in prediction_nodes:
        if node["id"] in settled:
            continue
        category = resolve_category(node["category"], lookup)
        if available.get(category):
            result.append(dict(prediction=node["id"], excluded=available[category].pop(0)))
    return result
