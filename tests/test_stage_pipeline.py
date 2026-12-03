"""Stages s01 -> s08 on a tiny synthetic scene with a fake model (no simulator, no Ollama)."""

import json
from pathlib import Path
import tempfile
import unittest

from scene_fixture import FakeModel, write_old_capture

from scene_graph.core import scene_files, storage
from scene_graph.core.usage_log import UsageLog
from scene_graph.s01_capture.import_old import import_capture
from scene_graph.s02_view_order.greedy_order import write_view_order
from scene_graph.s03_ground_truth.build import write_truth
from scene_graph.s04_describe.describe import describe_view
from scene_graph.s05_merge.run import run_merge
from scene_graph.s06_score.score import write_scores
from scene_graph.s08_report.tables import batch_totals, build_rows, load_scores, to_markdown


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.old = write_old_capture(root / "old")
        cls.capture = import_capture(cls.old, root / "scene/01_capture")
        cls.order_dir = root / "scene/02_view_order/greedy"
        cls.order = write_view_order(cls.capture, cls.order_dir)
        cls.truth_dir = root / "scene/03_ground_truth/truth"
        cls.truth_files, cls.truth_status = write_truth(cls.capture, cls.order_dir, cls.truth_dir)
        cls.runs = root / "runs"
        cls.model = FakeModel()
        cls.log = UsageLog(storage.usage_log_path("exp", "Tiny", root=cls.runs))
        cls.describe_root = storage.describe_dir("exp", "Tiny", cls.model.folder_name, root=cls.runs)
        cls.describe_status = {view: describe_view(capture_dir=cls.capture, order_dir=cls.order_dir, view=view,
                                                   model=cls.model, output_dir=cls.describe_root / view,
                                                   usage_log=cls.log)
                               for view in ("v1", "v2", "v3")}
        cls.merges = {}
        for method, n in (("text_basic", 2), ("text_basic", 3), ("image_direct", 3), ("true_objects", 3)):
            output = storage.merge_dir("exp", "Tiny", method, cls.model.folder_name, True, n, "v1", root=cls.runs)
            cls.merges[method, n] = (output, *run_merge(
                method, output, scene="Tiny", n=n, reference_view="v1",
                inputs=scene_files.input_views(cls.order, n), camera=True, model=cls.model,
                usage_log=cls.log, capture_dir=cls.capture, order=cls.order,
                describe_dir=cls.describe_root, truth_dir=cls.truth_dir))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_import_keeps_source_and_orders_views(self):
        self.assertTrue((self.old / "views.json").is_file())
        self.assertEqual([(v["view"], v["capture_view"], v["added_count"]) for v in self.order["views"]],
                         [("v1", "corner_1", 4), ("v2", "corner_3", 2), ("v3", "corner_2", 0)])
        self.assertEqual(self.order["views"][-1]["coverage"], 1.0)

    def test_truth_rules(self):
        full = self.truth_files["full/v1.json"]
        edges = {(e["source"], e["relation"], e["target"]) for e in full["edges"]}
        self.assertIn(("Apple|1", "on", "CounterTop|1"), edges)
        self.assertIn(("Mug|1", "inside", "Cabinet|1"), edges)
        self.assertIn(("Bowl|1", "on", "CounterTop|1"), edges)
        visibility = {n["id"]: n["visibility"] for n in full["nodes"]}
        self.assertEqual((visibility["Apple|1"], visibility["Sink|1"], visibility["Bowl|1"]),
                         ("reference_view", "other_input_view", "not_seen"))
        m = full["measurements"]
        self.assertEqual((m["Apple|1"]["horizontal_source"], m["Bowl|1"]["horizontal_source"]),
                         ("mask_mean", "projection"))
        self.assertAlmostEqual(m["Apple|1"]["horizontal_position"], 0.2)
        self.assertEqual(m["Apple|1"]["distance"], 1.5)
        self.assertAlmostEqual(m["Bowl|1"]["distance"], 5.0)
        # Plate's parent Sink has no rule: a review task, and the run reports needs_review.
        self.assertEqual(self.truth_status, "needs_review")
        self.assertEqual(len(full["review_tasks"]), 1)
        visible_v1 = self.truth_files["visible/v1.json"]
        self.assertNotIn("Bowl|1", {n["id"] for n in visible_v1["nodes"]})
        object_list = self.truth_files["object_lists/v1.json"]
        self.assertEqual([o["category"] for o in object_list["objects"]][:1], ["Apple"])

    def test_describe_retries_and_logs_usage(self):
        self.assertEqual(set(self.describe_status.values()), {"complete"})
        description = scene_files.load_description(self.describe_root / "v2")
        self.assertEqual([o["id"] for o in description["objects"]], ["v2_o1", "v2_o2"])
        records = [r for r in self.log.read() if r["stage"] == "s04_describe"]
        self.assertEqual(len(records), 4)  # three views plus one retry for v2
        self.assertEqual(sum(r["status"] == "failed" for r in records), 1)
        self.assertTrue((self.describe_root / "v2/records/describe_2.prompt.txt").is_file())
        self.assertFalse(any(c["think"] for c in self.model.calls if c["images"]))

    def test_merge_methods_write_graphs(self):
        for (method, n), (output, status, graph) in self.merges.items():
            with self.subTest(method=method, n=n):
                self.assertEqual(status, "complete")
                self.assertEqual(graph["input_views"], ["v1", "v2", "v3"][:n])
                self.assertTrue((output / "graph.json").is_file())
                self.assertTrue((output / "manifest.json").is_file())
        prompts = [c["prompt"] for c in self.model.calls if "These are all the objects visible" in c["prompt"]]
        self.assertTrue(prompts and "Apple|1" not in prompts[0])  # simulator ids stay hidden
        self.assertIn("Camera positions", prompts[0])

    def test_scores_and_report(self):
        singles = [self.describe_root / v for v in ("v1", "v2", "v3")]
        written = write_scores("single_view", "exp", self.truth_dir, singles, root=self.runs)
        v1 = next(score for _, score, _ in written if score["truth"]["reference_view"] == "v1")
        self.assertEqual((v1["objects"]["hits"], v1["unmatched_truth"]), (3, ["Cabinet|1"]))
        self.assertEqual(v1["relations"]["confirmed"]["on"]["hits"], 1)
        self.assertEqual(v1["relations"]["confirmed"]["image_left_of"]["hits"], 1)
        full_inputs = [self.describe_root / "v1"] + [output for output, _, _ in self.merges.values()]
        written = write_scores("full", "exp", self.truth_dir, full_inputs, root=self.runs)
        by_method = {(s["prediction"]["method"], s["prediction"]["n"]): s for _, s, _ in written}
        oracle = by_method["true_objects", 3]
        self.assertEqual(oracle["objects"]["hits"], 6)
        self.assertEqual(oracle["objects"]["false_negatives"], 1)  # the bowl nobody saw
        self.assertEqual(by_method["describe", 1]["relations"]["confirmed"]["on"]["false_negatives"], 1)  # the bowl on the counter
        rows = build_rows(load_scores("exp", "Tiny", self.runs), self.log.read())
        self.assertEqual(len(rows), 3 + 5)
        text_row = next(r for r in rows if r["method"] == "text_basic" and r["n"] == 3)
        self.assertEqual(text_row["calls"], 3 + 1 + 2)  # v1..v3 descriptions (+1 retry) and two merge requests
        self.assertTrue(text_row["camera"])
        image_row = next(r for r in rows if r["method"] == "image_direct")
        self.assertEqual(image_row["calls"], 1)
        self.assertIn("| full | image_direct | 3 |", to_markdown(rows, batch_totals(self.log.read()), "Tiny", "exp"))

    def test_outputs_are_never_overwritten(self):
        output, _, _ = self.merges["image_direct", 3]
        with self.assertRaises(storage.OutputExistsError):
            run_merge("image_direct", output, scene="Tiny", n=3, reference_view="v1", inputs=["v1", "v2", "v3"],
                      camera=True, model=self.model, usage_log=self.log, capture_dir=self.capture,
                      order=self.order)


class FailureTests(unittest.TestCase):
    def test_model_that_never_answers_validly_gives_empty_failed_graph(self):
        class Broken(FakeModel):
            def chat(self, *args, **kwargs):
                from scene_graph.models.base import ModelReply
                return ModelReply(text="not json", raw={})

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            capture = import_capture(write_old_capture(root / "old"), root / "c")
            order = write_view_order(capture, root / "o")
            log = UsageLog(root / "usage.jsonl")
            status, graph = run_merge("image_direct", root / "m", scene="Tiny", n=2, reference_view="v1",
                                      inputs=["v1", "v2"], camera=False, model=Broken(), usage_log=log,
                                      capture_dir=capture, order=order, retries=1)
            self.assertEqual((status, graph["status"], graph["nodes"]), ("failed", "failed", []))
            manifest = json.loads((root / "m/manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["status"], "failed")
            self.assertEqual(len(log.read()), 2)


if __name__ == "__main__":
    unittest.main()
