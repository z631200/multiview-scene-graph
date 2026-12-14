"""s06_score rules: category names, object matching, relation checking."""

import unittest

from scene_graph.core.metrics import counts
from scene_graph.m4_evaluate.s06_score.object_match import (category_lookup, ignored_predictions, match_objects, normalize,
                                                            resolve_category)
from scene_graph.m4_evaluate.s06_score.relation_check import check_relations, mapped_edges, scope_pairs


def node(id_, category, *observations):
    return dict(id=id_, category=category, observations=[dict(view=v, horizontal=h) for v, h in observations])


class CategoryTests(unittest.TestCase):
    def test_normalize_and_synonyms(self):
        self.assertEqual(normalize("Counter Top"), normalize("CounterTop"))
        self.assertEqual(normalize("cabinets"), "cabinet")
        self.assertEqual(normalize("glass"), "glass")
        lookup = category_lookup({"Fridge", "CounterTop", "Kettle"}, {"Fridge": ["refrigerator"], "Kettle": ["teapot"]})
        self.assertEqual(resolve_category("Refrigerator", lookup), "Fridge")
        self.assertEqual(resolve_category("white ceramic teapot", lookup), "Kettle")
        self.assertEqual(resolve_category("kitchen counter top", lookup), "CounterTop")
        self.assertIsNone(resolve_category("unicorn", lookup))
        # a synonym of a type the truth graph does not contain gives no category (an unmatched prediction)
        lookup = category_lookup({"Fridge"}, {"StoveBurner": ["stove"]})
        self.assertIsNone(resolve_category("stove", lookup))
        matches, review = match_objects([node("g1", "stove")], [dict(id="Fridge|1", category="Fridge")], {},
                                        {"StoveBurner": ["stove"]})
        self.assertEqual((matches, review), ([], []))


class MatchTests(unittest.TestCase):
    regions = {"order1": {"Cab|1": "left", "Cab|2": "right", "Cab|3": "right", "Fridge|1": "left"}}

    def test_single_candidate_and_contradiction(self):
        truth = [dict(id="Fridge|1", category="Fridge")]
        matches, _ = match_objects([node("g1", "fridge")], truth, self.regions, {})
        self.assertEqual(matches[0]["rule"], "single_candidate")
        matches, _ = match_objects([node("g1", "fridge", ("order1", "right"))], truth, self.regions, {})
        self.assertEqual(matches, [])

    def test_position_score_and_ties_go_to_review(self):
        truth = [dict(id=i, category="Cabinet") for i in ("Cab|1", "Cab|2", "Cab|3")]
        predictions = [node("g1", "cabinet", ("order1", "left")), node("g2", "cabinet", ("order1", "right"))]
        matches, review = match_objects(predictions, truth, self.regions, {})
        self.assertEqual([(m["prediction"], m["truth"]) for m in matches], [("g1", "Cab|1")])
        self.assertEqual(len(review), 1)
        self.assertIn("g2", review[0]["objects"])
        # without position evidence nothing can be matched among several candidates
        matches, review = match_objects([node("g1", "cabinet")], truth, self.regions, {})
        self.assertEqual((matches, review), ([], []))


    def test_view_with_too_few_pixels_is_no_counter_evidence(self):
        truth = [dict(id="Fork|1", category="Fork")]
        seen = node("g1", "fork", ("order1", "left"), ("order2", "right"))
        self.assertEqual(match_objects([seen], truth, {"order1": {}, "order2": {"Fork|1": "right"}}, {})[0], [])
        matches, _ = match_objects([seen], truth, {"order1": {"Fork|1": None}, "order2": {"Fork|1": "right"}}, {})
        self.assertEqual([(m["truth"], m["score"]) for m in matches], [("Fork|1", 1)])


class IgnoredTests(unittest.TestCase):
    """Predictions of objects that the truth excludes are neither hits nor false positives."""

    truth = dict(nodes=[dict(id="Fork|1", category="Fork"), dict(id="Cab|1", category="Cabinet"),
                        dict(id="Cab|2", category="Cabinet")],
                 excluded=[dict(id="Floor|1", category="Floor", reason="background"),
                           dict(id="Fork|2", category="Fork", reason="too_small"),
                           dict(id="Cab|3", category="Cabinet", reason="too_small")])

    def ignored(self, nodes, regions=None, truth=None):
        truth = truth or self.truth
        matches, review = match_objects(nodes, truth["nodes"], regions or {}, {"Floor": ["ground"]})
        return [(i["prediction"], i["excluded"])
                for i in ignored_predictions(nodes, matches, review, truth, {"Floor": ["ground"]})], review

    def test_one_prediction_per_excluded_object(self):
        nodes = [node("g1", "floor"), node("g2", "wooden ground"), node("g3", "unicorn")]
        self.assertEqual(self.ignored(nodes)[0], [("g1", "Floor|1")])  # g2 is one floor too many

    def test_matched_predictions_are_never_ignored(self):
        self.assertEqual(self.ignored([node("g1", "fork")])[0], [])  # matched to Fork|1
        nodes = [node("g1", "fork", ("order1", "left")), node("g2", "fork", ("order1", "right"))]
        self.assertEqual(self.ignored(nodes, {"order1": {"Fork|1": "left"}})[0], [("g2", "Fork|2")])

    def test_predictions_waiting_for_review_stay(self):
        ignored, review = self.ignored([node("g1", "cabinet", ("order1", "left"))], {"order1": {"Cab|1": "left", "Cab|2": "left"}})
        self.assertEqual((ignored, len(review)), ([], 1))

    def test_nothing_is_ignored_without_exclusions(self):
        self.assertEqual(self.ignored([node("g1", "floor")], truth=dict(nodes=self.truth["nodes"]))[0], [])


