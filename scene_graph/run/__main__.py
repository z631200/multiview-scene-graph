"""python3 -m scene_graph.run --stages full --capture 261105_2003-FloorPlan1

One command makes one experiment folder, outputs/experiments/<time>-<stages>--capture-<batch>/,
and runs the chosen stages for every scene of the capture batch.

    --stages full         s02 to s08 (s07 is not implemented yet and is skipped)
    --stages s05          one stage
    --stages s03_to_05    s03, s04 and s05
    --stages s03_05       s03 and s05 only
    --reuse EXPERIMENT    copy the outputs this run needs but does not make (for example s02 and s04
                          for --stages s05) from an experiment of the same capture batch
    --resume EXPERIMENT   continue an experiment with its stored settings; finished outputs are kept
    --object-list off     let s04 and image_direct name objects freely (default: categories must come
                          from configs/object_lists/ai2thor.yaml)

Stages that include s01 import an old capture-v2 folder (--import-source) into a new capture batch.
Exit code 0: done; 2: results written but manual review tasks remain; 1: a stage stopped with an error
or the arguments were wrong.
Build failures of model answers do not stop the run; they are counted in run_summary.md.
"""

import argparse
from pathlib import Path
import sys

from scene_graph.core.experiment import (DEFAULT_SETTINGS, RunContext, check_reuse, copy_reused, create_experiment,
                                         load_batch, load_experiment, parse_stages, reused_stages, save_experiment,
                                         scene_set)
from scene_graph.core.object_list import load_object_list
from scene_graph.core.stage_cli import StageArgumentParser
from scene_graph.core.storage import CAPTURES, EXPERIMENTS, experiment_dir, taiwan_now
from scene_graph.core.summary import write_summary
from scene_graph.models import ModelError, load_model
from scene_graph.run.stages import run_stage


def _scenes(requested, batch_scenes):
    if not requested:
        return list(batch_scenes)
    scenes = [scene for item in requested for scene in scene_set(item)]
    missing = [s for s in scenes if s not in batch_scenes]
    if missing:
        raise ValueError(f"Not in the capture batch: {', '.join(missing)}")
    return scenes


def start(args, root=EXPERIMENTS, captures=CAPTURES):
    """Make (or reopen with --resume) the experiment folder and return its manifest."""
    if args.resume:
        return load_experiment(args.resume, root)
    stages = parse_stages(args.stages)
    batch = args.capture
    if "s01" in stages:
        from scene_graph.s01_capture.import_old import import_batch

        if not args.import_source:
            raise ValueError("Stages with s01 need --import-source (an old capture-v2 folder)")
        batch = import_batch(args.import_source, scope=args.scope, time=args.time, root=captures)
    elif not batch:
        raise ValueError("--capture is required (a folder name under outputs/ai2thor/)")
    scenes = _scenes(args.scenes, load_batch(batch, captures)["scenes"])
    reuse = reused_stages(stages)
    if reuse and not args.reuse:
        raise ValueError(f"These stages need outputs of {', '.join(reuse)}; give --reuse <experiment>")
    load_object_list(args.object_list)  # a wrong name stops here, before the experiment folder is made
    settings = dict(model=args.model, describe_model=args.describe_model, think=args.think,
                    camera=args.camera == "on", reference_view=args.ref, merge=args.merge,
                    object_list=args.object_list)
    if reuse:
        check_reuse(args.reuse, batch, settings, reuse, root)  # before the experiment folder is made
    name = create_experiment(stages, batch, scenes, settings, time=args.time, root=root)
    manifest = load_experiment(name, root)
    if reuse:
        copy_reused(manifest, args.reuse, reuse, root=root)
    return manifest


def execute(manifest, *, root=EXPERIMENTS, captures=CAPTURES, model_loader=load_model, out=print):
    """Run the experiment's stages in order; return complete, needs_review or failed."""
    ctx = RunContext(manifest, root, captures, model_loader)
    run = dict(started_at=taiwan_now().isoformat(), stages=list(manifest["stages"]), results={}, error=None)
    status = "complete"
    try:
        for stage in manifest["stages"]:
            if stage == "s01":
                continue
            if stage == "s07":
                out("s07: not implemented yet, skipped")
                continue
            results = run_stage(ctx, stage)
            run["results"][stage] = {label: result for label, result in results}
            for label, result in results:
                out(f"{stage} {label}: {result}")
            if any(result == "needs_review" for _, result in results):
                status = "needs_review"
    except (OSError, ValueError, KeyError, ModelError) as exc:
        status, run["error"] = "failed", f"{type(exc).__name__}: {exc}"
        out(f"Stopped: {exc}")
    finally:
        run["finished_at"] = taiwan_now().isoformat()
        manifest.setdefault("runs", []).append(run)
        manifest["status"] = status
        save_experiment(manifest, root)
        summary = write_summary(manifest, root)
        out(f"Status: {status}\nExperiment: {experiment_dir(manifest['name'], root).resolve()}\nSummary: {summary}")
    return status


def build_parser():
    parser = StageArgumentParser(prog="python3 -m scene_graph.run", description=__doc__.split("\n\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stages", help="full, s05, s03_to_05 or s03_05")
    parser.add_argument("--capture", help="Capture batch under outputs/ai2thor/, e.g. 261105_2003-FloorPlan1")
    parser.add_argument("--scenes", nargs="+", help="Scenes or scene sets (configs/scene_sets/); default: all")
    parser.add_argument("--reuse", help="Experiment to copy needed outputs from")
    parser.add_argument("--resume", help="Experiment folder name to continue")
    parser.add_argument("--model", default=DEFAULT_SETTINGS["model"], help="Merge model (configs/models/)")
    parser.add_argument("--describe-model", help="Model for s04 descriptions (default: --model)")
    parser.add_argument("--think", choices=("auto", "on", "off"), default=DEFAULT_SETTINGS["think"])
    parser.add_argument("--camera", choices=("on", "off"), default="on", help="Give camera positions to s05")
    parser.add_argument("--ref", default=DEFAULT_SETTINGS["reference_view"], help="Reference view")
    parser.add_argument("--merge", nargs="+", default=DEFAULT_SETTINGS["merge"],
                        help="s05 conditions, e.g. text_basic:2,3,4 image_direct:4")
    parser.add_argument("--object-list", default=DEFAULT_SETTINGS["object_list"],
                        help="Object types the categories must come from (s04, image_direct): a name in "
                             "configs/object_lists/, a YAML path, or off (default ai2thor)")
    parser.add_argument("--import-source", type=Path, help="Old capture-v2 folder, for stages with s01")
    parser.add_argument("--scope", help="Capture batch scope name for s01 (default: the scene name)")
    parser.add_argument("--time", help="Folder time instead of now, e.g. 261105_2003")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if bool(args.resume) == bool(args.stages):
        parser.error("give either --stages (new experiment) or --resume EXPERIMENT")
    try:
        manifest = start(args)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return 1
    print(f"Experiment: {manifest['name']}")
    status = execute(manifest)
    return {"complete": 0, "needs_review": 2, "failed": 1}[status]


if __name__ == "__main__":
    raise SystemExit(main())
