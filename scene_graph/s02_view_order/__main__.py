"""python3 -m scene_graph.s02_view_order --experiment <experiment folder name> [--scene FloorPlan1]

Stage 2: order views by how many new objects each adds.
"""

import argparse

from scene_graph.run.single import add_arguments, run_single


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s02_view_order", description="Stage 2: order views by how many new objects each adds.")
    add_arguments(parser)
    args = parser.parse_args(argv)
    return run_single("s02", args.experiment, args.scene)


if __name__ == "__main__":
    raise SystemExit(main())
