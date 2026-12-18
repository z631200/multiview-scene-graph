"""Capture AI2-THOR scenes on this computer, with the same method and files as the Colab notebook.

    python3 -m scene_graph.m1_ai2thor.capture_local --scenes FloorPlan1
    python3 -m scene_graph.m1_ai2thor.capture_local --scenes FloorPlan1 FloorPlan201 --num-views 3 --image-size 800

Each scene gets a new folder scenes/<scene>/<YYMMDD_HHmm>-<scene>-<N>views-<size>/ (Taiwan time) holding the
files of one Colab ZIP (capture-v3: views.json, view_01.png, depth_01.npy ...), plus capture_local.json, which
records how this capture was made. The files are written to <folder>.partial first and renamed when the capture
is complete, so later modules never see a half-written scene.

This file stands alone: it imports nothing from scene_graph, and no other module imports it. The capture code
must stay in sync with AI2_THOR_Scene_Capture.ipynb.

Rendering: by default the simulator opens a window on this computer's X11 display and renders with its GPU
(OpenGL). --headless uses CloudRendering (Vulkan, no display), as in Colab; the first run downloads that
build. A capture rendered by a CPU software renderer (llvmpipe and the like) is refused, as in the notebook.

Exit codes: 0 every scene captured; 1 an error, or a scene could not be captured (the other scenes are kept).
"""

import argparse
import copy
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import platform
import re
import sys
import time

HERE = Path(__file__).resolve().parent
SCENES = HERE / "scenes"
TAIWAN = timezone(timedelta(hours=8), "Asia/Taipei")
TOOL = "scene_graph/m1_ai2thor/capture_local.py"
PARTIAL = ".partial"
VIEW_FILE_KEYS = ("image", "depth", "instance_masks", "instance_segmentation",
                  "segmentation_mapping", "metadata")
REQUIRED_FILES = ("view_00.png", "views.json", "reachable_positions.json")
UNITY_LOGS = (Path.home() / ".ai2thor/log/unity.log",
              Path.home() / ".config/unity3d/Allen Institute for Artificial Intelligence/AI2-THOR/Player.log")
SOFTWARE_RENDERERS = ("llvmpipe", "softpipe", "swiftshader", "software rasterizer")


# Folder names (notebook cell 6)

def safe_scene_name(scene):
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", scene).strip("._")
    if not name:
        raise ValueError(f"Invalid scene name: {scene!r}")
    return name


def capture_folder_name(stamp, scene, num_views, image_size, number=1):
    suffix = "" if number == 1 else f"_{number:02d}"
    return f"{stamp}{suffix}-{safe_scene_name(scene)}-{num_views}views-{image_size}"


def new_capture_dir(root, scene, num_views, image_size, now=None):
    """(staging folder, final folder): the final name is free, and so are its .partial and .zip forms."""
    stamp = (now or datetime.now(TAIWAN)).astimezone(TAIWAN).strftime("%y%m%d_%H%M")
    parent = Path(root) / safe_scene_name(scene)
    number = 1
    while True:
        final = parent / capture_folder_name(stamp, scene, num_views, image_size, number)
        staging = final.with_name(final.name + PARTIAL)
        if not any(p.exists() for p in (final, staging, final.with_name(final.name + ".zip"))):
            staging.mkdir(parents=True, exist_ok=False)
            return staging, final
        number += 1


