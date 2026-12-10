"""Read and check one raw scene downloaded from the Colab notebook (capture-v2: views.json, view_01.png ...).

The folder is only read. The notebook takes each view near one corner of the reachable area, so views
are named corner_1 .. corner_4 in the order they were captured.
"""

from dataclasses import dataclass
from pathlib import Path
import struct

from scene_graph.core.storage import read_json

RAW_SCHEMA = "capture-v2"


@dataclass
class RawScene:
    folder: Path
    scene: str
    ai2thor_version: str | None
    width: int
    height: int
    map_center: dict
    objects: dict  # objectId -> simulator record
    views: list    # dicts: name, raw_view, image, depth, masks_file, mapping_file (paths), camera


def _png_size(path):
    with Path(path).open("rb") as handle:
        header = handle.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"Not a PNG image: {path}")
    return struct.unpack(">II", header[16:24])


def _source(folder, name):
    path = (folder / name).resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        raise ValueError(f"Missing source file: {name}")
    return path


def load_raw_scene(folder):
    folder = Path(folder).resolve()
    if not (folder / "views.json").is_file():
        raise ValueError(f"No views.json in {folder}; unzip the Colab download there")
    data = read_json(folder / "views.json")
    if data.get("schema_version") != RAW_SCHEMA or data.get("capture_complete") is not True:
        raise ValueError(f"Expected a complete {RAW_SCHEMA} capture: {folder}")
    if data.get("depth_unit") != "meter" or data.get("position_unit") != "meter":
        raise ValueError("Expected meters for depth and positions")
    records = read_json(_source(folder, "objects.json"))
    objects = {record["objectId"]: record for record in records}
    if len(objects) != len(records):
        raise ValueError("objects.json has repeated objectId values")
    views, sizes = [], set()
    for index, view in enumerate(data["views"], 1):
        image = _source(folder, view["image"])
        size = _png_size(image)
        if size != (view["image_width"], view["image_height"]):
            raise ValueError(f"{view['image']}: size differs from views.json")
        sizes.add(size)
        camera = view["camera"]
        if camera.get("horizon_positive") != "down":
            raise ValueError("Expected camera_horizon to be positive downward")
        views.append(dict(name=f"corner_{index}", raw_view=view.get("view_id"), image=image,
                          depth=_source(folder, view["depth"]), masks_file=_source(folder, view["instance_masks"]),
                          mapping_file=_source(folder, view["segmentation_mapping"]),
                          camera=dict(position=camera["position"], yaw=camera["agent_rotation"]["y"],
                                      pitch=camera["camera_horizon"], vertical_fov=camera["vertical_fov"])))
    if len(sizes) != 1:
        raise ValueError("All views must have the same image size")
    (width, height), = sizes
    return RawScene(folder=folder, scene=data["scene"], ai2thor_version=data.get("ai2thor_version"), width=width,
                    height=height, map_center=dict(data["look_at_center_xz"]), objects=objects, views=views)


def load_raw_masks(view):
    """objectId -> boolean mask of one view, checked against the pixel counts saved at capture time."""
    import numpy as np

    entries = read_json(view["mapping_file"])["masks"]
    masks = {}
    with np.load(view["masks_file"], allow_pickle=False) as archive:
        for entry in entries:
            mask = np.asarray(archive[entry["key"]], dtype=bool)
            if int(mask.sum()) != entry["pixel_count"] or entry["pixel_count"] <= 0:
                raise ValueError(f"Mask pixel count mismatch: {entry['objectId']}")
            if entry["objectId"] in masks:
                raise ValueError(f"Repeated object ids in {view['masks_file'].name}")
            masks[entry["objectId"]] = mask
    return masks
