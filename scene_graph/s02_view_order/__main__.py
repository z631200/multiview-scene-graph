"""Stage 2: order views by how many new objects each adds.

    python3 -m scene_graph.s02_view_order --capture <01_capture folder> --output-dir <new folder>
    python3 -m scene_graph.s02_view_order --experiment <experiment folder name> [--scene FloorPlan1]
"""

import argparse
from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.core.storage import CAPTURES, EXPERIMENTS
from scene_graph.s02_view_order.stage import experiment_step, order_views


def build_parser():
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s02_view_order", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--capture", type=Path, help="01_capture folder")
    parser.add_argument("--output-dir", type=Path, help="New folder for view_order.json")
    stage_cli.add_experiment_arguments(parser)
    return parser


def main(argv=None, root=EXPERIMENTS, captures=CAPTURES):
    parser = build_parser()
    args = parser.parse_args(argv)
    if stage_cli.check_mode(parser, args, ["capture"]) == "experiment":
        return stage_cli.run_in_experiment("s02", experiment_step, args.experiment, args.scene,
                                           root=root, captures=captures)
    return stage_cli.run_paths("s02", lambda: order_views(args.capture, args.output_dir, str(args.output_dir)))


if __name__ == "__main__":
    raise SystemExit(main())
