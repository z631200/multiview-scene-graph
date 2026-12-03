"""The four relations and the wording every model prompt uses for them."""

RELATIONS = ("on", "inside", "image_left_of", "closer_to_camera")

DEFINITIONS = """Relations (subject, relation, object):
- on: the subject rests on and is supported by the object's surface (for example a cup on a counter).
- inside: the subject is inside the object, such as a cabinet, drawer, fridge or shelf.
- image_left_of: in the reference image, the subject appears to the left of the object.
- closer_to_camera: the subject is closer to the reference camera than the object.
For on and inside, give only the direct support or container, not things further below it.
Do not give an image_left_of or closer_to_camera relation in both directions for the same pair."""

CAMERA_NOTE = """Camera coordinates are in meters in one shared world frame: Y points up, X and Z are horizontal.
yaw is the horizontal heading in degrees: 0 faces +Z and 90 faces +X. pitch 0 is level; positive pitch looks down."""


def camera_text(cameras):
    """cameras: view -> {position, yaw, pitch, vertical_fov}."""
    lines = [CAMERA_NOTE]
    for view, data in cameras.items():
        p = data["position"]
        lines.append(f"- {view}: position (x={p['x']:.2f}, y={p['y']:.2f}, z={p['z']:.2f}), "
                     f"yaw {data['yaw']:.1f}, pitch {data['pitch']:.1f}, vertical field of view {data['vertical_fov']:.0f}")
    return "\n".join(lines)
