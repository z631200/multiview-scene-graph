"""Stage 4: describe each photo on its own (objects, then relations), two requests per view.

    python3 -m scene_graph.s04_describe --capture <01_capture> --view-order <02_view_order> --model qwen3_8_27b
        --output-dir <new folder> [--views v1 v2] [--think on] [--object-list ai2thor|off] [--usage-log FILE]
    python3 -m scene_graph.s04_describe --experiment <experiment folder name> [--scene FloorPlan1] [--views v1 v2]

With paths, each view goes to <output-dir>/<model>/<view>/ and the calls to <output-dir>/usage.jsonl
(or --usage-log). With --object-list (default ai2thor) every category must be a name from
configs/object_lists/<name>.yaml; off lets the model name objects freely.
Inside an experiment its settings are used and views already there are skipped.
"""

from pathlib import Path

from scene_graph.core import stage_cli
from scene_graph.core.object_list import DEFAULT_OBJECT_LIST, load_object_list
from scene_graph.core.storage import CAPTURES, EXPERIMENTS
from scene_graph.core.usage_log import UsageLog
from scene_graph.s04_describe.stage import describe_views, experiment_step


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.s04_describe", __doc__)
    parser.add_argument("--capture", type=Path, help="01_capture folder")
    parser.add_argument("--view-order", type=Path, help="02_view_order folder (s02 output)")
    parser.add_argument("--model", help="Model config: a name in configs/models/ or a YAML path")
    parser.add_argument("--think", choices=("auto", "on", "off"), default="on")
    parser.add_argument("--object-list", help="Object types the categories must come from: a name in "
                        "configs/object_lists/, a YAML path, or off (default ai2thor; experiments use their own)")
    parser.add_argument("--usage-log", type=Path, help="Default: <output-dir>/usage.jsonl")
    parser.add_argument("--output-dir", type=Path, help="New folder; views go to <output-dir>/<model>/<view>/")
    parser.add_argument("--views", nargs="+", help="Default: every ordered view")
    stage_cli.add_experiment_arguments(parser)
    return parser


def main(argv=None, root=EXPERIMENTS, captures=CAPTURES, model_loader=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    mode = stage_cli.check_mode(parser, args, ["capture", "view_order", "model"], ["usage_log", "object_list"])
    if mode == "experiment":
        return stage_cli.run_in_experiment("s04", experiment_step, args.experiment, args.scene, root=root,
                                           captures=captures, model_loader=model_loader, views=args.views)

    def work():
        if model_loader is None:
            from scene_graph.models import load_model as loader
        else:
            loader = model_loader
        object_list = load_object_list(args.object_list or DEFAULT_OBJECT_LIST)
        model = loader(args.model)
        model.prepare()
        return describe_views(capture_dir=args.capture, order_dir=args.view_order, model=model,
                              output_dir=args.output_dir, think=args.think, views=args.views, object_list=object_list,
                              usage_log=UsageLog(args.usage_log or args.output_dir / "usage.jsonl"))
    return stage_cli.run_paths("s04", work)


if __name__ == "__main__":
    raise SystemExit(main())
