"""object_grounding: two questions (or one with --single) per view, and the boxes drawn on the photo as answered."""

import ast
import contextlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest

from PIL import Image

from scene_fixture import FakeModel, write_raw_scene

from object_grounding import prompts
from object_grounding.__main__ import main
from object_grounding.ask import pixel_boxes, run_settings, select_views
from object_grounding.coordinates import BoxFormat, load_format, to_pixels
from object_grounding.draw import COLOURS, draw_boxes
from scene_graph.core.object_list import load_object_list
from scene_graph.core.storage import ROOT
from scene_graph.m2_process.s01_special_objects.__main__ import main as s01
from scene_graph.m2_process.s02_view_order.__main__ import main as s02
from scene_graph.m3_generate.s04_describe.__main__ import main as s04
from scene_graph.m3_generate.s04_describe.prompts import object_lines, objects_prompt

# boxes of the tiny scene as a model writes them: [x1, y1, x2, y2], 0-1000
BOXES = {"order1": {"apple": [100, 500, 300, 700], "mug": [600, 500, 800, 700], "countertop": [0, 750, 1000, 1000]},
         "order2": {"sink": [0, 500, 300, 800], "countertop": [0, 750, 1000, 1000]},
         "order3": {"apple": [500, 500, 700, 700], "countertop": [0, 750, 1000, 1000]}}


class Grounder(FakeModel):
    """FakeModel that also answers the second question. `log` keeps every call of every instance."""

    def __init__(self, settings, log, change=None, version="test"):
        super().__init__(settings)
        self.log, self.change, self.version = log, change, version

    def chat(self, system, prompt, images=(), schema=None, think=False):
        self.log.append(dict(prompt=prompt, images=list(images), think=think, system=system,
                             seed=self.settings["options"].get("seed"), settings=self.settings))
        if "around the visible part of the object" in prompt:  # --single: the object list with a box per object
            view = re.search(r"view (order\d)", prompt).group(1)
            listed = json.loads(super().chat(system, prompt, images, schema, think).text)
            answer = dict(objects=[dict(o, boxes=[dict(bbox_2d=BOXES[view][o["category"]])]) for o in listed["objects"]])
            if self.change:
                answer = self.change(view, answer)
            from scene_graph.models.base import ModelReply

            return ModelReply(text=json.dumps(answer), input_tokens=1, output_tokens=1, raw={"done": True})
        if "show where it is in the photo" not in prompt:
            return super().chat(system, prompt, images, schema, think)
        view = re.search(r"view (order\d)", prompt).group(1)
        objects = [dict(id=i, boxes=[dict(bbox_2d=BOXES[view][c])])
                   for i, c in re.findall(r"- (order\d_o\d+): ([^;]+);", prompt)]
        answer = dict(objects=objects)
        if self.change:
            answer = self.change(view, answer)
        from scene_graph.models.base import ModelReply

        return ModelReply(text=json.dumps(answer), input_tokens=1, output_tokens=1, raw={"done": True})