class MetricTests(unittest.TestCase):
    def test_standard_precision_recall_f1(self):
        self.assertAlmostEqual(counts(2, 1, 1)["f1"], 2 / 3)
        # nothing predicted: precision undefined, so F1 undefined (not 0)
        nothing = counts(0, 0, 3)
        self.assertEqual((nothing["precision"], nothing["recall"], nothing["f1"]), (None, 0.0, None))
        # predictions but no hits: P = R = 0, F1 = 0
        self.assertEqual(counts(0, 2, 3)["f1"], 0.0)
        self.assertIsNone(counts(0, 0, 0)["f1"])

    def test_relation_table_has_no_average(self):
        from scene_graph.core.metrics import RELATIONS, relation_table
        table = relation_table({r: counts(1, 0, 0) for r in RELATIONS})
        self.assertEqual(set(table), set(RELATIONS))


def truth_graph():
    measurements = {
        "A": dict(horizontal_position=0.2, distance=1.0), "B": dict(horizontal_position=0.6, distance=2.0),
        "C": dict(horizontal_position=0.61, distance=None), "D": dict(horizontal_position=None, distance=3.0),
    }
    return dict(edges=[dict(source="A", relation="on", target="B")], measurements=measurements)


def edge(id_, relation, source, target, certainty="confirmed"):
    return dict(id=id_, relation=relation, source=source, target=target, certainty=certainty)


class RelationTests(unittest.TestCase):
    matches = [dict(prediction=p, truth=t) for p, t in (("a", "A"), ("b", "B"), ("c", "C"), ("d", "D"))]

    def run_check(self, edges):
        mapped = mapped_edges(dict(edges=edges), self.matches)
        return check_relations(truth_graph(), mapped, {"A", "B", "C", "D"}, scope_pairs([mapped]), 0.03)

    def test_edges_to_ignored_objects_are_unscorable(self):
        edges = [edge("e1", "on", "a", "floor"), edge("e2", "image_left_of", "floor", "b"), edge("e3", "on", "a", "x")]
        mapped = mapped_edges(dict(edges=edges), self.matches, {"floor"})
        results, records = check_relations(truth_graph(), mapped, {"A", "B", "C", "D"}, scope_pairs([mapped]), 0.03)
        on, left = results["confirmed"]["on"], results["confirmed"]["image_left_of"]
        self.assertEqual((on["unscorable"], on["false_positives"]), (1, 1))  # e3 ends at an unmatched object
        self.assertEqual((left["unscorable"], left["false_positives"], left["false_negatives"]), (1, 0, 0))

    def test_hits_wrong_direction_and_unscorable(self):
        results, records = self.run_check([
            edge("e1", "on", "a", "b"),
            edge("e2", "image_left_of", "b", "a"),          # wrong direction: FP + FN
            edge("e3", "image_left_of", "b", "c"),          # gap below 3%: unscorable
            edge("e4", "image_left_of", "a", "d"),          # behind camera: unscorable
            edge("e5", "closer_to_camera", "a", "b", "tentative"),
            edge("e6", "on", "x", "b"),                     # unmatched end: FP
        ])
        confirmed, everything = results["confirmed"], results["all"]
        self.assertEqual((confirmed["on"]["hits"], confirmed["on"]["false_positives"]), (1, 1))
        left = confirmed["image_left_of"]
        self.assertEqual((left["hits"], left["false_positives"], left["false_negatives"], left["unscorable"]),
                         (0, 1, 1, 2))
        # the pair is in scope (the tentative edge) but no confirmed edge covers it: precision undefined
        self.assertIsNone(confirmed["closer_to_camera"]["f1"])
        self.assertEqual(confirmed["closer_to_camera"]["false_negatives"], 1)
        self.assertEqual(everything["closer_to_camera"]["hits"], 1)
        self.assertEqual(results["confirmed_conditional"]["on"]["false_positives"], 0)
        reasons = {r["prediction_edge"]: r["reason"] for r in records if r["prediction_edge"]}
        self.assertEqual(reasons["e2"], "wrong direction")
        self.assertIn("3%", reasons["e3"])


if __name__ == "__main__":
    unittest.main()