def save_view_data(controller, event, scene_dir, index):
    import numpy as np
    from PIL import Image

    # All data must come from this exact successful capture event.
    rgb = np.asarray(event.frame)
    segmentation = np.asarray(event.instance_segmentation_frame)
    if rgb.ndim != 3 or rgb.shape[2] != 3 or segmentation.shape != rgb.shape:
        raise RuntimeError("RGB and instance segmentation must be aligned H x W x 3 arrays")
    height, width = rgb.shape[:2]
    if event.depth_frame is None:
        raise RuntimeError("Depth unavailable; the Controller needs renderDepthImage=True")
    depth = np.asarray(event.depth_frame, dtype=np.float32)
    if depth.shape != (height, width):
        raise RuntimeError("Depth shape does not match the captured RGB image")
    metadata = copy.deepcopy(event.metadata)
    agent = metadata["agent"]
    camera_position = metadata.get("cameraPosition")
    fov = metadata.get("fov")
    if camera_position is None or fov is None or "cameraHorizon" not in agent:
        raise RuntimeError("Missing cameraPosition, fov or cameraHorizon in capture metadata")
    masks = {}
    mask_index = []
    for obj in metadata["objects"]:
        object_id = obj["objectId"]
        if object_id not in event.instance_masks:
            continue
        mask = np.asarray(event.instance_masks[object_id], dtype=bool)
        if mask.shape != (height, width):
            raise RuntimeError(f"Mask shape mismatch: {object_id}")
        mask_key = f"mask_{len(mask_index):04d}"
        masks[mask_key] = mask
        mask_index.append(dict(objectId=object_id, key=mask_key))
    # Unicode strings and bool arrays can be loaded with allow_pickle=False.
    masks["object_ids"] = np.asarray([item["objectId"] for item in mask_index], dtype=np.str_)
    suffix = f"{index:02d}"
    paths = dict(image=f"view_{suffix}.png", depth=f"depth_{suffix}.npy",
                 instance_masks=f"instance_masks_{suffix}.npz",
                 instance_segmentation=f"instance_segmentation_v{suffix}.png",
                 segmentation_mapping=f"segmentation_mapping_{suffix}.json",
                 metadata=f"metadata_{suffix}.json")
    colors = {key: [int(value) for value in color] for key, color in event.object_id_to_color.items()}
    mapping = dict(view_id=f"view_{index}", masks=mask_index, object_id_to_color=colors,
                   mask_scope="metadata objects with simulator masks",
                   array_order="row_y,column_x", pixel_origin="top_left")
    Image.fromarray(rgb).save(scene_dir / paths["image"])
    Image.fromarray(segmentation).save(scene_dir / paths["instance_segmentation"])
    np.save(scene_dir / paths["depth"], depth, allow_pickle=False)
    np.savez_compressed(scene_dir / paths["instance_masks"], **masks)
    for key, data in (("metadata", metadata), ("segmentation_mapping", mapping)):
        (scene_dir / paths[key]).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dict(**paths, image_width=width, image_height=height,
                camera=dict(position=camera_position, agent_rotation=agent["rotation"],
                            camera_horizon=agent["cameraHorizon"], vertical_fov=fov,
                            horizon_positive="down", position_unit="meter", rotation_unit="degree"),
                depth_info=dict(unit="meter", dtype="float32", source="event.depth_frame",
                                convention="AI2-THOR native depth; no geometric conversion",
                                invalid_values="preserved; finite positive pixels are usable",
                                near_plane=controller.server.camera_near_plane,
                                far_plane=controller.server.camera_far_plane))


