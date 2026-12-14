"""A tiny synthetic raw scene (capture-v2, as downloaded from Colab) and a fake model, so stage tests need no
simulator or Ollama.

Three 20 x 20 views:
- old view_1 sees CounterTop, Apple (left), Mug (right), Cabinet (right)  -> becomes order1
- old view_2 sees CounterTop and Apple                                    -> becomes order3
- old view_3 sees CounterTop, Sink and Plate (the legacy rules know no Sink parent) -> order2
Bowl is never seen, so it is left out of the full truth.
"""

import json
from pathlib import Path
import re

import numpy as np

from scene_graph.models.base import ChatModel, ModelError, ModelReply

SIZE = 20
OBJECTS = [
    dict(objectId="CounterTop|1", objectType="CounterTop", position=dict(x=0, y=0.9, z=1), parentReceptacles=None),
    dict(objectId="Apple|1", objectType="Apple", position=dict(x=-0.3, y=1, z=1), parentReceptacles=["CounterTop|1"]),
    dict(objectId="Mug|1", objectType="Mug", position=dict(x=0.3, y=1, z=1), parentReceptacles=["Cabinet|1"]),
    dict(objectId="Cabinet|1", objectType="Cabinet", position=dict(x=0.5, y=1, z=1.2), parentReceptacles=None),
    dict(objectId="Bowl|1", objectType="Bowl", position=dict(x=0, y=1, z=3), parentReceptacles=["CounterTop|1"]),
    dict(objectId="Sink|1", objectType="Sink", position=dict(x=-1, y=0.9, z=1), parentReceptacles=None),
    dict(objectId="Plate|1", objectType="Plate", position=dict(x=-1, y=1, z=1), parentReceptacles=["Sink|1"]),
]
# rows, columns (end exclusive)
BOXES = {
    1: {"CounterTop|1": (15, 20, 0, 20), "Apple|1": (10, 14, 2, 6), "Mug|1": (10, 14, 12, 16),
        "Cabinet|1": (2, 9, 16, 20)},
    2: {"CounterTop|1": (15, 20, 0, 20), "Apple|1": (10, 14, 10, 14)},
    3: {"CounterTop|1": (15, 20, 0, 20), "Sink|1": (10, 16, 0, 6), "Plate|1": (11, 13, 1, 4)},
}


def write_raw_scene(folder, scene="Tiny", objects=OBJECTS, boxes_by_view=BOXES):
    """A raw scene folder; use scenes/<scene>/<capture time>/ for tests that go through m2_process commands."""
    from PIL import Image

    folder = Path(folder)
    folder.mkdir(parents=True)
    views = []
    for index, boxes in boxes_by_view.items():
        suffix = f"{index:02d}"
        Image.fromarray(np.full((SIZE, SIZE, 3), 40 * index, dtype=np.uint8)).save(folder / f"view_{suffix}.png")
        depth = np.full((SIZE, SIZE), 2.0, dtype=np.float32)
        depth[10:14, 2:6] = 1.5
        np.save(folder / f"depth_{suffix}.npy", depth)
        masks, entries = {}, []
        for k, (object_id, (r0, r1, c0, c1)) in enumerate(boxes.items()):
            mask = np.zeros((SIZE, SIZE), dtype=bool)
            mask[r0:r1, c0:c1] = True
            masks[f"mask_{k:04d}"] = mask
            entries.append(dict(objectId=object_id, key=f"mask_{k:04d}", pixel_count=int(mask.sum())))
        np.savez_compressed(folder / f"instance_masks_{suffix}.npz",
                            object_ids=np.asarray(list(boxes), dtype=np.str_), **masks)
        (folder / f"segmentation_mapping_{suffix}.json").write_text(json.dumps(dict(masks=entries)))
        (folder / f"metadata_{suffix}.json").write_text("{}")
        camera = dict(position=dict(x=0, y=1, z=-2), agent_rotation=dict(x=0, y=0, z=0), camera_horizon=0,
                      vertical_fov=90, horizon_positive="down")
        views.append(dict(view_id=f"view_{index}", image=f"view_{suffix}.png", depth=f"depth_{suffix}.npy",
                          instance_masks=f"instance_masks_{suffix}.npz",
                          segmentation_mapping=f"segmentation_mapping_{suffix}.json",
                          metadata=f"metadata_{suffix}.json", image_width=SIZE, image_height=SIZE, camera=camera))
    (folder / "objects.json").write_text(json.dumps(objects))
    (folder / "views.json").write_text(json.dumps(dict(
        schema_version="capture-v2", capture_complete=True, scene=scene, ai2thor_version="test",
        depth_unit="meter", position_unit="meter", look_at_center_xz=dict(x=0, z=0), views=views)))
    return folder


