"""Stage 6: score prediction graphs against ground truth.

    python3 -m scene_graph.m4_evaluate.s06_score --experiment <experiment> [--scenes FloorPlan1]
    python3 -m scene_graph.m4_evaluate.s06_score --reuse <experiment> ... [--data <processed folder>]
    python3 -m scene_graph.m4_evaluate.s06_score --truth <03_ground_truth> --step full
        --predictions [<name>=]<folder> ... --output-dir <new folder>

single_view scores each graph against the visible truth of its view; full scores against the full truth of the
reference view. All predictions scored in one run share one left/right and near/far scope (docs/scoring.md), so
score everything you want to compare together. Inside an experiment single_view takes every s04 graph, and full
takes the reference view's s04 graph and every s05 graph. With paths, <name>= sets the model name used in the
scores, to tell graphs of the same model apart.
Exit code 2: scores were written but matching ties need review.
"""

from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.core.storage import SCORE_STEPS
from scene_graph.m4_evaluate.s06_score.stage import STEP, score_step


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.m4_evaluate.s06_score", __doc__)
    group = parser.add_argument_group("with paths")
    group.add_argument("--truth", type=Path, help="03_ground_truth folder (s03 output)")
    group.add_argument("--step", choices=SCORE_STEPS, help="single_view or full")
    group.add_argument("--predictions", type=stage_cli.labelled_path, nargs="+", metavar="[NAME=]FOLDER",
                       help="Folders holding graph.json (s04 or s05 output)")
    group.add_argument("--output-dir", type=Path, help="New folder for the scores")
    stage_cli.add_experiment_arguments(parser)
    return parser


def work(args):
    return score_step(args.step, args.truth, args.predictions, args.output_dir, str(args.output_dir))


def main(argv=None, **places):
    return stage_cli.experiment_command(build_parser(), argv, ["s06"], {"s06": STEP},
                                        required=["truth", "step", "predictions"], work=work, **places)


if __name__ == "__main__":
    raise SystemExit(main())
