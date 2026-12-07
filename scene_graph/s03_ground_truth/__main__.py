"""Stage 3: visible truth and full truth from simulator data.

    python3 -m scene_graph.s03_ground_truth --capture <01_capture> --view-order <02_view_order> --output-dir <new folder>
    python3 -m scene_graph.s03_ground_truth --experiment <experiment folder name> [--scene FloorPlan1]

Exit code 2: results were written but manual review tasks remain.
"""

import argparse
from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.core.storage import CAPTURES, EXPERIMENTS
from scene_graph.s03_ground_truth.stage import build_truth_folder, experiment_step


def build_parser():
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s03_ground_truth", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--capture", type=Path, help="01_capture folder")
    parser.add_argument("--view-order", type=Path, help="02_view_order folder (s02 output)")
    parser.add_argument("--output-dir", type=Path, help="New folder for visible/ and full/")
    stage_cli.add_experiment_arguments(parser)
    return parser


def main(argv=None, root=EXPERIMENTS, captures=CAPTURES):
    parser = build_parser()
    args = parser.parse_args(argv)
    if stage_cli.check_mode(parser, args, ["capture", "view_order"]) == "experiment":
        return stage_cli.run_in_experiment("s03", experiment_step, args.experiment, args.scene,
                                           root=root, captures=captures)
    return stage_cli.run_paths("s03", lambda: build_truth_folder(args.capture, args.view_order, args.output_dir,
                                                                 str(args.output_dir)))


if __name__ == "__main__":
    raise SystemExit(main())
