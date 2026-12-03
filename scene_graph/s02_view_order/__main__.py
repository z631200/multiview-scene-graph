"""python3 -m scene_graph.s02_view_order --scene FloorPlan1 [--order-id greedy]"""

import argparse
from pathlib import Path
import sys

from scene_graph.core.storage import capture_dir, view_order_dir
from scene_graph.s02_view_order.greedy_order import write_view_order


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s02_view_order",
                                     description="Stage 2: order views by how many new objects each adds.")
    parser.add_argument("--scene", required=True)
    parser.add_argument("--order-id", default="greedy", help="Output name under 02_view_order/ (default: greedy)")
    parser.add_argument("--capture-dir", type=Path, help="Default: data/scenes/<scene>/01_capture")
    parser.add_argument("--output-dir", type=Path, help="Default: data/scenes/<scene>/02_view_order/<order-id>")
    args = parser.parse_args(argv)
    try:
        output = args.output_dir or view_order_dir(args.scene, args.order_id)
        order = write_view_order(args.capture_dir or capture_dir(args.scene), output)
    except (OSError, ValueError, KeyError) as exc:
        print(f"View order failed: {exc}", file=sys.stderr)
        return 1
    for item in order["views"]:
        print(f"{item['view']} = {item['capture_view']}: sees {item['alone_count']}, "
              f"adds {item['added_count']}, coverage {item['coverage']:.1%}")
    print(f"Output: {Path(output).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
