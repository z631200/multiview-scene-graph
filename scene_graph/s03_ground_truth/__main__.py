"""python3 -m scene_graph.s03_ground_truth --scene FloorPlan1 [--truth-id truth] [--order-id greedy]

Exit code 2: results were written but manual review tasks remain.
"""

import argparse
from pathlib import Path
import sys

from scene_graph.core.manifest import exit_code
from scene_graph.core.storage import capture_dir, ground_truth_dir, view_order_dir
from scene_graph.s03_ground_truth.build import write_truth
from scene_graph.s03_ground_truth.relation_rules import RULES_FILE


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s03_ground_truth",
                                     description="Stage 3: visible truth, full truth and true object lists.")
    parser.add_argument("--scene", required=True)
    parser.add_argument("--truth-id", default="truth", help="Output name under 03_ground_truth/ (default: truth)")
    parser.add_argument("--order-id", default="greedy")
    parser.add_argument("--views", nargs="+", help="Views for visible truth and object lists; default: all")
    parser.add_argument("--full-views", nargs="+", help="Reference views for full truth; default: all")
    parser.add_argument("--rules", type=Path, default=RULES_FILE, help="Parent type -> on/inside table")
    parser.add_argument("--capture-dir", type=Path)
    parser.add_argument("--order-dir", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        output = args.output_dir or ground_truth_dir(args.scene, args.truth_id)
        files, status = write_truth(args.capture_dir or capture_dir(args.scene),
                                    args.order_dir or view_order_dir(args.scene, args.order_id),
                                    output, args.rules, args.views, args.full_views)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Ground truth failed: {exc}", file=sys.stderr)
        return 1
    for name, data in files.items():
        if data["schema"] == "scene_graph/v1":
            print(f"{name}: {len(data['nodes'])} objects, {len(data['edges'])} on/inside edges, "
                  f"{len(data['review_tasks'])} review tasks")
    print(f"Status: {status}\nOutput: {Path(output).resolve()}")
    return exit_code(status)


if __name__ == "__main__":
    raise SystemExit(main())