def capture_views(controller, output_dir, *, scene, num_views, horizon, image_size, ai2thor_version):
    """Take the views, write every capture file and views.json last; return (views, positions, center)."""
    event = controller.step(action="ResetObjectFilter")
    if not event.metadata["lastActionSuccess"]:
        raise RuntimeError(event.metadata["errorMessage"])

    event = controller.step(action="GetReachablePositions")
    if not event.metadata["lastActionSuccess"]:
        raise RuntimeError(event.metadata["errorMessage"])
    positions = event.metadata["actionReturn"]
    positions = list({tuple(p[a] for a in "xyz"): p for p in positions}.values())
    if len(positions) < num_views:
        raise RuntimeError("Not enough reachable positions for the views; choose another scene.")

    xmin, xmax = min(p["x"] for p in positions), max(p["x"] for p in positions)
    zmin, zmax = min(p["z"] for p in positions), max(p["z"] for p in positions)
    center_x, center_z = (xmin + xmax) / 2, (zmin + zmax) / 2
    corners = [(xmin, zmin), (xmax, zmin), (xmax, zmax), (xmin, zmax)]
    used = set()
    views = []
    for index, (corner_x, corner_z) in enumerate(corners[:num_views], 1):
        candidates = sorted(positions, key=lambda p: (p["x"] - corner_x) ** 2 + (p["z"] - corner_z) ** 2)
        last_error = ""
        for position in candidates:
            key = tuple(round(position[a], 4) for a in "xyz")
            if key in used:
                continue
            yaw = math.degrees(math.atan2(center_x - position["x"], center_z - position["z"])) % 360
            event = controller.step(action="Teleport", position=position,
                                    rotation=dict(x=0, y=yaw, z=0), horizon=horizon, standing=True)
            if not event.metadata["lastActionSuccess"]:
                last_error = event.metadata["errorMessage"]
                continue
            agent = copy.deepcopy(event.metadata["agent"])
            actual_key = tuple(round(agent["position"][a], 4) for a in "xyz")
            if actual_key in used:
                continue
            view_id = f"view_{index}"
            view_files = save_view_data(controller, event, output_dir, index)
            used.add(actual_key)
            views.append(dict(view_id=view_id, **view_files, agent=agent,
                              cameraPosition=event.metadata.get("cameraPosition"),
                              fov=event.metadata.get("fov")))
            print(f"  view_{index:02d}.png position: {agent['position']} rotation: {agent['rotation']}")
            break
        else:
            raise RuntimeError(f"Could not capture view {index}: {last_error}")

    manifest = dict(schema_version="capture-v3", capture_complete=True, scene=scene, num_views=len(views),
                    ai2thor_version=ai2thor_version,
                    position_unit="meter", rotation_unit="degree",
                    depth_unit="meter", depth_format="Meters", render_depth_image=True,
                    image_size=image_size, reference_image="view_00.png",
                    reference_image_used_for_computation=False,
                    look_at_center_xz=dict(x=center_x, z=center_z), views=views)
    (output_dir / "reachable_positions.json").write_text(json.dumps(positions, indent=2), encoding="utf-8")
    (output_dir / "views.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return views


def save_overhead_reference(controller, output_dir):
    # Keep every overhead event/frame local; only view_00.png leaves this function.
    from PIL import Image

    map_event = controller.step(action="GetMapViewCameraProperties", raise_for_failure=True)
    camera_properties = copy.deepcopy(map_event.metadata["actionReturn"])
    camera_properties["nearClippingPlane"] = 0.01
    camera_event = controller.step(action="AddThirdPartyCamera", **camera_properties, raise_for_failure=True)
    camera_id = camera_event.metadata["thirdPartyCameras"][-1]["thirdPartyCameraId"]
    Image.fromarray(camera_event.third_party_camera_frames[camera_id]).save(output_dir / "view_00.png")


# Completeness check

def check_complete(output_dir, views, num_views):
    saved = json.loads((output_dir / "views.json").read_text(encoding="utf-8"))
    if len(views) != num_views or saved.get("capture_complete") is not True or saved.get("views") != views:
        raise RuntimeError("Capture incomplete or stale")
    names = list(REQUIRED_FILES) + [view[key] for view in views for key in VIEW_FILE_KEYS]
    missing = [name for name in names if not (output_dir / name).is_file()]
    if missing:
        raise RuntimeError("Capture incomplete; missing " + ", ".join(missing))


# One scene

def capture_scene(controller, staging, final, *, scene, num_views, horizon, image_size, ai2thor_version,
                  record=None):
    """Capture into the staging folder, check it, write capture_local.json and rename it to the final name.

    A failed capture loses its views.json, so m2 never takes the staging folder for a scene."""
    try:
        views = capture_views(controller, staging, scene=scene, num_views=num_views,
                              horizon=horizon, image_size=image_size,
                              ai2thor_version=ai2thor_version)
        save_overhead_reference(controller, staging)
        check_complete(staging, views, num_views)
        (staging / "capture_local.json").write_text(json.dumps(record or {}, ensure_ascii=False, indent=2) + "\n",
                                                    encoding="utf-8")
    except BaseException:
        (staging / "views.json").unlink(missing_ok=True)
        raise
    if final.exists():
        raise FileExistsError(f"{final} appeared during the capture; the capture stays in {staging}")
    staging.rename(final)
    return final


def unity_renderer(since):
    """Renderer and graphics API named in the Unity logs written after `since` (epoch seconds)."""
    found = {}
    for log in UNITY_LOGS:
        if not log.is_file() or log.stat().st_mtime < since:
            continue
        for line in log.read_text(errors="replace").splitlines():
            line = line.strip()
            for key, prefix in (("renderer", "Renderer:"), ("vendor", "Vendor:"), ("version", "Version:")):
                if line.startswith(prefix) and key not in found:
                    found[key] = line[len(prefix):].strip()
            if "graphics device" in line and "api" not in found:
                found["api"] = line
    return found


def build_name(controller):
    """Name of the simulator build, such as thor-Linux64-<commit>; None when ai2thor does not expose it."""
    try:
        return str(controller._build.name)
    except AttributeError:
        return None


def is_software_renderer(renderer):
    text = " ".join(renderer.values()).lower()
    return any(name in text for name in SOFTWARE_RENDERERS)


def show_unity_logs():
    for log in UNITY_LOGS:
        if log.is_file():
            print(f"\nLog: {log}", file=sys.stderr)
            print(log.read_text(errors="replace")[-4000:], file=sys.stderr)


def start_controller(args, scene):
    from ai2thor.controller import Controller
    from ai2thor.server import DepthFormat

    options = dict(scene=scene, width=args.image_size, height=args.image_size,
                   gridSize=0.25, snapToGrid=False, renderInstanceSegmentation=True,
                   renderDepthImage=True, depth_format=DepthFormat.Meters,
                   server_timeout=args.timeout, server_start_timeout=args.timeout)
    if args.headless:
        from ai2thor.platform import CloudRendering

        options.update(platform=CloudRendering, gpu_device=args.gpu_device)
        mode = "CloudRendering"
    else:
        display = args.display or os.environ.get("DISPLAY")
        if not display:
            raise RuntimeError("No X11 display: set DISPLAY, pass --display :0, or use --headless")
        options["x_display"] = display
        mode = f"X11 display {display}"
    controller = Controller(**options)
    event = controller.last_event
    if not event.metadata["lastActionSuccess"]:
        controller.stop()
        raise RuntimeError(event.metadata["errorMessage"])
    if event.instance_segmentation_frame is None or event.depth_frame is None:
        controller.stop()
        raise RuntimeError("Controller did not initialize instance segmentation and depth rendering")
    # Stop physics between actions, as the notebook does: in FloorPlan8 the floor itself falls within a second
    # and takes the objects on it along, so later teleports fail.
    event = controller.step(action="PausePhysicsAutoSim")
    if not event.metadata["lastActionSuccess"]:
        controller.stop()
        raise RuntimeError(event.metadata["errorMessage"])
    return controller, mode


def run_scene(args, scene, ai2thor_version):
    started = time.time()
    controller, mode = start_controller(args, scene)
    staging = None
    try:
        renderer = unity_renderer(started)
        if is_software_renderer(renderer):
            raise RuntimeError(f"Unity used a CPU software renderer ({renderer}); refusing, as the notebook does")
        staging, final = new_capture_dir(args.scenes_root, scene, args.num_views, args.image_size)
        print(f"{scene}: {mode}, renderer {renderer.get('renderer', 'not found in the Unity log')}")
        print(f"  writing {staging}")
        record = dict(tool=TOOL, created_at=datetime.now(TAIWAN).isoformat(timespec="seconds"),
                      rendering=mode, renderer=renderer, ai2thor_build=build_name(controller),
                      settings=dict(scene=scene, num_views=args.num_views, horizon=args.horizon,
                                    image_size=args.image_size),
                      python=platform.python_version(), system=platform.platform())
        final = capture_scene(controller, staging, final, scene=scene, num_views=args.num_views,
                              horizon=args.horizon, image_size=args.image_size,
                              ai2thor_version=ai2thor_version, record=record)
        print(f"  done in {time.time() - started:.0f} s: {final}")
        return final
    except Exception:
        if staging is not None and staging.exists():
            print(f"  the incomplete capture stays in {staging}; delete it when no longer needed", file=sys.stderr)
        raise
    finally:
        controller.stop()


def camera_horizon(value):
    number = float(value)
    if not math.isfinite(number) or not -30 <= number <= 60:
        raise argparse.ArgumentTypeError("must be between -30 and 60 degrees")
    return number


def positive_float(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be a positive number")
    return number


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python3 -m scene_graph.m1_ai2thor.capture_local",
        description="Capture AI2-THOR scenes on this computer in the notebook's format (capture-v3).")
    parser.add_argument("--scenes", nargs="+", required=True, help="Scene names such as FloorPlan1; one new folder each")
    parser.add_argument("--num-views", type=int, choices=(3, 4), default=4)
    parser.add_argument("--image-size", type=int, choices=(400, 600, 800, 1600), default=1600,
                        help="Side of the square images (default: 1600)")
    parser.add_argument("--horizon", type=camera_horizon, default=0,
                        help="Camera pitch in degrees, -30 to 60; positive looks down (default: 0)")
    display = parser.add_mutually_exclusive_group()
    display.add_argument("--display", help="X11 display such as :1 (default: $DISPLAY)")
    display.add_argument("--headless", action="store_true",
                         help="CloudRendering (Vulkan, no window), as in Colab; downloads that build on first use")
    parser.add_argument("--gpu-device", type=int, default=0, help="GPU index for --headless (default: 0)")
    parser.add_argument("--timeout", type=positive_float, default=300,
                        help="Unity start and action timeout in seconds (default: 300)")
    parser.add_argument("--scenes-root", type=Path, default=SCENES,
                        help="Where scene folders go (default: scene_graph/m1_ai2thor/scenes)")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        for scene in args.scenes:
            safe_scene_name(scene)
        if len(set(args.scenes)) != len(args.scenes):
            raise ValueError("A scene is listed twice")
        import ai2thor
        import numpy  # noqa: F401
        from PIL import Image  # noqa: F401
    except ImportError as exc:
        print(f"Missing capture dependency: {exc}\n"
              "Install: python3 -m pip install -r requirements-capture.txt", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    failed = []
    for scene in args.scenes:
        try:
            run_scene(args, scene, ai2thor.__version__)
        except Exception as exc:  # one scene failing does not stop the others
            failed.append(scene)
            print(f"{scene}: capture failed: {exc}", file=sys.stderr)
            show_unity_logs()
    if failed:
        print("Failed scenes: " + ", ".join(failed), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
