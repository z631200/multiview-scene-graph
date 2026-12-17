"""m1 local capture with a fake simulator: folder names, the capture-v3 files, and that m2 can read them."""

import contextlib
from datetime import datetime
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch
import zipfile
import io
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from scene_graph.m1_ai2thor import capture_local as cl

SIZE = 32
# objectId -> (objectType, rows, columns) of its mask; Floor is seen from every position
OBJECTS = {
    "Floor|1": ("Floor", (24, 32), (0, 32)),
    "Mug|1": ("Mug", (10, 14), (2, 8)),
    "Mug|2": ("Mug", (10, 14), (20, 26)),
    "Fridge|1": ("Fridge", (0, 20), (12, 18)),
}
POSITIONS = [dict(x=x, y=0.9, z=z) for x in (0.0, 0.25, 1.0) for z in (0.0, 0.5, 1.0)]


class FakeEvent:
    def __init__(self, metadata, seen=(), success=True, error=""):
        self.metadata = dict(metadata, lastActionSuccess=success, errorMessage=error)
        self.frame = np.full((SIZE, SIZE, 3), 120, dtype=np.uint8)
        self.instance_segmentation_frame = np.zeros((SIZE, SIZE, 3), dtype=np.uint8)
        self.depth_frame = np.full((SIZE, SIZE), 2.5, dtype=np.float32)
        self.instance_masks = {}
        for object_id in seen:
            _, (r0, r1), (c0, c1) = OBJECTS[object_id]
            mask = np.zeros((SIZE, SIZE), dtype=bool)
            mask[r0:r1, c0:c1] = True
            self.instance_masks[object_id] = mask
        self.object_id_to_color = {object_id: (k * 40, 10, 10) for k, object_id in enumerate(OBJECTS)}
        self.third_party_camera_frames = [np.zeros((SIZE, SIZE, 3), dtype=np.uint8)]


class FakeServer:
    camera_near_plane = 0.1
    camera_far_plane = 20.0


class FakeController:
    """Answers the actions capture_local uses. The view at x == 1.0, z == 0.0 cannot be reached by teleport."""

    server = FakeServer()

    def __init__(self):
        self.agent = dict(position=dict(x=0, y=0.9, z=0), rotation=dict(x=0, y=0, z=0), cameraHorizon=0)

    def metadata(self, **extra):
        objects = [dict(objectId=i, objectType=t, name=t, position=dict(x=0, y=0, z=0), rotation=dict(x=0, y=0, z=0),
                        visible=False, parentReceptacles=None) for i, (t, _, _) in OBJECTS.items()]
        return dict(objects=objects, agent=json.loads(json.dumps(self.agent)), cameraPosition=dict(x=0, y=1.5, z=0),
                    fov=90, **extra)

    def step(self, action, raise_for_failure=False, **kwargs):
        if action in ("ResetObjectFilter",):
            return FakeEvent(self.metadata())
        if action == "GetReachablePositions":
            return FakeEvent(self.metadata(actionReturn=POSITIONS + POSITIONS[:1]))  # one repeated position
        if action == "Teleport":
            position = kwargs["position"]
            if (position["x"], position["z"]) == (1.0, 0.0):
                return FakeEvent(self.metadata(), success=False, error="blocked")
            self.agent.update(position=dict(position), rotation=dict(kwargs["rotation"]), cameraHorizon=kwargs["horizon"])
            seen = ["Floor|1", "Mug|1"] if position["x"] < 0.5 else ["Floor|1", "Mug|2", "Fridge|1"]
            return FakeEvent(self.metadata(), seen=seen)
        if action == "GetMapViewCameraProperties":
            return FakeEvent(self.metadata(actionReturn=dict(position=dict(x=0, y=3, z=0), orthographic=True)))
        if action == "AddThirdPartyCamera":
            return FakeEvent(self.metadata(thirdPartyCameras=[dict(thirdPartyCameraId=0)]))
        raise AssertionError(f"unexpected action {action}")


