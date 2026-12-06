"""Run one stage for one scene inside an experiment folder.

Used by the pipeline runner (python3 -m scene_graph.run) and by each stage's own command.
A stage skips outputs that already exist, so an interrupted experiment can be resumed.
Every function returns a list of (label, status) pairs; status is complete, needs_review,
failed (a build failure, results still written) or skipped (output already there).
"""

from dataclasses import dataclass, field
from pathlib import Path

from scene_graph.core import scene_files
from scene_graph.core.experiment import STAGE_IDS
from scene_graph.core.storage import (CAPTURES, EXPERIMENTS, STAGE_FOLDERS, capture_dir, describe_dir,
                                      ground_truth_dir, merge_dir, new_output_dir, report_dir, run_scene_dir,
                                      stamp, usage_log_path, view_order_dir)
from scene_graph.core.usage_log import UsageLog
from scene_graph.models import load_model

DEFAULT_SETTINGS = dict(model="qwen3_8_27b", describe_model=None, think="on", camera=True, reference_view="v1",
                        merge=["text_basic:2,3,4", "image_direct:4"])


def merge_conditions(specs):
    """['text_basic:2,3,4', 'image_direct:4'] -> [('text_basic', 2), ..., ('image_direct', 4)]."""
    conditions = []
    for spec in specs:
        method, colon, numbers = str(spec).partition(":")
        if not colon or not method:
            raise ValueError(f"Merge condition must look like text_basic:2,3,4: {spec!r}")
        conditions += [(method, int(n)) for n in numbers.split(",")]
    return conditions


@dataclass
class RunContext:
    manifest: dict
    root: Path = EXPERIMENTS
    captures: Path = CAPTURES
    model_loader: object = load_model
    _models: dict = field(default_factory=dict)

    @property
    def name(self):
        return self.manifest["name"]

    @property
    def settings(self):
        return {**DEFAULT_SETTINGS, **self.manifest["settings"]}

    @property
    def log(self):
        return UsageLog(usage_log_path(self.name, self.root))

    def capture(self, scene):
        return capture_dir(self.manifest["capture_batch"], scene, self.captures)

    def model(self, key, prepare=True):
        """key: 'model' (merge model) or 'describe_model' (defaults to the merge model)."""
        config = self.settings[key] or self.settings["model"]
        if config not in self._models:
            self._models[config] = [self.model_loader(config), False]
        model, ready = self._models[config]
        if prepare and not ready:
            model.prepare()
            self._models[config][1] = True
        return model


def s02_view_order(ctx, scene):
    from scene_graph.s02_view_order.greedy_order import write_view_order

    output = view_order_dir(ctx.name, scene, ctx.root)
    if output.exists():
        return [(scene, "skipped")]
    write_view_order(ctx.capture(scene), output)
    return [(scene, "complete")]


def s03_ground_truth(ctx, scene):
    from scene_graph.s03_ground_truth.build import write_truth

    output = ground_truth_dir(ctx.name, scene, ctx.root)
    if output.exists():
        return [(scene, "skipped")]
    _, status = write_truth(ctx.capture(scene), view_order_dir(ctx.name, scene, ctx.root), output)
    return [(scene, status)]


def s04_describe(ctx, scene, views=None):
    from scene_graph.s04_describe.describe import describe_view

    ordered = view_order_dir(ctx.name, scene, ctx.root)
    order = scene_files.load_view_order(ordered)
    results = []
    for view in views or [item["view"] for item in order["views"]]:
        model = ctx.model("describe_model")
        output = describe_dir(ctx.name, scene, model.folder_name, ctx.root) / view
        if output.exists():
            results.append((f"{scene} {view}", "skipped"))
            continue
        status = describe_view(capture_dir=ctx.capture(scene), order_dir=ordered, view=view, model=model,
                               output_dir=output, usage_log=ctx.log, think=ctx.settings["think"])
        results.append((f"{scene} {view}", status))
    return results


