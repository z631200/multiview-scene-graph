"""scene_graph.core: paths, write-once folders, manifests, registry, config."""

import argparse
import json
from pathlib import Path
import tempfile
import unittest

from scene_graph.core import manifest, registry, storage
from scene_graph.core.config import parse_args


class PathTests(unittest.TestCase):
    def test_paths_follow_stage_numbers_and_conditions(self):
        root = Path("runs")
        path = storage.merge_dir("exp 1", "FloorPlan1", "text_anchor", "qwen:8b", False, 4, "order1", root=root)
        self.assertEqual(path.as_posix(),
                         "runs/exp_1/FloorPlan1/05_merge/text_anchor/qwen_8b/camera-off/n4_ref-order1")
        score = storage.score_dir("exp 1", "FloorPlan1", "full", "text_anchor", "qwen:8b", False, 4, "order1", root=root)
        self.assertEqual(score.parts[-4:], path.parts[-4:])
        self.assertEqual(score.parts[3:5], ("06_score", "full"))
        with self.assertRaises(ValueError):
            storage.score_dir("e", "s", "overall", "m", "x", False, 1, "order1")
        for stage, folder in (("s01", "01_special_objects"), ("s02", "02_view_order"), ("s03_ground_truth", "03_ground_truth")):
            self.assertEqual(storage.processed_stage_dir("p", "F", stage, root=Path("d")).as_posix(), f"d/p/F/{folder}")
        self.assertEqual(storage.usage_log_path("e", root=root).as_posix(), "runs/e/usage.jsonl")
        self.assertEqual(storage.report_dir("e", root=root).as_posix(), "runs/e/08_report")

    def test_names_use_taiwan_time(self):
        from datetime import datetime, timezone
        moment = datetime(2026, 11, 5, 12, 3, 57, tzinfo=timezone.utc)
        self.assertEqual(storage.stamp(moment), "261105_2003")
        self.assertEqual(storage.processed_name("FloorPlan1", "default", "261211_1000"), "261211_1000-FloorPlan1-default")
        self.assertEqual(storage.experiment_name("s04", "261211_1030"), "261211_1030-s04")
        self.assertEqual(storage.experiment_name("s04", "261211_1030", "compare models"), "261211_1030-s04-compare_models")
        self.assertEqual(storage.folder_name("outputs/experiments/261211_1030-s04/"), "261211_1030-s04")
        for bad in ("261206-1700", "2612061700", "261206_17"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                storage.check_stamp(bad)
        with tempfile.TemporaryDirectory() as tmp:
            make = lambda t: f"{t}-FloorPlan1"
            self.assertEqual(storage.unique_name(tmp, make, "261206_1700"), "261206_1700-FloorPlan1")
            (Path(tmp) / "261206_1700-FloorPlan1").mkdir()
            self.assertEqual(storage.unique_name(tmp, make, "261206_1700"), "261206_1700_02-FloorPlan1")

    def test_invalid_conditions_are_rejected(self):
        for n, view, camera in ((0, "order1", True), (9, "order1", True), (2, "order9", True), (2, "view_1", True),
                                (True, "order1", True), (2, "order1", "yes")):
            with self.subTest(n=n, view=view, camera=camera), self.assertRaises(ValueError):
                storage.merge_dir("e", "s", "m", "x", camera, n, view)
        with self.assertRaises(ValueError):
            storage.safe_name("..")

    def test_new_output_dir_publishes_once_and_cleans_up_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out"
            with self.assertRaises(RuntimeError):
                with storage.new_output_dir(target) as folder:
                    (folder / "partial.json").write_text("{}")
                    raise RuntimeError("stage failed")
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(tmp).iterdir()), [])
            with storage.new_output_dir(target) as folder:
                storage.write_json(folder / "a.json", {"x": 1})
            self.assertEqual(storage.read_json(target / "a.json"), {"x": 1})
            with self.assertRaises(storage.OutputExistsError):
                with storage.new_output_dir(target):
                    pass

    def test_write_json_rejects_nan(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                storage.write_json(Path(tmp) / "x.json", {"x": float("nan")})
            self.assertEqual(list(Path(tmp).iterdir()), [])


class ManifestTests(unittest.TestCase):
    def test_manifest_records_inputs_and_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.json"
            source.write_text("{}", encoding="utf-8")
            data = manifest.build_manifest("s03_ground_truth", inputs={"objects": source},
                                           settings={"truth_id": "t1"}, status="needs_review", review_tasks=2)
            manifest.write_manifest(tmp, data)
            loaded = manifest.read_manifest(tmp)
            self.assertEqual(loaded["inputs"]["objects"]["sha256"], storage.sha256_file(source))
            self.assertTrue(manifest.is_usable(tmp))
            self.assertEqual(manifest.exit_code(loaded["status"]), 2)
            self.assertIn("commit", loaded["code"])
        with self.assertRaises(ValueError):
            manifest.build_manifest("s01_special_objects", status="done")

    def test_failed_or_missing_manifest_is_not_usable(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(manifest.is_usable(tmp))
            manifest.write_manifest(tmp, manifest.build_manifest("s05_merge", status="failed", error="x"))
            self.assertFalse(manifest.is_usable(tmp))


class RegistryTests(unittest.TestCase):
    def test_register_and_lookup(self):
        @registry.register("test_kind", "alpha")
        class Alpha:
            pass

        self.assertIs(registry.get("test_kind", "alpha"), Alpha)
        self.assertIn("alpha", registry.names("test_kind"))
        with self.assertRaises(ValueError):
            registry.register("test_kind", "alpha")(type("Other", (), {}))
        with self.assertRaisesRegex(KeyError, "Registered: alpha"):
            registry.get("test_kind", "beta")


class ConfigTests(unittest.TestCase):
    def test_flags_override_config_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"n": 4, "camera": True}), encoding="utf-8")
            parser = argparse.ArgumentParser()
            parser.add_argument("--n", type=int, required=True)
            parser.add_argument("--camera", action="store_true")
            args = parse_args(parser, ["--config", str(path), "--n", "8"])
            self.assertEqual((args.n, args.camera), (8, True))
            with self.assertRaises(SystemExit):
                path.write_text(json.dumps({"unknown": 1}), encoding="utf-8")
                parse_args(argparse.ArgumentParser(), ["--config", str(path)])


if __name__ == "__main__":
    unittest.main()
