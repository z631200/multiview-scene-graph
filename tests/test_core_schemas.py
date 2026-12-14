"""Shared data formats: scene_graph, description, usage."""

import copy
from pathlib import Path
import tempfile
import unittest

from scene_graph.core.schemas import SchemaError, validate
from scene_graph.core.usage_log import UsageLog


def truth_graph():
    return {
        "schema": "scene_graph/v1", "graph_kind": "full_truth", "scene": "FloorPlan1",
        "reference_view": "order1", "input_views": ["order1", "order2"], "n": None, "method": None, "model": None,
        "status": "complete",
        "nodes": [{"id": "Plate_1", "category": "Plate", "visibility": "reference_view"},
                  {"id": "Teapot_1", "category": "Teapot", "visibility": "not_seen"},
                  {"id": "CounterTop_1", "category": "CounterTop"}],
        "edges": [{"id": "e1", "relation": "on", "source": "Plate_1", "target": "CounterTop_1",
                   "certainty": "confirmed", "basis": "simulator"}],
        "measurements": {
            "Plate_1": {"horizontal_position": 0.45, "horizontal_source": "mask_mean", "distance": 2.1,
                        "distance_source": "mask_depth_median", "image_region": "center",
                        "distance_band": "middle"},
            "Teapot_1": {"horizontal_position": 0.62, "horizontal_source": "projection", "distance": 2.4,
                         "distance_source": "camera_distance"},
        },
        "unscorable": [{"relation": "on", "objects": ["Teapot_1"], "reason": "missing parent"}],
    }


def prediction_graph():
    return {
        "schema": "scene_graph/v1", "graph_kind": "full_prediction", "scene": "FloorPlan1",
        "reference_view": "order1", "input_views": ["order1", "order2"], "n": 2, "method": "text_basic",
        "model": "qwen:8b", "status": "complete",
        "nodes": [{"id": "g1", "category": "table", "sources": ["order1_o1", "order2_o2"]},
                  {"id": "g3", "category": "teapot", "attributes": {"color": "white"}, "sources": ["order2_o1"]}],
        "edges": [{"id": "e1", "relation": "on", "source": "g3", "target": "g1", "certainty": "confirmed",
                   "basis": "observed", "sources": ["order2_r1"]},
                  {"id": "e2", "relation": "image_left_of", "source": "g1", "target": "g3",
                   "certainty": "tentative", "basis": "cross_view_inference", "evidence": "V2 faces V1"}],
    }


def description():
    return {
        "schema": "description/v1", "scene": "FloorPlan1", "view": "order2",
        "model": {"name": "qwen-vl", "version": None, "settings": {"temperature": 0.2}},
        "input_size": {"width": 1600, "height": 1600},
        "objects": [
            {"id": "order2_o1", "category": "teapot", "color": "white", "parts": "round handle",
             "horizontal": "left", "distance": "middle", "occlusion": "", "description": "a teapot"},
            {"id": "order2_o2", "category": "table", "color": "brown", "parts": "four legs",
             "horizontal": "center", "distance": "middle", "occlusion": "", "description": "a table"},
        ],
        "relations": [{"id": "order2_r1", "subject": "order2_o1", "relation": "on", "object": "order2_o2",
                       "certainty": "confirmed", "evidence": "teapot base touches the table"}],
    }


class SchemaTests(unittest.TestCase):
    def assertInvalid(self, kind, data, text):
        with self.assertRaises(SchemaError) as caught:
            validate(kind, data)
        self.assertIn(text, str(caught.exception))

    def test_valid_examples(self):
        validate("scene_graph", truth_graph())
        validate("scene_graph", prediction_graph())
        validate("description", description())

    def test_truth_graph_keeps_left_and_distance_as_measurements(self):
        graph = truth_graph()
        graph["edges"].append({"id": "e2", "relation": "image_left_of", "source": "Plate_1",
                               "target": "Teapot_1", "certainty": "confirmed", "basis": "simulator"})
        self.assertInvalid("scene_graph", graph, "image_left_of")
        graph = truth_graph()
        del graph["measurements"]
        self.assertInvalid("scene_graph", graph, "measurements")
        graph = truth_graph()
        graph["n"] = 2
        self.assertInvalid("scene_graph", graph, "n")

    def test_prediction_needs_method_model_and_n(self):
        for key in ("method", "model", "n"):
            graph = prediction_graph()
            graph[key] = None
            with self.subTest(key=key):
                self.assertInvalid("scene_graph", graph, key)

    def test_scene_graph_cross_checks(self):
        # Truth graphs are checked strictly.
        graph = truth_graph()
        graph["edges"][0]["target"] = "Cup_9"
        self.assertInvalid("scene_graph", graph, "Cup_9 is not a node")
        graph = truth_graph()
        graph["edges"].append(dict(graph["edges"][0], id="e3"))
        self.assertInvalid("scene_graph", graph, "repeated edge")
        graph = truth_graph()
        graph["measurements"]["Cup_1"] = copy.deepcopy(graph["measurements"]["Plate_1"])
        self.assertInvalid("scene_graph", graph, "Cup_1 is not a node")
        # Prediction graphs keep the model's edges as given; scoring counts them as errors.
        graph = prediction_graph()
        graph["edges"][0]["target"] = "g9"
        graph["edges"].append(dict(graph["edges"][0], id="e3"))
        graph["edges"].append(dict(graph["edges"][0], id="e4", target=graph["edges"][0]["source"]))
        validate("scene_graph", graph)
        graph = prediction_graph()
        graph["nodes"].append(dict(graph["nodes"][0]))
        self.assertInvalid("scene_graph", graph, "duplicate node id")
        graph = prediction_graph()
        graph["reference_view"] = "order3"
        self.assertInvalid("scene_graph", graph, "reference_view")

    def test_description_checks(self):
        data = description()
        data["objects"][0]["horizontal"] = "middle"
        self.assertInvalid("description", data, "horizontal")
        data = description()
        data["objects"][0]["id"] = "order3_o1"
        data["relations"] = []
        self.assertInvalid("description", data, "must start with order2_o")
        # relation ends are kept as the model wrote them
        data = description()
        data["relations"][0]["object"] = data["relations"][0]["subject"]
        validate("description", data)
        data["relations"][0]["object"] = "the table"
        validate("description", data)
        data = description()
        data["relations"][0]["certainty"] = "unknown"
        self.assertInvalid("description", data, "certainty")


class UsageLogTests(unittest.TestCase):
    def test_timed_records_success_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = UsageLog(Path(tmp) / "usage.jsonl")
            with log.timed(stage="s04_describe", scene="FloorPlan1", task="describe",
                           condition={"view": "order1"}, model={"name": "qwen-vl", "version": None}) as record:
                record.update(input_tokens=1200, output_tokens=300, images=1)
            with self.assertRaises(RuntimeError):
                with log.timed(stage="s05_merge", scene="FloorPlan1", task="match_objects",
                               method="text_basic", condition={"n": 2, "reference_view": "order1"}):
                    raise RuntimeError("timeout")
            first, second = log.read()
            self.assertEqual((first["status"], first["input_tokens"]), ("ok", 1200))
            self.assertEqual(second["status"], "failed")
            self.assertIn("timeout", second["note"])
            self.assertGreaterEqual(second["wall_seconds"], 0)

    def test_invalid_record_is_not_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = UsageLog(Path(tmp) / "usage.jsonl")
            with self.assertRaises(SchemaError):
                with log.timed(stage="describe", scene="F", task="describe"):
                    pass
            self.assertEqual(log.read(), [])


if __name__ == "__main__":
    unittest.main()
