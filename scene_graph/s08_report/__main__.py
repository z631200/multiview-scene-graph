"""python3 -m scene_graph.s08_report --experiment <experiment folder name> [--scene FloorPlan1]

Stage 8: tables of scores and cost over every scene, in 08_report/<time>/.
"""

import argparse

from scene_graph.run.single import add_arguments, run_single


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s08_report", description="Stage 8: tables of scores and cost over every scene, in 08_report/<time>/.")
    add_arguments(parser)
    args = parser.parse_args(argv)
    return run_single("s08", args.experiment, args.scene)


if __name__ == "__main__":
    raise SystemExit(main())
