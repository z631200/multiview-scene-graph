"""The stages of this module, for the module command and scene_graph.run (s07 is not implemented yet)."""

from scene_graph.m4_evaluate.s06_score.stage import STEP as s06
from scene_graph.m4_evaluate.s08_report.stage import STEP as s08

STEPS = {"s06": s06, "s08": s08}
