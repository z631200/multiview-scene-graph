import tempfile
import unittest
from pathlib import Path

import yaml

from scene_fixture import write_raw_scene
from scene_graph.m2_process.s01_special_objects import part_groups


def record(object_id, center, size, asset=None):
    keys = "xyz"
    return dict(objectId=object_id, objectType=object_id.split("|")[0], assetId=asset or "",
                position=dict(zip(keys, center)), parentReceptacles=None,
                axisAlignedBoundingBox=dict(center=dict(zip(keys, center)), size=dict(zip(keys, size))))


OBJECTS = [
    # a dresser with two drawers inside it
    record("Dresser|1", (0, 0.5, 0), (1, 1, 0.5), asset="Dresser_1"),
    record("Drawer|1", (0, 0.3, 0), (0.8, 0.2, 0.4)),
    record("Drawer|2", (0, 0.6, 0), (0.8, 0.2, 0.4)),
    # a stack of three touching drawers and one drawer far away
    record("Drawer|3", (3, 0.1, 0), (0.5, 0.2, 0.4)),
    record("Drawer|4", (3, 0.32, 0), (0.5, 0.2, 0.4)),
    record("Drawer|5", (3, 0.54, 0), (0.5, 0.2, 0.4)),
    record("Drawer|6", (6, 0.1, 0), (0.5, 0.2, 0.4)),
    # two cabinets 0.08 m apart (one object) and one 0.5 m away
    record("Cabinet|1", (3, 2, 2), (0.5, 0.7, 0.3)),
    record("Cabinet|2", (3.58, 2, 2), (0.5, 0.7, 0.3)),
    record("Cabinet|3", (4.6, 2, 2), (0.5, 0.7, 0.3)),
    # stove parts
    record("StoveBurner|1", (8, 0.9, 0), (0.2, 0.02, 0.2)),
    record("StoveBurner|2", (8.3, 0.9, 0), (0.2, 0.02, 0.2)),
    record("StoveKnob|1", (8, 0.8, 0.3), (0.05, 0.05, 0.05)),
    record("Apple|1", (0, 1.1, 0), (0.1, 0.1, 0.1), asset="Apple_1"),
]


class PartGroupTests(unittest.TestCase):
    def test_groups_follow_the_three_rules(self):
        groups, separate = part_groups.scene_groups(OBJECTS)
        found = {(g["rule"], g["category"], tuple(g["members"])) for g in groups}
        self.assertEqual(found, {
            ("inside", "Dresser", ("Drawer|1", "Drawer|2")),
            ("stove", "StoveBurner", ("StoveBurner|1", "StoveBurner|2", "StoveKnob|1")),
            ("adjacent", "Drawer", ("Drawer|3", "Drawer|4", "Drawer|5")),
            ("adjacent", "Cabinet", ("Cabinet|1", "Cabinet|2")),
        })
        self.assertEqual(separate, {"Drawer": ["Drawer|6"], "Cabinet": ["Cabinet|3"]})
        inside = next(g for g in groups if g["rule"] == "inside")
        self.assertEqual((inside["id"], inside["also"], inside["status"]), ("Dresser|1", ["Drawer"], "candidate"))
        stove = next(g for g in groups if g["rule"] == "stove")
        self.assertEqual(stove["also"], ["StoveKnob"])

    def test_gap_decides_adjacency(self):
        groups, separate = part_groups.scene_groups(OBJECTS, gap=0.05)
        self.assertNotIn("Cabinet", {g["category"] for g in groups})
        self.assertEqual(separate["Cabinet"], ["Cabinet|1", "Cabinet|2", "Cabinet|3"])

    def test_candidates_and_drawing(self):
        with tempfile.TemporaryDirectory() as tmp:
            scenes = Path(tmp) / "scenes"
            boxes = {1: {"Drawer|3": (2, 6, 2, 6), "Drawer|4": (6, 9, 2, 6), "Cabinet|3": (2, 8, 12, 18)}}
            write_raw_scene(scenes / "Tiny" / "20261201T000000_000000Z", objects=OBJECTS, boxes_by_view=boxes)
            output = Path(tmp) / "groups.yaml"
            part_groups.write_candidates(["Tiny"], output, root=scenes)
            data = yaml.safe_load(output.read_text(encoding="utf-8"))
            self.assertEqual(data["scenes"]["Tiny"]["capture"], "20261201T000000_000000Z")
            self.assertEqual(len(data["scenes"]["Tiny"]["groups"]), 4)
            with self.assertRaises(FileExistsError):
                part_groups.write_candidates(["Tiny"], output, root=scenes)
            pictures = part_groups.draw(output, ["Tiny"], output_root=Path(tmp) / "out", root=scenes,
                                        time="261201_0000")
            self.assertTrue((pictures / "Tiny_groups.png").is_file())
            listing = (pictures / "Tiny_groups.txt").read_text(encoding="utf-8")
            self.assertIn("Dr1\tinside\tDresser\t2\tDrawer|1 Drawer|2", listing)
            self.assertIn("D1\tadjacent\tDrawer\t3\tDrawer|3 Drawer|4 Drawer|5", listing)
            self.assertIn("C2\tseparate\tCabinet\t1\tCabinet|3", listing)


if __name__ == "__main__":
    unittest.main()
