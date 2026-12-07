"""Per-object values from which left/right and near/far are decided at scoring time (正式 §4.3).

Visible objects: mean mask column (normalized by width) and median valid mask depth.
Objects not visible in the view: projected position and straight-line distance to the camera.
"""

REGIONS = ("left", "center", "right")
BANDS = ("near", "middle", "far")


def region(horizontal):
    if horizontal is None:
        return None
    return REGIONS[0] if horizontal < 1 / 3 else REGIONS[1] if horizontal < 2 / 3 else REGIONS[2]


def mask_stats(masks, depth, width, height):
    """objectId -> dict(horizontal, depth, box) for visible objects; depth None without valid pixels."""
    import numpy as np

    stats = {}
    for object_id, mask in masks.items():
        if mask.shape != depth.shape or mask.shape != (height, width):
            raise ValueError(f"Mask and depth sizes differ for {object_id}")
        rows, columns = np.nonzero(mask)
        if columns.size == 0:
            continue
        pixels = depth[mask]
        valid = pixels[np.isfinite(pixels) & (pixels > 0)]
        stats[object_id] = dict(
            horizontal=float((columns.mean() + 0.5) / width),
            depth=float(np.median(valid)) if valid.size else None,
            box=dict(left=float(columns.min() / width), top=float(rows.min() / height),
                     right=float((columns.max() + 1) / width), bottom=float((rows.max() + 1) / height)),
        )
    return stats


def distance_bands(stats):
    """Near / middle / far split at the 1/3 and 2/3 quantiles of visible objects' depths."""
    import numpy as np

    depths = [s["depth"] for s in stats.values() if s["depth"] is not None]
    if not depths:
        return {object_id: None for object_id in stats}
    low, high = (float(q) for q in np.quantile(depths, [1 / 3, 2 / 3]))
    bands = {}
    for object_id, s in stats.items():
        d = s["depth"]
        bands[object_id] = None if d is None else BANDS[0] if d <= low else BANDS[1] if d <= high else BANDS[2]
    return bands


def visible_measurement(stat, band):
    return dict(horizontal_position=stat["horizontal"], horizontal_source="mask_mean",
                distance=stat["depth"], distance_source="mask_depth_median",
                image_region=region(stat["horizontal"]), distance_band=band)


def hidden_measurement(obj, camera):
    position = obj["position"]
    return dict(horizontal_position=camera.horizontal_position(position), horizontal_source="projection",
                distance=camera.distance(position), distance_source="camera_distance",
                image_region=None, distance_band=None)
