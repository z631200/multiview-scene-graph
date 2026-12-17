"""Part groups: simulator parts (Shelf, Drawer, Cabinet, stove parts) that a person sees as one object.

    python3 -m scene_graph.m2_process.s01_special_objects.part_groups candidates --output configs/part_groups/<name>.yaml
        [--scenes FloorPlan1 FloorPlan2/<capture time> ...] [--gap 0.12]
    python3 -m scene_graph.m2_process.s01_special_objects.part_groups draw --groups configs/part_groups/<name>.yaml
        --scenes FloorPlan2 [FloorPlan1 ...]

candidates writes one YAML file of candidate groups by scene (default: every scene in m1_ai2thor/scenes/):
- inside: parts whose box lies inside a whole object with an assetId (Shelf in ShelvingUnit, Drawer in
  Dresser); the parts and the whole object are one object, and the part types also count as correct names.
  An object that rests on the part (its parentReceptacles) is not its whole: a television or a plant standing
  on a shelf can have that thin shelf inside its box.
- stove: every StoveBurner and StoveKnob of the scene is one object.
- adjacent: parts of one type without a whole object whose boxes are within --gap meters of each other.
Every group starts as status: candidate; check it in the photos and set status: confirmed.

draw gives every simulator object of the groups (and every part left on its own) its own color in the photos
of a scene. A group of several objects is drawn as a frame around all its members, labelled with a short code
(C cabinet, D drawer, S shelf, B stove, otherwise the first letters of the type); a part on its own
gets its code on the part. The listing names the members of each code.
It writes to outputs/part_groups/<time>/. Object ids of these parts do not change between captures of one
scene, so a scene with several captures uses its latest one unless a capture is named.
"""

import argparse
from pathlib import Path

from scene_graph.core.processed import find_raw_scene
from scene_graph.core.storage import OUTPUTS, SCENES, new_output_dir, shown_path, stamp, unique_name
from scene_graph.core.raw_scene import load_raw_masks, load_raw_scene

PARTS = ("Shelf", "Drawer", "Cabinet")
STOVE = ("StoveBurner", "StoveKnob")
NOT_HOSTS = ("Floor", "Window")
GAP = 0.12      # m: boxes this close count as adjacent (FloorPlan13's upper cabinet units are 0.101-0.104 m apart)
INSIDE = 0.05   # m: slack when a part's box must lie inside the box of its whole object
CODES = {"Cabinet": "C", "Drawer": "D", "Shelf": "S", "StoveBurner": "B"}
PALETTE = [(230, 25, 75), (60, 180, 75), (255, 225, 25), (0, 130, 200), (245, 130, 48), (145, 30, 180),
           (70, 240, 240), (240, 50, 230), (210, 245, 60), (250, 190, 212), (0, 128, 128), (170, 110, 40)]
GROUPS_ROOT = OUTPUTS / "part_groups"


# Grouping

def box(record):
    """((x0, x1), (y0, y1), (z0, z1)) of an object's axis-aligned bounding box."""
    center, size = record["axisAlignedBoundingBox"]["center"], record["axisAlignedBoundingBox"]["size"]
    return tuple((center[k] - size[k] / 2, center[k] + size[k] / 2) for k in "xyz")


def box_gap(a, b):
    """Largest gap between two boxes along one axis; 0 when they touch or overlap."""
    return max(max(a[i][0] - b[i][1], b[i][0] - a[i][1], 0) for i in range(3))


def box_inside(part, whole, slack=INSIDE):
    return all(part[i][0] >= whole[i][0] - slack and part[i][1] <= whole[i][1] + slack for i in range(3))


def adjacent_sets(ids, boxes, gap):
    """Connected sets of ids whose boxes are within `gap` of each other, each sorted."""
    parent = {i: i for i in ids}

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i
    for n, a in enumerate(ids):
        for b in ids[n + 1:]:
            if box_gap(boxes[a], boxes[b]) <= gap:
                parent[root(a)] = root(b)
    sets = {}
    for i in ids:
        sets.setdefault(root(i), []).append(i)
    return sorted((sorted(s) for s in sets.values()), key=lambda s: s[0])