def write_model_config(folder, label, think=None, **settings):
    """A model config for FakeModel; returns its path. The label is the file name."""
    path = Path(folder) / f"{label}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = dict(provider="fake", name="fake-vlm", **settings)
    path.write_text(json.dumps(dict(data, think=think) if think else data), encoding="utf-8")  # JSON is YAML
    return str(path)


DESCRIPTIONS = {
    "order1": [("apple", "left", "near"), ("mug", "right", "middle"), ("countertop", "center", "middle")],
    "order2": [("sink", "left", "middle"), ("countertop", "center", "middle")],
    "order3": [("apple", "center", "near"), ("countertop", "center", "middle")],
}


def _reply(data):
    return ModelReply(text=json.dumps(data), input_tokens=100, output_tokens=20, raw={"done": True})


class FakeModel(ChatModel):
    """Answers each task from the prompt text. In order3 it also writes a relation to an object id
    that is not in its list (order3_o9), an error the pipeline must keep and score.

    settings: as in a model config. options.drop names a category the model never lists; a model
    named "down" cannot be reached."""

    provider = "fake"

    def __init__(self, settings=None):
        settings = dict(settings or {"options": {"seed": 1}})
        super().__init__(settings.pop("name", "fake-vlm"), settings)
        self.version = "test"
        self.calls = []

    def prepare(self):
        if self.name == "down":
            raise ModelError("cannot reach the model")

    def chat(self, system, prompt, images=(), schema=None, think=False):
        self.calls.append(dict(prompt=prompt, images=len(images), think=think))
        if "List every object you can recognize" in prompt:
            view = "order" + re.search(r"This photo is view (?:order|v)(\d)", prompt).group(1)  # v: older data
            return _reply(dict(objects=[dict(category=c, color="white", parts="", horizontal=h, distance=d,
                                             occlusion="", description=c) for c, h, d in DESCRIPTIONS[view]
                                        if c != self.settings.get("options", {}).get("drop")]))
        if "These objects were listed in it" in prompt:
            view = "order" + re.search(r"This photo is view (?:order|v)(\d)", prompt).group(1)  # v: older data
            ids = {c.strip(): i for i, c in re.findall(r"- ((?:order|v)\d_o\d+): ([^;]+);", prompt)}
            relations = []
            if "apple" in ids:
                relations.append(dict(subject=ids["apple"], relation="on", object=ids["countertop"],
                                      certainty="confirmed", evidence="rests on it"))
            if "mug" in ids and "apple" in ids:
                relations.append(dict(subject=ids["apple"], relation="image_left_of", object=ids["mug"],
                                      certainty="confirmed", evidence="left"))
            if view == "order3":
                relations.append(dict(subject="order3_o9", relation="on", object=ids["countertop"],
                                      certainty="confirmed", evidence="an object it never listed"))
            return _reply(dict(relations=relations))
        if "same physical object seen from different views" in prompt:
            return _reply(dict(objects=_group(re.findall(r"- ((?:order|v)\d_o\d+): ([^;]+);", prompt)), unsure=[]))
        if "Write the relations between the global objects" in prompt:
            ids = dict((c, g) for g, c in re.findall(r"- (g\d+): ([^;]+); members", prompt))
            return _reply(dict(relations=_relations(ids, sources=True)))
        if "Build one scene graph" in prompt:
            objects = [dict(id="g1", category="apple", color="red", parts="",
                            seen_in=[dict(view="order1", horizontal="left", distance="near")]),
                       dict(id="g2", category="mug", color="white", parts="",
                            seen_in=[dict(view="order1", horizontal="right", distance="middle")]),
                       dict(id="g3", category="countertop", color="gray", parts="", seen_in=[])]
            return _reply(dict(objects=objects, relations=_relations({"apple": "g1", "mug": "g2", "countertop": "g3"})))
        raise AssertionError("Unexpected prompt: " + prompt[:200])


def _group(pairs):
    groups = {}
    for local_id, category in pairs:
        groups.setdefault(category.strip().lower(), []).append(local_id)
    return [dict(id=f"g{i}", category=c, members=m, evidence="same look") for i, (c, m) in enumerate(groups.items(), 1)]


def _relations(ids, sources=False):
    relations = []
    if ids.get("apple") and ids.get("countertop"):
        relations.append(dict(relation="on", source=ids["apple"], target=ids["countertop"], certainty="confirmed",
                              basis="observed", evidence="rests on it"))
    if ids.get("apple") and ids.get("mug"):
        relations.append(dict(relation="image_left_of", source=ids["apple"], target=ids["mug"],
                              certainty="confirmed", basis="observed", evidence="left"))
    if sources:
        for item in relations:
            item["sources"] = []
    return relations
