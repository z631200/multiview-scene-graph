"""Import an old capture-v2 folder (views.json + view_01.png ...) into 01_capture/.

The source folder is only read. Old views were taken near the four corners of the
reachable area, so they are named corner_1 .. corner_4 in the order they were captured.
"""

import shutil
import struct
from pathlib import Path

from scene_graph.core.manifest import build_manifest, write_manifest
from scene_graph.core.scene_files import CAPTURE_FILE
from scene_graph.core.schemas import validate
from scene_graph.core.storage import new_output_dir, read_json, write_json

OLD_SCHEMA = "capture-v2"


def _png_size(path):
    header = Path(path).read_bytes()[:24]
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"Not a PNG image: {path}")
    return struct.unpack(">II", header[16:24])


def _source(folder, name):
    path = (folder / name).resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        raise ValueError(f"Missing source file: {name}")
    return path


def _copy_masks(source, mapping, target):
    """Rewrite masks as object_ids + mask_0000, mask_0001, ... in the same order."""
    import numpy as np

    entries = mapping["masks"]
    with np.load(source, allow_pickle=False) as archive:
        arrays = {}
        for index, entry in enumerate(entries):
            mask = np.asarray(archive[entry["key"]], dtype=bool)
            if int(mask.sum()) != entry["pixel_count"] or entry["pixel_count"] <= 0:
                raise ValueError(f"Mask pixel count mismatch: {entry['objectId']}")
            arrays[f"mask_{index:04d}"] = mask
    ids = [entry["objectId"] for entry in entries]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Repeated object ids in {source.name}")
    target.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(target, object_ids=np.asarray(ids, dtype=np.str_), **arrays)


def import_capture(source_dir, output_dir, scene=None):
    source_dir = Path(source_dir).resolve()
    old = read_json(source_dir / "views.json")
    if old.get("schema_version") != OLD_SCHEMA or old.get("capture_complete") is not True:
        raise ValueError(f"Expected a complete {OLD_SCHEMA} capture: {source_dir}")
    if old.get("depth_unit") != "meter" or old.get("position_unit") != "meter":
        raise ValueError("Expected meters for depth and positions")
    scene = scene or old["scene"]
    inputs = {"views.json": source_dir / "views.json", "objects.json": _source(source_dir, "objects.json")}
    sizes = set()
    with new_output_dir(output_dir) as folder:
        views = []
        for index, view in enumerate(old["views"], 1):
            name = f"corner_{index}"
            width, height = _png_size(_source(source_dir, view["image"]))
            if (width, height) != (view["image_width"], view["image_height"]):
                raise ValueError(f"{view['image']}: size differs from views.json")
            sizes.add((width, height))
            files = dict(image=f"images/{name}.png", depth=f"depth/{name}.npy",
                         masks=f"masks/{name}.npz", metadata=f"metadata/{name}.json")
            for key in ("image", "depth", "metadata"):
                source = _source(source_dir, view[key])
                inputs[view[key]] = source
                (folder / files[key]).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, folder / files[key])
            mapping_path = _source(source_dir, view["segmentation_mapping"])
            masks_path = _source(source_dir, view["instance_masks"])
            inputs[view["segmentation_mapping"]] = mapping_path
            inputs[view["instance_masks"]] = masks_path
            _copy_masks(masks_path, read_json(mapping_path), folder / files["masks"])
            old_camera = view["camera"]
            if old_camera.get("horizon_positive") != "down":
                raise ValueError("Expected camera_horizon to be positive downward")
            views.append(dict(name=name, **files, camera=dict(
                position=old_camera["position"], yaw=old_camera["agent_rotation"]["y"],
                pitch=old_camera["camera_horizon"], vertical_fov=old_camera["vertical_fov"])))
        if len(sizes) != 1:
            raise ValueError("All views must have the same image size")
        (width, height), = sizes
        shutil.copyfile(inputs["objects.json"], folder / "objects.json")
        capture = dict(schema="capture/v1", scene=scene,
                       source=dict(format=OLD_SCHEMA, path=str(source_dir)),
                       ai2thor_version=old.get("ai2thor_version"), image_width=width, image_height=height,
                       map_center=dict(old["look_at_center_xz"]), objects="objects.json", views=views)
        validate("capture", capture)
        write_json(folder / CAPTURE_FILE, capture)
        write_manifest(folder, build_manifest(
            "s01_capture", method="import_capture_v2", inputs=inputs,
            settings=dict(source_dir=str(source_dir), scene=scene),
            outputs=[CAPTURE_FILE, "objects.json"] + [v[k] for v in views for k in ("image", "depth", "masks", "metadata")]))
    return Path(output_dir)


def import_batch(source_dir, scope=None, scene=None, time=None, root=None):
    """Import one old capture into a new capture batch <time>-<scope>; return the batch name."""
    from scene_graph.core.experiment import new_capture_batch, write_batch_manifest
    from scene_graph.core.storage import CAPTURES, capture_dir, shown_path

    root = root or CAPTURES
    source_dir = Path(source_dir)
    scene = scene or read_json(source_dir / "views.json")["scene"]
    scope = scope or scene
    batch = new_capture_batch(scope, time, root)
    import_capture(source_dir, capture_dir(batch, scene, root), scene)
    write_batch_manifest(batch, scope, [scene], dict(method="import_capture_v2", source=shown_path(source_dir)),
                         root=root)
    return batch