def scene_groups(objects, gap=GAP):
    """(groups, separate) of one scene's simulator records. separate: part type -> parts left on their own."""
    records = {o["objectId"]: o for o in objects}
    kind = {i: o["objectType"] for i, o in records.items()}
    boxes = {i: box(o) for i, o in records.items() if o.get("axisAlignedBoundingBox")}
    parts = [i for i in sorted(records) if kind[i] in PARTS and not records[i].get("assetId") and i in boxes]
    wholes = [i for i in sorted(records) if records[i].get("assetId") and kind[i] not in NOT_HOSTS and i in boxes]
    groups, used = [], set()
    for whole in wholes:
        rests_on = set(records[whole].get("parentReceptacles") or [])
        members = [p for p in parts if p not in used and p not in rests_on and box_inside(boxes[p], boxes[whole])]
        if members:
            used.update(members)
            groups.append(dict(id=whole, category=kind[whole], also=sorted({kind[p] for p in members}),
                               rule="inside", status="candidate", members=members))
    stove = [i for i in sorted(records) if kind[i] in STOVE]
    if stove:
        groups.append(dict(id=stove[0], category="StoveBurner", also=["StoveKnob"] if len({kind[i] for i in stove}) > 1
                           else [], rule="stove", status="candidate", members=stove))
    separate = {}
    for part_type in PARTS:
        left = [p for p in parts if kind[p] == part_type and p not in used]
        for members in adjacent_sets(left, boxes, gap):
            if len(members) > 1:
                groups.append(dict(id=members[0], category=part_type, also=[], rule="adjacent",
                                   status="candidate", members=members))
            else:
                separate.setdefault(part_type, []).extend(members)
    return groups, separate


def resolve_scene(name, root=SCENES):
    """(scene, raw folder); a scene with several captures uses its latest unless one is named."""
    scene = str(name).replace("\\", "/").strip("/").split("/")[0]
    if "/" not in str(name).replace("\\", "/").strip("/"):
        captures = sorted(p.parent for p in (Path(root) / scene).glob("*/views.json"))
        if len(captures) > 1:
            name = f"{scene}/{captures[-1].name}"
    return find_raw_scene(name, root)


def all_scenes(root=SCENES):
    return sorted(p.name for p in Path(root).iterdir() if p.is_dir() and any(p.glob("*/views.json")))


