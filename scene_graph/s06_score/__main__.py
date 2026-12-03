"""python3 -m scene_graph.s06_score --step full --experiment EXP --scene FloorPlan1 --predictions DIR [DIR ...]

Score every prediction folder (graph.json + manifest.json) in one batch, so they share one
left/right and near/far scope. Exit code 2: scores were written but matching ties need review.
"""

import argparse
from pathlib import Path
import sys

from scene_graph.core.manifest import exit_code
from scene_graph.core.storage import RUNS, ground_truth_dir
from scene_graph.s06_score.metrics import RELATIONS
from scene_graph.s06_score.score import CONFIG_FILE, write_scores


def _number(value):
    return "-" if value is None else f"{value:.3f}"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s06_score",
                                     description="Stage 6: score predictions against ground truth.")
    parser.add_argument("--step", choices=("single_view", "full"), required=True,
                        help="single_view: against visible truth; full: against full truth")
    parser.add_argument("--experiment", required=True)
    parser.add_argument("--scene", required=True)
    parser.add_argument("--predictions", type=Path, nargs="+", required=True)
    parser.add_argument("--truth-id", default="truth")
    parser.add_argument("--truth-dir", type=Path, help="Default: data/scenes/<scene>/03_ground_truth/<truth-id>")
    parser.add_argument("--rules", type=Path, default=CONFIG_FILE)
    parser.add_argument("--output-root", type=Path, default=RUNS, help="Runs folder (default: data/runs)")
    args = parser.parse_args(argv)
    try:
        written = write_scores(args.step, args.experiment, args.truth_dir or ground_truth_dir(args.scene, args.truth_id),
                               args.predictions, args.rules, args.output_root)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Scoring failed: {exc}", file=sys.stderr)
        return 1
    worst = "complete"
    for output, score, status in written:
        p = score["prediction"]
        print(f"{p['method']} n={p['n']} ref={score['truth']['reference_view']}: "
              f"object F1 {_number(score['objects']['f1'])}, relation F1 "
              + ", ".join(f"{r} {_number(score['relations']['confirmed'][r]['f1'])}" for r in RELATIONS)
              + ", "
              f"{len(score['review_tasks'])} review tasks -> {output}")
        worst = "needs_review" if status == "needs_review" else worst
    return exit_code(worst)


if __name__ == "__main__":
    raise SystemExit(main())
