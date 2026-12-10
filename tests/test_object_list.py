"""--object-list: the AI2-THOR type list given to the requests that name objects from photos."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from scene_fixture import FakeModel, write_old_capture

from scene_graph.core import experiment, scene_files, storage
from scene_graph.core.manifest import read_manifest
from scene_graph.core.object_list import load_object_list, restrict_categories
from scene_graph.core.usage_log import UsageLog
from scene_graph.models.base import ModelReply
from scene_graph.run.__main__ import build_parser, execute, start
from scene_graph.s01_capture.import_old import import_batch, import_capture
from scene_graph.s02_view_order.greedy_order import write_view_order
from scene_graph.s04_describe.__main__ import main as s04
from scene_graph.s04_describe.describe import describe_view
from scene_graph.s04_describe.prompts import OBJECTS_FORMAT, objects_format, objects_prompt
from scene_graph.s05_merge.run import run_merge


class SchemaModel(FakeModel):
    """FakeModel that keeps the JSON format of every request."""

    def __init__(self, replace=None):
        super().__init__()
        self.schemas, self.replace = [], replace or {}

    def chat(self, system, prompt, images=(), schema=None, think=False):
        self.schemas.append(schema)
        reply = super().chat(system, prompt, images=images, schema=schema, think=think)
        text = reply.text
        for old, new in self.replace.items():
            text = text.replace(old, new)
        return ModelReply(text=text, input_tokens=reply.input_tokens, output_tokens=reply.output_tokens, raw=reply.raw)


def category_rule(schema):
    return schema["properties"]["objects"]["items"]["properties"]["category"]


class ObjectListTests(unittest.TestCase):
    def test_ai2thor_list(self):
        object_list = load_object_list("ai2thor")
        self.assertEqual((object_list.name, len(object_list.types)), ("ai2thor", 125))
        self.assertIn("countertop", object_list.types)
        self.assertIsNone(load_object_list("off"))
        self.assertIsNone(load_object_list(None))
        with self.assertRaises(ValueError):
            load_object_list("no_such_list")

    def test_list_file_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mine.json"
            path.write_text(json.dumps({"types": ["mug", "mug"]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_object_list(path)
            path.write_text(json.dumps({"types": ["mug", "apple"]}), encoding="utf-8")
            self.assertEqual(load_object_list(str(path)).name, "mine")

    def test_prompt_and_format(self):
        object_list = load_object_list("ai2thor")
        free, listed = objects_prompt("v1"), objects_prompt("v1", object_list)
        self.assertIn('such as "mug", "cabinet" or "counter top"', free)
        self.assertNotIn("alarmclock", free)
        self.assertIn("alarmclock, aluminumfoil, apple", listed)
        self.assertIn("leave out objects that match none of them", listed)
        self.assertEqual(category_rule(objects_format()), {"type": "string"})
        self.assertEqual(category_rule(objects_format(object_list))["enum"], list(object_list.types))
        self.assertEqual(category_rule(OBJECTS_FORMAT), {"type": "string"})  # the shared format is not changed
        self.assertIs(restrict_categories(OBJECTS_FORMAT, None), OBJECTS_FORMAT)


class StageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.capture = import_capture(write_old_capture(cls.root / "old"), cls.root / "01_capture")
        cls.order_dir = cls.root / "02_view_order"
        cls.order = write_view_order(cls.capture, cls.order_dir)
        cls.list = load_object_list("ai2thor")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def describe(self, folder, model, object_list):
        log = UsageLog(self.root / folder / "usage.jsonl")
        output = self.root / folder / "v1"
        status = describe_view(capture_dir=self.capture, order_dir=self.order_dir, view="v1", model=model,
                               output_dir=output, usage_log=log, object_list=object_list)
        return status, output

    def test_describe_with_and_without_list(self):
        model = SchemaModel()
        status, output = self.describe("on", model, self.list)
        self.assertEqual(status, "complete")
        self.assertEqual(category_rule(model.schemas[0])["enum"], list(self.list.types))
        manifest = read_manifest(output)
        self.assertEqual(manifest["settings"]["object_list"], {"name": "ai2thor", "types": 125})
        self.assertIn("object_list", manifest["inputs"])
        self.assertIn("alarmclock", (output / "records/describe_objects.prompt.txt").read_text(encoding="utf-8"))

        model = SchemaModel()
        status, output = self.describe("off", model, None)
        self.assertEqual(status, "complete")
        self.assertEqual(category_rule(model.schemas[0]), {"type": "string"})
        manifest = read_manifest(output)
        self.assertEqual(manifest["settings"]["object_list"], "off")
        self.assertNotIn("object_list", manifest["inputs"])

    def test_category_outside_the_list_is_a_build_failure(self):
        status, output = self.describe("outside", SchemaModel({'"mug"': '"coffee mug"'}), self.list)
        self.assertEqual(status, "failed")
        self.assertIn("coffee mug", read_manifest(output)["error"])
        status, _ = self.describe("outside_free", SchemaModel({'"mug"': '"coffee mug"'}), None)
        self.assertEqual(status, "complete")

    def test_image_direct_uses_the_list_and_text_basic_does_not(self):
        describe_dir = self.root / "merge_describe"
        for view in ("v1", "v2"):
            describe_view(capture_dir=self.capture, order_dir=self.order_dir, view=view, model=FakeModel(),
                          output_dir=describe_dir / view, usage_log=UsageLog(self.root / "merge_usage.jsonl"),
                          object_list=self.list)
        for method in ("image_direct", "text_basic"):
            with self.subTest(method=method):
                model = SchemaModel()
                output = self.root / "merge" / method
                status, _ = run_merge(method, output, scene="Tiny", n=2, reference_view="v1",
                                      inputs=scene_files.input_views(self.order, 2), camera=True, model=model,
                                      usage_log=UsageLog(self.root / "merge_usage.jsonl"), capture_dir=self.capture,
                                      order=self.order, describe_dir=describe_dir, object_list=self.list)
                self.assertEqual(status, "complete")
                settings = read_manifest(output)["settings"]
                prompt = next((output / "records").glob("*.prompt.txt")).read_text(encoding="utf-8")
                if method == "image_direct":
                    self.assertEqual(settings["object_list"], {"name": "ai2thor", "types": 125})
                    self.assertEqual(category_rule(model.schemas[0])["enum"], list(self.list.types))
                    self.assertIn("alarmclock", prompt)
                else:
                    self.assertIsNone(settings["object_list"])
                    self.assertNotIn("enum", category_rule(model.schemas[0]))
                    self.assertNotIn("alarmclock", prompt)


class ExperimentSettingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.captures, cls.experiments = root / "ai2thor", root / "experiments"
        cls.batch = import_batch(write_old_capture(root / "old"), time="261105_2003", root=cls.captures)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_new(self, argv):
        manifest = start(build_parser().parse_args(argv + ["--capture", self.batch]), root=self.experiments,
                         captures=self.captures)
        execute(manifest, root=self.experiments, captures=self.captures, model_loader=lambda name: FakeModel(),
                out=lambda *_: None)
        return experiment.load_experiment(manifest["name"], self.experiments)

    def describe_manifest(self, manifest):
        return read_manifest(storage.describe_dir(manifest["name"], "Tiny", "fake-vlm", root=self.experiments) / "v1")

    def test_default_is_on_and_off_is_stored(self):
        on = self.run_new(["--stages", "s02_04", "--time", "261209_1000"])
        self.assertEqual(on["settings"]["object_list"], "ai2thor")
        self.assertEqual(self.describe_manifest(on)["settings"]["object_list"]["name"], "ai2thor")
        off = self.run_new(["--stages", "s02_04", "--time", "261209_1001", "--object-list", "off"])
        self.assertEqual(off["settings"]["object_list"], "off")
        self.assertEqual(self.describe_manifest(off)["settings"]["object_list"], "off")
        summary = (storage.experiment_dir(on["name"], self.experiments) / "run_summary.md").read_text(encoding="utf-8")
        self.assertIn("物件列表 ai2thor（125 類）", summary)

        # reusing s04 needs the same object list, checked before a folder is made
        with self.assertRaisesRegex(ValueError, "--object-list off"):
            self.run_new(["--stages", "s05", "--time", "261209_1002", "--reuse", off["name"],
                          "--merge", "text_basic:2"])
        self.assertFalse(any(self.experiments.glob("261209_1002*")))
        reused = self.run_new(["--stages", "s05", "--time", "261209_1003", "--reuse", off["name"],
                               "--merge", "text_basic:2", "--object-list", "off"])
        self.assertEqual(reused["reused"]["s04"]["source"], off["name"])

    def test_experiments_from_before_the_option_ran_without_a_list(self):
        self.assertEqual(experiment.effective_settings({"model": "x"})["object_list"], "off")
        self.assertEqual(experiment.DEFAULT_SETTINGS["object_list"], "ai2thor")
        ctx = experiment.RunContext(dict(name="old", settings={}))
        self.assertIsNone(ctx.object_list)

    def test_unknown_list_stops_before_the_folder_is_made(self):
        with self.assertRaises(ValueError):
            start(build_parser().parse_args(["--stages", "s02", "--capture", self.batch, "--time", "261209_1100",
                                             "--object-list", "nope"]), root=self.experiments, captures=self.captures)
        self.assertFalse(any(self.experiments.glob("261209_1100*")))

    def test_stage_command_rejects_list_inside_an_experiment(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit) as raised:
            s04(["--experiment", "x", "--object-list", "off"], root=self.experiments, captures=self.captures)
        self.assertEqual(raised.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
