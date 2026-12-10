"""Stage 3: visible truth and full truth from simulator data.

    python3 -m scene_graph.m2_process.s03_ground_truth --scenes FloorPlan1 [--rules default]
    python3 -m scene_graph.m2_process.s03_ground_truth --data <processed folder>
    python3 -m scene_graph.m2_process.s03_ground_truth --objects <01_special_objects> --view-order <02_view_order>
        --output-dir <new folder>

The first form makes a new processed folder with s01 and s02, which this stage reads, and s03.
on / inside follow parent_relations of the rules that s01 used.
Exit code 2: results were written but manual review tasks remain.
"""

from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.m2_process.s03_ground_truth.stage import build_truth_folder


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.m2_process.s03_ground_truth", __doc__)
    group = parser.add_argument_group("with paths")
    group.add_argument("--objects", type=Path, help="01_special_objects folder (s01 output)")
    group.add_argument("--view-order", type=Path, help="02_view_order folder (s02 output)")
    group.add_argument("--output-dir", type=Path, help="New folder for visible/ and full/")
    stage_cli.add_processing_arguments(parser)
    return parser


def work(args):
    return build_truth_folder(args.objects, args.view_order, args.output_dir, str(args.output_dir))


def main(argv=None, **places):
    from scene_graph.m2_process.steps import STEPS  # a new folder also needs the earlier stages

    return stage_cli.processing_command(build_parser(), argv, ["s01", "s02", "s03"], STEPS, only=["s03"],
                                        required=["objects", "view_order"], work=work, **places)


if __name__ == "__main__":
    raise SystemExit(main())
