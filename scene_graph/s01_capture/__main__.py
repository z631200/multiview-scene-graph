"""python3 -m scene_graph.s01_capture import --source <old basic folder> [--scene NAME] [--output-dir DIR]"""

import argparse
from pathlib import Path
import sys

from scene_graph.core.storage import capture_dir
from scene_graph.s01_capture.import_old import import_capture


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s01_capture",
                                     description="Stage 1: capture views (import only for now).")
    commands = parser.add_subparsers(dest="command", required=True)
    old = commands.add_parser("import", help="Import an old capture-v2 folder; the source is not changed.")
    old.add_argument("--source", type=Path, required=True, help="Old folder containing views.json")
    old.add_argument("--scene", help="Scene name; default: the scene in views.json")
    old.add_argument("--output-dir", type=Path, help="Default: data/scenes/<scene>/01_capture")
    args = parser.parse_args(argv)
    try:
        scene = args.scene
        if scene is None:
            from scene_graph.core.storage import read_json
            scene = read_json(args.source / "views.json")["scene"]
        output = args.output_dir or capture_dir(scene)
        print(f"Imported: {import_capture(args.source, output, scene).resolve()}")
    except (OSError, ValueError, KeyError) as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
