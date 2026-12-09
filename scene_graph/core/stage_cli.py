"""Command-line plumbing shared by every stage's own command (python3 -m scene_graph.sNN_<name>).

Each stage runs in one of two ways:
- with paths: the inputs are named folders and the results go to a new --output-dir;
- with --experiment NAME: the paths come from an experiment folder made by python3 -m scene_graph.run,
  its stored settings are used, outputs that already exist are skipped and run_summary.md is rebuilt.

Exit code 0: done; 2: results written but manual review tasks remain; 1: an error stopped the stage,
including a usage error (argparse would exit with 2, which this project keeps for review tasks).
"""

import argparse
from pathlib import Path
import sys

from scene_graph.core.experiment import RunContext, load_experiment, save_experiment
from scene_graph.core.storage import CAPTURES, EXPERIMENTS, OutputExistsError, taiwan_now

ERRORS = (OSError, ValueError, KeyError)
USAGE_ERROR = 1


class StageArgumentParser(argparse.ArgumentParser):
    """ArgumentParser whose usage errors exit with 1, so exit code 2 only ever means review tasks remain."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(USAGE_ERROR, f"{self.prog}: error: {message}\n")


def new_parser(prog, description):
    return StageArgumentParser(prog=prog, description=description,
                               formatter_class=argparse.RawDescriptionHelpFormatter)


def add_experiment_arguments(parser):
    group = parser.add_argument_group("inside an experiment (instead of the path arguments)")
    group.add_argument("--experiment", help="Experiment folder name under outputs/experiments/")
    group.add_argument("--scene", nargs="+", help="Default: every scene of the experiment")


def check_mode(parser, args, required, path_only=()):
    """Either --experiment, or every path argument in `required` (dest names) and --output-dir."""
    given = [name for name in (*required, *path_only, "output_dir") if getattr(args, name, None)]
    if args.experiment:
        if given:
            parser.error(f"--experiment cannot be combined with --{given[0].replace('_', '-')}")
        return "experiment"
    missing = [name for name in (*required, "output_dir") if not getattr(args, name, None)]
    if missing:
        parser.error("give --experiment NAME, or the paths " + ", ".join(f"--{m.replace('_', '-')}" for m in missing))
    if Path(args.output_dir).exists():
        parser.error(f"--output-dir already exists; choose a new folder: {args.output_dir}")
    return "paths"


def model_errors():
    from scene_graph.models import ModelError

    return ERRORS + (ModelError, OutputExistsError)


def print_results(stage, results):
    for label, result in results:
        print(f"{stage} {label}: {result}")


def exit_code(results):
    return 2 if any(result == "needs_review" for _, result in results) else 0


def run_paths(stage, work):
    """Run `work()` (returns [(label, status)]) for the path mode and turn the outcome into an exit code."""
    try:
        results = work()
    except model_errors() as exc:
        print(f"{stage} failed: {exc}", file=sys.stderr)
        return 1
    print_results(stage, results)
    return exit_code(results)


def run_in_experiment(stage, step, experiment, scenes=None, *, per_scene=True, root=EXPERIMENTS,
                      captures=CAPTURES, model_loader=None, **options):
    """Run step(ctx, scene, **options) for each scene (or step(ctx) when per_scene is false) inside
    an existing experiment, record the run in its manifest and rebuild run_summary.md."""
    from scene_graph.core.summary import write_summary

    try:
        manifest = load_experiment(experiment, root)
        ctx = RunContext(manifest, root, captures, model_loader)
        run = dict(started_at=taiwan_now().isoformat(), stages=[stage], single_stage=True, results={}, error=None)
        if per_scene:
            results = []
            for scene in scenes or manifest["scenes"]:
                if scene not in manifest["scenes"]:
                    raise ValueError(f"{scene} is not a scene of {experiment}")
                results += step(ctx, scene, **options)
        else:
            results = step(ctx, **options)
    except model_errors() as exc:
        print(f"{stage} failed: {exc}", file=sys.stderr)
        return 1
    print_results(stage, results)
    run.update(results={stage: dict(results)}, finished_at=taiwan_now().isoformat())
    manifest.setdefault("runs", []).append(run)
    save_experiment(manifest, root)
    print(f"Summary: {write_summary(manifest, root)}")
    return exit_code(results)
