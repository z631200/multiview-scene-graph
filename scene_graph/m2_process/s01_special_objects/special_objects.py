"""Apply the object rules of a processing config to one raw scene and write 01_special_objects/.

In this order (each rule can be off, see configs/processing/):
1. merge_parts: a simulator part (SinkBasin) becomes part of its main object (Sink): masks are joined and
   objects whose parent was the part get the main object as parent.
2. exclude_background: room structure (Floor, Window) is not an object to score.
3. min_visible_fraction: an object whose mask is smaller than this in a view is not visible in that view;
   one that is too small in every view is excluded.

Merged parts and excluded objects stay known (changes.json), so scoring can ignore a model that names them
instead of counting an error. Photos and depth maps are not copied: capture.json points to the raw scene.
"""

from pathlib import Path

from scene_graph.core.manifest import build_manifest, read_manifest, write_manifest
from scene_graph.core.schemas import validate
from scene_graph.core.scene_files import CAPTURE_FILE, CHANGES_FILE, OBJECTS_FILE
from scene_graph.core.storage import ROOT, read_json, new_output_dir, sha256_file, shown_path, write_json
from scene_graph.core.raw_scene import load_raw_masks, load_raw_scene


def part_owners(objects, merge_parts):
    """part id -> main object id. A part's id is its main object's id plus |<part type>."""
    owners = {}
    for object_id, record in objects.items():
        main_type = merge_parts.get(record["objectType"])
        main_id = object_id.rpartition("|")[0]
        if main_type and main_id in objects and objects[main_id]["objectType"] == main_type:
            owners[object_id] = main_id
    return owners


def merge_objects(objects, owners):
    """Simulator records without the parts; parents that were parts now name the main object."""
    result = {}
    for object_id, record in objects.items():
        if object_id in owners:
            continue
        parents = record.get("parentReceptacles")
        if parents and any(p in owners for p in parents):
            renamed = dict.fromkeys(owners.get(p, p) for p in parents)
            record = dict(record, parentReceptacles=[p for p in renamed if p != object_id] or None)
        result[object_id] = record
    return result


def merge_masks(masks, owners):
    result = {}
    for object_id, mask in masks.items():
        main = owners.get(object_id, object_id)
        result[main] = result[main] | mask if main in result else mask
    return result


def split_visible(pixels, background, minimum):
    """(visible ids, {id: pixels} of the too small ones) of one view; background objects are in neither."""
    seen = {i: count for i, count in pixels.items() if i not in background}
    return ([i for i, count in seen.items() if count >= minimum],
            {i: count for i, count in seen.items() if count < minimum})


