"""Stage 6: score prediction graphs against ground truth.

    python3 -m scene_graph.s06_score --truth <03_ground_truth> --step full --predictions <folder> ...
        --output-dir <new folder>
    python3 -m scene_graph.s06_score --experiment <experiment folder name> [--scene FloorPlan1]

single_view scores each graph against the visible truth of its view; full scores against the full
truth of the reference view. Predictions scored in one command share one left/right and near/far
scope, so give every full prediction together. Inside an experiment the predictions are found
automatically: single_view takes every s04 graph, full takes the reference view's s04 graph and every
s05 graph. Scores go to <output-dir>/<step>/<method>/<model>/camera-<on|off>/n<k>_ref-v<r>/.
Exit code 2: scores were written but matching ties need review.
"""

import argparse
from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.core.storage import CAPTURES, EXPERIMENTS, SCORE_STEPS
from scene_graph.s06_score.stage import experiment_step, score_step


def build_parser():
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s06_score", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--truth", type=Path, help="03_ground_truth folder (s03 output)")
    parser.add_argument("--step", choices=SCORE_STEPS, help="single_view or full")
    parser.add_argument("--predictions", type=Path, nargs="+", help="Folders holding graph.json (s04 or s05 output)")
    parser.add_argument("--output-dir", type=Path, help="New folder for the scores")
    stage_cli.add_experiment_arguments(parser)
    return parser


def main(argv=None, root=EXPERIMENTS, captures=CAPTURES):
    parser = build_parser()
    args = parser.parse_args(argv)
    if stage_cli.check_mode(parser, args, ["truth", "step", "predictions"]) == "experiment":
        return stage_cli.run_in_experiment("s06", experiment_step, args.experiment, args.scene,
                                           root=root, captures=captures)
    return stage_cli.run_paths("s06", lambda: score_step(args.step, args.truth, args.predictions,
                                                         args.output_dir, str(args.output_dir)))


if __name__ == "__main__":
    raise SystemExit(main())
