"""Read one immutable capture and derive observations before applying any experiment rules."""

import csv

from scene_graph.core.manifest import build_manifest, write_manifest
from scene_graph.core.raw_scene import load_raw_masks, load_raw_scene
from scene_graph.core.runner import Step
from scene_graph.core.storage import new_output_dir, read_json, shown_path, write_json
from scene_graph.m2_process.s00_raw_objects.draw import (
    build_repeated_instance_labels, save_labeled_instance_segmentations, save_viewpoints_plot,
)


def write_tables(folder, objects):
    write_json(folder / "objects.json", objects)
    keys = ("objectId", "objectType", "name", "position", "rotation", "visible_views")
    write_json(folder / "visible_objects.json",
               [{k: obj.get(k) for k in keys} for obj in objects if obj["visible"]])
    with (folder / "objects.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([*keys[:3], *(f"{field}_{axis}" for field in keys[3:5] for axis in "xyz")])
        for obj in objects:
            writer.writerow([*(obj.get(k) for k in keys[:3]),
                             *(obj.get(field, {}).get(axis) for field in keys[3:5] for axis in "xyz")])


def write_observations(raw_dir, output_dir):
    import numpy as np

    raw = load_raw_scene(raw_dir)
    source = raw.folder
    data = read_json(source / "views.json")
    inputs = {"views.json": source / "views.json"}
    if raw.schema == "capture-v2":
        inputs["objects.json"] = source / "objects.json"
    objects = list(raw.objects.values())
    for obj in objects:
        obj.setdefault("ai2thor_visible", obj.get("visible"))
        obj["visible_views"] = []
    observations = []
    for view, record in zip(raw.views, data["views"]):
        for key in ("image", "depth", "masks_file", "mapping_file"):
            inputs[f"{view['name']}/{key}"] = view[key]
        if raw.schema == "capture-v3":
            inputs[f"{view['name']}/metadata"] = source / record["metadata"]
        if "instance_segmentation" in record:
            image = (source / record["instance_segmentation"]).resolve()
            if not image.is_relative_to(source):
                raise ValueError(f"Invalid segmentation path: {image}")
            inputs[f"{view['name']}/segmentation"] = image
        depth = np.load(view["depth"], allow_pickle=False)
        if depth.shape != (raw.height, raw.width):
            raise ValueError(f"Depth dimensions differ: {view['depth']}")
        counts = {i: int(mask.sum()) for i, mask in load_raw_masks(view).items()}
        for object_id in counts:
            if object_id not in raw.objects:
                raise ValueError(f"Unknown object in mask: {object_id}")
            raw.objects[object_id]["visible_views"].append(view["raw_view"])
        observations.append(dict(view_id=view["raw_view"], visible_object_pixel_counts=counts,
                                 invalid_pixel_count=int((~np.isfinite(depth) | (depth <= 0)).sum())))
    for obj in objects:
        obj["visible"] = bool(obj["visible_views"])
    labels = build_repeated_instance_labels(objects)
    positions = source / "reachable_positions.json"
    with new_output_dir(output_dir) as folder:
        write_tables(folder, objects)
        write_json(folder / "instance_labels.json", labels)
        # Some legacy captures omit the rendering inputs.
        if all("instance_segmentation" in v for v in data["views"]):
            save_labeled_instance_segmentations(source, folder, data["views"], labels)
            for record, view in zip(data["views"], observations):
                view["instance_segmentation_labeled"] = record["instance_segmentation_labeled"]
        if raw.schema == "capture-v3" or positions.is_file():
            inputs["reachable_positions.json"] = positions
            center = raw.map_center
            save_viewpoints_plot(folder, raw.scene, data["views"], read_json(positions), (center["x"], center["z"]))
        write_json(folder / "observations.json", dict(schema="observations/v1", source=shown_path(source),
                   scene=raw.scene, capture_format=raw.schema, object_count=len(objects), views=observations))
        write_manifest(folder, build_manifest("s00_raw_objects", inputs=inputs,
                                              outputs=[p.name for p in folder.iterdir()]))


def processing_step(ctx, scene):
    folder = ctx.stage_dir(scene, "s00")
    if folder.exists():
        return [(scene, "skipped")]
    write_observations(ctx.raw_scene(scene), folder)
    return [(scene, "complete")]


STEP = Step("s00", processing_step)
