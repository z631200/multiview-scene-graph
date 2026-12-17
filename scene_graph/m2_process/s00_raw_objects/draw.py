"""Render cross-view instance IDs and camera locations from read-only captures."""

import json
import math
from pathlib import Path


def build_repeated_instance_labels(objects):
    # Share consistent numbering across all captured views by objectId within each objectType.
    # Only label objectTypes that have at least 2 distinct visible instances across the captured views.
    by_type = {}
    for obj in objects:
        if obj.get("visible") is True:
            by_type.setdefault(obj["objectType"], set()).add(obj["objectId"])
    labels = {}
    for obj_type in sorted(by_type):
        object_ids = sorted(by_type[obj_type])
        if len(object_ids) >= 2:
            for idx, object_id in enumerate(object_ids, 1):
                labels[object_id] = f"{obj_type} #{idx}"
    return labels


def _load_label_font(image_height):
    from PIL import ImageFont
    font_size = max(14, int(round(image_height * 0.014)))
    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    try:
        import matplotlib
        font_candidates.append(str(Path(matplotlib.__file__).parent / "mpl-data/fonts/ttf/DejaVuSans-Bold.ttf"))
    except Exception:
        pass
    for font_path in font_candidates:
        if Path(font_path).is_file():
            return ImageFont.truetype(font_path, font_size), font_size
    try:
        return ImageFont.load_default(size=font_size), font_size
    except TypeError:
        return ImageFont.load_default(), font_size


def _mask_anchor(mask):
    import numpy as np
    try:
        import cv2
    except ImportError:
        # A point on the mask nearest its centroid when OpenCV is unavailable.
        ys, xs = np.nonzero(mask)
        index = np.argmin((xs - xs.mean()) ** 2 + (ys - ys.mean()) ** 2)
        return int(xs[index]), int(ys[index]), 0.0
    padded = np.pad(mask.astype(np.uint8), 1, mode="constant", constant_values=0)
    dist = cv2.distanceTransform(padded, cv2.DIST_L2, 5)[1:-1, 1:-1]
    flat_idx = int(np.argmax(dist))
    ay, ax = divmod(flat_idx, mask.shape[1])
    return int(ax), int(ay), float(dist[ay, ax])


def _boxes_overlap(box_a, box_b, margin=4):
    return not (box_a[2] + margin <= box_b[0] or box_b[2] + margin <= box_a[0]
                or box_a[3] + margin <= box_b[1] or box_b[3] + margin <= box_a[1])


def _clamp_box(cx, cy, box_w, box_h, width, height, margin=6):
    x0 = int(round(cx - box_w / 2))
    y0 = int(round(cy - box_h / 2))
    x0 = max(margin, min(width - margin - box_w, x0))
    y0 = max(margin, min(height - margin - box_h, y0))
    return (x0, y0, x0 + box_w, y0 + box_h)


def _closest_point_on_box(box, px, py):
    x0, y0, x1, y1 = box
    cx = max(x0, min(px, x1))
    cy = max(y0, min(py, y1))
    return (int(cx), int(cy))