def write_special_objects(raw_dir, output_dir, rules, rules_path=None):
    """rules: a mapping as in configs/processing/*.yaml (core.processed.load_rules)."""
    import numpy as np

    raw_dir = Path(raw_dir)
    objects_file = raw_dir / "objects.json"
    observed = {}
    if (raw_dir / "observations.json").is_file():
        observations = read_json(raw_dir / "observations.json")
        source = ROOT / observations["source"]
        manifest = read_manifest(raw_dir)
        if observations.get("schema") != "observations/v1" or manifest["stage"] != "s00_raw_objects":
            raise ValueError(f"Expected s00 observations: {raw_dir}")
        if (ROOT / manifest["inputs"]["views.json"]["path"]).parent != source:
            raise ValueError("s00 capture source does not match its manifest")
        for item in manifest["inputs"].values():
            if sha256_file(ROOT / item["path"]) != item["sha256"]:
                raise ValueError(f"Capture changed after s00: {item['path']}")
        raw = load_raw_scene(source, objects_file=objects_file)
        observed = {v["view_id"]: v["visible_object_pixel_counts"] for v in observations["views"]}
    elif (raw_dir / "views.json").is_file() and read_json(raw_dir / "views.json")["schema_version"] == "capture-v3":
        raise ValueError("Run s00_raw_objects first and supply its 00_raw_objects folder")
    else:
        raw = load_raw_scene(raw_dir)  # direct path to a legacy capture-v2
    owners = part_owners(raw.objects, rules["merge_parts"])
    objects = merge_objects(raw.objects, owners)
    background = {i for i, o in objects.items() if o["objectType"] in rules["exclude_background"]}
    minimum = rules["min_visible_fraction"] * raw.width * raw.height
    inputs = {"views.json": raw.folder / "views.json", "objects.json": objects_file}
    if observed:
        inputs["observations.json"] = raw_dir / "observations.json"
    if rules_path:
        inputs["rules"] = rules_path
    views, seen_in, parts_seen, visible_somewhere = [], {}, {}, set()
    with new_output_dir(output_dir) as folder:
        (folder / "masks").mkdir()
        for view in raw.views:
            raw_masks = load_raw_masks(view)
            for part in set(raw_masks) & set(owners):
                parts_seen.setdefault(part, []).append(view["name"])
            masks = merge_masks(raw_masks, owners)
            unknown = set(masks) - set(objects)
            if unknown:
                raise ValueError(f"{view['name']}: masks for unknown objects {sorted(unknown)[:5]}")
            # Only merged masks need a new area; overlapping parts cannot be counted twice.
            counts = observed.get(view["raw_view"], {})
            merged_ids = {owners[i] for i in raw_masks if i in owners}
            pixels = {i: counts[i] if i in counts and i not in merged_ids else int(mask.sum())
                      for i, mask in masks.items()}
            visible, faint = split_visible(pixels, background, minimum)
            visible_somewhere.update(visible)
            for object_id in pixels:
                seen_in.setdefault(object_id, []).append(view["name"])
            kept = [i for i in masks if i not in background]
            file = f"masks/{view['name']}.npz"
            np.savez_compressed(folder / file, object_ids=np.asarray(kept, dtype=np.str_),
                                **{f"mask_{k:04d}": masks[i] for k, i in enumerate(kept)})
            views.append(dict(name=view["name"], raw_view=view["raw_view"], image=shown_path(view["image"]),
                              image_sha256=sha256_file(view["image"]), depth=shown_path(view["depth"]),
                              depth_sha256=sha256_file(view["depth"]), masks=file, visible=sorted(visible),
                              too_small=dict(sorted(faint.items())), camera=view["camera"]))
            inputs.update({f"{name}/{view['name']}": view[key] for name, key in (
                ("image", "image"), ("depth", "depth"), ("masks", "masks_file"), ("mapping", "mapping_file"))})
        excluded = [dict(id=i, category=objects[i]["objectType"], seen_in=seen_in[i],
                         reason="background" if i in background else "too_small")
                    for i in sorted(seen_in) if i in background or i not in visible_somewhere]
        capture = validate("capture", dict(
            schema="capture/v2", scene=raw.scene, source=dict(format=raw.schema, path=shown_path(raw.folder)),
            ai2thor_version=raw.ai2thor_version, image_width=raw.width, image_height=raw.height,
            map_center=raw.map_center, objects=OBJECTS_FILE, views=views))
        changes = validate("object_changes", dict(
            schema="object_changes/v1", scene=raw.scene, rules=dict(rules), min_visible_pixels=minimum,
            merged=[dict(id=part, category=raw.objects[part]["objectType"], into=main,
                         seen_in=parts_seen.get(part, [])) for part, main in sorted(owners.items())],
            excluded=excluded))
        write_json(folder / CAPTURE_FILE, capture)
        write_json(folder / OBJECTS_FILE, list(objects.values()))
        write_json(folder / CHANGES_FILE, changes)
        write_manifest(folder, build_manifest(
            "s01_special_objects", method=rules["name"], inputs=inputs, settings=dict(rules=dict(rules)),
            outputs=[CAPTURE_FILE, OBJECTS_FILE, CHANGES_FILE] + [v["masks"] for v in views]))
    return Path(output_dir)
