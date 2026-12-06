"""Run one stage inside an existing experiment (each stage's own command uses this).

The experiment folder must already exist (made by python3 -m scene_graph.run); its stored
settings are used, outputs that exist are skipped, and run_summary.md is rebuilt afterwards.
"""

import sys

from scene_graph.core.experiment import load_experiment, save_experiment
from scene_graph.core.storage import EXPERIMENTS, taiwan_now
from scene_graph.models import ModelError
from scene_graph.run.stages import RunContext, SCENE_STAGES, s08_report
from scene_graph.run.summary import write_summary


def add_arguments(parser):
    parser.add_argument("--experiment", required=True, help="Experiment folder name under outputs/experiments/")
    parser.add_argument("--scene", nargs="+", help="Default: every scene of the experiment")


def run_single(stage, experiment, scenes=None, root=EXPERIMENTS, **options):
    try:
        manifest = load_experiment(experiment, root)
        ctx = RunContext(manifest, root)
        run = dict(started_at=taiwan_now().isoformat(), stages=[stage], single_stage=True, results={}, error=None)
        if stage == "s08":
            results = s08_report(ctx)
        else:
            results = []
            for scene in scenes or manifest["scenes"]:
                if scene not in manifest["scenes"]:
                    raise ValueError(f"{scene} is not a scene of {experiment}")
                results += SCENE_STAGES[stage](ctx, scene, **options)
    except (OSError, ValueError, KeyError, ModelError) as exc:
        print(f"{stage} failed: {exc}", file=sys.stderr)
        return 1
    for label, result in results:
        print(f"{stage} {label}: {result}")
    run.update(results={stage: dict(results)}, finished_at=taiwan_now().isoformat())
    manifest.setdefault("runs", []).append(run)
    save_experiment(manifest, root)
    print(f"Summary: {write_summary(manifest, root)}")
    return 2 if any(r == "needs_review" for _, r in results) else 0
