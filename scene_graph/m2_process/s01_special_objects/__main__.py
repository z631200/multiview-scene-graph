"""Stage 1: merge and exclude special objects and make a raw scene readable for the later stages.

    python3 -m scene_graph.m2_process.s01_special_objects --scenes FloorPlan1 [--rules default]
    python3 -m scene_graph.m2_process.s01_special_objects --data <processed folder>
    python3 -m scene_graph.m2_process.s01_special_objects --raw-scene <m1 scene folder> --output-dir <new folder>
        [--rules default]

Writes capture.json (cameras, paths of the raw photos), objects.json, masks/ and changes.json (merged and
excluded objects). The rules are in configs/processing/.
"""

from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.core.processed import DEFAULT_RULES, load_rules
from scene_graph.m2_process.s01_special_objects.stage import STEP, special_objects_folder


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.m2_process.s01_special_objects", __doc__)
    group = parser.add_argument_group("with paths")
    group.add_argument("--raw-scene", type=Path, help="Folder of one Colab download (views.json, view_01.png, ...)")
    group.add_argument("--output-dir", type=Path, help="New folder for the prepared scene")
    stage_cli.add_processing_arguments(parser)
    return parser


def work(args):
    rules, path = load_rules(args.rules or DEFAULT_RULES)
    return special_objects_folder(args.raw_scene, args.output_dir, rules, str(args.output_dir), path)


def main(argv=None, **places):
    return stage_cli.processing_command(build_parser(), argv, ["s01"], {"s01": STEP}, required=["raw_scene"],
                                        work=work, **places)


if __name__ == "__main__":
    raise SystemExit(main())