def quiet(command, argv, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return command(argv, **kwargs)


class FlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.tmp.name)
        scene = cls.base / "processed" / "data" / "Tiny"
        quiet(s01, ["--raw-scene", str(write_raw_scene(cls.base / "raw")), "--rules", "legacy",
                    "--output-dir", str(scene / "01_special_objects")])
        quiet(s02, ["--objects", str(scene / "01_special_objects"), "--output-dir", str(scene / "02_view_order")])
        cls.scene = scene
        cls.config = cls.write_config("warm", temperature=1.0, seed=5)
        cls.greedy = cls.write_config("greedy", temperature=0.0, seed=5)
        quiet(s04, ["--objects", str(scene / "01_special_objects"), "--view-order", str(scene / "02_view_order"),
                    "--models", cls.config, "--output-dir", str(cls.base / "describe")], model_loader=FakeModel)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @classmethod
    def write_config(cls, label, **options):
        path = cls.base / "models" / f"{label}.yaml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(dict(provider="fake", name="qwen3.5:fake", think="off", options=options)))
        return str(path)

    def setUp(self):
        self.root, self.calls, self.lines = Path(tempfile.mkdtemp(dir=self.base)), [], []

    def ask(self, *argv, change=None, version="test", scene="Tiny"):
        loader = lambda settings: Grounder(settings, self.calls, change, version)
        return main(["--data", "data", "--scene", scene, *argv], model_loader=loader, root=self.root,
                    processed=self.base / "processed", out=self.lines.append)

    def folder(self):
        (folder,) = self.root.iterdir()
        return folder

    def read(self, *parts):
        return json.loads(self.folder().joinpath(*parts).read_text(encoding="utf-8"))

    def pictures(self):
        return sorted(p.name for p in self.folder().iterdir() if p.name != "records")

    def test_one_view_two_questions_one_picture(self):
        self.assertEqual(self.ask("--views", "order1", "--models", self.config), 0, self.lines)
        first, second = self.calls
        self.assertEqual(first["prompt"], objects_prompt("order1", load_object_list("ai2thor")))  # exactly s04's
        objects = self.read("records/warm/order1/first_answer.json")["objects"]
        self.assertEqual(second["prompt"], prompts.boxes_prompt("order1", objects, load_format("qwen3.5:9b")))
        self.assertIn(object_lines(objects), second["prompt"])  # the complete first answer
        self.assertEqual((first["images"], len(second["images"])), (second["images"], 1))
        self.assertEqual(self.pictures(), ["warm_order1.png"])  # nothing else is produced
        for name in ("first_question.reply.json", "second_question.prompt.txt", "second_question.reply.json"):
            self.assertTrue((self.folder() / "records/warm/order1" / name).is_file(), name)
        log = (self.folder() / "records/usage.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(line)["task"] for line in log], ["first_question", "second_question"])

    def test_boxes_file_of_the_two_questions(self):
        self.assertEqual(self.ask("--views", "order1", "--models", self.config), 0, self.lines)
        boxes = self.read("records/warm/order1/boxes.json")
        self.assertEqual(boxes["objects"], self.read("records/warm/order1/first_answer.json")["objects"])
        self.assertEqual(boxes["box_format"], dict(key="bbox_2d", order="xyxy", scale="thousand"))
        self.assertEqual(boxes["boxes"][0], dict(id="order1_o1", answered=[[100, 500, 300, 700]],
                                                 pixels=[[2.0, 10.0, 6.0, 14.0]]))

    def test_single_question(self):
        self.assertEqual(self.ask("--views", "order1", "order2", "--models", self.config, "--single"), 0, self.lines)
        self.assertEqual(len(self.calls), 2)  # one question per view
        box_format, object_list = load_format("qwen3.5:9b"), load_object_list("ai2thor")
        self.assertEqual(self.calls[0]["prompt"], prompts.single_prompt("order1", box_format, object_list))
        self.assertTrue(self.calls[0]["prompt"].startswith(objects_prompt("order1", object_list)))  # s04's, plus boxes
        self.assertEqual(self.pictures(), ["warm_order1.png", "warm_order2.png"])
        boxes = self.read("records/warm/order1/boxes.json")
        self.assertEqual([o["id"] for o in boxes["objects"]], ["order1_o1", "order1_o2", "order1_o3"])
        self.assertNotIn("boxes", boxes["objects"][0])  # the objects are numbered exactly as s04 numbers them
        self.assertEqual(boxes["boxes"][1]["pixels"], [[12.0, 10.0, 16.0, 14.0]])
        self.assertEqual(self.read("records/manifest.json")["questions"], "single")
        log = (self.folder() / "records/usage.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual({json.loads(line)["task"] for line in log}, {"single_question"})

    def test_single_question_needs_a_model(self):
        source = self.base / "describe" / "warm"
        self.assertEqual(self.ask("--views", "order1", "--first-answer", str(source), "--single"), 1)
        self.assertIn("--single", self.lines[-1])
        self.assertEqual(self.calls, [])

    def test_single_question_schema_keeps_the_category_list(self):
        schema = prompts.single_schema(load_format("gemma4:12b"), load_object_list("ai2thor"))
        item = schema["properties"]["objects"]["items"]
        self.assertIn("boxes", item["required"])
        self.assertIn("fridge", item["properties"]["category"]["enum"])
        self.assertEqual(list(item["properties"]["boxes"]["items"]["properties"]), ["box_2d"])

    def test_several_views_and_models_stay_apart(self):
        self.assertEqual(self.ask("--views", "order3", "order1", "--models", self.config, self.greedy), 0, self.lines)
        self.assertEqual(self.pictures(), ["greedy_order1.png", "greedy_order3.png", "warm_order1.png", "warm_order3.png"])
        for call in self.calls:
            view = re.search(r"view (order\d)", call["prompt"]).group(1)
            self.assertEqual(set(re.findall(r"- (order\d)_o", call["prompt"])) | {view}, {view})
        photos = {re.search(r"view (order\d)", c["prompt"]).group(1): c["images"][0] for c in self.calls}
        self.assertNotEqual(photos["order1"], photos["order3"])

    def test_all_views_and_bad_view_names(self):
        self.assertEqual(self.ask("--views", "all", "--models", self.config), 0, self.lines)
        self.assertEqual(self.pictures(), ["warm_order1.png", "warm_order2.png", "warm_order3.png"])
        self.calls.clear()
        for views in (["order9"], ["order1", "order1"], ["all", "order1"]):
            with self.subTest(views=views):
                self.assertEqual(self.ask("--views", *views, "--models", self.config), 1)
        self.assertEqual(self.ask("--views", "order1", "--models", self.config, scene="Nowhere"), 1)
        self.assertEqual(self.calls, [])
        with self.assertRaises(SystemExit):
            quiet(main, ["--data", "data", "--scene", "Tiny", "--models", self.config])  # --views is required

    def test_stored_first_answer(self):
        source = self.base / "describe" / "warm"
        self.assertEqual(self.ask("--views", "order1", "order2", "--first-answer", str(source)), 0, self.lines)
        self.assertEqual(len(self.calls), 2)  # only the second question, once per view
        call = self.calls[0]
        self.assertEqual((call["settings"]["options"], call["think"]), (dict(temperature=1.0, seed=5), False))
        stored = json.loads((source / "order1" / "description.json").read_text(encoding="utf-8"))["objects"]
        self.assertEqual(self.read("records/warm/order1/first_answer.json")["objects"], stored)

    def test_stored_answer_is_checked_before_asking(self):
        import shutil

        source = self.base / "describe" / "warm"
        self.assertEqual(self.ask("--views", "order1", "--first-answer", str(source), version="newer"), 1)
        self.assertIn("is now version newer", self.lines[-1])
        self.assertEqual(self.ask("--views", "order1", "--first-answer", str(source), str(source)), 1)  # same name
        changed = self.root.parent / f"{self.root.name}_changed"
        shutil.copytree(source, changed)
        manifest = json.loads((changed / "order1/manifest.json").read_text(encoding="utf-8"))
        manifest["inputs"]["image"]["sha256"] = "0" * 64
        (changed / "order1/manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.assertEqual(self.ask("--views", "order1", "--first-answer", str(changed)), 1)
        self.assertIn("another photo", self.lines[-1])
        shutil.rmtree(changed / "order2")
        self.assertEqual(self.ask("--views", "order2", "--first-answer", str(changed)), 1)
        self.assertEqual((self.calls, list(self.root.iterdir())), ([], []))

    def test_repeat_changes_only_the_seed_of_the_second_question(self):
        self.assertEqual(self.ask("--views", "order1", "--models", self.config, "--repeat", "3"), 0, self.lines)
        self.assertEqual([c["seed"] for c in self.calls], [5, 5, 6, 7])
        self.assertEqual(len({c["prompt"] for c in self.calls[1:]}), 1)
        self.assertEqual(self.pictures(), ["warm_order1_run1.png", "warm_order1_run2.png", "warm_order1_run3.png"])
        self.assertEqual(len(run_settings(dict(options=dict(temperature=0.0, seed=5)), 3)), 1)

    def test_one_failed_view_does_not_stop_the_others(self):
        change = lambda view, answer: dict(wrong=1) if view == "order1" else answer
        self.assertEqual(self.ask("--views", "order1", "order2", "--models", self.config, change=change), 1)
        self.assertEqual(self.pictures(), ["warm_order2.png"])
        results = self.read("records/manifest.json")["results"]
        self.assertEqual([r["picture"] for r in results], [None, "warm_order2.png"])
        self.assertIn("objects", results[0]["error"])
        self.assertTrue((self.folder() / "records/warm/order1/second_question.reply.json").is_file())

    def test_odd_answers_are_drawn_as_they_are(self):
        """Unknown ids, swapped corners, boxes past the edge and missing objects are not refused or repaired."""
        change = lambda view, answer: dict(objects=[dict(id="order1_o99", boxes=[dict(bbox_2d=[1200, 900, -50, 100])])])
        self.assertEqual(self.ask("--views", "order1", "--models", self.config, change=change), 0, self.lines)
        self.assertEqual(self.pictures(), ["warm_order1.png"])


class BoxTests(unittest.TestCase):
    def test_only_order_and_unit_change(self):
        yx, xy = BoxFormat("box_2d", "yxyx"), BoxFormat()
        self.assertEqual(to_pixels([100, 200, 300, 400], yx, 1000, 500), (200, 50, 400, 150))
        self.assertEqual(to_pixels([100, 200, 300, 400], xy, 1000, 500), (100, 100, 300, 200))
        self.assertEqual(to_pixels([1, 2, 30, 40], BoxFormat(scale="pixel"), 1000, 500), (1, 2, 30, 40))
        self.assertEqual(to_pixels([1200, 400, -100, 200], xy, 1000, 1000), (1200, 400, -100, 200))
        with self.assertRaises(ValueError):
            BoxFormat(order="xywh")

    def test_formats_of_the_models(self):
        self.assertEqual(load_format("gemma4:12b").order, "yxyx")
        self.assertEqual(load_format("qwen3.5:9b").order, "xyxy")
        with self.assertRaises(ValueError):
            load_format("unknown:1b")

    def test_answer_is_kept_in_order(self):
        answer = dict(objects=[dict(id="b", boxes=[dict(bbox_2d=[0, 0, 10, 10])]), dict(id="a", boxes=[]),
                               dict(id="b", boxes=[dict(bbox_2d=[20, 20, 30, 30])])])
        self.assertEqual(pixel_boxes(answer, BoxFormat(), 1000, 1000),
                         [("b", [(0, 0, 10, 10)]), ("a", []), ("b", [(20, 20, 30, 30)])])

    def test_box_is_drawn_at_its_place_with_a_legend_below(self):
        data = io.BytesIO()
        Image.new("RGB", (400, 300), "white").save(data, "PNG")
        objects = [dict(id="order1_o1", category="mug", description="A mug."),
                   dict(id="order1_o2", category="pan", description="A pan.")]
        page = draw_boxes(data.getvalue(), objects, [("order1_o2", [(100, 100, 200, 250)])])
        self.assertEqual(page.width, 400)
        self.assertGreater(page.height, 300)
        for place in ((150, 100), (150, 250), (100, 200), (200, 200)):
            self.assertEqual(page.getpixel(place), COLOURS[1], place)
        for place in ((150, 200), (90, 200), (210, 200)):  # inside and outside stay as they were
            self.assertEqual(page.getpixel(place), (255, 255, 255), place)

    def test_select_views(self):
        order = dict(views=[dict(view="order1"), dict(view="order2")])
        self.assertEqual(select_views(order, ["all"]), ["order1", "order2"])
        self.assertEqual(select_views(order, ["order2"]), ["order2"])


class IndependenceTests(unittest.TestCase):
    def test_the_truth_is_never_read(self):
        for path in (ROOT / "object_grounding").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            for word in ("load_masks", "load_objects", "ground_truth", "visible_in", "m4_evaluate"):
                self.assertNotIn(word, text, path.name)

    def test_scene_graph_does_not_use_it(self):
        for path in (ROOT / "scene_graph").glob("**/*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = [node.module or ""] if isinstance(node, ast.ImportFrom) else (
                    [a.name for a in node.names] if isinstance(node, ast.Import) else [])
                self.assertFalse(any(n.startswith("object_grounding") for n in names), path)


if __name__ == "__main__":
    unittest.main()
