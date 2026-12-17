"""Experiments with several model settings: folders, snapshots, failures, reuse, the shared scoring scope."""

import contextlib
import csv
import io
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest

from scene_fixture import FakeModel, write_model_config, write_raw_scene

from scene_graph.core import experiment, storage
from scene_graph.core.manifest import read_manifest
from scene_graph.core.model_configs import model_entries, read_model_config
from scene_graph.core.storage import read_json
from scene_graph.core.summary import _status_text
from scene_graph.core.usage_log import UsageLog
from scene_graph.m2_process.__main__ import main as process
from scene_graph.m3_generate.__main__ import main as generate
from scene_graph.m3_generate.s04_describe.__main__ import main as s04
from scene_graph.m3_generate.s05_merge.__main__ import main as s05
from scene_graph.m4_evaluate.__main__ import main as evaluate
from scene_graph.m4_evaluate.s06_score.__main__ import main as s06
from scene_graph.m4_evaluate.s08_report.__main__ import main as s08
from scene_graph.run.__main__ import main as run


class StageNameTests(unittest.TestCase):
    def test_stage_kinds(self):
        cases = {"full": ["s00", "s01", "s02", "s03", "s04", "s05", "s06", "s08"], "s05": ["s05"],
                 "s04_to_08": ["s04", "s05", "s06", "s08"], "s04_06": ["s04", "s06"], "s04_05": ["s04", "s05"]}
        for kind, stages in cases.items():
            with self.subTest(kind=kind):
                self.assertEqual(experiment.parse_stages(kind), stages)
        self.assertEqual(experiment.stage_kind(["s04", "s05", "s06", "s08"]), "s04_to_08")
        self.assertEqual(experiment.stage_kind(["s06", "s08"]), "s06_08")
        self.assertEqual(experiment.stage_kind(["s04", "s06", "s08"]), "s04_06_08")
        for bad in ("s09", "s05_04", "s04_to_04", "all", "s04_05_05", "s07", "s06_07"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                experiment.parse_stages(bad)

    def test_merge_conditions(self):
        self.assertEqual(experiment.merge_conditions(["text_basic:2,3", "image_direct:4"]),
                         [("text_basic", 2), ("text_basic", 3), ("image_direct", 4)])
        for bad in ("text_basic", "text_basic:", "text_basic:two"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                experiment.merge_conditions([bad])


class ModelConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_think_of_the_config_wins(self):
        on, plain = write_model_config(self.root, "a", think="on"), write_model_config(self.root, "b")
        self.assertEqual([read_model_config(p, "off")["think"] for p in (on, plain)], ["on", "off"])
        self.assertNotIn("think", read_model_config(on)["settings"])
        (self.root / "c.yaml").write_text("provider: fake\nname: x\nthink: off\n")  # YAML reads this as false
        self.assertEqual(read_model_config(self.root / "c.yaml", "on")["think"], "off")
        (self.root / "d.yaml").write_text("provider: fake\nname: x\nthink: maybe\n")
        with self.assertRaises(ValueError):
            read_model_config(self.root / "d.yaml")

    def test_names(self):
        a, b = write_model_config(self.root, "a"), write_model_config(self.root, "b")
        models, configs = model_entries([a, dict(config=b, describer=a), dict(config=b, name="b_again")])
        self.assertEqual([(m["name"], m["config"], m["describer"]) for m in models],
                         [("a", "a", "a"), ("a__b", "b", "a"), ("b_again", "b", "b")])
        self.assertEqual(sorted(configs), ["a", "b"])
        other = write_model_config(self.root / "sub", "a", options={"seed": 2})
        for items in ([a, a], [a, other], [dict(describer=a)], [dict(config=a, think="on")], ["no_such_model"]):
            with self.subTest(items=items), self.assertRaises(ValueError):
                model_entries(items)

    def test_the_twelve_s04_settings_have_their_own_think(self):
        for path in (storage.ROOT / "configs/models/s04_settings").glob("*.yaml"):
            with self.subTest(path=path.name):
                wanted = "off" if "greedy" in path.stem else "on"
                self.assertEqual(read_model_config(path.stem, "auto")["think"], wanted)


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.tmp.name)
        write_raw_scene(cls.base / "scenes/Tiny/shot")
        models = cls.base / "models"
        # two settings of one model (seed, reasoning), one that misses the mug, one that cannot be reached
        cls.a = write_model_config(models, "seed_1", think="on", options={"seed": 1})
        cls.b = write_model_config(models, "seed_2", think="off", options={"seed": 2})
        cls.blind = write_model_config(models, "no_mug", options={"drop": "mug"})
        cls.down = str(models / "unreachable.yaml")
        Path(cls.down).write_text(json.dumps(dict(provider="fake", name="down")), encoding="utf-8")
        cls.root, cls.processed = cls.base / "experiments", cls.base / "processed"
        for rules in ("default", "legacy"):
            cls.call(process, ["--scenes", "Tiny", "--rules", rules, "--time", "261211_1000"], processed=cls.processed,
                     scenes_root=cls.base / "scenes")
        cls.data = ["--data", "261211_1000-Tiny-default"]
        cls.merge = ["--merge", "text_basic:2,3", "image_direct:3"]
        cls.full = cls.go(run, ["--stages", "s04_to_08", *cls.data, "--models", cls.a, cls.b, cls.blind, *cls.merge,
                                "--time", "261211_1100", "--name", "compare"])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @staticmethod
    def call(command, argv, **places):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as errors:
            try:
                code = command([str(a) for a in argv], **places)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue() + errors.getvalue()

    @classmethod
    def go(cls, command, argv, loader=None):
        """Run a command and return (exit code, printed text, manifest or None)."""
        cls.loaded = []

        def fake(settings):
            cls.loaded.append(FakeModel(settings))
            return cls.loaded[-1]
        code, text = cls.call(command, argv, root=cls.root, processed=cls.processed, model_loader=loader or fake)
        name = next((line.split(": ", 1)[1] for line in text.splitlines() if line.startswith("Experiment: ")), None)
        return code, text, experiment.load_experiment(Path(name).name, cls.root) if name else None

    def usage(self, manifest):
        return UsageLog(storage.usage_log_path(manifest["name"], self.root)).read()

    def scene(self, manifest):
        return storage.run_scene_dir(manifest["name"], "Tiny", self.root)

    def report(self, manifest, name="comparison.csv"):
        path = sorted(storage.report_dir(manifest["name"], self.root).glob(f"*/{name}"))[-1]
        with path.open(encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    # one experiment, several settings

    def test_folders_manifest_and_settings_copies(self):
        code, text, manifest = self.full
        self.assertEqual(code, 0, text)
        self.assertEqual(manifest["name"], "261211_1100-s04_to_08-compare")
        self.assertEqual([m["name"] for m in manifest["models"]], ["seed_1", "seed_2", "no_mug"])
        self.assertEqual(manifest["model_configs"]["seed_2"]["settings"]["options"], {"seed": 2})
        self.assertEqual(manifest["data"]["name"], "261211_1000-Tiny-default")
        scene = self.scene(manifest)
        self.assertEqual(sorted(p.name for p in scene.iterdir()), ["04_describe", "05_merge", "06_score"])
        for part in ("04_describe/seed_1/order3/graph.json", "04_describe/seed_2/order3/graph.json",
                     "05_merge/text_basic/seed_2/camera-on/n3_ref-order1/graph.json",
                     "05_merge/image_direct/no_mug/camera-on/n3_ref-order1/graph.json",
                     "06_score/single_view/describe/seed_1/camera-off/n1_ref-order2/score.json",
                     "06_score/full/text_basic/seed_2/camera-on/n2_ref-order1/score.json"):
            self.assertTrue((scene / part).is_file(), part)
        self.assertEqual(read_json(scene / "04_describe/seed_2/order1/graph.json")["model"], "seed_2")

    def test_data_with_the_older_view_names_still_works(self):
        """Data prepared before the rename calls the ordered views v1, v2, ...; it is read, merged and scored as it is."""
        older = self.processed / "261210_0900-Tiny-default"
        shutil.copytree(self.processed / "261211_1000-Tiny-default", older)
        for path in sorted(p for p in older.rglob("*.json")):
            text = re.sub(r"\border([1-8])\b", r"v\1", path.read_text(encoding="utf-8"))
            text = re.sub(r"\border([1-8])(?=_r)", r"v\1", text).replace("261211_1000-", "261210_0900-")
            path.write_text(text, encoding="utf-8")
            path.rename(path.with_name(re.sub(r"^order([1-8])\.json$", r"v\1.json", path.name)))
        code, text, manifest = self.go(run, ["--stages", "s04_to_08", "--data", older.name, "--models", self.a,
                                             "--merge", "text_basic:2", "--name", "older"])
        self.assertEqual(code, 0, text)
        self.assertEqual(manifest["settings"]["reference_view"], "v1")
        scene = self.scene(manifest)
        for part in ("04_describe/seed_1/v3/graph.json", "05_merge/text_basic/seed_1/camera-on/n2_ref-v1/graph.json",
                     "06_score/single_view/describe/seed_1/camera-off/n1_ref-v3/score.json",
                     "06_score/full/text_basic/seed_1/camera-on/n2_ref-v1/score.json"):
            self.assertTrue((scene / part).is_file(), part)
        new = self.report(self.full[2])
        for row in self.report(manifest):
            same = next(r for r in new if all(r[k] == row[k] for k in ("step", "method", "n", "model")))
            self.assertEqual(row["object_f1"], same["object_f1"])

    def test_reasoning_follows_each_setting(self):
        manifest = self.full[2]
        think = {label: read_manifest(self.scene(manifest) / f"04_describe/{label}/order1")["settings"]["think"]
                 for label in ("seed_1", "seed_2", "no_mug")}
        self.assertEqual(think, dict(seed_1="on", seed_2="off", no_mug="on"))

    def test_models_run_one_after_another_and_costs_stay_apart(self):
        manifest = self.full[2]
        records = self.usage(manifest)
        labels = [r["model"]["label"] for r in records]
        self.assertEqual(labels, sorted(labels, key=["seed_1", "seed_2", "no_mug"].index))
        self.assertEqual(len(records), 3 * (3 * 2 + 2 * 2 + 1))
        for row in self.report(manifest, "summary.csv"):
            calls = dict(describe=2, image_direct=1, text_basic=2 * int(row["n"]) + 2)[row["method"]]
            self.assertEqual(int(row["calls"]), calls, row)

    def test_scoring_scope_is_shared_by_all_models(self):
        manifest = self.full[2]
        rows = {r["model"]: r for r in self.report(manifest) if r["step"] == "single_view"}
        self.assertEqual(set(rows), {"seed_1", "seed_2", "no_mug"})
        self.assertEqual((rows["seed_1"]["image_left_of_f1"], rows["seed_1"]["built"]), ("1.0", "3"))
        # no_mug never mentions apple and mug, but other models do: a miss, not an empty denominator
        score = read_json(self.scene(manifest) / "06_score/single_view/describe/no_mug/camera-off/n1_ref-order1/score.json")
        left = score["relations"]["confirmed"]["image_left_of"]
        self.assertEqual((left["hits"], left["false_negatives"], left["recall"]), (0, 1, 0.0))
        settings = read_manifest(self.scene(manifest) / "06_score/single_view/describe/no_mug/camera-off/n1_ref-order1")["settings"]
        self.assertEqual(settings["models"], ["no_mug", "seed_1", "seed_2"])

    def test_comparison_is_in_the_run_summary(self):
        text = (storage.experiment_dir(self.full[2]["name"], self.root) / "run_summary.md").read_text(encoding="utf-8")
        for part in ("## 模型設定", "`seed_2` | fake-vlm | 相同 | off | seed=2 | 3/3 | 3/3", "## 模型設定比較",
                     "| 模型設定 | 成功視角 | 物件 F1 | on F1 | inside F1 | 左右 F1 | 遠近 F1 |", "| no_mug | 3/3 |"):
            self.assertIn(part, text)
        self.assertNotIn("平均 F1", text)

    def test_waiting_reviews_stay_in_the_overall_status(self):
        scores = {"s06": [dict(status="needs_review"), dict(status="complete")], "s08": [dict(status="complete")]}
        self.assertEqual(_status_text(dict(status="complete"), scores), "完成；1 份評分待核對")
        self.assertEqual(_status_text(dict(status="complete"), {"s06": []}), "完成")
        self.assertEqual(_status_text(dict(status="failed"), scores), "失敗")

    # problems before the folder is made

    def test_wrong_settings_make_no_folder(self):
        before = set(self.root.iterdir())
        for argv, words in (([*self.data], "--models is required"),
                            ([*self.data, "--models", self.a, self.a], "different names"),
                            ([*self.data, "--models", "nope"], "No model config"),
                            (["--data", "nope", "--models", self.a], "No processed data"),
                            ([*self.data, "--models", self.a, "--scenes", "Other"], "Not in the processed data"),
                            ([*self.data, "--models", self.a, "--merge", "magic:2"], "Unknown merge 'magic'"),
                            ([*self.data, "--models", self.a, "--merge", "image_direct:7"], ""),
                            ([*self.data, "--models", self.a, "--ref", "order3", "--merge", "image_direct:2"], "reference view")):
            with self.subTest(argv=argv):
                code, text, _ = self.go(generate, argv)
                self.assertEqual(code, 1)
                self.assertIn(words, text)
        code, text, _ = self.go(s05, [*self.data, "--models", self.a, "--merge", "text_basic:2"])
        self.assertEqual(code, 1)
        self.assertIn("Missing s04 descriptions of seed_1", text)
        self.assertEqual(set(self.root.iterdir()), before)

    def test_old_experiments_are_refused_with_a_reason(self):
        folder = self.root / "261204_0023-full--capture-x"
        storage.write_json(folder / "manifest.json", dict(schema="experiment/v1", name=folder.name))
        try:
            code, text, _ = self.go(run, ["--resume", folder.name])
            self.assertEqual(code, 1)
            self.assertIn("older version", text)
        finally:
            shutil.rmtree(folder)

    # failures and continuing

    def test_unreachable_model_does_not_stop_the_others(self):
        code, text, manifest = self.go(run, ["--stages", "s04_06_08", *self.data, "--models", self.down, self.a,
                                             "--time", "261211_1200"])
        self.assertEqual(code, 1)
        self.assertEqual(list(manifest["runs"][0]["failed_models"]), ["unreachable"])
        scene = self.scene(manifest)
        self.assertTrue((scene / "04_describe/seed_1/order3/graph.json").is_file())
        self.assertFalse((scene / "06_score").exists())  # never scored with a model missing
        self.assertIn("Not scored: 3 predictions are missing", text)
        # the model works again: only its own work is done, then everything is scored. The stored copy of the
        # settings is used, not the file
        Path(self.down).rename(self.down + ".gone")
        try:
            def works(settings):
                return FakeModel(dict(settings, name="fake-vlm"))
            code, text, manifest = self.go(run, ["--resume", manifest["name"]], loader=works)
        finally:
            Path(self.down + ".gone").rename(self.down)
        self.assertEqual(code, 0, text)
        self.assertEqual(len(manifest["runs"]), 2)
        self.assertEqual({k: v for k, v in manifest["runs"][1]["results"]["s04"].items() if "seed_1" in k},
                         {f"Tiny seed_1 {v}": "skipped" for v in ("order1", "order2", "order3")})
        self.assertEqual(len(self.usage(manifest)), 2 * 3 * 2)
        self.assertTrue((scene / "06_score/full").is_dir())

    def test_resume_of_a_finished_experiment_needs_no_model(self):
        _, _, manifest = self.go(s04, [*self.data, "--models", self.a, "--time", "261211_1230"])
        code, text, _ = self.go(s04, ["--experiment", manifest["name"]],
                                loader=lambda settings: FakeModel(dict(settings, name="down")))
        self.assertEqual((code, text.count("skipped")), (0, 3), text)

    # one stage after another

    def test_stages_called_one_by_one(self):
        code, _, manifest = self.go(s04, [*self.data, "--models", self.a, self.b, "--name", "steps",
                                          "--time", "261211_1300"])
        name = manifest["name"]
        self.assertEqual((code, name), (0, "261211_1300-s04-steps"))
        code, text, _ = self.go(s05, ["--experiment", name, "--merge", "text_basic:2"])
        self.assertEqual(code, 0, text)
        code, text, _ = self.go(s05, ["--experiment", name, "--merge", "image_direct:2"])
        self.assertEqual(code, 1)  # its conditions are fixed once s05 ran
        self.assertIn("already has its s05 settings", text)
        self.assertEqual(self.go(s06, ["--experiment", name])[0], 0)
        self.assertEqual(self.go(s08, ["--experiment", name])[0], 0)
        self.assertEqual(self.go(s08, ["--experiment", name])[0], 0)  # a second report, the first one stays
        manifest = experiment.load_experiment(name, self.root)
        self.assertEqual(manifest["stages"], ["s04", "s05", "s06", "s08"])
        self.assertEqual(len(list(storage.report_dir(name, self.root).iterdir())), 2)
        for argv in (["--experiment", name, "--models", self.a], ["--experiment", name, "--data", "x"]):
            with self.subTest(argv=argv):
                self.assertEqual(self.go(s04, argv)[0], 1)

    def test_predictions_added_after_scoring_are_not_left_out_silently(self):
        _, _, manifest = self.go(s04, [*self.data, "--models", self.a, "--time", "261211_1330"])
        self.assertEqual(self.go(s06, ["--experiment", manifest["name"]])[0], 0)
        self.assertEqual(self.go(s05, ["--experiment", manifest["name"], "--merge", "image_direct:2"])[0], 0)
        code, text, _ = self.go(s06, ["--experiment", manifest["name"]])
        self.assertEqual(code, 1)
        self.assertIn("was scored without", text)

    # describer of another model, YAML files

    def test_config_file_with_a_shared_describer(self):
        path = self.base / "shared.yaml"
        path.write_text(json.dumps(dict(stages="s04_05", data="261211_1000-Tiny-default", time="261211_1400",
                                        models=[self.a, dict(config=self.b, describer=self.a)],
                                        merge=["text_basic:2"])), encoding="utf-8")
        code, text, manifest = self.go(run, ["--config", str(path), "--name", "shared"])
        self.assertEqual(code, 0, text)
        self.assertEqual(manifest["name"], "261211_1400-s04_05-shared")
        scene = self.scene(manifest)
        self.assertEqual([p.name for p in (scene / "04_describe").iterdir()], ["seed_1"])  # described once
        self.assertEqual(len(self.usage(manifest)), 3 * 2 + 2 * 2)
        self.assertEqual(self.go(evaluate, ["--experiment", manifest["name"]])[0], 0)
        rows = {r["model"]: r for r in self.report(manifest, "summary.csv") if r["method"] == "text_basic"}
        self.assertEqual(rows["seed_1__seed_2"]["calls"], str(2 * 2 + 2))  # with the descriptions of seed_1

    # reuse

    def test_adding_a_model_with_reuse(self):
        _, _, first = self.go(s04, [*self.data, "--models", self.a, "--time", "261211_1500"])
        code, text, joined = self.go(run, ["--stages", "s04_06_08", "--reuse", first["name"], "--models", self.a,
                                           self.blind, "--time", "261211_1501"])
        self.assertEqual(code, 0, text)
        self.assertEqual(joined["reused"], [dict(stage="s04", source=first["name"], models=["seed_1"], folders=3)])
        usage = self.usage(joined)
        self.assertEqual({r["model"]["label"] for r in usage if r.get("reused_from")}, {"seed_1"})
        self.assertEqual(len([r for r in usage if not r.get("reused_from")]), 3 * 2)  # only no_mug was asked
        text = (storage.experiment_dir(joined["name"], self.root) / "run_summary.md").read_text(encoding="utf-8")
        self.assertIn(f"沿用 `{first['name']}`（seed_1）", text)

    def test_scoring_several_experiments_together(self):
        names = []
        for time, model in (("261211_1600", self.a), ("261211_1601", self.blind)):
            names.append(self.go(s04, [*self.data, "--models", model, "--time", time])[2]["name"])
        code, text, joined = self.go(evaluate, ["--reuse", *names, "--time", "261211_1602"])
        self.assertEqual(code, 0, text)
        self.assertEqual([m["name"] for m in joined["models"]], ["seed_1", "no_mug"])
        self.assertEqual(len(self.report(joined, "summary.csv")), 2 * (3 + 1))
        # the same predictions against the truth of other rules: same photos, so this is allowed
        code, text, other = self.go(s06, ["--reuse", *names, "--data", "261211_1000-Tiny-legacy",
                                          "--time", "261211_1603"])
        self.assertEqual(code, 0, text)
        self.assertEqual(other["data"]["rules"], "legacy")

    def test_report_alone_copies_the_scores(self):
        code, text, manifest = self.go(s08, ["--reuse", self.full[2]["name"], "--time", "261211_1700"])
        self.assertEqual(code, 0, text)
        self.assertEqual(self.report(manifest), self.report(self.full[2]))

    def test_reuse_is_refused_when_something_differs(self):
        _, _, first = self.go(s04, [*self.data, "--models", self.a, "--time", "261211_1800"])
        changed = write_model_config(self.base / "changed", "seed_1", think="on", options={"seed": 9})
        merge = ["--reuse", first["name"], "--merge", "text_basic:2", "--time", "261211_1801"]
        for argv, words in (([*merge, "--models", changed], "other settings for seed_1"),
                            ([*merge, "--object-list", "off"], "--object-list")):
            with self.subTest(words=words):
                code, text, _ = self.go(s05, argv)
                self.assertEqual(code, 1)
                self.assertIn(words, text)
        # other prompts: the stored prompt version no longer fits
        path = self.scene(first) / "04_describe/seed_1/order2/manifest.json"
        manifest = read_json(path)
        manifest["settings"]["prompt_version"] = "00000000"
        storage.write_json(path, manifest)
        code, text, _ = self.go(s05, merge)
        self.assertEqual(code, 1)
        self.assertIn("another prompt version", text)
        self.assertFalse(any(self.root.glob("261211_1801*")))

    def test_uneven_experiments_are_not_scored_together(self):
        _, _, merged = self.go(generate, [*self.data, "--models", self.a, "--merge", "image_direct:2",
                                          "--time", "261211_1900"])
        _, _, single = self.go(s04, [*self.data, "--models", self.blind, "--time", "261211_1901"])
        code, text, _ = self.go(s06, ["--reuse", merged["name"], single["name"]])
        self.assertEqual(code, 1)
        self.assertIn("no_mug has no s05", text)

    def test_changed_processed_data_is_noticed(self):
        copy = self.base / "processed_copy"
        shutil.copytree(self.processed, copy)
        _, text = self.call(s04, [*self.data, "--models", self.a, "--time", "261211_2000"], root=self.base / "e2",
                            processed=copy, model_loader=FakeModel)
        (copy / "261211_1000-Tiny-default/Tiny/03_ground_truth/manifest.json").write_text("{}")
        code, text = self.call(s06, ["--experiment", "261211_2000-s04"], root=self.base / "e2", processed=copy)
        self.assertEqual(code, 1)
        self.assertIn("changed after", text)

    # everything with one command

    def test_full_run_makes_data_and_experiment(self):
        places = dict(root=self.base / "full_e", processed=self.base / "full_p", scenes_root=self.base / "scenes",
                      model_loader=FakeModel)
        argv = ["--stages", "full", "--scenes", "Tiny", "--models", self.a, "--merge", "image_direct:2",
                "--time", "261211_2100"]
        code, text = self.call(run, argv, **places)
        self.assertEqual(code, 0, text)
        self.assertTrue((places["root"] / "261211_2100-s04_to_08/08_report").is_dir())
        self.assertTrue((places["processed"] / "261211_2100-Tiny-default/Tiny/03_ground_truth").is_dir())
        # the review task of the legacy truth is reported by the whole run
        code, text = self.call(run, [*argv[:-1], "261211_2101", "--rules", "legacy"], **places)
        self.assertEqual(code, 2, text)
        code, text = self.call(run, ["--stages", "full", "--scenes", "Tiny", "--models", "nope"], **places)
        self.assertEqual((code, len(list(places["processed"].iterdir()))), (1, 2))


if __name__ == "__main__":
    unittest.main()
