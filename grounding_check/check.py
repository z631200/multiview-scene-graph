"""Compare the boxes of object_grounding with the truth masks of the same photo.

For every view of a grounding run: the objects and boxes in records/<source>/<view>/boxes[_run<n>].json, and the
masks of the capture view (m2's 01_special_objects, after merged parts). Nothing is corrected or matched by hand.

Per object (the model's own entry):
- boxes: how many boxes it has; valid when x1 < x2 and y1 < y2 and the box overlaps the photo.
- truth type: its category through the s06 synonym table; None when no visible truth object has that type.
- best IoU with any truth object of the same type (the box against the bounding box of the object's mask).
- center: the center of its first valid box lies on a mask of the same type.
- one-to-one: per view and type, boxes and truth objects are paired greedily by IoU (highest first), so two boxes
  on the same cabinet count once. A pair with IoU >= IOU_HIT is a hit.
- several: the view has two or more truth objects of that type, where left / center / right alone cannot tell
  them apart.
- region: the third of the image its box center falls in, against the model's own `horizontal` field.
"""

from dataclasses import dataclass

from scene_graph.m4_evaluate.s06_score.object_match import category_lookup, resolve_category

IOU_HIT = 0.5
REGIONS = ("left", "center", "right")


@dataclass
class Truth:
    id: str
    type: str
    box: tuple  # x1, y1, x2, y2 in pixels, inclusive edges
    mask: object  # boolean rows x columns
    pixels: int


def mask_box(mask):
    import numpy as np

    rows, columns = np.any(mask, axis=1), np.any(mask, axis=0)
    y1, y2 = np.flatnonzero(rows)[[0, -1]]
    x1, x2 = np.flatnonzero(columns)[[0, -1]]
    return float(x1), float(y1), float(x2 + 1), float(y2 + 1)


def truth_objects(masks, types):
    """masks: objectId -> mask; types: objectId -> objectType. Empty masks are left out."""
    found = []
    for object_id, mask in masks.items():
        pixels = int(mask.sum())
        if pixels:
            found.append(Truth(object_id, types.get(object_id) or object_id.split("|")[0], mask_box(mask), mask, pixels))
    return found


def valid(box, width, height):
    x1, y1, x2, y2 = box
    return x1 < x2 and y1 < y2 and x2 > 0 and y2 > 0 and x1 < width and y1 < height


def iou(a, b):
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    inter = width * height
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def center_on(box, truth, width, height):
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    if not (0 <= x < width and 0 <= y < height):
        return False
    return bool(truth.mask[int(y), int(x)])


def region(box, width):
    x = (box[0] + box[2]) / 2
    return REGIONS[min(2, max(0, int(3 * x / width)))]


def one_to_one(pairs):
    """pairs: [(iou, object id, truth id)] -> object id -> (truth id, iou), greedily from the highest IoU."""
    used_objects, used_truth, result = set(), set(), {}
    for value, object_id, truth_id in sorted(pairs, key=lambda p: -p[0]):
        if value <= 0 or object_id in used_objects or truth_id in used_truth:
            continue
        used_objects.add(object_id)
        used_truth.add(truth_id)
        result[object_id] = (truth_id, value)
    return result


def check_view(answer, truth, synonyms):
    """answer: a boxes.json; truth: [Truth] of the same photo -> one row per object of the answer."""
    width, height = answer["image_size"]
    lookup = category_lookup({t.type for t in truth}, synonyms)
    by_type = {}
    for item in truth:
        by_type.setdefault(item.type, []).append(item)
    boxes = {}
    for entry in answer["boxes"]:  # ids the model made up have no object and are left out
        boxes.setdefault(entry["id"], []).extend(entry["pixels"])

    rows, pairs = [], {}
    for obj in answer["objects"]:
        given = boxes.get(obj["id"], [])
        good = [tuple(b) for b in given if valid(b, width, height)]
        kind = resolve_category(obj["category"], lookup)
        same = by_type.get(kind, [])
        best, center = 0.0, None
        if good and same:
            best = max(iou(b, t.box) for b in good for t in same)
            center = any(center_on(good[0], t, width, height) for t in same)
            pairs.setdefault(kind, []).extend(
                (max(iou(b, t.box) for b in good), obj["id"], t.id) for t in same)
        rows.append(dict(id=obj["id"], category=obj["category"], truth_type=kind, boxes=len(given),
                         valid_boxes=len(good), same_type_truth=len(same), several=len(same) >= 2,
                         best_iou=round(best, 3), center_on_type=center,
                         stated_region=obj.get("horizontal"), box_region=region(good[0], width) if good else None))
    matched = {}
    for kind_pairs in pairs.values():
        matched.update(one_to_one(kind_pairs))
    for row in rows:
        truth_id, value = matched.get(row["id"], (None, 0.0))
        row.update(matched_truth=truth_id, matched_iou=round(value, 3), hit=value >= IOU_HIT)
    return rows


def summarize(rows):
    """Counts and rates of a list of object rows (one model, or one model and view)."""
    listed = len(rows)
    with_box = [r for r in rows if r["valid_boxes"]]
    known = [r for r in with_box if r["same_type_truth"]]
    several = [r for r in known if r["several"]]
    rate = lambda part, whole: round(len(part) / len(whole), 3) if whole else None
    mean = lambda items: round(sum(r["best_iou"] for r in items) / len(items), 3) if items else None
    return dict(
        objects=listed,
        exactly_one_box=rate([r for r in rows if r["boxes"] == 1], rows),
        no_valid_box=rate([r for r in rows if not r["valid_boxes"]], rows),
        checked=len(known),
        mean_best_iou=mean(known),
        best_iou_hit=rate([r for r in known if r["best_iou"] >= IOU_HIT], known),
        center_on_type=rate([r for r in known if r["center_on_type"]], known),
        one_to_one_hit=rate([r for r in known if r["hit"]], known),
        several_checked=len(several),
        several_one_to_one_hit=rate([r for r in several if r["hit"]], several),
        region_agrees=rate([r for r in with_box if r["stated_region"] == r["box_region"]], with_box),
    )
