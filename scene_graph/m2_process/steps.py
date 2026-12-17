"""The stages of this module, for the module command and scene_graph.run."""

from scene_graph.m2_process.s00_raw_objects.stage import STEP as s00
from scene_graph.m2_process.s01_special_objects.stage import STEP as s01
from scene_graph.m2_process.s02_view_order.stage import STEP as s02
from scene_graph.m2_process.s03_ground_truth.stage import STEP as s03

STEPS = {"s00": s00, "s01": s01, "s02": s02, "s03": s03}
