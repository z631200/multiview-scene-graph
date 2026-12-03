"""python3 -m scene_graph.s05_merge --method text_basic --experiment EXP --scene FloorPlan1 --n 4

Methods: text_basic (needs s04 descriptions), image_direct, true_objects (needs s03 object lists).
"""

import argparse
from pathlib import Path
import sys

from scene_graph.core import registry, scene_files
from scene_graph.core.manifest import exit_code
from scene_graph.core.storage import (RUNS, capture_dir, describe_dir, ground_truth_dir, merge_dir, safe_name,
                                      usage_log_path, view_order_dir)
from scene_graph.core.usage_log import UsageLog
from scene_graph.models import ModelError, load_model
from scene_graph.s05_merge import methods  # noqa: F401
from scene_graph.s05_merge.run import run_merge


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m scene_graph.s05_merge",
                                     description="Stage 5: merge the first N views into one graph.")
    parser.add_argument("--method", required=True, choices=registry.names("merge"))
    parser.add_argument("--experiment", required=True)
    parser.add_argument("--scene", required=True)
    parser.add_argument("--n", type=int, required=True, help="Use the first N ordered views")
    parser.add_argument("--ref", default="v1", help="Reference view (default: v1)")
    parser.add_argument("--camera", choices=("on", "off"), default="on", help="Give camera positions (default: on)")
    parser.add_argument("--model", default="gemma4_e4b", help="Merge model: name in configs/models/ or a path")
    parser.add_argument("--describe-model", help="Model whose s04 descriptions to read (default: --model)")
    parser.add_argument("--order-id", default="greedy")
    parser.add_argument("--truth-id", default="truth")
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--think", choices=("auto", "on", "off"), default="auto",
                        help="auto: reasoning mode only for text-only requests")
    parser.add_argument("--output-root", type=Path, default=RUNS)
    args = parser.parse_args(argv)
    try:
        order = scene_files.load_view_order(view_order_dir(args.scene, args.order_id))
        inputs = scene_files.input_views(order, args.n)
        if args.ref not in inputs:
            raise ValueError(f"Reference view {args.ref} is not among the input views {inputs}")
        model = load_model(args.model)
        describe_model = load_model(args.describe_model) if args.describe_model else model
        model_part = model.folder_name if describe_model.name == model.name \
            else f"{describe_model.folder_name}__{model.folder_name}"
        camera = args.camera == "on"
        output = merge_dir(args.experiment, args.scene, args.method, model_part, camera, args.n, args.ref,
                           root=args.output_root)
        model.prepare()
        status, graph = run_merge(
            args.method, output, scene=args.scene, n=args.n, reference_view=args.ref, inputs=inputs,
            camera=camera, model=model, think=args.think, retries=args.retries,
            usage_log=UsageLog(usage_log_path(args.experiment, args.scene, root=args.output_root)),
            capture_dir=capture_dir(args.scene), order=order,
            describe_dir=describe_dir(args.experiment, args.scene, describe_model.folder_name, root=args.output_root),
            truth_dir=ground_truth_dir(args.scene, args.truth_id))
    except (OSError, ValueError, KeyError, ModelError) as exc:
        print(f"Merge failed: {exc}", file=sys.stderr)
        return 1
    print(f"{args.method} n={args.n} ref={args.ref}: {status}, {len(graph['nodes'])} objects, "
          f"{len(graph['edges'])} relations -> {output}")
    return exit_code(status)


if __name__ == "__main__":
    raise SystemExit(main())
