"""s00: consolidate simulator metadata, measure visibility and draw inspection images.

    python3 -m scene_graph.m2_process.s00_raw_objects --scenes FloorPlan1
    python3 -m scene_graph.m2_process.s00_raw_objects --raw-scene <capture> --output-dir <new folder>
"""

from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.m2_process.s00_raw_objects.stage import STEP, write_observations


def work(args):
    write_observations(args.raw_scene, args.output_dir)
    return [(str(args.output_dir), "complete")]


def main(argv=None, **places):
    parser = stage_cli.new_parser("python3 -m scene_graph.m2_process.s00_raw_objects", __doc__)
    parser.add_argument("--raw-scene", type=Path, help="Raw capture-v2 or capture-v3 folder")
    parser.add_argument("--output-dir", type=Path, help="New observation folder")
    stage_cli.add_processing_arguments(parser)
    return stage_cli.processing_command(parser, argv, ["s00"], {"s00": STEP}, required=["raw_scene"],
                                        work=work, **places)


if __name__ == "__main__":
    raise SystemExit(main())
