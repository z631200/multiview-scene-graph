"""Stage 5: merge the first N views into one graph. One request each, never repeated.

    python3 -m scene_graph.s05_merge --capture <01_capture> --view-order <02_view_order> --model qwen3_8_27b
        --merge text_basic:2,3 image_direct:4 --output-dir <new folder>
        [--describe-dir <s04 output>/<model>] [--ref v1] [--camera on] [--think on] [--object-list ai2thor|off]
        [--usage-log FILE]
    python3 -m scene_graph.s05_merge --experiment <experiment folder name> [--merge text_basic:2 image_direct:4]

Methods: text_basic (needs the s04 descriptions in --describe-dir, the folder holding v1/, v2/ ...)
and image_direct. With --object-list (default ai2thor) image_direct categories must be names from
configs/object_lists/<name>.yaml; text_basic does not read photos and ignores it. With paths, each condition goes to
<output-dir>/<method>/<model>/camera-<on|off>/n<k>_ref-v<r>/ and the calls to <output-dir>/usage.jsonl.
Inside an experiment its settings are used (default conditions: its --merge) and outputs already there are skipped.
"""

from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.core.object_list import DEFAULT_OBJECT_LIST, load_object_list
from scene_graph.core.storage import CAPTURES, EXPERIMENTS
from scene_graph.core.usage_log import UsageLog
from scene_graph.s05_merge.stage import experiment_step, merge_conditions, merge_views


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.s05_merge", __doc__)
    parser.add_argument("--capture", type=Path, help="01_capture folder")
    parser.add_argument("--view-order", type=Path, help="02_view_order folder (s02 output)")
    parser.add_argument("--describe-dir", type=Path, help="s04 descriptions: the folder holding v1/, v2/ ...")
    parser.add_argument("--model", help="Merge model: a name in configs/models/ or a YAML path")
    parser.add_argument("--merge", nargs="+", help="Conditions, e.g. text_basic:2,3 image_direct:4")
    parser.add_argument("--ref", default="v1", help="Reference view (default v1)")
    parser.add_argument("--camera", choices=("on", "off"), default="on", help="Give camera positions")
    parser.add_argument("--think", choices=("auto", "on", "off"), default="on")
    parser.add_argument("--object-list", help="Object types the categories must come from: a name in "
                        "configs/object_lists/, a YAML path, or off (default ai2thor; experiments use their own)")
    parser.add_argument("--usage-log", type=Path, help="Default: <output-dir>/usage.jsonl")
    parser.add_argument("--output-dir", type=Path, help="New folder for the condition folders")
    stage_cli.add_experiment_arguments(parser)
    return parser


def main(argv=None, root=EXPERIMENTS, captures=CAPTURES, model_loader=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        conditions = merge_conditions(args.merge) if args.merge else None
    except ValueError as exc:
        parser.error(str(exc))
    if stage_cli.check_mode(parser, args, ["capture", "view_order", "model", "merge"],
                            ["describe_dir", "usage_log", "object_list"]) == "experiment":
        return stage_cli.run_in_experiment("s05", experiment_step, args.experiment, args.scene, root=root,
                                           captures=captures, model_loader=model_loader, conditions=conditions)

    def work():
        if model_loader is None:
            from scene_graph.models import load_model as loader
        else:
            loader = model_loader
        object_list = load_object_list(args.object_list or DEFAULT_OBJECT_LIST)
        return merge_views(capture_dir=args.capture, order_dir=args.view_order, conditions=conditions,
                           model=loader(args.model), output_dir=args.output_dir, describe_dir=args.describe_dir,
                           reference_view=args.ref, camera=args.camera == "on", think=args.think,
                           object_list=object_list,
                           usage_log=UsageLog(args.usage_log or args.output_dir / "usage.jsonl"))
    return stage_cli.run_paths("s05", work)


if __name__ == "__main__":
    raise SystemExit(main())
