"""m2_process: object rules (merge parts, background, too few pixels), raw scenes and processed folders."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from scene_fixture import BOXES, OBJECTS, write_raw_scene

from scene_graph.core import processed, scene_files
from scene_graph.core.manifest import read_manifest
from scene_graph.m2_process.__main__ import main as process
from scene_graph.m2_process.s01_special_objects.__main__ import main as s01
from scene_graph.m2_process.s01_special_objects.special_objects import write_special_objects
from scene_graph.m2_process.s02_view_order.__main__ import main as s02
from scene_graph.m2_process.s02_view_order.greedy_order import write_view_order
from scene_graph.m2_process.s03_ground_truth.__main__ import main as s03
from scene_graph.m2_process.s03_ground_truth.build import build_truth


def record(object_id, parents=None):
    return dict(objectId=object_id, objectType=object_id.split("|")[-1] if "Basin" in object_id else object_id.split("|")[0],
                position=dict(x=0, y=1, z=1), parentReceptacles=parents)


# The Tiny scene plus room structure, a sink basin and things that are hard to see.
SPECIAL_OBJECTS = [o for o in OBJECTS if o["objectId"] != "Plate|1"] + [
    record("Floor|1"), record("Window|1"), record("Sink|1|SinkBasin"), record("Plate|1", ["Sink|1", "Sink|1|SinkBasin"]),
    record("Fork|1", ["CounterTop|1"]), record("Spoon|1", ["CounterTop|1"]),
    record("Chair|1", ["Floor|1"]), record("Apple|1|AppleSliced_0", ["CounterTop|1"])]
SPECIAL_BOXES = {
    1: {**BOXES[1], "Floor|1": (0, 2, 0, 20), "Chair|1": (2, 6, 0, 4), "Fork|1": (14, 15, 0, 1),
        "Spoon|1": (14, 15, 4, 5)},
    2: {**BOXES[2], "Window|1": (0, 4, 0, 20), "Fork|1": (6, 9, 0, 6), "Apple|1|AppleSliced_0": (6, 9, 8, 14)},
    3: {"CounterTop|1": (15, 20, 0, 20), "Sink|1": (10, 13, 0, 6), "Sink|1|SinkBasin": (13, 15, 0, 6),
        "Plate|1": (8, 10, 1, 4)},
}


def quiet(command, argv, **places):
    """-> (exit code, output, errors)"""
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as errors:
        try:
            code = command(argv, **places)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), errors.getvalue()


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.raw = write_raw_scene(self.root / "raw", objects=SPECIAL_OBJECTS, boxes_by_view=SPECIAL_BOXES)
        self.count = 0

    def tearDown(self):
        self.tmp.cleanup()

    def prepare(self, **changes):
        """Run s01 to s03 with the default rules and a limit of 4 pixels (of 400), or with changed rules."""
        rules = dict(processed.load_rules("default")[0], min_visible_fraction=0.01, **{})
        rules.update(changes)
        self.count += 1
        folder = self.root / f"out{self.count}"
        write_special_objects(self.raw, folder / "o", rules)
        order = write_view_order(folder / "o", folder / "v")
        return scene_files.load_capture(folder / "o"), scene_files.load_changes(folder / "o"), order, \
            build_truth(folder / "o", folder / "v"), folder / "o"

    @staticmethod
    def edges(graph):
        return {(e["source"], e["relation"], e["target"]) for e in graph["edges"]}

    @staticmethod
    def excluded(graph):
        return {e["id"]: e["reason"] for e in graph["excluded"]}

    def test_parts_are_merged_into_their_main_object(self):
        capture, changes, _, truth, folder = self.prepare()
        self.assertEqual(changes["merged"], [dict(id="Sink|1|SinkBasin", category="SinkBasin", into="Sink|1",
                                                  seen_in=["corner_3"])])
        masks = scene_files.load_masks(folder, scene_files.capture_view(capture, "corner_3"))
        self.assertEqual(int(masks["Sink|1"].sum()), 5 * 6)  # both masks together
        self.assertNotIn("Sink|1|SinkBasin", scene_files.load_objects(folder, capture))
        # the plate stood in both the sink and its basin: one parent is left, and Sink has a rule now
        self.assertIn(("Plate|1", "inside", "Sink|1"), self.edges(truth["full/order1.json"]))
        self.assertEqual(truth["full/order1.json"]["review_tasks"], [])
        self.assertEqual(self.excluded(truth["full/order1.json"])["Sink|1|SinkBasin"], "merged")
        # only the listed part types are merged: the sliced apple has a similar id but stays an object
        self.assertIn("Apple|1|AppleSliced_0", {n["id"] for n in truth["full/order1.json"]["nodes"]})

    def test_merging_can_be_off(self):
        _, changes, _, truth, _ = self.prepare(merge_parts={})
        self.assertEqual(changes["merged"], [])
        self.assertIn("Sink|1|SinkBasin", {n["id"] for n in truth["full/order1.json"]["nodes"]})
        self.assertEqual([t["objects"][0] for t in truth["full/order1.json"]["review_tasks"]], ["Plate|1"])  # two parents

    def test_background_is_excluded_with_its_relations(self):
        _, _, _, truth, _ = self.prepare()
        full = truth["full/order1.json"]
        self.assertFalse({"Floor|1", "Window|1"} & {n["id"] for n in full["nodes"]})
        self.assertFalse([e for e in self.edges(full) if "Floor|1" in e])
        self.assertEqual(self.excluded(full)["Floor|1"], "background")
        # a visible truth only lists what its own photo shows
        visible = truth["visible/order1.json"]
        self.assertIn("Floor|1", self.excluded(visible))
        self.assertNotIn("Window|1", self.excluded(visible))
        _, _, _, truth, _ = self.prepare(exclude_background=[])
        self.assertIn(("Chair|1", "on", "Floor|1"), self.edges(truth["full/order1.json"]))

    def test_too_few_pixels_count_per_view(self):
        capture, changes, order, truth, _ = self.prepare()
        first = scene_files.capture_view(capture, "corner_1")
        self.assertEqual(first["too_small"], {"Fork|1": 1, "Spoon|1": 1})
        self.assertNotIn("Fork|1", first["visible"])
        # the spoon is too small everywhere: excluded. The fork is large enough in corner_2: kept there
        self.assertEqual([e["id"] for e in changes["excluded"] if e["reason"] == "too_small"], ["Spoon|1"])
        fork_view = next(i["view"] for i in order["views"] if i["capture_view"] == "corner_2")
        self.assertEqual(order["visible_in"]["Fork|1"], [fork_view])
        first_view = next(i["view"] for i in order["views"] if i["capture_view"] == "corner_1")
        visible, full = truth[f"visible/{first_view}.json"], truth[f"full/{first_view}.json"]
        self.assertEqual(self.excluded(visible)["Fork|1"], "too_small")
        self.assertNotIn("Fork|1", {n["id"] for n in visible["nodes"]})
        self.assertIn("Fork|1", {n["id"] for n in full["nodes"]})
        # its position in that view still comes from its real pixels, not from a projection
        self.assertEqual(full["measurements"]["Fork|1"]["horizontal_source"], "mask_mean")
        _, changes, _, _, _ = self.prepare(min_visible_fraction=0)
        self.assertEqual([e["id"] for e in changes["excluded"]], ["Floor|1", "Window|1"])

    def test_legacy_rules_change_nothing(self):
        legacy = processed.load_rules("legacy")[0]
        capture, changes, _, truth, folder = self.prepare(**legacy)
        self.assertEqual((changes["merged"], changes["excluded"]), ([], []))
        self.assertEqual(truth["full/order1.json"]["excluded"], [])
        self.assertEqual(list(scene_files.load_objects(folder, capture).values()), SPECIAL_OBJECTS)
        seen = set().union(*(view["visible"] for view in capture["views"]))
        self.assertEqual(seen, set().union(*SPECIAL_BOXES.values()))

    def test_raw_files_are_only_read_and_changes_are_noticed(self):
        before = {p.name: p.read_bytes() for p in self.raw.iterdir()}
        capture, *_ = self.prepare()
        self.assertEqual({p.name: p.read_bytes() for p in self.raw.iterdir()}, before)
        (self.raw / "view_01.png").write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "changed after"):
            scene_files.read_image(capture["views"][0])


class RulesFileTests(unittest.TestCase):
    def test_default_and_legacy(self):
        default, legacy = processed.load_rules("default")[0], processed.load_rules("legacy")[0]
        self.assertEqual(default["merge_parts"], {"SinkBasin": "Sink", "BathtubBasin": "Bathtub"})
        self.assertEqual((legacy["merge_parts"], legacy["exclude_background"], legacy["min_visible_fraction"]), ({}, [], 0))
        self.assertEqual({k: v for k, v in default["parent_relations"].items() if k not in ("Sink", "Bathtub")},
                         legacy["parent_relations"])

    def test_bad_rules_are_refused(self):
        good = dict(parent_relations={"Shelf": "on"})
        for change in (dict(min_visible_fraction=2), dict(exclude_background="Floor"), dict(merge_parts=["Sink"]),
                       dict(parent_relations={"Shelf": "under"}), dict(parent_relations={}), dict(exclude=["Floor"])):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "mine.yaml"
                path.write_text(json.dumps({**good, **change}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    processed.load_rules(path)
        with self.assertRaisesRegex(ValueError, "No processing rules"):
            processed.load_rules("nope")


class CommandTests(unittest.TestCase):
    """The three ways to run m2: new processed folder, inside one (--data), and with paths."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.scenes = self.root / "scenes"
        write_raw_scene(self.scenes / "Tiny/shot_a")
        self.places = dict(processed=self.root / "processed", scenes_root=self.scenes)

    def tearDown(self):
        self.tmp.cleanup()

    def test_module_makes_a_new_folder_and_fills_in_missing_parts(self):
        code, out, _ = quiet(process, ["--scenes", "Tiny", "--time", "261211_1000"], **self.places)
        self.assertEqual(code, 0)
        folder = self.places["processed"] / "261211_1000-Tiny-default"
        self.assertEqual(sorted(p.name for p in (folder / "Tiny").iterdir()),
                         ["00_raw_objects", "01_special_objects", "02_view_order", "03_ground_truth"])
        manifest = processed.load_processed(folder.name, self.places["processed"])
        self.assertEqual((manifest["scenes"][0]["scene"], manifest["rules"]["name"], manifest["status"]),
                         ("Tiny", "default", "complete"))
        code, out, _ = quiet(process, ["--data", str(folder)], **self.places)
        self.assertEqual((code, out.count("skipped")), (0, 4))
        # the legacy rules leave a review task (the plate in the sink): exit code 2
        self.assertEqual(quiet(process, ["--scenes", "Tiny", "--rules", "legacy"], **self.places)[0], 2)

    def test_s00_reusable_unless_capture_changed(self):
        from scene_graph.m2_process.s00_raw_objects.__main__ import main as s00

        raw = self.scenes / "Tiny/shot_a"
        observations = self.root / "observations"
        self.assertEqual(quiet(s00, ["--raw-scene", str(raw), "--output-dir", str(observations)])[0], 0)
        for rule in ("legacy", "default"):
            args = ["--raw-scene", str(observations), "--rules", rule, "--output-dir", str(self.root / rule)]
            code, log, _ = quiet(s01, args)
            self.assertEqual(code, 0, log)
            self.assertIn("s01 ", log)
        (raw / "view_01.png").write_bytes(b"changed")
        code, _, log = quiet(s01, ["--raw-scene", str(observations), "--output-dir", str(self.root / "bad")])
        self.assertEqual(code, 1)
        self.assertIn("Capture changed after s00", log)
        self.assertFalse((self.root / "bad").exists())

    def test_each_stage_alone(self):
        root = self.places["processed"]
        for command, name, made in ((s01, "261211_1001", 1), (s02, "261211_1002", 2), (s03, "261211_1003", 3)):
            self.assertEqual(quiet(command, ["--scenes", "Tiny", "--time", name], **self.places)[0], 0)
            self.assertEqual(len(list((root / f"{name}-Tiny-default/Tiny").iterdir())), made + 1)
        first = "261211_1001-Tiny-default"
        self.assertEqual(quiet(s03, ["--data", first], **self.places)[0], 1)  # s02 is missing
        self.assertEqual(quiet(s02, ["--data", first], **self.places)[0], 0)
        self.assertEqual(quiet(s03, ["--data", first], **self.places)[0], 0)
        o, v, t = (str(self.root / x) for x in "ovt")
        self.assertEqual(quiet(s01, ["--raw-scene", str(self.scenes / "Tiny/shot_a"), "--output-dir", o])[0], 0)
        self.assertEqual(quiet(s02, ["--objects", o, "--output-dir", v])[0], 0)
        self.assertEqual(quiet(s03, ["--objects", o, "--view-order", v, "--output-dir", t])[0], 0)
        self.assertEqual(read_manifest(t)["settings"]["rules"], "default")
        self.assertTrue((Path(t) / "full/order1.json").is_file())

    def test_wrong_arguments_exit_with_one(self):
        for argv in ([], ["--data", "x", "--rules", "legacy"], ["--data", "x", "--output-dir", "y"],
                     ["--objects", "x"], ["--scenes", "Tiny", "--objects", "x"]):
            with self.subTest(argv=argv):
                self.assertEqual(quiet(s02, argv, **self.places)[0], 1)
        self.assertFalse(self.places["processed"].exists())

    def test_scene_names(self):
        self.assertEqual(processed.find_raw_scene("Tiny", self.scenes)[1].name, "shot_a")
        write_raw_scene(self.scenes / "Tiny/shot_b")
        with self.assertRaisesRegex(ValueError, "Tiny/shot_a, Tiny/shot_b"):  # never chosen silently
            processed.find_raw_scene("Tiny", self.scenes)
        self.assertEqual(processed.find_raw_scene("Tiny/shot_b", self.scenes)[1].name, "shot_b")
        write_raw_scene(self.scenes / "Wrong/shot")
        for bad in ("Nowhere", "Tiny/shot_c", "Wrong", "../Tiny"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                processed.find_raw_scene(bad, self.scenes)

    def test_several_scenes(self):
        write_raw_scene(self.scenes / "Small/shot", scene="Small")
        self.assertEqual(quiet(process, ["--scenes", "Tiny", "Small", "--time", "261211_1100"], **self.places)[0], 0)
        manifest = processed.load_processed("261211_1100-2_scenes-default", self.places["processed"])
        self.assertEqual(processed.scene_names(manifest), ["Tiny", "Small"])


if __name__ == "__main__":
    unittest.main()
