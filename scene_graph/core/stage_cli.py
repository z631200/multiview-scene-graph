"""Command-line parts shared by every stage, module and scene_graph.run.

A stage can run in three ways:
- new folder: m3 and m4 stages make a new experiment (--data and/or --reuse), m2 stages a new processed
  folder (--scenes);
- inside an existing folder: --experiment for m3 and m4, --data for m2; outputs already there are skipped;
- with paths: the inputs are named folders and the results go to a new --output-dir.

Exit code 0: done; 2: results written but manual review tasks remain; 1: an error stopped the work or a model
could not be reached, or the arguments were wrong (argparse would exit with 2, which this project keeps for
review tasks).
"""

import argparse
from pathlib import Path
import sys

from scene_graph.core.config import parse_args
from scene_graph.core.experiment import (DEFAULT_SETTINGS, load_experiment, merge_conditions, save_experiment,
                                         start_experiment)
from scene_graph.core.model_configs import THINK, read_model_config
from scene_graph.core.processed import DEFAULT_RULES, create_processed, load_processed
from scene_graph.core.runner import ERRORS, EXIT_CODES, run_experiment, run_processing
from scene_graph.core.storage import EXPERIMENTS, PROCESSED, SCENES, stage_dir

USAGE_ERROR = 1


class StageArgumentParser(argparse.ArgumentParser):
    """ArgumentParser whose usage errors exit with 1, so exit code 2 only ever means review tasks remain."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(USAGE_ERROR, f"{self.prog}: error: {message}\n")


def new_parser(prog, description):
    return StageArgumentParser(prog=prog, description=description, formatter_class=argparse.RawDescriptionHelpFormatter)


def _given(args, names):
    return [n for n in names if getattr(args, n, None) not in (None, [])]


FLAGS = {"reference_view": "--ref"}


def _flag(name):
    return FLAGS.get(name) or "--" + name.replace("_", "-")


def _refuse(parser, args, names, reason):
    given = _given(args, names)
    if given:
        parser.error(f"{_flag(given[0])} {reason}")


def _require_paths(parser, args, required, hint):
    missing = [n for n in (*required, "output_dir") if not _given(args, [n])]
    if missing:
        parser.error(f"{hint}, or the paths {', '.join(map(_flag, missing))}")
    if Path(args.output_dir).exists():
        parser.error(f"--output-dir already exists; choose a new folder: {args.output_dir}")


def run_paths(stage, work):
    """Run `work()` (returns [(label, status)]) for the path mode and turn the outcome into an exit code."""
    from scene_graph.models import ModelError

    try:
        results = work()
    except (*ERRORS, ModelError) as exc:
        print(f"{stage} failed: {exc}", file=sys.stderr)
        return 1
    for label, result in results:
        print(f"{stage} {label}: {result}")
    return 2 if any(result == "needs_review" for _, result in results) else 0


# m2_process: processed folders

PROCESS_NEW = ("rules", "scope", "time")


def add_processing_arguments(parser):
    group = parser.add_argument_group("new processed folder, or --data for an existing one")
    group.add_argument("--scenes", nargs="+", help="Raw scenes in m1_ai2thor/scenes/: FloorPlan1, "
                       "FloorPlan1/<capture time>, or a scene set in configs/scene_sets/. With --data: only these scenes")
    group.add_argument("--rules", help="Object rules: a name in configs/processing/ or a YAML path "
                                       f"(default {DEFAULT_RULES})")
    group.add_argument("--scope", help="Scope in the folder name (default: the scene)")
    group.add_argument("--time", help="Folder time instead of now, e.g. 261211_1000")
    group.add_argument("--data", help="Existing folder in outputs/processed/: add the outputs it does not have yet")


def processing_command(parser, argv, stages, steps, *, only=None, required=None, path_only=(), work=None,
                       processed=PROCESSED, scenes_root=SCENES):
    """stages: what a new folder needs, earlier stages included; only: what runs with --data.
    required, path_only, work(args): the path mode (None: the command has no path mode)."""
    args = parse_args(parser, argv)
    path_names = (*(required or ()), *path_only, "output_dir")
    if args.data or args.scenes:
        _refuse(parser, args, path_names,
                f"belongs to the path mode; it cannot be combined with {'--data' if args.data else '--scenes'}")
        if args.data:
            _refuse(parser, args, PROCESS_NEW, "is fixed when a processed folder is made; leave it out with --data")
        try:
            manifest = (load_processed(args.data, processed) if args.data else
                        create_processed(args.scenes, args.rules or DEFAULT_RULES, scope=args.scope, time=args.time,
                                         root=processed, scenes_root=scenes_root))
        except ERRORS as exc:
            print(f"Cannot start: {exc}", file=sys.stderr)
            return 1
        print(f"Processed data: {manifest['name']}")
        return EXIT_CODES[run_processing(manifest, steps, (only or stages) if args.data else stages,
                                         scenes=args.scenes if args.data else None, root=processed)]
    if work is None:
        parser.error("give --scenes <scene> (new folder) or --data <processed folder>")
    _refuse(parser, args, ("scope", "time"), "cannot be combined with the path arguments")
    _require_paths(parser, args, required, "give --scenes <scene>, --data <processed folder>")
    return run_paths((only or stages)[0], lambda: work(args))


# m3_generate and m4_evaluate: experiments

EXPERIMENT_NEW = ("data", "reuse", "name", "time")
MODEL_SETTINGS = ("models", "think", "object_list")
MERGE_SETTINGS = ("merge", "reference_view", "camera")


def add_experiment_arguments(parser, *, models=True, merge=True, existing=True):
    group = parser.add_argument_group("new experiment")
    group.add_argument("--data", help="Processed folder in outputs/processed/ (default with --reuse: the same one)")
    group.add_argument("--name", help="Short name added to the folder name")
    group.add_argument("--reuse", nargs="+", metavar="EXPERIMENT",
                       help="Copy finished s04 and s05 outputs of these experiments (same photos, settings and prompts)")
    group.add_argument("--scenes", nargs="+", help="Default: every scene of the data or experiment")
    group.add_argument("--time", help="Folder time instead of now, e.g. 261211_1030")
    if models:
        group = parser.add_argument_group("model settings")
        group.add_argument("--models", nargs="+", help="One or more names in configs/models/ (subfolders too) or YAML "
                                                       "paths; default with --reuse: the models of those experiments")
        group.add_argument("--think", choices=THINK, help="Reasoning for configs without their own think setting "
                                                          f"(default {DEFAULT_SETTINGS['think']})")
        group.add_argument("--object-list", help="Object types the categories must come from: a name in "
                           f"configs/object_lists/, a YAML path, or off (default {DEFAULT_SETTINGS['object_list']})")
    if merge:
        group = parser.add_argument_group("cross-view merge")
        group.add_argument("--merge", nargs="+", help=f"Conditions (default {' '.join(DEFAULT_SETTINGS['merge'])})")
        group.add_argument("--ref", dest="reference_view",
                           help=f"Reference view (default {DEFAULT_SETTINGS['reference_view']})")
        group.add_argument("--camera", choices=("on", "off"),
                           help=f"Give camera positions (default {DEFAULT_SETTINGS['camera']})")
    if existing:
        parser.add_argument_group("existing experiment").add_argument(
            "--experiment", help="Folder name in outputs/experiments/; its stored settings are used")


def start_from_arguments(args, stages, steps, data=None, *, root=EXPERIMENTS, processed=PROCESSED):
    values = {key: getattr(args, key, None) for key in
              ("models", "name", "scenes", "reuse", "think", "camera", "reference_view", "merge", "object_list", "time")}
    data = data or args.data
    if not data and args.reuse:
        data = load_experiment(args.reuse[0], root)["data"]["name"]
    if not data:
        raise ValueError("--data is required (a folder in outputs/processed/, made by scene_graph.m2_process)")
    return start_experiment(stages, data, steps=steps, root=root, processed_root=processed, **values)


def _change_merge_settings(manifest, args, steps, root):
    """--merge, --ref and --camera may still be chosen while the experiment has no s05 output."""
    given = _given(args, MERGE_SETTINGS)
    if not given:
        return
    if any(stage_dir(manifest["name"], scene, "s05", root).exists() for scene in manifest["scenes"]):
        raise ValueError(f"{_flag(given[0])}: {manifest['name']} already has its s05 settings; "
                         f"make a new experiment with --reuse {manifest['name']}")
    settings = dict(manifest["settings"], **{key: getattr(args, key) for key in given})
    steps["s05"].check(settings)
    manifest["settings"] = settings
    save_experiment(manifest, root)


def experiment_command(parser, argv, stages, steps, *, required=None, path_only=(), work=None, options=None,
                       root=EXPERIMENTS, processed=PROCESSED, model_loader=None):
    """required, path_only, work(args): the path mode (None: no path mode); options(args): stage -> extra
    arguments of its step. Names shared by the new-experiment and path modes may be in both."""
    args = parse_args(parser, argv)
    paths = [n for n in (*(required or ()), *path_only, "output_dir") if n not in (*MODEL_SETTINGS, *MERGE_SETTINGS)]
    if args.experiment or args.data or args.reuse:
        mode = "--experiment" if args.experiment else "a new experiment"
        _refuse(parser, args, paths, f"belongs to the path mode; it cannot be combined with {mode}")
        if args.experiment:
            _refuse(parser, args, (*EXPERIMENT_NEW, *MODEL_SETTINGS),
                    "is fixed when an experiment is made; leave it out with --experiment")
            if "s05" not in stages:
                _refuse(parser, args, MERGE_SETTINGS, "is only used by s05")
        try:
            if args.experiment:
                manifest = load_experiment(args.experiment, root)
                _change_merge_settings(manifest, args, steps, root)
            else:
                manifest = start_from_arguments(args, stages, steps, root=root, processed=processed)
        except ERRORS as exc:
            print(f"Cannot start: {exc}", file=sys.stderr)
            return 1
        print(f"Experiment: {manifest['name']}")
        return EXIT_CODES[run_experiment(manifest, steps, stages, scenes=args.scenes if args.experiment else None,
                                         options=options(args) if options else None, root=root,
                                         processed_root=processed, model_loader=model_loader)]
    if work is None:
        parser.error("give --data <processed folder> (new experiment) or --experiment <experiment>")
    _refuse(parser, args, ("name", "time", "scenes"), "cannot be combined with the path arguments")
    _require_paths(parser, args, required, "give --data <processed folder>, --experiment <experiment>")
    return run_paths(stages[0], lambda: work(args))


def path_models(args, model_loader=None):
    """[(label, model, think)] for the path mode, each --models value on its own."""
    if model_loader is None:
        from scene_graph.models import load_model as model_loader
    configs = [read_model_config(m, setting(args, "think")) for m in args.models]
    labels = [c["label"] for c in configs]
    if len(set(labels)) != len(labels):
        raise ValueError(f"Models must have different names: {', '.join(labels)}")
    return [(c["label"], model_loader(c["settings"]), c["think"]) for c in configs]


def setting(args, name):
    """A path-mode setting, or its default."""
    value = getattr(args, name)
    return DEFAULT_SETTINGS[name] if value is None else value


def labelled_path(text):
    """'name=folder' -> (name, folder); 'folder' -> (None, folder)."""
    label, equals, folder = str(text).partition("=")
    if equals and label and folder and "/" not in label and "\\" not in label:
        return label, Path(folder)
    return None, Path(text)


__all__ = ["add_experiment_arguments", "add_processing_arguments", "experiment_command", "labelled_path",
           "merge_conditions", "new_parser", "path_models", "processing_command", "run_paths", "setting",
           "start_from_arguments"]
