"""Run stages in order: inside a processed folder (s01 to s03) or inside an experiment (s04 to s08).

Every stage package defines a Step in its stage.py. The commands (a stage, a module or scene_graph.run) pass
the steps they know, so this file imports no stage.

Generation goes model by model: all stages and scenes of one model, then the next, so a local server loads
each model once. A model that cannot be reached fails alone; the others still run, but nothing is scored
until every prediction exists, because all models share one scoring scope.
"""

from dataclasses import dataclass

from scene_graph.core.experiment import (GENERATE_STAGES, RunContext, check_data, missing_predictions,
                                         save_experiment)
from scene_graph.core.processed import ProcessingContext, save_processed, scene_names
from scene_graph.core.storage import EXPERIMENTS, PROCESSED, experiment_dir, processed_dir, taiwan_now

ERRORS = (OSError, ValueError, KeyError)


@dataclass(frozen=True)
class Step:
    """run returns [(label, status)]; status is complete, needs_review, failed (a build failure, results
    still written) or skipped (output already there).

    per: how run is called
        scene       run(ctx, scene)
        describer   run(ctx, scene, config label), once per model that describes photos
        model       run(ctx, scene, model entry)
        experiment  run(ctx)
    """
    stage: str
    run: object
    per: str = "scene"
    check: object = None    # check(settings): raises ValueError before an experiment folder is made
    needs: object = None    # needs(settings) -> earlier stages whose outputs are read
    version: object = None  # version(method) -> prompt version, to tell whether an output can be reused


def _report(results, stage, found, out):
    results.setdefault(stage, {}).update(dict(found))
    for label, status in found:
        out(f"{stage} {label}: {status}")


def _status(results):
    """needs_review when some result has review tasks; build failures of model answers do not change it."""
    return "needs_review" if any(s == "needs_review" for r in results.values() for s in r.values()) else "complete"


def _finish(manifest, run, status, save, root):
    run["finished_at"] = taiwan_now().isoformat()
    manifest.setdefault("runs", []).append(run)
    manifest["status"] = status
    save(manifest, root)


def run_processing(manifest, steps, stages, *, scenes=None, root=PROCESSED, out=print):
    """Run s01, s02 or s03 for the scenes of a processed folder; return complete, needs_review or failed."""
    ctx = ProcessingContext(manifest, root)
    run = dict(started_at=taiwan_now().isoformat(), stages=list(stages), results={}, error=None)
    status = "failed"
    try:
        known = scene_names(manifest)
        unknown = [s for s in scenes or () if s not in known]
        if unknown:
            raise ValueError(f"Not in {manifest['name']}: {', '.join(unknown)}")
        for stage in stages:
            for scene in scenes or known:
                _report(run["results"], stage, steps[stage].run(ctx, scene), out)
        status = _status(run["results"])
    except ERRORS as exc:
        run["error"] = f"{type(exc).__name__}: {exc}"
        out(f"Stopped: {exc}")
    finally:
        _finish(manifest, run, status, save_processed, root)
        out(f"Status: {status}\nProcessed data: {processed_dir(manifest['name'], root).resolve()}")
    return status


def run_experiment(manifest, steps, stages=None, *, scenes=None, options=None, root=EXPERIMENTS,
                   processed_root=PROCESSED, model_loader=None, out=print):
    """Run stages of an experiment; return complete, needs_review or failed. Finished outputs are skipped.

    options: stage -> extra arguments of its step (views for s04).
    """
    from scene_graph.core.summary import write_summary
    from scene_graph.models import ModelError

    ctx = RunContext(manifest, root, processed_root, model_loader)
    stages, options = list(stages or manifest["stages"]), options or {}
    run = dict(started_at=taiwan_now().isoformat(), stages=stages, results={}, failed_models={}, error=None)
    results, status = run["results"], "failed"
    try:
        unknown = [s for s in scenes or () if s not in manifest["scenes"]]
        if unknown:
            raise ValueError(f"Not a scene of {manifest['name']}: {', '.join(unknown)}")
        check_data(ctx)
        manifest["stages"] = sorted(set(manifest["stages"]) | set(stages))
        chosen, done = scenes or manifest["scenes"], set()
        for model in manifest["models"]:
            try:
                for stage in [s for s in stages if s in GENERATE_STAGES]:
                    step = steps[stage]
                    target = model["describer"] if step.per == "describer" else model
                    key = (stage, model["describer"] if step.per == "describer" else model["name"])
                    if key in done:
                        continue
                    for scene in chosen:
                        _report(results, stage, step.run(ctx, scene, target, **options.get(stage, {})), out)
                    done.add(key)
            except ModelError as exc:
                run["failed_models"][model["name"]] = str(exc)
                out(f"{model['name']} stopped: {exc}")
        evaluate = [s for s in stages if s not in GENERATE_STAGES]
        if evaluate:
            missing = missing_predictions(ctx)
            if missing:
                raise ValueError(f"Not scored: {len(missing)} predictions are missing ({', '.join(missing[:3])}"
                                 f"{', ...' if len(missing) > 3 else ''}). Finish them with --resume first")
            for stage in evaluate:
                if steps[stage].per == "experiment":
                    _report(results, stage, steps[stage].run(ctx), out)
                else:
                    for scene in chosen:
                        _report(results, stage, steps[stage].run(ctx, scene), out)
        status = "failed" if run["failed_models"] else _status(results)
    except (*ERRORS, ModelError) as exc:
        run["error"] = f"{type(exc).__name__}: {exc}"
        out(f"Stopped: {exc}")
    finally:
        _finish(manifest, run, status, save_experiment, root)
        summary = write_summary(manifest, root)
        out(f"Status: {status}\nExperiment: {experiment_dir(manifest['name'], root).resolve()}\nSummary: {summary}")
    return status


EXIT_CODES = {"complete": 0, "needs_review": 2, "failed": 1}
