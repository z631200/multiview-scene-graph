"""Module 2: prepare raw scenes of m1_ai2thor. Runs s00 (raw observations), s01 (special objects), s02 (view order) and s03 (ground truth).

    python3 -m scene_graph.m2_process --scenes FloorPlan1 [--rules default]
    python3 -m scene_graph.m2_process --data <processed folder> [--scenes FloorPlan1]

The first form makes a new folder outputs/processed/<time>-<scope>-<rules>/. The second one adds what an
existing folder does not have yet. Raw scenes are only read.
Exit code 2: results were written but manual review tasks remain.
"""

from scene_graph.core import stage_cli
from scene_graph.m2_process.steps import STEPS


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.m2_process", __doc__)
    stage_cli.add_processing_arguments(parser)
    return parser


def main(argv=None, **places):
    return stage_cli.processing_command(build_parser(), argv, ["s00", "s01", "s02", "s03"], STEPS, **places)


if __name__ == "__main__":
    raise SystemExit(main())
