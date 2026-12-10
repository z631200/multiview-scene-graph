"""Stage 2: order views by how many new objects each adds.

    python3 -m scene_graph.m2_process.s02_view_order --scenes FloorPlan1 [--rules default]
    python3 -m scene_graph.m2_process.s02_view_order --data <processed folder>
    python3 -m scene_graph.m2_process.s02_view_order --objects <01_special_objects> --output-dir <new folder>

The first form makes a new processed folder with s01, which this stage reads, and s02.
"""

from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.m2_process.s02_view_order.stage import order_views


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.m2_process.s02_view_order", __doc__)
    group = parser.add_argument_group("with paths")
    group.add_argument("--objects", type=Path, help="01_special_objects folder (s01 output)")
    group.add_argument("--output-dir", type=Path, help="New folder for view_order.json")
    stage_cli.add_processing_arguments(parser)
    return parser


def work(args):
    return order_views(args.objects, args.output_dir, str(args.output_dir))


def main(argv=None, **places):
    from scene_graph.m2_process.steps import STEPS  # a new folder also needs the earlier stage

    return stage_cli.processing_command(build_parser(), argv, ["s01", "s02"], STEPS, only=["s02"],
                                        required=["objects"], work=work, **places)


if __name__ == "__main__":
    raise SystemExit(main())
