"""s05_merge repairs: invalid model answers are fixed by rule instead of being asked again."""

import json
from pathlib import Path
import tempfile
import unittest

from scene_fixture import FakeModel, write_old_capture

from scene_graph.core.usage_log import UsageLog
from scene_graph.models.base import ModelReply
from scene_graph.s01_capture.import_old import import_capture
from scene_graph.s02_view_order.greedy_order import write_view_order
from scene_graph.s03_ground_truth.build import write_truth
from scene_graph.s05_merge.base import check_groups, repair_groups, repair_objects, repair_relations, restrict
from scene_graph.s05_merge.run import run_merge

VIEWS = {"v1_o1": "v1", "v1_o2": "v1", "v1_o3": "v1", "v2_o1": "v2", "v2_o2": "v2", "v2_o3": "v2"}
CATEGORIES = {k: "cabinet" for k in VIEWS} | {"v2_o3": "mug"}


def group(id_, *members, category="cabinet"):
    return dict(id=id_, category=category, members=list(members), evidence="")


class RepairGroupTests(unittest.TestCase):
    def test_split_same_view_members_in_order(self):
        groups, fixes, id_map = repair_groups(
            [group("g1", "v1_o1", "v1_o2", "v2_o1", "v1_o3", "v2_o2"), group("g2", "v2_o3", category="mug")],
            VIEWS, CATEGORIES)
        self.assertEqual([(g["id"], g["members"]) for g in groups],
                         [("g1", ["v1_o1", "v2_o1"]), ("g3", ["v1_o2", "v2_o2"]), ("g4", ["v1_o3"]),
                          ("g2", ["v2_o3"])])
        self.assertEqual(check_groups(groups, VIEWS), [])
        self.assertEqual(id_map, {"g1": "g1", "g2": "g2"})
        self.assertEqual(len(fixes), 1)

    def test_missing_unknown_repeated_and_bad_ids(self):
        groups, fixes, id_map = repair_groups(
            [group("g1", "v1_o1", "x9"), group("g1", "v1_o1", "v2_o1"), group("obj", "v1_o2", category=" "),
             group("g7", "zz")],
            VIEWS, CATEGORIES)
        self.assertEqual(check_groups(groups, VIEWS), [])
        by_member = {m: g for g in groups for m in g["members"]}
        self.assertEqual(by_member["v1_o1"]["id"], "g1")
        self.assertEqual(by_member["v2_o1"]["id"], "g2")      # second "g1" renamed
        self.assertEqual(by_member["v1_o2"]["category"], "cabinet")  # empty category filled
        self.assertEqual(by_member["v2_o3"]["category"], "mug")      # missing id added alone
        self.assertEqual(id_map["g1"], "g1")                   # relations on "g1" stay on the first object
        self.assertNotIn("g7", id_map)                         # emptied object: its relations are dropped
        self.assertTrue(any("missing" in f for f in fixes))

    def test_objects_and_relations(self):
        objects = [dict(id="g1", category="mug", color="", parts="",
                        seen_in=[dict(view="v1", horizontal="left", distance="near"),
                                 dict(view="v1", horizontal="right", distance="far"),
                                 dict(view="v9", horizontal="left", distance="near")]),
                   dict(id="g2", category="", color="", parts="", seen_in=[])]
        fixed, fixes, id_map = repair_objects(objects, {"v1", "v2"})
        self.assertEqual(fixed[0]["seen_in"], [dict(view="v1", horizontal="left", distance="near")])
        self.assertEqual(fixed[1]["category"], "object")
        self.assertEqual(len(fixes), 3)
        relation = dict(relation="on", certainty="confirmed", basis="observed", evidence="", sources=["v1_r1", "zz"])
        relations, fixes = repair_relations(
            [dict(relation, source="g1", target="g2"), dict(relation, source="g1", target="g9"),
             dict(relation, source="g2", target="g2"), dict(relation, source="g2", target="g1", basis="camera_inference")],
            id_map, camera=False, known_sources={"v1_r1"})
        self.assertEqual([(r["source"], r["target"], r["sources"]) for r in relations], [("g1", "g2", ["v1_r1"])])
        self.assertEqual(len(fixes), 4)


class RestrictTests(unittest.TestCase):
    def test_known_ids_become_enums_without_changing_the_original(self):
        from scene_graph.s05_merge.text_basic import RELATION_FORMAT
        item = ("properties", "relations", "items", "properties")
        schema = restrict(RELATION_FORMAT, (item + ("source",), ["g1", "g2", "g1"]), (item + ("sources", "items"), []))
        props = schema["properties"]["relations"]["items"]["properties"]
        self.assertEqual(props["source"], {"enum": ["g1", "g2"]})
        self.assertEqual(props["sources"]["items"], {"type": "string", "maxLength": 0})
        self.assertEqual(RELATION_FORMAT["properties"]["relations"]["items"]["properties"]["source"], {"type": "string"})


class SloppyModel(FakeModel):
    """Puts two v1 objects into one oracle object and forgets one local id."""

    def chat(self, system, prompt, images=(), schema=None, think=False):
        if "These are all the objects visible" not in prompt:
            return super().chat(system, prompt, images, schema, think)
        self.calls.append(dict(prompt=prompt, images=len(images), think=think))
        objects = [dict(id="g1", category="CounterTop", members=["v1_o1", "v2_o1", "v1_o2"]),
                   dict(id="g2", category="Mug", members=["v1_o3"])]
        relations = [dict(relation="on", source="g1", target="g2", certainty="confirmed", basis="observed",
                          evidence="x"),
                     dict(relation="on", source="g2", target="g9", certainty="confirmed", basis="observed",
                          evidence="x")]
        return ModelReply(text=json.dumps(dict(objects=objects, relations=relations)), input_tokens=1,
                          output_tokens=1, raw={"done": True})


class RepairRunTests(unittest.TestCase):
    def test_repaired_answer_is_used_without_retry_and_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            capture = import_capture(write_old_capture(root / "old"), root / "c")
            order = write_view_order(capture, root / "o")
            write_truth(capture, root / "o", root / "t")
            log = UsageLog(root / "usage.jsonl")
            status, graph = run_merge("true_objects", root / "m", scene="Tiny", n=2, reference_view="v1",
                                      inputs=["v1", "v2"], camera=True, model=SloppyModel(), usage_log=log,
                                      capture_dir=capture, order=order, truth_dir=root / "t")
            self.assertEqual(status, "complete")
            records = log.read()
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["status"], "ok")
            self.assertGreater(records[0]["repairs"], 0)
            manifest = json.loads((root / "m/manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["repairs"], records[0]["repairs"])
            self.assertTrue((root / "m/records/oracle_merge_1.repairs.json").is_file())
            self.assertEqual(len(graph["edges"]), 1)
            members = sorted(m for n in graph["nodes"] for m in n["sources"])
            self.assertEqual(len(members), len(set(members)))


if __name__ == "__main__":
    unittest.main()
