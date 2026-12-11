"""How each model family writes boxes (configs/grounding/formats.yaml), and the same corners in photo pixels."""

from dataclasses import dataclass
from pathlib import Path

from scene_graph.core.config import read_config
from scene_graph.core.storage import ROOT

FORMATS_FILE = ROOT / "configs" / "grounding" / "formats.yaml"
ORDERS = {"xyxy": "[x1, y1, x2, y2]", "yxyx": "[y1, x1, y2, x2]"}
SCALES = {"thousand": "where x and y are scaled to 0-1000 of the image width and height",
          "pixel": "in pixels of the image"}


@dataclass(frozen=True)
class BoxFormat:
    key: str = "bbox_2d"
    order: str = "xyxy"
    scale: str = "thousand"

    def __post_init__(self):
        if self.order not in ORDERS or self.scale not in SCALES:
            raise ValueError(f"Unknown box format: order {self.order!r}, scale {self.scale!r}")

    @property
    def layout(self):
        return ORDERS[self.order]

    @property
    def scale_text(self):
        return SCALES[self.scale]


def load_format(model_name, path=FORMATS_FILE):
    """The format of a model: the longest `prefix` in the file that its name starts with."""
    entries = read_config(Path(path)).get("formats") or []
    found = [e for e in entries if str(model_name).startswith(e["prefix"])]
    if not found:
        raise ValueError(f"No box format for model {model_name!r} in {path}; add it first (docs/object_grounding.md)")
    best = max(found, key=lambda e: len(e["prefix"]))
    return BoxFormat(best["key"], best["order"], best["scale"])


def to_pixels(box, box_format, width, height):
    """(x1, y1, x2, y2) in pixels. Only the unit and the order change: nothing is swapped, cut or rounded."""
    x1, y1, x2, y2 = box if box_format.order == "xyxy" else (box[1], box[0], box[3], box[2])
    if box_format.scale == "thousand":
        x1, y1, x2, y2 = x1 * width / 1000, y1 * height / 1000, x2 * width / 1000, y2 * height / 1000
    return x1, y1, x2, y2
