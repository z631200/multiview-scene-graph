"""Stage 8: tables of scores and cost (summary.md, summary.csv).

    python3 -m scene_graph.s08_report --scores <s06 output> ... [--usage-log FILE ...] --output-dir <new folder>
    python3 -m scene_graph.s08_report --experiment <experiment folder name>

With paths, every score.json under the --scores folders is reported; cost comes from the given
usage logs (the s04 and s05 usage.jsonl files), and is left empty without them. Inside an
experiment the report covers every scene and goes to 08_report/<time>/.
"""

import argparse
from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.core.storage import CAPTURES, EXPERIMENTS
from scene_graph.s08_report.report import write_report
from scene_graph.s08_report.stage import experiment_step


def build_parser():
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s08_report", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scores", type=Path, nargs="+", help="Folders holding score.json files (s06 output)")
    parser.add_argument("--usage-log", type=Path, nargs="+", default=[], help="usage.jsonl files of s04 and s05")
    parser.add_argument("--title", help="Report title (default: the output folder name)")
    parser.add_argument("--output-dir", type=Path, help="New folder for the report")
    stage_cli.add_experiment_arguments(parser)
    return parser


def main(argv=None, root=EXPERIMENTS, captures=CAPTURES):
    parser = build_parser()
    args = parser.parse_args(argv)
    if stage_cli.check_mode(parser, args, ["scores"], ["usage_log", "title"]) == "experiment":
        if args.scene:
            parser.error("s08 reports every scene of the experiment; --scene is not used")
        return stage_cli.run_in_experiment("s08", experiment_step, args.experiment, per_scene=False,
                                           root=root, captures=captures)

    def work():
        missing = [str(p) for p in args.usage_log if not p.is_file()]
        if missing:
            raise ValueError(f"Usage log not found: {', '.join(missing)}")
        write_report(args.scores, args.usage_log, args.output_dir, args.title or args.output_dir.name)
        return [(str(args.output_dir), "complete")]
    return stage_cli.run_paths("s08", work)


if __name__ == "__main__":
    raise SystemExit(main())
