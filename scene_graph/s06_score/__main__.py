"""python3 -m scene_graph.s06_score --experiment <experiment folder name> [--scene FloorPlan1]

Stage 6: score every prediction against ground truth.
single_view: s04 graphs against visible truth; full: the reference view's description and every
s05 graph against full truth, in one batch so they share one left/right and near/far scope.
Exit code 2: scores were written but matching ties need review.
"""

import argparse

from scene_graph.run.single import add_arguments, run_single


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s06_score", description="Stage 6: score every prediction against ground truth.")
    add_arguments(parser)
    args = parser.parse_args(argv)
    return run_single("s06", args.experiment, args.scene)


if __name__ == "__main__":
    raise SystemExit(main())
