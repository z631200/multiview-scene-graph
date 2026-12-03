"""s06_score rules: category names, object matching, relation checking."""

import unittest

from scene_graph.s06_score.metrics import counts
from scene_graph.s06_score.object_match import (category_lookup, match_by_sources, match_objects, normalize,
                                               resolve_category)
from scene_graph.s06_score.relation_check import check_relations, mapped_edges, scope_pairs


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
    regions = {"v1": {"Cab|1": "left", "Cab|2": "right", "Cab|3": "right", "Fridge|1": "left"}}

    def test_single_candidate_and_contradiction(self):
        truth = [dict(id="Fridge|1", category="Fridge")]
        matches, _ = match_objects([node("g1", "fridge")], truth, self.regions, {})
        self.assertEqual(matches[0]["rule"], "single_candidate")
        matches, _ = match_objects([node("g1", "fridge", ("v1", "right"))], truth, self.regions, {})
        self.assertEqual(matches, [])

    def test_position_score_and_ties_go_to_review(self):
        truth = [dict(id=i, category="Cabinet") for i in ("Cab|1", "Cab|2", "Cab|3")]
        predictions = [node("g1", "cabinet", ("v1", "left")), node("g2", "cabinet", ("v1", "right"))]
        matches, review = match_objects(predictions, truth, self.regions, {})
        self.assertEqual([(m["prediction"], m["truth"]) for m in matches], [("g1", "Cab|1")])
        self.assertEqual(len(review), 1)
        self.assertIn("g2", review[0]["objects"])
        # without position evidence nothing can be matched among several candidates
        matches, review = match_objects([node("g1", "cabinet")], truth, self.regions, {})
        self.assertEqual((matches, review), ([], []))


class OracleMatchTests(unittest.TestCase):
    def test_majority_of_member_truth_ids(self):
        local = {"v1_o1": "Cab|1", "v2_o4": "Cab|1", "v1_o2": "Cab|2", "v2_o1": "Cab|3", "v1_o3": "Cab|3"}
        nodes = [dict(id="g1", sources=["v1_o1", "v2_o4", "v1_o2"]),   # 2 votes Cab|1
                 dict(id="g2", sources=["v1_o2", "v2_o1"]),            # tie inside: unmatched
                 dict(id="g3", sources=["v1_o3"]),                     # Cab|3
                 dict(id="g4", sources=["v2_o1"])]                     # also Cab|3, same votes: both dropped
        matches, review = match_by_sources(nodes, {"Cab|1", "Cab|2", "Cab|3"}, local)
        self.assertEqual([(m["prediction"], m["truth"]) for m in matches], [("g1", "Cab|1")])
        self.assertEqual(review, [])


class MetricTests(unittest.TestCase):
    def test_f1_is_zero_when_nothing_predicted_but_truth_exists(self):
        self.assertEqual(counts(0, 0, 3)["f1"], 0.0)
        self.assertIsNone(counts(0, 0, 3)["precision"])
        self.assertIsNone(counts(0, 0, 0)["f1"])
        self.assertAlmostEqual(counts(2, 1, 1)["f1"], 2 / 3)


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
        # the pair is in scope (the tentative edge) but no confirmed edge covers it: F1 0, not undefined
        self.assertEqual(confirmed["closer_to_camera"]["f1"], 0.0)
        self.assertEqual(everything["closer_to_camera"]["hits"], 1)
        self.assertEqual(results["confirmed_conditional"]["on"]["false_positives"], 0)
        reasons = {r["prediction_edge"]: r["reason"] for r in records if r["prediction_edge"]}
        self.assertEqual(reasons["e2"], "wrong direction")
        self.assertIn("3%", reasons["e3"])


if __name__ == "__main__":
    unittest.main()
