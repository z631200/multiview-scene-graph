"""Stage 4: describe each photo on its own (objects, then relations), two requests per view.

    python3 -m scene_graph.m3_generate.s04_describe --data <processed folder> --models gemma4_e4b qwen3_5_9b
        [--name compare]
    python3 -m scene_graph.m3_generate.s04_describe --experiment <experiment> [--scenes FloorPlan1] [--views order1 order2]
    python3 -m scene_graph.m3_generate.s04_describe --objects <01_special_objects> --view-order <02_view_order>
        --models gemma4_e4b --output-dir <new folder> [--views order1 order2] [--usage-log FILE]

Every view goes to 04_describe/<model>/<view>/, or <output-dir>/<model>/<view>/ with paths; <model> is the name
of the config file. With --object-list (default ai2thor) every category must be a name from
configs/object_lists/<name>.yaml; off lets the model name objects freely.
"""

from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.core.object_list import load_object_list
from scene_graph.core.usage_log import UsageLog
from scene_graph.m3_generate.s04_describe.stage import STEP, describe_views


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.m3_generate.s04_describe", __doc__)
    parser.add_argument("--views", nargs="+", help="Default: every ordered view")
    group = parser.add_argument_group("with paths")
    group.add_argument("--objects", type=Path, help="01_special_objects folder (s01 output)")
    group.add_argument("--view-order", type=Path, help="02_view_order folder (s02 output)")
    group.add_argument("--usage-log", type=Path, help="Default: <output-dir>/usage.jsonl")
    group.add_argument("--output-dir", type=Path, help="New folder; views go to <output-dir>/<model>/<view>/")
    stage_cli.add_experiment_arguments(parser, merge=False)
    return parser


def main(argv=None, model_loader=None, **places):
    def work(args):
        object_list = load_object_list(stage_cli.setting(args, "object_list"))
        results = []
        for label, model, think in stage_cli.path_models(args, model_loader):
            results += describe_views(capture_dir=args.objects, order_dir=args.view_order, model=model, label=label,
                                      output_dir=args.output_dir, think=think, views=args.views,
                                      object_list=object_list,
                                      usage_log=UsageLog(args.usage_log or args.output_dir / "usage.jsonl"))
        return results

    return stage_cli.experiment_command(
        build_parser(), argv, ["s04"], {"s04": STEP}, required=["objects", "view_order", "models"],
        path_only=["usage_log"], work=work, options=lambda args: {"s04": dict(views=args.views)},
        model_loader=model_loader, **places)


if __name__ == "__main__":
    raise SystemExit(main())
