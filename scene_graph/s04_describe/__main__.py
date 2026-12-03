"""python3 -m scene_graph.s04_describe --experiment EXP --scene FloorPlan1 [--views v1 v2] [--model gemma4_e4b]

Views that already have an output folder are skipped, so a run can be repeated to fill gaps.
"""

import argparse
from pathlib import Path
import sys

from scene_graph.core import scene_files
from scene_graph.core.manifest import exit_code
from scene_graph.core.storage import RUNS, capture_dir, describe_dir, usage_log_path, view_order_dir
from scene_graph.core.usage_log import UsageLog
from scene_graph.models import ModelError, load_model
from scene_graph.s04_describe.describe import describe_view


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s04_describe",
                                     description="Stage 4: describe each photo on its own.")
    parser.add_argument("--experiment", required=True)
    parser.add_argument("--scene", required=True)
    parser.add_argument("--views", nargs="+", help="Default: every ordered view")
    parser.add_argument("--model", default="gemma4_e4b", help="Name in configs/models/ or a config path")
    parser.add_argument("--order-id", default="greedy")
    parser.add_argument("--retries", type=int, default=2, help="Extra attempts after an invalid answer")
    parser.add_argument("--think", choices=("auto", "on", "off"), default="auto",
                        help="auto: no reasoning mode for image description")
    parser.add_argument("--output-root", type=Path, default=RUNS)
    args = parser.parse_args(argv)
    try:
        captured, ordered = capture_dir(args.scene), view_order_dir(args.scene, args.order_id)
        order = scene_files.load_view_order(ordered)
        views = args.views or [item["view"] for item in order["views"]]
        model = load_model(args.model)
        model.prepare()
        log = UsageLog(usage_log_path(args.experiment, args.scene, root=args.output_root))
        worst = "complete"
        for view in views:
            output = describe_dir(args.experiment, args.scene, model.folder_name, root=args.output_root) / view
            if output.exists():
                print(f"{view}: already described, skipped ({output})")
                continue
            status = describe_view(capture_dir=captured, order_dir=ordered, view=view, model=model,
                                   output_dir=output, usage_log=log, retries=args.retries, think=args.think)
            print(f"{view}: {status} -> {output}")
            worst = "failed" if status == "failed" else worst
    except (OSError, ValueError, KeyError, ModelError) as exc:
        print(f"Describe failed: {exc}", file=sys.stderr)
        return 1
    return exit_code(worst)


if __name__ == "__main__":
    raise SystemExit(main())