def _place_label_box(mask, ax, ay, max_dist, box_w, box_h, placed_boxes):
    height, width = mask.shape
    margin = 6

    # 1. Try placing directly inside the mask near its pole of inaccessibility.
    inside_candidates = [(ax, ay)]
    if max_dist * 2 >= min(box_w, box_h) * 0.7:
        step_x = max(8, box_w // 3)
        step_y = max(8, box_h // 2)
        for dy in (-step_y, 0, step_y):
            for dx in (-step_x, 0, step_x):
                if dx != 0 or dy != 0:
                    inside_candidates.append((ax + dx, ay + dy))

    for cx, cy in inside_candidates:
        box = _clamp_box(cx, cy, box_w, box_h, width, height, margin=margin)
        x0, y0, x1, y1 = box
        if any(_boxes_overlap(box, other) for other in placed_boxes):
            continue
        if float(mask[y0:y1, x0:x1].mean()) >= 0.80:
            return box, False

    # 2. Too small, occluded, or crowded inside: place beside the mask with a short leader line.
    angles = [math.radians(deg) for deg in range(0, 360, 22)]
    base_r = max(18, int(round(max_dist)) + max(box_w, box_h) // 3 + 8)
    r_step = max(16, box_h // 2 + 8)
    best_choice = None
    for ring in range(14):
        radius = base_r + ring * r_step
        ring_candidates = []
        for angle in angles:
            cx = ax + math.cos(angle) * radius
            cy = ay + math.sin(angle) * radius
            box = _clamp_box(cx, cy, box_w, box_h, width, height, margin=margin)
            if any(_boxes_overlap(box, other) for other in placed_boxes):
                continue
            x0, y0, x1, y1 = box
            covers_anchor = (x0 - 2 <= ax <= x1 + 2) and (y0 - 2 <= ay <= y1 + 2)
            mask_overlap = float(mask[y0:y1, x0:x1].mean())
            lx, ly = _closest_point_on_box(box, ax, ay)
            leader_len = math.hypot(lx - ax, ly - ay)
            score = (1 if covers_anchor else 0, round(mask_overlap, 2), leader_len)
            ring_candidates.append((score, box))
        if ring_candidates:
            ring_candidates.sort(key=lambda item: item[0])
            return ring_candidates[0][1], True

    # Fallback if the image is extremely crowded: pick the least-overlapping nearby box.
    for angle in angles:
        cx = ax + math.cos(angle) * base_r
        cy = ay + math.sin(angle) * base_r
        box = _clamp_box(cx, cy, box_w, box_h, width, height, margin=margin)
        overlap_count = sum(1 for other in placed_boxes if _boxes_overlap(box, other, margin=0))
        if best_choice is None or overlap_count < best_choice[0]:
            best_choice = (overlap_count, box)
    return best_choice[1], True


def save_labeled_instance_segmentations(scene_dir, output_dir, views, instance_labels):
    import numpy as np
    from PIL import Image, ImageDraw
    for index, view in enumerate(views, 1):
        suffix = f"{index:02d}"
        out_name = f"instance_segmentation_labeled_v{suffix}.png"
        base = Image.open(scene_dir / view["instance_segmentation"]).convert("RGBA")
        width, height = base.size
        font, font_size = _load_label_font(height)
        pad_x = max(6, font_size // 3)
        pad_y = max(4, font_size // 5)
        radius = max(4, font_size // 4)
        border_w = max(1, font_size // 12)
        line_w = max(2, font_size // 8)
        dot_r = max(3, font_size // 6)

        mapping = json.loads((scene_dir / view["segmentation_mapping"]).read_text(encoding="utf-8"))
        items = []
        with np.load(scene_dir / view["instance_masks"], allow_pickle=False) as mask_archive:
            for entry in mapping.get("masks", []):
                object_id = entry["objectId"]
                label = instance_labels.get(object_id)
                if not label:
                    continue
                mask = np.asarray(mask_archive[entry["key"]], dtype=bool)
                if not mask.any():
                    continue
                items.append((int(mask.sum()), object_id, label, mask))

        # Place larger objects inside their masks first, then smaller/occluded objects around them.
        items.sort(key=lambda item: (-item[0], item[1]))

        overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        placed_boxes = []
        placements = []
        for _, _, label, mask in items:
            ax, ay, max_dist = _mask_anchor(mask)
            tb = draw.textbbox((0, 0), label, font=font)
            text_w = tb[2] - tb[0]
            text_h = tb[3] - tb[1]
            box_w = text_w + 2 * pad_x
            box_h = text_h + 2 * pad_y
            box, use_leader = _place_label_box(mask, ax, ay, max_dist, box_w, box_h, placed_boxes)
            placed_boxes.append(box)
            placements.append((label, box, tb, ax, ay, use_leader))

        # Layer 1: draw leader lines and anchor dots underneath all label boxes.
        for _, box, _, ax, ay, use_leader in placements:
            if not use_leader:
                continue
            lx, ly = _closest_point_on_box(box, ax, ay)
            draw.line([(lx, ly), (ax, ay)], fill=(15, 15, 15, 235), width=line_w + 2)
            draw.line([(lx, ly), (ax, ay)], fill=(255, 255, 255, 245), width=line_w)
            draw.ellipse([ax - dot_r - 1, ay - dot_r - 1, ax + dot_r + 1, ay + dot_r + 1], fill=(15, 15, 15, 235))
            draw.ellipse([ax - dot_r, ay - dot_r, ax + dot_r, ay + dot_r], fill=(255, 255, 255, 250))

        # Layer 2: draw dark pill backgrounds and crisp white labels.
        for label, box, tb, _, _, _ in placements:
            x0, y0, x1, y1 = box
            draw.rounded_rectangle(box, radius=radius, fill=(18, 18, 18, 215),
                                   outline=(255, 255, 255, 220), width=border_w)
            tx = x0 + pad_x - tb[0]
            ty = y0 + pad_y - tb[1]
            draw.text((tx, ty), label, font=font, fill=(255, 255, 255, 255))

        composite = Image.alpha_composite(base, overlay).convert("RGB")
        composite.save(output_dir / out_name)
        view["instance_segmentation_labeled"] = out_name


def save_viewpoints_plot(output_dir, scene, views, positions, center):
    from matplotlib.figure import Figure

    fig = Figure(figsize=(7, 7))
    ax = fig.subplots()
    ax.scatter([p["x"] for p in positions], [p["z"] for p in positions], s=8, color="lightgray")
    ax.scatter(center[0], center[1], marker="x", color="red")
    for i, view in enumerate(views, 1):
        p = view["agent"]["position"]
        yaw = math.radians(view["agent"]["rotation"]["y"])
        ax.quiver(p["x"], p["z"], math.sin(yaw), math.cos(yaw), angles="xy", scale_units="xy", scale=2)
        ax.annotate(str(i), (p["x"], p["z"]))
    ax.set(xlabel="X (m)", ylabel="Z (m)", title=scene)
    ax.set_aspect("equal")
    fig.savefig(output_dir / "viewpoints.png", dpi=150, bbox_inches="tight")
