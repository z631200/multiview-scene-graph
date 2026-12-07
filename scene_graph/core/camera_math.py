"""Camera geometry shared by capture, ground truth, 3D methods and scoring.

AI2-THOR conventions: world Y is up; yaw 0 faces +Z and yaw 90 faces +X; positive pitch
(cameraHorizon) looks down; no roll. Camera coordinates are (right, up, forward).
"""

from dataclasses import dataclass
import math

_CARDINAL = {0: (0.0, 1.0), 90: (1.0, 0.0), 180: (0.0, -1.0), 270: (-1.0, 0.0)}


def _sin_cos(degrees):
    # Exact values at right angles keep points on the camera plane exactly at forward = 0.
    angle = degrees % 360
    if angle in _CARDINAL:
        return _CARDINAL[angle]
    radians = math.radians(angle)
    return math.sin(radians), math.cos(radians)


def _finite(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def point(value, label="point"):
    """Accept {'x','y','z'} or a 3-sequence; return an (x, y, z) tuple of floats."""
    items = [value[k] for k in "xyz"] if isinstance(value, dict) else list(value)
    if len(items) != 3:
        raise ValueError(f"{label} needs three coordinates")
    return tuple(_finite(v, f"{label}.{axis}") for v, axis in zip(items, "xyz"))


@dataclass(frozen=True)
class Camera:
    position: tuple
    yaw: float
    pitch: float
    vertical_fov: float
    image_width: int
    image_height: int

    def __post_init__(self):
        object.__setattr__(self, "position", point(self.position, "camera.position"))
        for name in ("yaw", "pitch", "vertical_fov"):
            object.__setattr__(self, name, _finite(getattr(self, name), f"camera.{name}"))
        if not 0 < self.vertical_fov < 180:
            raise ValueError("vertical_fov must be between 0 and 180 degrees")
        if not all(type(n) is int and n > 0 for n in (self.image_width, self.image_height)):
            raise ValueError("Image size must be positive integers")

    @property
    def half_height_ratio(self):
        return math.tan(math.radians(self.vertical_fov) / 2)

    @property
    def half_width_ratio(self):
        return self.half_height_ratio * self.image_width / self.image_height

    @property
    def horizontal_fov(self):
        return math.degrees(2 * math.atan(self.half_width_ratio))

    def to_camera(self, world_point):
        """World point -> (right, up, forward) in meters relative to this camera."""
        dx, dy, dz = (a - b for a, b in zip(point(world_point), self.position))
        sin_yaw, cos_yaw = _sin_cos(self.yaw)
        sin_pitch, cos_pitch = _sin_cos(self.pitch)
        ahead = sin_yaw * dx + cos_yaw * dz
        right = cos_yaw * dx - sin_yaw * dz
        up = cos_pitch * dy + sin_pitch * ahead
        forward = cos_pitch * ahead - sin_pitch * dy
        return right, up, forward

    def horizontal_position(self, world_point):
        """Projected horizontal position normalized by image width (0 = left edge, 1 = right edge).

        Values outside [0, 1] are outside the frame. Returns None when the point is on the
        camera plane or behind the camera, where left/right cannot be scored.
        """
        right, _, forward = self.to_camera(world_point)
        if forward <= 0:
            return None
        return 0.5 + (right / forward) / (2 * self.half_width_ratio)

    def pixel(self, world_point):
        """Projected (column, row) in pixels, or None behind the camera. Not clipped to the frame."""
        right, up, forward = self.to_camera(world_point)
        if forward <= 0:
            return None
        column = self.image_width * (0.5 + (right / forward) / (2 * self.half_width_ratio))
        row = self.image_height * (0.5 - (up / forward) / (2 * self.half_height_ratio))
        return column, row

    def distance(self, world_point):
        """Straight-line 3D distance in meters from the camera to the point."""
        return math.dist(point(world_point), self.position)


def yaw_towards(source, target):
    """Yaw in degrees [0, 360) that makes a camera at `source` face `target` horizontally."""
    sx, _, sz = point(source, "source")
    tx, _, tz = point(target, "target")
    if sx == tx and sz == tz:
        raise ValueError("Source and target share the same horizontal position")
    return math.degrees(math.atan2(tx - sx, tz - sz)) % 360


def vertical_fov_for(horizontal_fov, image_width, image_height):
    """Vertical FOV that keeps a given horizontal FOV for another aspect ratio."""
    half = math.tan(math.radians(_finite(horizontal_fov, "horizontal_fov")) / 2)
    return math.degrees(2 * math.atan(half * image_height / image_width))
