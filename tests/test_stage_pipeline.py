"""Stages s01 -> s08 on a tiny synthetic scene with a fake model (no simulator, no Ollama). Uses the legacy
object rules; tests/test_special_objects.py covers the other rules."""

import json
from pathlib import Path
import tempfile
import unittest

from scene_fixture import FakeModel, write_raw_scene

from scene_graph.core import scene_files, storage
from scene_graph.core.processed import load_rules
from scene_graph.core.usage_log import UsageLog
from scene_graph.models.base import ModelReply
from scene_graph.m2_process.s01_special_objects.special_objects import write_special_objects
from scene_graph.m2_process.s02_view_order.greedy_order import write_view_order
from scene_graph.m2_process.s03_ground_truth.build import write_truth
from scene_graph.m3_generate.s04_describe.describe import describe_view
from scene_graph.m3_generate.s05_merge.run import run_merge
from scene_graph.m4_evaluate.s06_score.score import write_scores
from scene_graph.m4_evaluate.s08_report.tables import batch_totals, build_rows, load_scores, to_markdown


LABEL = "fake_greedy"  # the model setting; the model itself is called fake-vlm


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.raw = write_raw_scene(root / "raw")
        cls.rules, _ = load_rules("legacy")
        cls.capture = write_special_objects(cls.raw, root / "scene/01_special_objects", cls.rules)
        cls.order_dir = root / "scene/02_view_order"
        cls.order = write_view_order(cls.capture, cls.order_dir)
        cls.truth_dir = root / "scene/03_ground_truth"
        cls.truth_files, cls.truth_status = write_truth(cls.capture, cls.order_dir, cls.truth_dir)
        cls.runs = root / "runs"
        cls.model = FakeModel()
        cls.log = UsageLog(storage.usage_log_path("exp", root=cls.runs))
        cls.describe_root = storage.describe_dir("exp", "Tiny", LABEL, root=cls.runs)
        cls.describe_status = {view: describe_view(capture_dir=cls.capture, order_dir=cls.order_dir, view=view,
                                                   model=cls.model, label=LABEL, output_dir=cls.describe_root / view,
                                                   usage_log=cls.log)
                               for view in ("order1", "order2", "order3")}
        cls.merges = {}
        for method, n in (("text_basic", 2), ("text_basic", 3), ("image_direct", 3)):
            output = storage.merge_dir("exp", "Tiny", method, LABEL, True, n, "order1", root=cls.runs)
            cls.merges[method, n] = (output, *run_merge(
                method, output, scene="Tiny", n=n, reference_view="order1",
                inputs=scene_files.input_views(cls.order, n), camera=True, model=cls.model, label=LABEL,
                usage_log=cls.log, capture_dir=cls.capture, order=cls.order, describe_dir=cls.describe_root))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_raw_scene_is_referenced_and_views_are_ordered(self):
        capture = scene_files.load_capture(self.capture)
        self.assertEqual([p.name for p in self.capture.iterdir() if p.suffix == ".png"], [])
        self.assertEqual(scene_files.read_image(capture["views"][0]), (self.raw / "view_01.png").read_bytes())
        self.assertEqual([(v["view"], v["capture_view"], v["added_count"]) for v in self.order["views"]],
                         [("order1", "corner_1", 4), ("order2", "corner_3", 2), ("order3", "corner_2", 0)])
        self.assertEqual(self.order["views"][-1]["coverage"], 1.0)

    def test_truth_rules(self):
        self.assertEqual(self.rules["parent_relations"]["Shelf"], "on")
        full = self.truth_files["full/order1.json"]
        edges = {(e["source"], e["relation"], e["target"]) for e in full["edges"]}
        self.assertIn(("Apple|1", "on", "CounterTop|1"), edges)
        self.assertIn(("Mug|1", "inside", "Cabinet|1"), edges)
        # Bowl is seen by no view: not in the full truth, nor its on edge
        self.assertNotIn("Bowl|1", {n["id"] for n in full["nodes"]})
        self.assertFalse(any("Bowl|1" in edge for edge in edges))
        visibility = {n["id"]: n["visibility"] for n in full["nodes"]}
        self.assertEqual((visibility["Apple|1"], visibility["Sink|1"]), ("reference_view", "other_input_view"))
        self.assertNotIn("not_seen", visibility.values())
        m = full["measurements"]
        self.assertEqual((m["Apple|1"]["horizontal_source"], m["Sink|1"]["horizontal_source"]),
                         ("mask_mean", "projection"))
        self.assertAlmostEqual(m["Apple|1"]["horizontal_position"], 0.2)
        self.assertEqual(m["Apple|1"]["distance"], 1.5)
        # Plate's parent Sink has no rule: a review task, and the run reports needs_review.
        self.assertEqual(self.truth_status, "needs_review")
        self.assertEqual(len(full["review_tasks"]), 1)
        self.assertNotIn("object_lists/order1.json", self.truth_files)

    def test_describe_two_requests_once_each(self):
        self.assertEqual(set(self.describe_status.values()), {"complete"})
        description = scene_files.load_description(self.describe_root / "order1")
        self.assertEqual([o["id"] for o in description["objects"]], ["order1_o1", "order1_o2", "order1_o3"])
        self.assertEqual([r["id"] for r in description["relations"]], ["order1_r1", "order1_r2"])
        records = [r for r in self.log.read() if r["stage"] == "s04_describe"]
        self.assertEqual([r["task"] for r in records], ["describe_objects", "describe_relations"] * 3)
        self.assertTrue(all(r["status"] == "ok" and r["attempt"] == 1 for r in records))
        folder = self.describe_root / "order1/records"
        self.assertTrue((folder / "describe_objects.prompt.txt").is_file())
        relations_prompt = (folder / "describe_relations.prompt.txt").read_text(encoding="utf-8")
        self.assertIn("- order1_o1: apple", relations_prompt)
        self.assertTrue(all(c["think"] for c in self.model.calls))  # reasoning on for every request by default

    def test_model_errors_are_kept(self):
        # the model is known by its setting, and order3 named an object it never listed: the edge stays in the graph as the model wrote it
        graph = scene_files.load_graph(self.describe_root / "order3")
        self.assertIn("order3_o9", {e["source"] for e in graph["edges"]})
        self.assertEqual(graph["model"], LABEL)
        self.assertEqual({(r["model"]["name"], r["model"]["label"]) for r in self.log.read()}, {("fake-vlm", LABEL)})

    def test_merge_methods_write_graphs(self):
        for (method, n), (output, status, graph) in self.merges.items():
            with self.subTest(method=method, n=n):
                self.assertEqual(status, "complete")
                self.assertEqual(graph["input_views"], ["order1", "order2", "order3"][:n])
                self.assertTrue((output / "graph.json").is_file())
                self.assertTrue((output / "manifest.json").is_file())
        prompts = [c["prompt"] for c in self.model.calls if "same physical object" in c["prompt"]]
        self.assertIn("Camera positions", prompts[0])

    def test_scores_and_report(self):
        singles = [self.describe_root / v for v in ("order1", "order2", "order3")]
        scores = storage.stage_dir("exp", "Tiny", "s06_score", root=self.runs)
        written = write_scores("single_view", self.truth_dir, singles, scores)
        by_view = {score["truth"]["reference_view"]: score for _, score, _ in written}
        order1 = by_view["order1"]
        self.assertEqual((order1["objects"]["hits"], order1["unmatched_truth"]), (3, ["Cabinet|1"]))
        self.assertEqual(order1["relations"]["confirmed"]["on"]["hits"], 1)
        self.assertEqual(order1["relations"]["confirmed"]["image_left_of"]["hits"], 1)
        self.assertNotIn("mean_f1", order1["relations"]["confirmed"])
        reasons = [r["reason"] for r in by_view["order3"]["relation_records"] if r["result"] == "false_positive"]
        self.assertIn("end object not matched", reasons)  # the edge to order3_o9
        full_inputs = [self.describe_root / "order1"] + [output for output, _, _ in self.merges.values()]
        written = write_scores("full", self.truth_dir, full_inputs, scores)
        by_method = {(s["prediction"]["method"], s["prediction"]["n"]): s for _, s, _ in written}
        self.assertNotIn("Bowl|1", by_method["describe", 1]["unmatched_truth"])
        self.assertEqual(by_method["describe", 1]["relations"]["confirmed"]["on"]["false_negatives"], 0)
        rows = build_rows(load_scores([scores]), self.log.read())
        self.assertEqual(len(rows), 3 + 4)
        text_row = next(r for r in rows if r["method"] == "text_basic" and r["n"] == 3)
        self.assertEqual(text_row["calls"], 3 * 2 + 2)  # two requests per description, two merge requests
        self.assertTrue(text_row["camera"])
        image_row = next(r for r in rows if r["method"] == "image_direct")
        self.assertEqual(image_row["calls"], 1)
        markdown = to_markdown(rows, batch_totals(self.log.read()), "exp")
        for title in ("## Objects", "## on", "## inside", "## image_left_of", "## closer_to_camera", "## Cost"):
            self.assertIn(title, markdown)
        self.assertIn("| Tiny | full | image_direct | fake_greedy | 3 |", markdown)
        self.assertNotIn("mean f1", markdown.lower())
        self.assertNotIn("average", markdown.lower())

    def test_outputs_are_never_overwritten(self):
        output, _, _ = self.merges["image_direct", 3]
        with self.assertRaises(storage.OutputExistsError):
            run_merge("image_direct", output, scene="Tiny", n=3, reference_view="order1", inputs=["order1", "order2", "order3"],
                      camera=True, model=self.model, label=LABEL, usage_log=self.log, capture_dir=self.capture,
                      order=self.order)


class FailureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.root = root
        self.capture = write_special_objects(write_raw_scene(root / "raw"), root / "c", load_rules("legacy")[0])
        self.order = write_view_order(self.capture, root / "o")
        self.log = UsageLog(root / "usage.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def merge_with(self, text, folder="m"):
        class Fixed(FakeModel):
            def chat(self, *args, **kwargs):
                return ModelReply(text=text, raw={"done": True})

        return run_merge("image_direct", self.root / folder, scene="Tiny", n=2, reference_view="order1",
                         inputs=["order1", "order2"], camera=False, model=Fixed(), label=LABEL, usage_log=self.log,
                         capture_dir=self.capture, order=self.order)

    def test_unusable_answer_is_a_build_failure_without_retry(self):
        status, graph = self.merge_with("not json")
        self.assertEqual((status, graph["status"], graph["nodes"]), ("failed", "failed", []))
        manifest = json.loads((self.root / "m/manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "failed")
        self.assertEqual(len(self.log.read()), 1)  # asked once, never again

    def test_missing_field_and_repeated_ids_fail(self):
        status, _ = self.merge_with(json.dumps(dict(objects=[])), "missing")
        self.assertEqual(status, "failed")
        item = dict(id="g1", category="mug", color="", parts="", seen_in=[])
        status, _ = self.merge_with(json.dumps(dict(objects=[item, item], relations=[])), "repeated")
        self.assertEqual(status, "failed")

    def test_other_errors_are_kept(self):
        objects = [dict(id="g1", category="mug", color="", parts="",
                        seen_in=[dict(view="order1", horizontal="left", distance="near"),
                                 dict(view="order1", horizontal="right", distance="far"),
                                 dict(view="view 7", horizontal="left", distance="near")])]
        relations = [dict(relation="on", source="g1", target="g9", certainty="confirmed",
                          basis="camera_inference", evidence="")] * 2
        status, graph = self.merge_with(json.dumps(dict(objects=objects, relations=relations)))
        self.assertEqual(status, "complete")
        self.assertEqual(len(graph["nodes"][0]["observations"]), 3)
        self.assertEqual([e["target"] for e in graph["edges"]], ["g9", "g9"])


if __name__ == "__main__":
    unittest.main()
