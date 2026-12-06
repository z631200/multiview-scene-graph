"""python3 -m scene_graph.s01_capture import --source <old basic folder> [--scope NAME] [--time 261105_2003]

Makes a capture batch outputs/ai2thor/<time>-<scope>/<scene>/01_capture/ with a batch manifest.json.
The source folder is only read.
"""

import argparse
from pathlib import Path
import sys

from scene_graph.core.storage import CAPTURES, capture_batch_dir
from scene_graph.s01_capture.import_old import import_batch


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s01_capture",
                                     description="Stage 1: capture views (import only for now).")
    commands = parser.add_subparsers(dest="command", required=True)
    old = commands.add_parser("import", help="Import an old capture-v2 folder into a new capture batch.")
    old.add_argument("--source", type=Path, required=True, help="Old folder containing views.json")
    old.add_argument("--scene", help="Scene name; default: the scene in views.json")
    old.add_argument("--scope", help="Batch scope name; default: the scene name")
    old.add_argument("--time", help="Batch time instead of now (Taiwan time), e.g. 261105_2003")
    old.add_argument("--output-root", type=Path, default=CAPTURES, help="Default: outputs/ai2thor")
    args = parser.parse_args(argv)
    try:
        batch = import_batch(args.source, scope=args.scope, scene=args.scene, time=args.time, root=args.output_root)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        return 1
    print(f"Capture batch: {batch}\nOutput: {capture_batch_dir(batch, args.output_root).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
