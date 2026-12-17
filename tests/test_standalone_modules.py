"""Every stage runs on its own with explicit paths; modules and stages stay independent of each other."""

import ast
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from scene_fixture import FakeModel, write_model_config, write_raw_scene

from scene_graph.core.storage import ROOT
from scene_graph.m2_process.s01_special_objects.__main__ import main as s01
from scene_graph.m2_process.s02_view_order.__main__ import main as s02
from scene_graph.m2_process.s03_ground_truth.__main__ import main as s03
from scene_graph.m3_generate.s04_describe.__main__ import main as s04
from scene_graph.m3_generate.s05_merge.__main__ import main as s05
from scene_graph.m4_evaluate.s06_score.__main__ import main as s06
from scene_graph.m4_evaluate.s08_report.__main__ import main as s08

PACKAGE = ROOT / "scene_graph"


def quiet(command, argv, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return command(argv, **kwargs)


class StandaloneTests(unittest.TestCase):
    """s01 -> s08 with paths only: no experiment folder, no runner."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        fake = FakeModel
        model = write_model_config(root / "models", "fake-vlm")
        cls.paths = {name: root / name for name in ("capture", "order", "truth", "describe", "merge", "score",
                                                    "report")}
        p = {k: str(v) for k, v in cls.paths.items()}
        cls.codes = dict(
            s01=quiet(s01, ["--raw-scene", str(write_raw_scene(root / "raw")), "--rules", "legacy",
                            "--output-dir", p["capture"]]),
            s02=quiet(s02, ["--objects", p["capture"], "--output-dir", p["order"]]),
            s03=quiet(s03, ["--objects", p["capture"], "--view-order", p["order"], "--output-dir", p["truth"]]),
            s04=quiet(s04, ["--objects", p["capture"], "--view-order", p["order"], "--models", model,
                            "--output-dir", p["describe"]], model_loader=fake),
            s05=quiet(s05, ["--objects", p["capture"], "--view-order", p["order"], "--models", model,
                            "--describe-dir", f"{p['describe']}/fake-vlm", "--merge", "text_basic:2", "image_direct:3",
                            "--output-dir", p["merge"]], model_loader=fake))
        describe = cls.paths["describe"] / "fake-vlm"
        merges = sorted(path.parent for path in cls.paths["merge"].glob("**/graph.json"))
        cls.codes["s06_single"] = quiet(s06, ["--truth", p["truth"], "--step", "single_view", "--predictions",
                                              *[str(describe / v) for v in ("order1", "order2", "order3")],
                                              "--output-dir", p["score"] + "/single"])
        cls.codes["s06_full"] = quiet(s06, ["--truth", p["truth"], "--step", "full", "--predictions",
                                            str(describe / "order1"), *map(str, merges), "--output-dir", p["score"] + "/full"])
        cls.codes["s08"] = quiet(s08, ["--scores", p["score"], "--usage-log", f"{p['describe']}/usage.jsonl",
                                       f"{p['merge']}/usage.jsonl", "--output-dir", p["report"]])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_stage_finishes(self):
        # s03 exits 2: with the legacy rules the truth has a review task (Plate on Sink); its results are still written
        self.assertEqual(self.codes, dict(s01=0, s02=0, s03=2, s04=0, s05=0, s06_single=0, s06_full=0, s08=0))

    def test_outputs_follow_the_stage_layout(self):
        p = self.paths
        for path in (p["capture"] / "capture.json", p["order"] / "view_order.json", p["truth"] / "full/order1.json",
                     p["describe"] / "fake-vlm/order3/graph.json", p["describe"] / "usage.jsonl",
                     p["merge"] / "text_basic/fake-vlm/camera-on/n2_ref-order1/graph.json",
                     p["merge"] / "image_direct/fake-vlm/camera-on/n3_ref-order1/graph.json",
                     p["score"] / "single/single_view/describe/fake-vlm/camera-off/n1_ref-order1/score.json",
                     p["score"] / "full/full/image_direct/fake-vlm/camera-on/n3_ref-order1/score.json",
                     p["report"] / "summary.md", p["report"] / "comparison.md"):
            self.assertTrue(path.is_file(), path)
        report = (p["report"] / "summary.md").read_text(encoding="utf-8")
        self.assertIn("| Tiny | full | text_basic | fake-vlm | 2 |", report)
        rows = (p["report"] / "summary.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(rows), 1 + 3 + 3)  # header, three single views, order1 + two merges

    def test_cost_comes_from_the_given_usage_logs(self):
        import csv

        with (self.paths["report"] / "summary.csv").open(encoding="utf-8") as handle:
            rows = {(r["step"], r["method"], r["n"]): r for r in csv.DictReader(handle)}
        self.assertEqual(rows["full", "text_basic", "2"]["calls"], str(2 * 2 + 2))
        self.assertEqual(rows["full", "image_direct", "3"]["calls"], "1")

    def test_existing_output_and_mixed_modes_are_refused(self):
        p = {k: str(v) for k, v in self.paths.items()}
        # usage errors exit with 1: exit code 2 is kept for "results written, review tasks remain"
        for command, argv in ((s02, ["--objects", p["capture"], "--output-dir", p["order"]]),
                              (s02, ["--data", "x", "--objects", p["capture"]]),
                              (s04, ["--objects", p["capture"], "--output-dir", p["order"] + "_new"]),
                              (s04, ["--experiment", "x", "--objects", p["capture"]]),
                              (s05, ["--data", "x", "--output-dir", p["order"] + "_new"]),
                              (s06, ["--truth", p["truth"], "--step", "everything"]),
                              (s01, [])):
            with self.subTest(argv=argv), self.assertRaises(SystemExit) as raised:
                quiet(command, argv)
            self.assertEqual(raised.exception.code, 1)
        with self.assertRaises(SystemExit) as raised:
            quiet(s02, ["--help"])
        self.assertEqual(raised.exception.code, 0)

    def test_runner_usage_error_exits_with_one(self):
        from scene_graph.run.__main__ import main as run

        with self.assertRaises(SystemExit) as raised:
            quiet(run, [])
        self.assertEqual(raised.exception.code, 1)

    def test_names_given_to_predictions(self):
        """Graphs of the same model can be told apart with NAME=folder, and their costs too."""
        import csv

        p, folder = self.paths, self.paths["describe"].parent / "named"
        view = str(p["describe"] / "fake-vlm/order1")
        argv = ["--truth", str(p["truth"]), "--step", "full", "--output-dir", str(folder / "score"), "--predictions"]
        self.assertEqual(quiet(s06, [*argv, view, view]), 1)  # both would be called fake-vlm
        self.assertEqual(quiet(s06, [*argv, f"first={view}", f"second={view}"]), 0)
        log = str(p["describe"] / "usage.jsonl")
        self.assertEqual(quiet(s08, ["--scores", str(folder / "score"), "--usage-log", f"first={log}",
                                     "--output-dir", str(folder / "report")]), 0)
        with (folder / "report/summary.csv").open(encoding="utf-8") as handle:
            self.assertEqual({r["model"]: r["calls"] for r in csv.DictReader(handle)}, {"first": "2", "second": "0"})


class DependencyTests(unittest.TestCase):
    """run -> m2, m3, m4 -> core, models. m1 has no code, and a stage never imports another stage."""

    MODULES = ("m2_process", "m3_generate", "m4_evaluate")

    @staticmethod
    def imports(path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module)
            elif isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
        return {name.split(".")[1:] and tuple(name.split(".")[1:]) for name in found if name.startswith("scene_graph")}

    def check(self, folder, allowed):
        for path in folder.glob("**/*.py"):
            for parts in self.imports(path):
                with self.subTest(file=str(path.relative_to(PACKAGE)), imports=".".join(parts)):
                    self.assertTrue(any(parts[:len(a)] == a for a in allowed), parts)

    def test_stages_are_independent(self):
        stages = [p for module in self.MODULES for p in sorted((PACKAGE / module).glob("s0*_*")) if p.is_dir()]
        self.assertEqual([p.name for p in stages], ["s00_raw_objects", "s01_special_objects", "s02_view_order", "s03_ground_truth",
                                                    "s04_describe", "s05_merge", "s06_score", "s08_report"])
        for stage in stages:
            module = stage.parent.name
            # steps lists the stages of the module; s02 and s03 use it to make a new folder with the earlier stages
            self.check(stage, [("core",), ("models",), (module, stage.name), (module, "steps")])

    def test_modules_do_not_import_each_other(self):
        for module in self.MODULES:
            self.check(PACKAGE / module, [("core",), ("models",), (module,)])
        for folder in ("core", "models"):
            self.check(PACKAGE / folder, [("core",), ("models",)])

    def test_m1_is_independent(self):
        """m1 imports nothing of scene_graph, and nothing of scene_graph imports m1."""
        m1 = PACKAGE / "m1_ai2thor"
        self.assertEqual(sorted(p.name for p in m1.glob("**/*.py")), ["capture_local.py"])
        for path in m1.glob("**/*.py"):
            self.assertEqual(self.imports(path), set(), path.name)
        self.assertNotIn("scene_graph", (m1 / "AI2_THOR_Scene_Capture.ipynb").read_text(encoding="utf-8"))
        for path in PACKAGE.glob("**/*.py"):
            if not path.is_relative_to(m1):
                with self.subTest(file=str(path.relative_to(PACKAGE))):
                    self.assertNotIn(("m1_ai2thor",), {parts[:1] for parts in self.imports(path)})
                    self.assertNotIn("capture_local", path.read_text(encoding="utf-8"))

    def test_generation_never_reads_the_truth(self):
        for path in (PACKAGE / "m3_generate").glob("**/*.py"):
            text = path.read_text(encoding="utf-8")
            for word in ("ground_truth", "truth_graph_path", "load_changes", "load_objects", "load_masks", '"s03"'):
                self.assertNotIn(word, text, path.name)


if __name__ == "__main__":
    unittest.main()
