"""Read stage outputs through their shared formats, so stages never import each other's code.

File names inside each stage folder:

    01_special_objects/capture.json, objects.json, changes.json, masks/
    02_view_order/view_order.json
    03_ground_truth/visible/<v>.json, full/<v>.json
    04_describe/<model label>/<v>/description.json, graph.json
    05_merge/.../graph.json

Photos and depth maps are read from the raw scene (m1_ai2thor/scenes/) that capture.json points to; a file
that changed since s01 ran is refused.
"""

import hashlib
import io
from pathlib import Path

from scene_graph.core.camera_math import Camera
from scene_graph.core.schemas import validate
from scene_graph.core.storage import ROOT, read_json

CAPTURE_FILE = "capture.json"
OBJECTS_FILE = "objects.json"
CHANGES_FILE = "changes.json"
VIEW_ORDER_FILE = "view_order.json"
GRAPH_FILE = "graph.json"
DESCRIPTION_FILE = "description.json"


def _inside(folder, relative):
    folder = Path(folder).resolve()
    path = (folder / relative).resolve()
    if not path.is_relative_to(folder):
        raise ValueError(f"Path leaves its folder: {relative}")
    if not path.is_file():
        raise FileNotFoundError(f"Missing file: {path}")
    return path


# 01_special_objects

def load_capture(folder):
    path = Path(folder) / CAPTURE_FILE
    if not path.is_file():
        raise FileNotFoundError(f"Missing file: {path} (made by s01_special_objects)")
    return validate("capture", read_json(path))


def capture_view(capture, name):
    for view in capture["views"]:
        if view["name"] == name:
            return view
    raise KeyError(f"Capture has no view named {name}")


def raw_path(view, kind):
    """kind: image or depth. The file in the raw scene folder."""
    return ROOT / view[kind]  # an absolute path stays as it is


def _read_raw(view, kind):
    path = raw_path(view, kind)
    if not path.is_file():
        raise FileNotFoundError(f"Missing raw scene file: {path}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != view[f"{kind}_sha256"]:
        raise ValueError(f"{path} changed after this data was prepared; prepare it again with m2_process")
    return data


def read_image(view):
    return _read_raw(view, "image")


def load_depth(view):
    import numpy as np

    return np.load(io.BytesIO(_read_raw(view, "depth")), allow_pickle=False)


def camera(capture, view):
    data = view["camera"]
    return Camera(position=data["position"], yaw=data["yaw"], pitch=data["pitch"],
                  vertical_fov=data["vertical_fov"], image_width=capture["image_width"],
                  image_height=capture["image_height"])


def load_objects(folder, capture):
    objects = read_json(_inside(folder, capture["objects"]))
    ids = [obj["objectId"] for obj in objects]
    if len(ids) != len(set(ids)):
        raise ValueError("objects.json has repeated objectId values")
    return {obj["objectId"]: obj for obj in objects}


def load_changes(folder):
    return validate("object_changes", read_json(_inside(folder, CHANGES_FILE)))


def mask_path(folder, view):
    return _inside(folder, view["masks"])


def load_masks(folder, view):
    """objectId -> boolean mask (rows x columns), too small objects included."""
    import numpy as np

    with np.load(mask_path(folder, view), allow_pickle=False) as archive:
        ids = archive["object_ids"].tolist()
        masks = {object_id: np.asarray(archive[f"mask_{index:04d}"], dtype=bool)
                 for index, object_id in enumerate(ids)}
    if len(masks) != len(ids):
        raise ValueError(f"{view['name']}: repeated object ids in masks")
    return masks


# 02_view_order

def load_view_order(folder):
    path = Path(folder) / VIEW_ORDER_FILE
    if not path.is_file():
        raise FileNotFoundError(f"Missing file: {path} (made by s02_view_order)")
    return validate("view_order", read_json(path))


def input_views(order, n):
    views = [item["view"] for item in order["views"]]
    if not 1 <= n <= len(views):
        raise ValueError(f"n={n} needs at least {n} ordered views; this scene has {len(views)}")
    return views[:n]


def capture_view_name(order, view):
    for item in order["views"]:
        if item["view"] == view:
            return item["capture_view"]
    raise KeyError(f"View order has no {view}")


def visibility_group(order, object_id, reference_view, inputs):
    """reference_view / other_input_view / not_seen for one object and one set of input views."""
    seen = set(order["visible_in"].get(object_id, []))
    if reference_view in seen:
        return "reference_view"
    if seen & set(inputs):
        return "other_input_view"
    return "not_seen"


# 03_ground_truth and predictions

def load_graph(path):
    path = Path(path)
    return validate("scene_graph", read_json(path / GRAPH_FILE if path.is_dir() else path))


def truth_graph_path(truth_folder, kind, view):
    if kind not in ("visible", "full"):
        raise ValueError("kind must be visible or full")
    return Path(truth_folder) / kind / f"{view}.json"


def load_description(folder):
    return validate("description", read_json(Path(folder) / DESCRIPTION_FILE))
