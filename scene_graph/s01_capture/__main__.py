"""Stage 1: capture views (import of old capture-v2 folders for now). The source folder is only read.

    python3 -m scene_graph.s01_capture import --source <old basic folder> [--scope NAME] [--time 261105_2003]
    python3 -m scene_graph.s01_capture import --source <old basic folder> --output-dir <new folder>

Without --output-dir it makes a capture batch outputs/ai2thor/<time>-<scope>/<scene>/01_capture/
with a batch manifest.json; with --output-dir it writes one 01_capture folder there, outside any batch.
"""

import argparse
from pathlib import Path
import sys

from scene_graph.core.storage import CAPTURES, capture_batch_dir
from scene_graph.s01_capture.import_old import import_batch, import_capture


def build_parser():
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s01_capture", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    old = commands.add_parser("import", help="Import an old capture-v2 folder.")
    old.add_argument("--source", type=Path, required=True, help="Old folder containing views.json")
    old.add_argument("--scene", help="Scene name; default: the scene in views.json")
    old.add_argument("--scope", help="Batch scope name; default: the scene name")
    old.add_argument("--time", help="Batch time instead of now (Taiwan time), e.g. 261105_2003")
    old.add_argument("--output-root", type=Path, help="Folder of capture batches (default: outputs/ai2thor)")
    old.add_argument("--output-dir", type=Path, help="Write one 01_capture folder here instead of a batch")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.output_dir:
        clash = [name for name in ("scope", "time", "output_root") if getattr(args, name)]
        if clash:
            parser.error(f"--output-dir cannot be combined with --{clash[0].replace('_', '-')}")
        if args.output_dir.exists():
            parser.error(f"--output-dir already exists; choose a new folder: {args.output_dir}")
    try:
        if args.output_dir:
            output = import_capture(args.source, args.output_dir, args.scene)
            print(f"Output: {output.resolve()}")
            return 0
        root = args.output_root or CAPTURES
        batch = import_batch(args.source, scope=args.scope, scene=args.scene, time=args.time, root=root)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        return 1
    print(f"Capture batch: {batch}\nOutput: {capture_batch_dir(batch, root).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
