"""Capture batches, experiment folders, the pipeline runner, reused outputs and run_summary.md."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from scene_fixture import FakeModel, write_old_capture

from scene_graph.core import experiment, storage
from scene_graph.core.usage_log import UsageLog
from scene_graph.run.__main__ import build_parser, execute, start
from scene_graph.s01_capture.import_old import import_batch
from scene_graph.s08_report.tables import batch_totals


class StageNameTests(unittest.TestCase):
    def test_stage_kinds(self):
        cases = {"full": ["s02", "s03", "s04", "s05", "s06", "s07", "s08"], "s05": ["s05"],
                 "s03_to_05": ["s03", "s04", "s05"], "s03_05": ["s03", "s05"], "s02_04_06": ["s02", "s04", "s06"]}
        for kind, stages in cases.items():
            with self.subTest(kind=kind):
                self.assertEqual(experiment.parse_stages(kind), stages)
                self.assertEqual(experiment.stage_kind(stages), kind)
        self.assertEqual(experiment.stage_kind(["s03", "s04"]), "s03_04")
        for bad in ("s09", "s05_03", "s03_to_03", "all", "s03_05_05"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                experiment.parse_stages(bad)

    def test_reused_stages(self):
        self.assertEqual(experiment.reused_stages(["s05"]), ["s02", "s04"])
        self.assertEqual(experiment.reused_stages(["s03", "s05"]), ["s02", "s04"])
        self.assertEqual(experiment.reused_stages(experiment.parse_stages("full")), [])
        self.assertEqual(experiment.reused_stages(["s06", "s08"]), ["s03", "s04", "s05"])


class RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.captures, cls.experiments = root / "ai2thor", root / "experiments"
        cls.batch = import_batch(write_old_capture(root / "old"), time="261105_2003", root=cls.captures)
        cls.full = cls.run_new(["--stages", "full", "--capture", cls.batch, "--time", "261206_1700",
                                "--merge", "text_basic:2,3", "image_direct:3"])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @classmethod
    def run_new(cls, argv):
        manifest = start(build_parser().parse_args(argv), root=cls.experiments, captures=cls.captures)
        status = execute(manifest, root=cls.experiments, captures=cls.captures,
                         model_loader=lambda name: FakeModel(), out=lambda *_: None)
        return experiment.load_experiment(manifest["name"], cls.experiments), status

    def test_capture_batch(self):
        self.assertEqual(self.batch, "261105_2003-Tiny")
        batch = experiment.load_batch(self.batch, self.captures)
        self.assertEqual((batch["scope"], batch["scenes"]), ("Tiny", ["Tiny"]))
        self.assertTrue((storage.capture_dir(self.batch, "Tiny", self.captures) / "capture.json").is_file())

    def test_full_experiment_layout(self):
        manifest, status = self.full
        self.assertEqual(manifest["name"], "261206_1700-full--capture-261105_2003-Tiny")
        self.assertEqual(status, "needs_review")  # the truth has a review task (Plate on Sink)
        folder = storage.experiment_dir(manifest["name"], self.experiments)
        scene = folder / "Tiny"
        for part in ("02_view_order/view_order.json", "03_ground_truth/full/v1.json",
                     "04_describe/fake-vlm/v3/graph.json",
                     "05_merge/text_basic/fake-vlm/camera-on/n3_ref-v1/graph.json",
                     "05_merge/image_direct/fake-vlm/camera-on/n3_ref-v1/graph.json",
                     "06_score/single_view", "06_score/full/image_direct"):
            self.assertTrue((scene / part).exists(), part)
        self.assertEqual(len(list((folder / "08_report").glob("*/summary.md"))), 1)
        self.assertTrue((folder / "usage.jsonl").is_file())
        describe = json.loads((scene / "04_describe/fake-vlm/v1/manifest.json").read_text(encoding="utf-8"))
        self.assertRegex(describe["settings"]["prompt_version"], r"^[0-9a-f]{8}$")
        summary = (folder / "run_summary.md").read_text(encoding="utf-8")
        for text in ("## 實驗資訊", "## 模組", "## 模型用量", "`261105_2003-Tiny`", "s07 問答 | 尚未實作",
                     "融合模型 fake-vlm", "text_basic N=2,3"):
            self.assertIn(text, summary)

    def test_resume_skips_finished_outputs(self):
        manifest, _ = self.run_new(["--stages", "s02_to_04", "--capture", self.batch, "--time", "261206_1800"])
        calls = len(UsageLog(storage.usage_log_path(manifest["name"], self.experiments)).read())
        execute(manifest, root=self.experiments, captures=self.captures,
                model_loader=lambda name: FakeModel(), out=lambda *_: None)
        manifest = experiment.load_experiment(manifest["name"], self.experiments)
        self.assertEqual(len(manifest["runs"]), 2)
        self.assertEqual(set(manifest["runs"][1]["results"]["s04"].values()), {"skipped"})
        self.assertEqual(len(UsageLog(storage.usage_log_path(manifest["name"], self.experiments)).read()), calls)

    def test_reuse_copies_outputs_and_marks_their_calls(self):
        full_name = self.full[0]["name"]
        with self.assertRaisesRegex(ValueError, "--reuse"):
            start(build_parser().parse_args(["--stages", "s05", "--capture", self.batch]),
                  root=self.experiments, captures=self.captures)
        manifest, status = self.run_new(["--stages", "s05", "--capture", self.batch, "--time", "261206_1900",
                                         "--reuse", full_name, "--merge", "image_direct:2"])
        self.assertEqual(status, "complete")
        self.assertEqual(manifest["name"], "261206_1900-s05--capture-261105_2003-Tiny")
        self.assertEqual(sorted(manifest["reused"]), ["s02", "s04"])
        scene = storage.run_scene_dir(manifest["name"], "Tiny", self.experiments)
        self.assertTrue((scene / "04_describe/fake-vlm/v2/description.json").is_file())
        self.assertFalse((scene / "03_ground_truth").exists())
        usage = UsageLog(storage.usage_log_path(manifest["name"], self.experiments)).read()
        copied = [r for r in usage if r.get("reused_from")]
        self.assertEqual(len(copied), 6)  # two describe requests for each of three views
        self.assertTrue(all(r["reused_from"] == full_name for r in copied))
        self.assertEqual((batch_totals(usage)["calls"], batch_totals(usage)["reused_calls"]), (1, 6))
        summary = (storage.experiment_dir(manifest["name"], self.experiments) / "run_summary.md").read_text("utf-8")
        self.assertIn(f"沿用 `{full_name}`", summary)
        self.assertIn("沿用的呼叫（不計入本次總量）", summary)

    def test_same_minute_gets_a_number(self):
        manifest, _ = self.run_new(["--stages", "s02", "--capture", self.batch, "--time", "261206_2000"])
        again, _ = self.run_new(["--stages", "s02", "--capture", self.batch, "--time", "261206_2000"])
        self.assertEqual(again["name"], "261206_2000_02-s02--capture-261105_2003-Tiny")
        self.assertNotEqual(manifest["name"], again["name"])

    def test_single_stage_command_uses_the_experiment(self):
        from scene_graph.s02_view_order.__main__ import main

        name = self.full[0]["name"]
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            code = main(["--experiment", name], root=self.experiments, captures=self.captures)
        self.assertEqual(code, 0)
        self.assertIn("s02 Tiny: skipped", printed.getvalue())
        manifest = experiment.load_experiment(name, self.experiments)
        self.assertTrue(manifest["runs"][-1]["single_stage"])
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["--experiment", "261206_0000-s02--capture-none"], root=self.experiments), 1)


if __name__ == "__main__":
    unittest.main()
