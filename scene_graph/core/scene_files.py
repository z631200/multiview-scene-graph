"""Read stage outputs through their shared formats, so stages never import each other's code.

File names inside each stage folder:

    01_capture/capture.json, objects.json, images/, depth/, masks/, metadata/
    02_view_order/<order_id>/view_order.json
    03_ground_truth/<truth_id>/visible/<v>.json, full/<v>.json, object_lists/<v>.json
    04_describe/<model>/<v>/description.json, graph.json
    05_merge/.../graph.json
"""

from pathlib import Path

from scene_graph.core.camera_math import Camera
from scene_graph.core.schemas import validate
from scene_graph.core.storage import read_json

CAPTURE_FILE = "capture.json"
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


# 01_capture

def load_capture(folder):
    return validate("capture", read_json(Path(folder) / CAPTURE_FILE))


def capture_view(capture, name):
    for view in capture["views"]:
        if view["name"] == name:
            return view
    raise KeyError(f"Capture has no view named {name}")


def capture_path(folder, relative):
    return _inside(folder, relative)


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


def load_masks(folder, view):
    """objectId -> boolean mask (rows x columns) for every object with visible pixels."""
    import numpy as np

    with np.load(_inside(folder, view["masks"]), allow_pickle=False) as archive:
        ids = archive["object_ids"].tolist()
        masks = {object_id: np.asarray(archive[f"mask_{index:04d}"], dtype=bool)
                 for index, object_id in enumerate(ids)}
    if len(masks) != len(ids):
        raise ValueError(f"{view['name']}: repeated object ids in masks")
    return masks


def load_depth(folder, view):
    import numpy as np

    return np.load(_inside(folder, view["depth"]), allow_pickle=False)


# 02_view_order

def load_view_order(folder):
    return validate("view_order", read_json(Path(folder) / VIEW_ORDER_FILE))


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


def load_object_list(truth_folder, view):
    return validate("object_list", read_json(Path(truth_folder) / "object_lists" / f"{view}.json"))


def load_description(folder):
    return validate("description", read_json(Path(folder) / DESCRIPTION_FILE))
