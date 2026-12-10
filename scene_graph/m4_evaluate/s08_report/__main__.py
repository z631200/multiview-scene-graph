"""Stage 8: tables of scores and cost: comparison.md (one row per model setting) and summary.md (every graph).

    python3 -m scene_graph.m4_evaluate.s08_report --experiment <experiment>
    python3 -m scene_graph.m4_evaluate.s08_report --reuse <experiment>
    python3 -m scene_graph.m4_evaluate.s08_report --scores <s06 output> ... [--usage-log [<name>=]FILE ...]
        --output-dir <new folder>

Inside an experiment the report covers every scene and model and goes to 08_report/<time>/. --reuse makes a new
experiment with the scores of one experiment. With paths, cost comes from the given usage logs (the usage.jsonl
files of s04 and s05); <name>= uses a log only for the model with that name in the scores.
"""

from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.m4_evaluate.s08_report.report import write_report
from scene_graph.m4_evaluate.s08_report.stage import STEP


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.m4_evaluate.s08_report", __doc__)
    group = parser.add_argument_group("with paths")
    group.add_argument("--scores", type=Path, nargs="+", help="Folders holding score.json files (s06 output)")
    group.add_argument("--usage-log", type=stage_cli.labelled_path, nargs="+", metavar="[NAME=]FILE",
                       help="usage.jsonl files of s04 and s05")
    group.add_argument("--title", help="Report title (default: the output folder name)")
    group.add_argument("--output-dir", type=Path, help="New folder for the report")
    stage_cli.add_experiment_arguments(parser, models=False, merge=False)
    return parser


def work(args):
    logs = args.usage_log or []
    missing = [str(path) for _, path in logs if not path.is_file()]
    if missing:
        raise ValueError(f"Usage log not found: {', '.join(missing)}")
    write_report(args.scores, logs, args.output_dir, args.title or args.output_dir.name)
    return [(str(args.output_dir), "complete")]


def main(argv=None, **places):
    return stage_cli.experiment_command(build_parser(), argv, ["s08"], {"s08": STEP}, required=["scores"],
                                        path_only=["usage_log", "title"], work=work, **places)


if __name__ == "__main__":
    raise SystemExit(main())
