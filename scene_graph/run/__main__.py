"""Run stages of several modules with one command.

    python3 -m scene_graph.run --stages s04_to_08 --data <processed folder> --models gemma4_e4b qwen3_5_9b
    python3 -m scene_graph.run --stages full --scenes FloorPlan1 --models gemma4_e4b
    python3 -m scene_graph.run --config configs/experiments/<name>.yaml
    python3 -m scene_graph.run --resume <experiment>

--stages: full (s00 to s08), one stage (s05), a range (s04_to_08) or a list (s04_06). Stages s00 to s03 make a
new folder in outputs/processed/ from raw scenes (--scenes) or, with --data, add what that folder lacks. Stages
s04 to s08 make a new folder in outputs/experiments/. s07 is not implemented yet and is left out.
--resume continues an experiment with its stored settings; finished outputs are kept.
Build failures of model answers do not stop the run; they are counted in run_summary.md.
Exit code 0: done; 2: results written but manual review tasks remain; 1: stopped with an error, a model could
not be reached, or the arguments were wrong.
"""

import sys

from scene_graph.core import stage_cli
from scene_graph.core.config import parse_args
from scene_graph.core.experiment import PROCESS_STAGES, load_experiment, parse_stages
from scene_graph.core.model_configs import model_entries
from scene_graph.core.processed import DEFAULT_RULES, create_processed, load_processed
from scene_graph.core.runner import ERRORS, EXIT_CODES, run_experiment, run_processing
from scene_graph.core.storage import EXPERIMENTS, PROCESSED, SCENES
from scene_graph.m2_process.steps import STEPS as PROCESS
from scene_graph.m3_generate.steps import STEPS as GENERATE
from scene_graph.m4_evaluate.steps import STEPS as EVALUATE

STEPS = {**PROCESS, **GENERATE, **EVALUATE}


def build_parser():
    parser = stage_cli.new_parser("python3 -m scene_graph.run", __doc__)
    parser.add_argument("--stages", help="full, s05, s04_to_08 or s04_06")
    parser.add_argument("--resume", metavar="EXPERIMENT", help="Experiment folder to continue")
    parser.add_argument("--rules", help=f"Object rules for s01 (configs/processing/, default {DEFAULT_RULES})")
    parser.add_argument("--scope", help="Scope in the processed folder name (default: the scene)")
    stage_cli.add_experiment_arguments(parser, existing=False)
    return parser


def _process(args, stages, processed, scenes_root):
    """Run the m2 stages -> (processed folder name, status)."""
    if args.data:
        if args.rules or args.scope:
            raise ValueError("--rules and --scope are fixed when a processed folder is made; leave them out with --data")
        manifest = load_processed(args.data, processed)
    else:
        if not args.scenes:
            raise ValueError("--scenes is required: raw scenes in m1_ai2thor/scenes/ (or --data <processed folder>)")
        if stages[0] == "s01":  # original CLI accepted s01 as the first stage
            stages = ["s00", *stages]
        if stages != list(PROCESS_STAGES)[:len(stages)]:
            raise ValueError(f"{stages[-1]} needs the outputs of the stages before it; start at s00 or give --data")
        manifest = create_processed(args.scenes, args.rules or DEFAULT_RULES, scope=args.scope, time=args.time,
                                    root=processed, scenes_root=scenes_root)
    status = run_processing(manifest, STEPS, stages, scenes=args.scenes if args.data else None, root=processed)
    return manifest["name"], status


def main(argv=None, *, root=EXPERIMENTS, processed=PROCESSED, scenes_root=SCENES, model_loader=None):
    parser = build_parser()
    args = parse_args(parser, argv)
    if bool(args.resume) == bool(args.stages):
        parser.error("give either --stages (new run) or --resume EXPERIMENT")
    places = dict(root=root, processed_root=processed, model_loader=model_loader)
    try:
        if args.resume:
            return EXIT_CODES[run_experiment(load_experiment(args.resume, root), STEPS, **places)]
        stages = parse_stages(args.stages)
        first = [s for s in stages if s in PROCESS_STAGES]
        later = [s for s in stages if s not in PROCESS_STAGES]
        data, status = args.data, "complete"
        if not first and (args.rules or args.scope):
            raise ValueError("--rules and --scope are only used by s01")
        if first:
            if later:  # wrong model names stop here, before any folder is made
                if not args.models and not args.reuse:
                    raise ValueError("--models is required: one or more names in configs/models/")
                model_entries(args.models or [], args.think or "on")
            data, status = _process(args, first, processed, scenes_root)
            if status == "failed" or not later:
                return EXIT_CODES[status]
            if not args.data:
                args.scenes = None  # all scenes of the new folder; --scenes named raw captures
        manifest = stage_cli.start_from_arguments(args, later, STEPS, data, root=root, processed=processed)
    except ERRORS as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return 1
    print(f"Experiment: {manifest['name']}")
    result = run_experiment(manifest, STEPS, **places)
    return EXIT_CODES["needs_review" if status == "needs_review" and result == "complete" else result]


if __name__ == "__main__":
    raise SystemExit(main())
