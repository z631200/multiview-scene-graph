"""Every stage runs on its own with explicit paths, and stages depend only on core and models."""

import ast
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from scene_fixture import FakeModel, write_old_capture

from scene_graph.core.storage import ROOT
from scene_graph.s01_capture.__main__ import main as s01
from scene_graph.s02_view_order.__main__ import main as s02
from scene_graph.s03_ground_truth.__main__ import main as s03
from scene_graph.s04_describe.__main__ import main as s04
from scene_graph.s05_merge.__main__ import main as s05
from scene_graph.s06_score.__main__ import main as s06
from scene_graph.s08_report.__main__ import main as s08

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
        fake = lambda name: FakeModel()
        cls.paths = {name: root / name for name in ("capture", "order", "truth", "describe", "merge", "score",
                                                    "report")}
        p = {k: str(v) for k, v in cls.paths.items()}
        cls.codes = dict(
            s01=quiet(s01, ["import", "--source", str(write_old_capture(root / "old")), "--output-dir", p["capture"]]),
            s02=quiet(s02, ["--capture", p["capture"], "--output-dir", p["order"]]),
            s03=quiet(s03, ["--capture", p["capture"], "--view-order", p["order"], "--output-dir", p["truth"]]),
            s04=quiet(s04, ["--capture", p["capture"], "--view-order", p["order"], "--model", "fake",
                            "--output-dir", p["describe"]], model_loader=fake),
            s05=quiet(s05, ["--capture", p["capture"], "--view-order", p["order"], "--model", "fake",
                            "--describe-dir", f"{p['describe']}/fake-vlm", "--merge", "text_basic:2", "image_direct:3",
                            "--output-dir", p["merge"]], model_loader=fake))
        describe = cls.paths["describe"] / "fake-vlm"
        merges = sorted(path.parent for path in cls.paths["merge"].glob("**/graph.json"))
        cls.codes["s06_single"] = quiet(s06, ["--truth", p["truth"], "--step", "single_view", "--predictions",
                                              *[str(describe / v) for v in ("v1", "v2", "v3")],
                                              "--output-dir", p["score"] + "/single"])
        cls.codes["s06_full"] = quiet(s06, ["--truth", p["truth"], "--step", "full", "--predictions",
                                            str(describe / "v1"), *map(str, merges), "--output-dir", p["score"] + "/full"])
        cls.codes["s08"] = quiet(s08, ["--scores", p["score"], "--usage-log", f"{p['describe']}/usage.jsonl",
                                       f"{p['merge']}/usage.jsonl", "--output-dir", p["report"]])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_stage_finishes(self):
        # s03 exits 2: the truth has a review task (Plate on Sink); its results are still written
        self.assertEqual(self.codes, dict(s01=0, s02=0, s03=2, s04=0, s05=0, s06_single=0, s06_full=0, s08=0))

    def test_outputs_follow_the_stage_layout(self):
        p = self.paths
        for path in (p["capture"] / "capture.json", p["order"] / "view_order.json", p["truth"] / "full/v1.json",
                     p["describe"] / "fake-vlm/v3/graph.json", p["describe"] / "usage.jsonl",
                     p["merge"] / "text_basic/fake-vlm/camera-on/n2_ref-v1/graph.json",
                     p["merge"] / "image_direct/fake-vlm/camera-on/n3_ref-v1/graph.json",
                     p["score"] / "single/single_view/describe/fake-vlm/camera-off/n1_ref-v1/score.json",
                     p["score"] / "full/full/image_direct/fake-vlm/camera-on/n3_ref-v1/score.json",
                     p["report"] / "summary.md"):
            self.assertTrue(path.is_file(), path)
        report = (p["report"] / "summary.md").read_text(encoding="utf-8")
        self.assertIn("| Tiny | full | text_basic | 2 |", report)
        rows = (p["report"] / "summary.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(rows), 1 + 3 + 3)  # header, three single views, v1 + two merges

    def test_cost_comes_from_the_given_usage_logs(self):
        import csv

        with (self.paths["report"] / "summary.csv").open(encoding="utf-8") as handle:
            rows = {(r["step"], r["method"], r["n"]): r for r in csv.DictReader(handle)}
        self.assertEqual(rows["full", "text_basic", "2"]["calls"], str(2 * 2 + 2))
        self.assertEqual(rows["full", "image_direct", "3"]["calls"], "1")

    def test_existing_output_and_mixed_modes_are_refused(self):
        p = {k: str(v) for k, v in self.paths.items()}
        # usage errors exit with 1: exit code 2 is kept for "results written, review tasks remain"
        for command, argv in ((s02, ["--capture", p["capture"], "--output-dir", p["order"]]),
                              (s02, ["--experiment", "x", "--capture", p["capture"]]),
                              (s04, ["--capture", p["capture"], "--output-dir", p["order"] + "_new"]),
                              (s06, ["--truth", p["truth"], "--step", "everything"]),
                              (s01, ["import"])):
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

    def test_build_failure_is_written_not_raised(self):
        manifest = json.loads((self.paths["describe"] / "fake-vlm/v1/manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "complete")


class DependencyTests(unittest.TestCase):
    """run -> stages -> core/models: a stage never imports the runner or another stage."""

    @staticmethod
    def imports(path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module)
            elif isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
        return {name for name in found if name.startswith("scene_graph")}

    def test_stages_are_independent(self):
        stages = sorted(p.name for p in PACKAGE.glob("s0*_*") if p.is_dir())
        self.assertGreaterEqual(len(stages), 7)
        for stage in stages:
            for path in (PACKAGE / stage).glob("**/*.py"):
                for name in self.imports(path):
                    part = name.split(".")[1] if "." in name else ""
                    with self.subTest(file=str(path.relative_to(PACKAGE)), imports=name):
                        self.assertIn(part, ("core", "models", stage))

    def test_core_and_models_import_no_stage(self):
        for folder in ("core", "models"):
            for path in (PACKAGE / folder).glob("**/*.py"):
                for name in self.imports(path):
                    part = name.split(".")[1] if "." in name else ""
                    with self.subTest(file=str(path.relative_to(PACKAGE)), imports=name):
                        self.assertIn(part, ("core", "models"))


if __name__ == "__main__":
    unittest.main()
