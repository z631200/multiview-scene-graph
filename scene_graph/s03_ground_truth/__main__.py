"""python3 -m scene_graph.s03_ground_truth --experiment <experiment folder name> [--scene FloorPlan1]

Stage 3: visible truth and full truth from simulator data.
Exit code 2: results were written but manual review tasks remain.
"""

import argparse

from scene_graph.run.single import add_arguments, run_single


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s03_ground_truth", description="Stage 3: visible truth and full truth from simulator data.")
    add_arguments(parser)
    args = parser.parse_args(argv)
    return run_single("s03", args.experiment, args.scene)


if __name__ == "__main__":
    raise SystemExit(main())