def s05_merge(ctx, scene, conditions=None):
    from scene_graph.s05_merge.run import run_merge

    settings = ctx.settings
    order = scene_files.load_view_order(view_order_dir(ctx.name, scene, ctx.root))
    reference, camera = settings["reference_view"], settings["camera"]
    results = []
    for method, n in conditions or merge_conditions(settings["merge"]):
        model = ctx.model("model", prepare=False)
        describer = ctx.model("describe_model", prepare=False)
        part = model.folder_name if describer.name == model.name else f"{describer.folder_name}__{model.folder_name}"
        output = merge_dir(ctx.name, scene, method, part, camera, n, reference, ctx.root)
        label = f"{scene} {method} n={n}"
        if output.exists():
            results.append((label, "skipped"))
            continue
        inputs = scene_files.input_views(order, n)
        if reference not in inputs:
            raise ValueError(f"Reference view {reference} is not among the input views {inputs}")
        status, _ = run_merge(method, output, scene=scene, n=n, reference_view=reference, inputs=inputs,
                              camera=camera, model=ctx.model("model"), think=settings["think"], usage_log=ctx.log,
                              capture_dir=ctx.capture(scene), order=order,
                              describe_dir=describe_dir(ctx.name, scene, describer.folder_name, ctx.root))
        results.append((label, status))
    return results


def prediction_dirs(ctx, scene):
    """single_view: every described view; full: the reference view's description and every merge."""
    folder = run_scene_dir(ctx.name, scene, ctx.root)
    graphs = lambda pattern: sorted(p.parent for p in folder.glob(pattern)
                                    if (p.parent / "manifest.json").is_file())
    described = graphs(f"{STAGE_FOLDERS['s04_describe']}/*/v*/graph.json")
    reference = ctx.settings["reference_view"]
    return dict(single_view=described,
                full=[p for p in described if p.name == reference]
                + graphs(f"{STAGE_FOLDERS['s05_merge']}/**/graph.json"))


def s06_score(ctx, scene):
    from scene_graph.s06_score.score import write_scores

    results = []
    for step, predictions in prediction_dirs(ctx, scene).items():
        output = run_scene_dir(ctx.name, scene, ctx.root) / STAGE_FOLDERS["s06_score"] / step
        if output.exists():
            results.append((f"{scene} {step}", "skipped"))
            continue
        if not predictions:
            continue
        written = write_scores(step, ctx.name, ground_truth_dir(ctx.name, scene, ctx.root), predictions,
                               root=ctx.root)
        status = "needs_review" if any(s == "needs_review" for _, _, s in written) else "complete"
        results.append((f"{scene} {step}", status))
    return results


def s08_report(ctx):
    """One report over every scene of the experiment, in 08_report/<time>/."""
    from scene_graph.core.manifest import build_manifest, write_manifest
    from scene_graph.s08_report.tables import batch_totals, build_rows, load_scores, to_csv, to_markdown

    scores = load_scores(ctx.name, ctx.root)
    if not scores:
        raise ValueError("No score.json found; run s06 first")
    log_path = usage_log_path(ctx.name, ctx.root)
    usage = UsageLog(log_path).read()
    rows = build_rows(scores, usage)
    output = report_dir(ctx.name, ctx.root) / stamp()
    with new_output_dir(output) as folder:
        (folder / "summary.csv").write_text(to_csv(rows), encoding="utf-8")
        (folder / "summary.md").write_text(to_markdown(rows, batch_totals(usage), ctx.name), encoding="utf-8")
        write_manifest(folder, build_manifest(
            "s08_report", outputs=["summary.csv", "summary.md"],
            inputs={"usage.jsonl": log_path} if log_path.is_file() else {},
            settings=dict(score_count=len(scores), scenes=sorted({s["scene"] for s, _ in scores}))))
    return [(output.name, "complete")]


SCENE_STAGES = {"s02": s02_view_order, "s03": s03_ground_truth, "s04": s04_describe, "s05": s05_merge,
                "s06": s06_score}


def run_stage(ctx, stage, scenes=None):
    if stage == "s08":
        return s08_report(ctx)
    if stage not in SCENE_STAGES:
        raise ValueError(f"{STAGE_IDS.get(stage, stage)} cannot run inside an experiment")
    results = []
    for scene in scenes or ctx.manifest["scenes"]:
        results += SCENE_STAGES[stage](ctx, scene)
    return results