def write_candidates(scenes, output, gap=GAP, root=SCENES):
    import yaml

    output = Path(output)
    if output.exists():
        raise FileExistsError(f"{output} exists; write a new file (a used groups file is never changed)")
    data = dict(version=1, gap=gap, inside_slack=INSIDE, scenes={})
    for name in scenes:
        scene, folder = resolve_scene(name, root)
        groups, separate = scene_groups(load_raw_scene(folder).objects.values(), gap)
        data["scenes"][scene] = dict(capture=folder.name, groups=groups, separate=separate)
    header = ("# Part groups by scene (scene_graph.m2_process.s01_special_objects.part_groups).\n"
              "# Rules: inside = parts inside a whole object; stove = all burners and knobs; adjacent = same-type\n"
              "# parts within `gap` m. id: the object that stays; category: its type; also: other names that count\n"
              "# as correct. Check each group in the photos (part_groups draw) and set status: confirmed.\n")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(header + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    return output


# Drawing

def labels(groups, separate, records):
    """object id -> code of its group; codes in order of the groups, then the parts on their own."""
    result, counts, order = {}, {}, []

    def code(category):
        short = CODES.get(category, category[:2])
        counts[short] = counts.get(short, 0) + 1
        return f"{short}{counts[short]}"
    for group in groups:
        name = code(group["category"])
        order.append((name, group))
        for member in [group["id"], *group["members"]]:
            result[member] = name
    for part_type, ids in separate.items():
        for i in ids:
            name = code(part_type)
            order.append((name, dict(id=i, category=records[i]["objectType"], rule="separate", members=[i])))
            result[i] = name
    return result, order


OBJECT_ALPHA = 0.6   # share of an object's color in its pixels, as in the photo checks of single objects
FRAME = 1 / 266     # frame line width as a share of the photo height: 6 px at 1600 px, inside a black line twice as wide


def distinct_colors(n):
    """n different colors (up to the 12 of the palette and 200 more): the palette first, then each next color as far as possible (in RGB) from those taken."""
    colors = list(PALETTE[:n])
    steps = range(0, 256, 51)                          # 6 levels per channel: 216 candidates
    candidates = [(r, g, b) for r in steps for g in steps for b in steps
                  if 120 <= r + g + b <= 680]          # leave out near-black and near-white
    while len(colors) < n:
        far = max(candidates, key=lambda c: min(sum((a - b) ** 2 for a, b in zip(c, taken)) for taken in colors)
                  if colors else 0)
        colors.append(far)
        candidates.remove(far)
    return colors


def object_colors(order):
    """object id -> its own color; no two objects of a scene share one."""
    ids = list(dict.fromkeys(i for _, group in order for i in [group["id"], *group["members"]]))
    return dict(zip(ids, distinct_colors(len(ids))))


def mask_box(masks):
    """(x0, y0, x1, y1) around the pixels of several masks."""
    import numpy as np

    rows = np.any(np.logical_or.reduce(masks), axis=1)
    columns = np.any(np.logical_or.reduce(masks), axis=0)
    y0, y1 = np.flatnonzero(rows)[[0, -1]]
    x0, x1 = np.flatnonzero(columns)[[0, -1]]
    return int(x0), int(y0), int(x1), int(y1)


def tag(pen, x, y, text, font, color, width, height):
    """Code on a black plate whose top left is near (x, y), kept inside the photo."""
    left, top, right, bottom = pen.textbbox((0, 0), text, font=font)
    w, h = right - left + 16, bottom - top + 10
    x, y = min(max(0, x), width - w), min(max(0, y), height - h)
    pen.rectangle([x, y, x + w, y + h], fill=(0, 0, 0))
    pen.text((x + 8 - left, y + 5 - top), text, fill=color, font=font)


def draw_scene(folder, scene_entry, output_dir, scene):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    raw = load_raw_scene(folder)
    records = raw.objects
    names, order = labels(scene_entry.get("groups") or [], scene_entry.get("separate") or {}, records)
    colors = object_colors(order)
    font = ImageFont.load_default(44)   # Pillow's own font: the same on every computer
    tiles = []
    for view in raw.views:
        pixels = np.asarray(Image.open(view["image"]).convert("RGB")).astype(float)
        height, width = pixels.shape[:2]
        by_code = {}
        for object_id, mask in load_raw_masks(view).items():
            if object_id not in names:
                continue
            pixels[mask] = pixels[mask] * (1 - OBJECT_ALPHA) + np.array(colors[object_id], dtype=float) * OBJECT_ALPHA
            by_code.setdefault(names[object_id], []).append(mask)
        image = Image.fromarray(pixels.astype(np.uint8))
        pen = ImageDraw.Draw(image)
        for name, group in order:
            masks = by_code.get(name)
            if not masks:
                continue
            x0, y0, x1, y1 = mask_box(masks)
            if group["rule"] == "separate":
                ys, xs = np.nonzero(masks[0])
                tag(pen, int(xs.mean()) - 30, int(ys.mean()) - 25, name, font, (255, 255, 255), width, height)
                continue
            line = max(1, round(height * FRAME))
            pad = line + 2
            frame = [max(0, x0 - pad), max(0, y0 - pad), min(width - 1, x1 + pad), min(height - 1, y1 + pad)]
            pen.rectangle(frame, outline=(0, 0, 0), width=2 * line)
            pen.rectangle(frame, outline=(255, 255, 255), width=line)
            tag(pen, frame[0], frame[1] - 58, name, font, (255, 255, 255), width, height)
        pen.rectangle([0, 0, 420, 60], fill=(0, 0, 0))
        pen.text((10, 6), f"{scene} {view['name']}", fill=(255, 255, 255), font=font)
        tiles.append(image.resize((800, 800)))
    columns = 2 if len(tiles) > 1 else 1
    rows = (len(tiles) + columns - 1) // columns
    sheet = Image.new("RGB", (800 * columns, 800 * rows))
    for k, tile in enumerate(tiles):
        sheet.paste(tile, ((k % columns) * 800, (k // columns) * 800))
    sheet.save(output_dir / f"{scene}_groups.png")
    lines = [f"# {scene} ({shown_path(folder)})", "# Each object has its own color; a frame holds the objects of one group.",
             "code\trule\tcategory\tcount\tmembers"]
    for name, group in order:
        lines.append(f"{name}\t{group['rule']}\t{group['category']}\t{len(group['members'])}\t"
                     + " ".join(group["members"]))
    (output_dir / f"{scene}_groups.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def draw(groups_file, scenes, output_root=GROUPS_ROOT, root=SCENES, time=None):
    import yaml

    data = yaml.safe_load(Path(groups_file).read_text(encoding="utf-8"))
    output = Path(output_root) / unique_name(Path(output_root), lambda t: t, time or stamp())
    with new_output_dir(output) as folder:
        for name in scenes:
            scene, raw_folder = resolve_scene(name, root)
            entry = data["scenes"].get(scene)
            if entry is None:
                raise ValueError(f"{groups_file} has no scene {scene}")
            draw_scene(raw_folder, entry, folder, scene)
    return Path(output)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.m2_process.s01_special_objects.part_groups",
                                     description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("candidates", help="Write candidate groups as YAML")
    make.add_argument("--output", type=Path, required=True, help="New YAML file, e.g. configs/part_groups/<name>.yaml")
    make.add_argument("--scenes", nargs="+", help="Default: every scene in scene_graph/m1_ai2thor/scenes/")
    make.add_argument("--gap", type=float, default=GAP, help=f"Meters between adjacent parts (default {GAP})")
    show = commands.add_parser("draw", help="Color the groups in the photos of scenes")
    show.add_argument("--groups", type=Path, required=True, help="YAML file written by candidates")
    show.add_argument("--scenes", nargs="+", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "candidates":
            print(f"Part groups: {shown_path(write_candidates(args.scenes or all_scenes(), args.output, args.gap))}")
        else:
            print(f"Pictures: {shown_path(draw(args.groups, args.scenes))}")
    except (OSError, ValueError, KeyError) as error:
        print(f"Error: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
