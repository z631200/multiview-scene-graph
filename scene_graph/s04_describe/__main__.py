"""python3 -m scene_graph.s04_describe --experiment <experiment folder name> [--scene FloorPlan1] [--views v1 v2]

Stage 4: describe each photo on its own (objects, then relations), with the experiment's model
settings. Views that already have an output folder are skipped, so a run can fill gaps.
"""

import argparse

from scene_graph.run.single import add_arguments, run_single


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s04_describe",
                                     description="Stage 4: describe each photo on its own.")
    add_arguments(parser)
    parser.add_argument("--views", nargs="+", help="Default: every ordered view")
    args = parser.parse_args(argv)
    return run_single("s04", args.experiment, args.scene, views=args.views)


if __name__ == "__main__":
    raise SystemExit(main())
