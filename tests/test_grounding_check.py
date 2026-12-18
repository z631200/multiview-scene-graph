"""grounding_check: object_grounding's boxes against the truth masks of the same photo."""

import ast
import contextlib
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from scene_fixture import FakeModel, write_raw_scene
from test_object_grounding import Grounder

from grounding_check.__main__ import main as check
from grounding_check.check import Truth, check_view, iou, one_to_one, summarize
from object_grounding.__main__ import main as ground
from scene_graph.core.storage import ROOT
from scene_graph.m2_process.s01_special_objects.__main__ import main as s01
from scene_graph.m2_process.s02_view_order.__main__ import main as s02


def quiet(command, argv, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return command(argv, **kwargs)


def truth(object_id, kind, box, size=20):
    x1, y1, x2, y2 = box
    mask = np.zeros((size, size), dtype=bool)
    mask[y1:y2, x1:x2] = True
    return Truth(object_id, kind, tuple(map(float, box)), mask, int(mask.sum()))


def answer(objects, boxes, size=20):
    return dict(image_size=[size, size], objects=[dict(id=i, category=c, horizontal=h) for i, c, h in objects],
                boxes=[dict(id=i, pixels=items) for i, items in boxes])


class RuleTests(unittest.TestCase):
    def test_iou(self):
        self.assertEqual(iou((0, 0, 10, 10), (0, 0, 10, 10)), 1.0)
        self.assertEqual(iou((0, 0, 10, 10), (10, 0, 20, 10)), 0.0)
        self.assertAlmostEqual(iou((0, 0, 10, 10), (5, 0, 15, 10)), 1 / 3)

    def test_one_to_one_counts_a_truth_object_once(self):
        pairs = [(0.9, "a", "t1"), (0.8, "b", "t1"), (0.6, "b", "t2"), (0.0, "c", "t3")]
        self.assertEqual(one_to_one(pairs), {"a": ("t1", 0.9), "b": ("t2", 0.6)})

    def test_two_cabinets_on_one_box_are_one_hit(self):
        cabinets = [truth("Cabinet|1", "Cabinet", (0, 0, 5, 5)), truth("Cabinet|2", "Cabinet", (10, 0, 15, 5))]
        given = answer([("o1", "cabinet", "left"), ("o2", "cupboard", "left")],
                       [("o1", [[0, 0, 5, 5]]), ("o2", [[0, 0, 5, 5]])])
        rows = check_view(given, cabinets, {"Cabinet": ["cupboard"]})
        self.assertEqual([r["truth_type"] for r in rows], ["Cabinet", "Cabinet"])  # through the synonym table
        self.assertEqual([r["best_iou"] for r in rows], [1.0, 1.0])
        self.assertEqual([r["hit"] for r in rows], [True, False])
        self.assertEqual([r["several"] for r in rows], [True, True])
        values = summarize(rows)
        self.assertEqual((values["best_iou_hit"], values["one_to_one_hit"], values["several_one_to_one_hit"]),
                         (1.0, 0.5, 0.5))

    def test_odd_boxes(self):
        mug = [truth("Mug|1", "Mug", (12, 10, 16, 14))]
        given = answer([("o1", "mug", "right"), ("o2", "mug", "left"), ("o3", "dragon", "center"), ("o4", "mug", "left")],
                       [("o1", [[16, 14, 12, 10]]), ("o2", []), ("o3", [[0, 0, 20, 20]]), ("o4", [[0, 0, 4, 4]]),
                        ("o9", [[12, 10, 16, 14]])])  # swapped corners, none, unknown type, wrong place, made-up id
        rows = {r["id"]: r for r in check_view(given, mug, {})}
        self.assertEqual(set(rows), {"o1", "o2", "o3", "o4"})
        self.assertEqual((rows["o1"]["boxes"], rows["o1"]["valid_boxes"]), (1, 0))
        self.assertEqual(rows["o2"]["boxes"], 0)
        self.assertIsNone(rows["o3"]["truth_type"])
        self.assertEqual((rows["o4"]["best_iou"], rows["o4"]["center_on_type"], rows["o4"]["box_region"]),
                         (0.0, False, "left"))
        values = summarize(list(rows.values()))
        self.assertEqual((values["objects"], values["checked"], values["no_valid_box"]), (4, 1, 0.5))


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        scene = base / "processed" / "data" / "Tiny"
        quiet(s01, ["--raw-scene", str(write_raw_scene(base / "raw")), "--rules", "legacy",
                    "--output-dir", str(scene / "01_special_objects")])
        quiet(s02, ["--objects", str(scene / "01_special_objects"), "--output-dir", str(scene / "02_view_order")])
        config = base / "warm.yaml"
        config.write_text(json.dumps(dict(provider="fake", name="qwen3.5:fake", think="off",
                                          options=dict(temperature=1.0, seed=5))))
        self.base, self.config, self.lines = base, str(config), []

    def tearDown(self):
        self.tmp.cleanup()

    def ground(self, change=None):
        root = self.base / "grounding"
        loader = lambda settings: Grounder(settings, [], change)
        code = quiet(ground, ["--data", "data", "--scene", "Tiny", "--views", "all", "--models", self.config,
                              "--single"], model_loader=loader, root=root, processed=self.base / "processed")
        self.assertEqual(code, 0)
        return sorted(root.iterdir())[-1]

    def check(self, *runs):
        root = self.base / "checks"
        code = check([str(r) for r in runs], root=root, processed=self.base / "processed", out=self.lines.append)
        return code, (sorted(root.iterdir())[-1] if root.is_dir() else None)

    def test_exact_boxes_all_hit(self):
        code, folder = self.check(self.ground())
        self.assertEqual(code, 0, self.lines)
        with (folder / "objects.csv").open(encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 7)  # 3 + 2 + 2 objects in the three views
        self.assertEqual({r["hit"] for r in rows}, {"True"})
        self.assertEqual({r["truth_type"] for r in rows}, {"Apple", "Mug", "CounterTop", "Sink"})
        self.assertIn("| warm | 7 | 1.0 |", (folder / "summary.md").read_text(encoding="utf-8"))

    def test_moved_box_misses(self):
        def change(view, given):
            for item in given["objects"]:
                if view == "order1" and item["category"] == "apple":
                    item["boxes"] = [dict(bbox_2d=[600, 500, 800, 700])]  # on the mug
            return given

        code, folder = self.check(self.ground(change))
        self.assertEqual(code, 0, self.lines)
        with (folder / "objects.csv").open(encoding="utf-8") as handle:
            apple = [r for r in csv.DictReader(handle) if r["view"] == "order1" and r["category"] == "apple"][0]
        self.assertEqual((apple["hit"], apple["best_iou"], apple["center_on_type"], apple["box_region"]),
                         ("False", "0.0", "False", "right"))

    def test_another_photo_is_refused(self):
        run = self.ground()
        path = run / "records/warm/order1/boxes.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(dict(data, image="elsewhere.png")), encoding="utf-8")
        self.assertEqual(self.check(run), (1, None))
        self.assertIn("not about the photo", self.lines[-1])


class IndependenceTests(unittest.TestCase):
    def test_nothing_imports_it(self):
        for folder in ("scene_graph", "object_grounding"):
            for path in (ROOT / folder).glob("**/*.py"):
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    names = [node.module or ""] if isinstance(node, ast.ImportFrom) else (
                        [a.name for a in node.names] if isinstance(node, ast.Import) else [])
                    self.assertFalse(any(n.startswith("grounding_check") for n in names), path)


if __name__ == "__main__":
    unittest.main()
