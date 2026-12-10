"""Stage 5: merge the first N views into one graph. One request each, never repeated.

    python3 -m scene_graph.m3_generate.s05_merge --data <processed folder> --models qwen3_5_9b --merge text_basic:4
        --reuse <experiment with the s04 descriptions>
    python3 -m scene_graph.m3_generate.s05_merge --experiment <experiment> [--merge text_basic:2 image_direct:4]
    python3 -m scene_graph.m3_generate.s05_merge --objects <01_special_objects> --view-order <02_view_order>
        --models qwen3_5_9b --merge text_basic:2,3 --describe-dir <s04 output>/<model> --output-dir <new folder>

Methods: text_basic (needs s04 descriptions) and image_direct (reads the photos; --object-list applies to it).
Every condition goes to 05_merge/<method>/<model>/camera-<on|off>/n<k>_ref-v<r>/, or the same folders in
--output-dir. With --experiment, --merge, --ref and --camera can only be chosen before its first s05 run.
"""

from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.core.object_list import load_object_list
from scene_graph.core.usage_log import UsageLog
from scene_graph.m3_generate.s05_merge.stage import STEP, check_settings, merge_views


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.m3_generate.s05_merge", __doc__)
    group = parser.add_argument_group("with paths")
    group.add_argument("--objects", type=Path, help="01_special_objects folder (s01 output)")
    group.add_argument("--view-order", type=Path, help="02_view_order folder (s02 output)")
    group.add_argument("--describe-dir", type=Path, help="s04 descriptions: the folder holding v1/, v2/ ...")
    group.add_argument("--usage-log", type=Path, help="Default: <output-dir>/usage.jsonl")
    group.add_argument("--output-dir", type=Path, help="New folder for the condition folders")
    stage_cli.add_experiment_arguments(parser)
    return parser


def main(argv=None, model_loader=None, **places):
    def work(args):
        check_settings(dict(merge=args.merge))
        object_list = load_object_list(stage_cli.setting(args, "object_list"))
        results = []
        for label, model, think in stage_cli.path_models(args, model_loader):
            results += merge_views(capture_dir=args.objects, order_dir=args.view_order,
                                   conditions=stage_cli.merge_conditions(args.merge), model=model, label=label,
                                   output_dir=args.output_dir, describe_dir=args.describe_dir,
                                   reference_view=stage_cli.setting(args, "reference_view"),
                                   camera=stage_cli.setting(args, "camera") == "on", think=think,
                                   object_list=object_list,
                                   usage_log=UsageLog(args.usage_log or args.output_dir / "usage.jsonl"))
        return results

    return stage_cli.experiment_command(
        build_parser(), argv, ["s05"], {"s05": STEP}, required=["objects", "view_order", "models", "merge"],
        path_only=["describe_dir", "usage_log"], work=work, model_loader=model_loader, **places)


if __name__ == "__main__":
    raise SystemExit(main())
