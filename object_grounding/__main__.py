"""Ask models where the objects they described are, and draw the boxes on the photo exactly as answered.

    python3 -m object_grounding --data <processed folder> --scene FloorPlan1 --views order1 order3
        --models gemma4_12b_greedy qwen3_5_9b_greedy [--name test]
    python3 -m object_grounding --data <processed folder> --scene FloorPlan1 --views all
        --models gemma4_12b_card_s42 --single
    python3 -m object_grounding --data <processed folder> --scene FloorPlan1 --views order1
        --first-answer <experiment>/FloorPlan1/04_describe/<model> [more folders] [--repeat 3]

Two questions per view: the first lists the objects (as s04 does, or a stored s04 answer), the second gets only the
photo and that list, and returns boxes. With --single there is one question: s04's object list with boxes per
object. The result is one picture per model and view in outputs/grounding/<time>[-<name>]/; settings, raw answers
and boxes[_run<n>].json are in its records/ folder.
Exit code 1: an error, or a picture that could not be made.
"""

from pathlib import Path

from scene_graph.core import scene_files, stage_cli
from scene_graph.core.manifest import code_version, now
from scene_graph.core.model_configs import THINK
from scene_graph.core.object_list import DEFAULT_OBJECT_LIST, load_object_list, setting
from scene_graph.core.storage import (OUTPUTS, PROCESSED, folder_name, processed_stage_dir, safe_name, shown_path,
                                      stamp, unique_name, write_json)
from scene_graph.models.json_call import ModelError

from object_grounding import ask

GROUNDING = OUTPUTS / "grounding"
SCHEMA = "grounding/v3"


def build_parser():
    parser = stage_cli.new_parser("python3 -m object_grounding", __doc__)
    parser.add_argument("--data", required=True, help="Folder in outputs/processed/ (name or path)")
    parser.add_argument("--scene", required=True)
    parser.add_argument("--views", nargs="+", required=True, help="order1, order1 order3 ... or all")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--models", nargs="+", help="Model configs; both questions are asked")
    source.add_argument("--first-answer", nargs="+", metavar="FOLDER",
                        help="s04 model folders ([NAME=]folder) whose answers are reused; only the second is asked")
    parser.add_argument("--single", action="store_true",
                        help="With --models: one question, s04's object list with a boxes field per object")
    parser.add_argument("--repeat", type=int, default=1, help="Box answers (and pictures) per view, "
                        "each with the next seed; temperature 0 is asked once")
    parser.add_argument("--think", choices=THINK, default="on", help="With --models; a config's own think wins")
    parser.add_argument("--object-list", default=None, help=f"With --models; default {DEFAULT_OBJECT_LIST}, or off")
    parser.add_argument("--name", help="Added to the folder name")
    return parser


def _stage(data, scene, stage, root):
    return processed_stage_dir(folder_name(data), scene, stage, root)


def _unique(sources):
    names = [s.name for s in sources]
    repeated = sorted({n for n in names if names.count(n) > 1})
    if repeated:
        raise ValueError(f"Two sources are named {', '.join(repeated)}; name them with NAME=folder")
    return sources


def run(args, model_loader, root, processed, out):
    if args.repeat < 1:
        raise ValueError("--repeat must be 1 or more")
    if args.single and not args.models:
        raise ValueError("--single asks the object question itself; it needs --models")
    if args.first_answer and args.object_list is not None:
        raise ValueError("--object-list belongs to the first question; it cannot be used with --first-answer")
    capture_dir, order_dir = (_stage(args.data, args.scene, s, processed) for s in ("s01", "s02"))
    capture, order = scene_files.load_capture(capture_dir), scene_files.load_view_order(order_dir)
    views = ask.select_views(order, args.views)
    photos = {v: scene_files.capture_view(capture, scene_files.capture_view_name(order, v)) for v in views}
    object_list = None
    if args.models:
        object_list = load_object_list(args.object_list or DEFAULT_OBJECT_LIST)
        sources = [ask.model_source(m, args.think) for m in args.models]
    else:
        places = map(stage_cli.labelled_path, args.first_answer)
        sources = [ask.stored_source(folder, views, args.scene, photos, name) for name, folder in places]
    ask.check_models(_unique(sources), model_loader)

    make = lambda time: f"{time}-{safe_name(args.name)}" if args.name else time
    folder = Path(root) / unique_name(root, make, stamp())
    folder.mkdir(parents=True)
    records = folder / ask.RECORDS
    manifest = dict(
        schema=SCHEMA, created_at=now(), finished_at=None, code=code_version(), prompt_versions=ask.prompt_versions(),
        data=folder_name(args.data), scene=args.scene, views=views, repeat=args.repeat,
        questions="single" if args.single else "two",
        object_list=setting(object_list) if args.models else None,
        sources=[dict(name=s.name, model=s.settings, think=s.think, **s.origin) for s in sources], results=[])
    write_json(records / "manifest.json", manifest)
    out(f"Output: {shown_path(folder)}")
    log = ask.CallLog(records / "usage.jsonl")
    for source in sources:
        for view in views:
            results = ask.ask_view(source=source, model_loader=model_loader, scene=args.scene, view=view,
                                   record=photos[view], size=(capture["image_width"], capture["image_height"]),
                                   folder=folder, usage_log=log, object_list=object_list, repeat=args.repeat, out=out,
                                   single=args.single)
            manifest["results"] += [dict(source=source.name, **r) for r in results]
            write_json(records / "manifest.json", manifest)
    write_json(records / "manifest.json", dict(manifest, finished_at=now()))
    return int(any(r["error"] for r in manifest["results"]))


def main(argv=None, model_loader=None, root=GROUNDING, processed=PROCESSED, out=print):
    args = build_parser().parse_args(argv)
    try:
        if model_loader is None:
            from scene_graph.models import load_model as model_loader
        return run(args, model_loader, root, processed, out)
    except (ValueError, OSError, KeyError, ModelError) as exc:
        out(f"Error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