class FolderNameTests(unittest.TestCase):
    def test_names_follow_the_notebook_and_skip_used_ones(self):
        with tempfile.TemporaryDirectory() as tmp:
            now = datetime.fromisoformat("2026-12-17T06:30:00+00:00")  # 14:30 in Taiwan
            staging, final = cl.new_capture_dir(tmp, "FloorPlan1", 4, 1600, now)
            self.assertEqual(final, Path(tmp) / "FloorPlan1/261217_1430-FloorPlan1-4views-1600")
            self.assertEqual(staging.name, final.name + ".partial")
            self.assertTrue(staging.is_dir())
            # the .partial folder of the first capture takes the name; a ZIP of the same name does too
            (final.parent / "261217_1430_02-FloorPlan1-4views-1600.zip").touch()
            _, second = cl.new_capture_dir(tmp, "FloorPlan1", 4, 1600, now)
            self.assertEqual(second.name, "261217_1430_03-FloorPlan1-4views-1600")

    def test_bad_arguments_exit_with_one(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cl.main(["--scenes", "FloorPlan1", "FloorPlan1"]), 1)
            self.assertEqual(cl.main(["--scenes", "///"]), 1)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            cl.build_parser().parse_args(["--scenes", "FloorPlan1", "--horizon", "90"])

    def test_software_renderers_are_recognised(self):
        self.assertTrue(cl.is_software_renderer({"renderer": "llvmpipe (LLVM 17.0.6, 256 bits)"}))
        self.assertFalse(cl.is_software_renderer({"renderer": "NVIDIA GeForce RTX 5070 Ti/PCIe/SSE2"}))


class PhysicsPauseTests(unittest.TestCase):
    """Both the notebook and the local tool stop physics right after Unity starts (FloorPlan8's floor falls)."""

    def test_notebook_pauses_physics_in_the_workspace_cell(self):
        cells = json.loads((cl.HERE / "AI2_THOR_Scene_Capture.ipynb").read_text())["cells"]
        workspace = next("".join(c["source"]) for c in cells if "controller = Controller(" in "".join(c["source"]))
        self.assertIn("PausePhysicsAutoSim", workspace)
        self.assertLess(workspace.index("controller = Controller("), workspace.index("PausePhysicsAutoSim"))

    def test_local_tool_pauses_physics_before_capturing(self):
        actions = []

        class Started:
            def __init__(self, **options):
                self.last_event = FakeEvent(dict(objects=[]), seen=["Floor|1"])

            def step(self, action, **kwargs):
                actions.append(action)
                return FakeEvent(dict(objects=[]))

        fake = {"ai2thor.controller": SimpleNamespace(Controller=Started),
                "ai2thor.server": SimpleNamespace(DepthFormat=SimpleNamespace(Meters="Meters"))}
        args = cl.build_parser().parse_args(["--scenes", "FloorPlan8", "--display", ":1"])
        with patch.dict(sys.modules, fake):
            cl.start_controller(args, "FloorPlan8")
        self.assertEqual(actions, ["PausePhysicsAutoSim"])


class CaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        staging, final = cl.new_capture_dir(cls.tmp.name, "Tiny", 4, SIZE)
        with contextlib.redirect_stdout(io.StringIO()):
            cls.folder = cl.capture_scene(FakeController(), staging, final, scene="Tiny", num_views=4, horizon=0,
                                          image_size=SIZE, ai2thor_version="5.0.0", record=dict(tool=cl.TOOL))
        cls.staging = staging

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_folder_is_renamed_when_complete(self):
        self.assertFalse(self.staging.exists())
        self.assertTrue((self.folder / "views.json").is_file())
        self.assertEqual(json.loads((self.folder / "capture_local.json").read_text())["tool"], cl.TOOL)

    def test_views_and_visibility(self):
        views = json.loads((self.folder / "views.json").read_text())
        self.assertEqual((views["schema_version"], views["num_views"], views["capture_complete"]), ("capture-v3", 4, True))
        # the corner at x = 1.0, z = 0.0 is blocked, so view 2 takes the next nearest position
        self.assertEqual([(v["agent"]["position"]["x"], v["agent"]["position"]["z"]) for v in views["views"]],
                         [(0.0, 0.0), (1.0, 0.5), (1.0, 1.0), (0.0, 1.0)])
        self.assertNotIn("instance_labels", views)
        self.assertNotIn("visible_object_pixel_counts", views["views"][0])
        self.assertEqual(len(list(self.folder.iterdir())), 28)
        self.assertFalse((self.folder / "objects.json").exists())
        metadata = json.loads((self.folder / "metadata_01.json").read_text())
        self.assertEqual(metadata["objects"], FakeController().metadata()["objects"])
        mapping = json.loads((self.folder / "segmentation_mapping_01.json").read_text())
        self.assertNotIn("pixel_count", mapping["masks"][0])

    def test_s00_and_s01(self):
        from scene_graph.m2_process.s00_raw_objects.__main__ import main as s00
        from scene_graph.m2_process.s01_special_objects.__main__ import main as s01

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out = Path(tmp) / "00_raw_objects"
            before = {p.name: p.read_bytes() for p in self.folder.iterdir()}
            self.assertEqual(s00(["--raw-scene", str(self.folder), "--output-dir", str(out)]), 0)
            self.assertEqual(before, {p.name: p.read_bytes() for p in self.folder.iterdir()})
            self.assertEqual(json.loads((out / "instance_labels.json").read_text()),
                             {"Mug|1": "Mug #1", "Mug|2": "Mug #2"})
            objects = {o["objectId"]: o for o in json.loads((out / "objects.json").read_text())}
            self.assertEqual(objects["Mug|1"]["visible_views"], ["view_1", "view_4"])
            self.assertEqual(objects["Mug|2"]["visible_views"], ["view_2", "view_3"])
            self.assertTrue(objects["Fridge|1"]["visible"])
            self.assertFalse(objects["Fridge|1"]["ai2thor_visible"])
            views = json.loads((out / "observations.json").read_text())["views"]
            self.assertEqual(views[0]["visible_object_pixel_counts"]["Mug|1"], 24)
            for name in ("viewpoints.png", "objects.csv", "visible_objects.json",
                         "instance_segmentation_labeled_v04.png"):
                self.assertTrue((out / name).is_file(), name)
            self.assertEqual(s01(["--raw-scene", str(out), "--output-dir", str(Path(tmp) / "objects")]), 0)

    def test_colab_capture_and_zip_match_local(self):
        from PIL import Image
        import copy
        import math

        cells = json.loads((cl.HERE / "AI2_THOR_Scene_Capture.ipynb").read_text())["cells"]
        code = ["".join(c["source"]) for c in cells if c["cell_type"] == "code"]
        files = Mock()
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, {"google.colab": SimpleNamespace(files=files)}):
            folder = Path(tmp) / "capture"
            folder.mkdir()
            ns = dict(output_dir=folder, SCENE="Tiny", NUM_VIEWS=4, HORIZON=0, IMAGE_SIZE=SIZE,
                      ai2thor=SimpleNamespace(__version__="5.0.0"), controller=FakeController(),
                      _overhead_camera_id=None, Image=Image, copy=copy, math=math, json=json, plot_frames=Mock())
            for marker in ("def save_view_data", "def capture_views", "def save_overhead_reference", "files.download"):
                with contextlib.redirect_stdout(io.StringIO()):
                    exec(next(cell for cell in code if marker in cell), ns)
            with zipfile.ZipFile(files.download.call_args.args[0]) as archive:
                self.assertEqual(set(archive.namelist()), {p.name for p in self.folder.iterdir()} - {"capture_local.json"})
                for name in archive.namelist():
                    if name.endswith(".json"):
                        self.assertEqual(json.loads(archive.read(name)), json.loads((self.folder / name).read_text()))

    def test_a_failed_capture_has_no_views_json(self):
        class NoOverhead(FakeController):
            def step(self, action, **kwargs):
                if action == "GetMapViewCameraProperties":
                    raise RuntimeError("no map camera")
                return super().step(action, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            staging, final = cl.new_capture_dir(tmp, "Tiny", 4, SIZE)
            with self.assertRaises(RuntimeError), contextlib.redirect_stdout(io.StringIO()):
                cl.capture_scene(NoOverhead(), staging, final, scene="Tiny", num_views=4, horizon=0,
                                 image_size=SIZE, ai2thor_version="5.0.0")
            self.assertTrue((staging / "view_01.png").is_file())
            self.assertFalse((staging / "views.json").exists())
            self.assertFalse(final.exists())

    def test_m2_reads_the_capture(self):
        from scene_graph.m2_process.s01_special_objects.raw_scene import load_raw_masks, load_raw_scene

        raw = load_raw_scene(self.folder)
        self.assertEqual((raw.scene, raw.width, len(raw.views)), ("Tiny", SIZE, 4))
        self.assertEqual(set(load_raw_masks(raw.views[2])), {"Floor|1", "Mug|2", "Fridge|1"})


if __name__ == "__main__":
    unittest.main()
