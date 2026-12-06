"""python3 -m scene_graph.s05_merge --experiment <experiment folder name> [--merge text_basic:2 image_direct:4]

Stage 5: merge the first N views into one graph, with the experiment's model settings.
Default conditions: the experiment's --merge setting. Methods: text_basic (needs s04
descriptions) and image_direct. One request each, never repeated; existing outputs are skipped.
"""

import argparse

from scene_graph.run.single import add_arguments, run_single
from scene_graph.run.stages import merge_conditions


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s05_merge",
                                     description="Stage 5: merge the first N views into one graph.")
    add_arguments(parser)
    parser.add_argument("--merge", nargs="+", help="Conditions, e.g. text_basic:2,3 image_direct:4")
    args = parser.parse_args(argv)
    conditions = merge_conditions(args.merge) if args.merge else None
    return run_single("s05", args.experiment, args.scene, conditions=conditions)


if __name__ == "__main__":
    raise SystemExit(main())
