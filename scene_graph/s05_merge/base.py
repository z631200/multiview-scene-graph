"""What every merge method receives (MergeContext) and shared checks for model answers."""

import copy
from dataclasses import dataclass, field
from pathlib import Path
import re

from scene_graph.core import scene_files
from scene_graph.core.relations import RELATIONS, camera_text
from scene_graph.models.json_call import ask_json

GLOBAL_ID = re.compile(r"g[1-9][0-9]*")
BASES = ("observed", "cross_view_inference", "camera_inference")


@dataclass
class MergeContext:
    scene: str
    n: int
    reference_view: str
    inputs: list
    camera: bool
    model: object
    usage_log: object
    records_dir: Path
    capture_dir: Path
    order: dict
    describe_dir: Path | None = None
    truth_dir: Path | None = None
    think: str = "auto"
    retries: int = 2
    method: str = ""
    repairs: list = field(default_factory=list)
    _capture: dict = field(default=None, repr=False)

    @property
    def capture(self):
        if self._capture is None:
            self._capture = scene_files.load_capture(self.capture_dir)
        return self._capture

    def capture_record(self, view):
        return scene_files.capture_view(self.capture, scene_files.capture_view_name(self.order, view))

    def image_path(self, view):
        return scene_files.capture_path(self.capture_dir, self.capture_record(view)["image"])

    def image(self, view):
        return self.image_path(view).read_bytes()

    def description(self, view):
        if self.describe_dir is None:
            raise ValueError(f"{self.method} needs --describe-model outputs")
        return scene_files.load_description(Path(self.describe_dir) / view)

    def object_list(self, view):
        if self.truth_dir is None:
            raise ValueError(f"{self.method} needs a ground truth folder")
        return scene_files.load_object_list(self.truth_dir, view)

    def camera_section(self):
        if not self.camera:
            return "No camera positions are given."
        cameras = {view: self.capture_record(view)["camera"] for view in self.inputs}
        return "Camera positions and headings:\n" + camera_text(cameras)

    def ask(self, name, prompt, *, schema, check, images=(), task=None, repair=None):
        return ask_json(self.model, prompt, schema=schema, check=check, images=images,
                        usage_log=self.usage_log, records_dir=self.records_dir, name=name,
                        retries=self.retries, think=self.think, repair=repair, repairs=self.repairs,
                        usage=dict(stage="s05_merge", scene=self.scene, task=task or name, method=self.method,
                                   condition=dict(n=self.n, reference_view=self.reference_view,
                                                  camera=self.camera)))


class MergeMethod:
    """Subclasses set `name` and implement run(context) -> (nodes, edges)."""

    name = ""
    uses_descriptions = False
    uses_object_lists = False

    def run(self, context):
        raise NotImplementedError


# JSON output pieces shared by the methods

RELATION_ITEM = {
    "type": "object",
    "required": ["relation", "source", "target", "certainty", "basis", "evidence"],
    "properties": {
        "relation": {"enum": list(RELATIONS)}, "source": {"type": "string"}, "target": {"type": "string"},
        "certainty": {"enum": ["confirmed", "tentative"]}, "basis": {"enum": list(BASES)},
        "evidence": {"type": "string"},
    },
}

RELATION_RULES = """For every relation also give:
- certainty: confirmed or tentative
- basis: observed (seen directly in one photo), cross_view_inference (worked out by comparing photos)
  or camera_inference (worked out from the camera positions)
- evidence: a short reason
Use the global object ids. image_left_of and closer_to_camera are judged from the reference
view's camera, including for objects that the reference photo does not show."""


def check_relations(relations, node_ids, camera, extra=None):
    errors = []
    for index, item in enumerate(relations, 1):
        label = f"relation {index}"
        if item["source"] not in node_ids or item["target"] not in node_ids:
            errors.append(f"{label}: source and target must be listed global object ids")
        if item["source"] == item["target"]:
            errors.append(f"{label}: source and target must differ")
        if item["basis"] == "camera_inference" and not camera:
            errors.append(f"{label}: camera_inference is not possible without camera positions")
        if extra:
            errors += [f"{label}: {e}" for e in extra(item)]
    return errors


def check_groups(groups, local_views):
    """Every local id exactly once; never two ids from the same view in one object; ids g1, g2, ..."""
    errors, seen = [], {}
    ids = [g["id"] for g in groups]
    errors += [f"object id {i} must look like g1, g2, ..." for i in ids if not GLOBAL_ID.fullmatch(i)]
    errors += [f"object id {i} is used twice" for i in {i for i in ids if ids.count(i) > 1}]
    for group in groups:
        if not str(group.get("category", "")).strip():
            errors.append(f"{group['id']}: category must not be empty")
        views = [local_views.get(member) for member in group["members"]]
        for member, view in zip(group["members"], views):
            if view is None:
                errors.append(f"{group['id']}: unknown local id {member}")
            seen[member] = seen.get(member, 0) + 1
        known = [v for v in views if v]
        if len(known) != len(set(known)):
            errors.append(f"{group['id']}: two local ids from the same view cannot be one object")
        if not group["members"]:
            errors.append(f"{group['id']}: needs at least one local id")
    errors += [f"local id {m} is in {c} objects; use exactly one" for m, c in seen.items() if c > 1]
    errors += [f"local id {m} is missing; put it in exactly one object" for m in local_views if m not in seen]
    return errors


def one_of(values):
    """JSON schema for a string limited to known ids, so the model cannot write any other value."""
    values = list(dict.fromkeys(values))
    return {"enum": values} if values else {"type": "string", "maxLength": 0}


def restrict(schema, *paths):
    """Copy of schema with each (path, values) replaced by one_of(values); path is a tuple of keys."""
    schema = copy.deepcopy(schema)
    for path, values in paths:
        node = schema
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = one_of(values)
    return schema


# Repairs: make a model answer valid with fixed rules instead of asking again. Every change is
# described in the returned list of fixes, which is saved next to the reply and counted in the log.

class _Ids:
    """Hands out global ids: keeps the first use of each valid model id, renames the rest."""

    def __init__(self, objects):
        self.reserved = {o["id"] for o in objects if GLOBAL_ID.fullmatch(str(o["id"]))}
        self.used, self.map = set(), {}

    def new(self):
        k = 1
        while f"g{k}" in self.reserved or f"g{k}" in self.used:
            k += 1
        self.used.add(f"g{k}")
        return f"g{k}"

    def assign(self, model_id, fixes):
        """Id for one object; the model's id maps to its first object (relations follow it)."""
        if GLOBAL_ID.fullmatch(str(model_id)) and model_id not in self.used:
            self.used.add(model_id)
            given = model_id
        else:
            given = self.new()
            fixes.append(f"object id {model_id!r} renamed to {given}")
        self.map.setdefault(model_id, given)
        return given


def repair_groups(groups, local_views, local_category):
    """Groups of local ids -> (valid groups, fixes, model id -> kept id).

    - unknown local ids and ids already used by an earlier object are removed;
    - an object with several local ids from one view is split in order: the k-th id of each view
      goes to the k-th piece; the first piece keeps the id (and the relations);
    - empty categories take the first member's category; objects left empty are removed;
    - local ids nobody used become single-member objects.
    """
    fixes, result, placed = [], [], {}
    ids = _Ids(groups)
    for group in groups:
        gid = ids.assign(group["id"], fixes)
        members = []
        for member in group["members"]:
            if member not in local_views:
                fixes.append(f"{gid}: unknown local id {member} removed")
            elif member in placed or member in members:
                fixes.append(f"{gid}: {member} removed (already in {placed.get(member, gid)})")
            else:
                members.append(member)
        if not members:
            fixes.append(f"{gid}: no valid local ids, object removed")
            ids.map = {k: v for k, v in ids.map.items() if v != gid}
            continue
        category = str(group.get("category", "")).strip() or local_category[members[0]]
        if not str(group.get("category", "")).strip():
            fixes.append(f"{gid}: empty category set to {category!r}")
        pieces, rank = [], {}
        for member in members:
            index = rank.get(local_views[member], 0)
            rank[local_views[member]] = index + 1
            if index == len(pieces):
                pieces.append([])
            pieces[index].append(member)
        piece_ids = [gid] + [ids.new() for _ in pieces[1:]]
        if len(pieces) > 1:
            fixes.append(f"{gid}: several local ids from one view; split into {', '.join(piece_ids)}")
        for piece_id, piece in zip(piece_ids, pieces):
            result.append({**group, "id": piece_id, "category": category, "members": piece})
            placed.update((m, piece_id) for m in piece)
    for member in local_views:
        if member not in placed:
            gid = ids.new()
            fixes.append(f"{member} was missing; added as {gid}")
            result.append(dict(id=gid, category=local_category[member], members=[member],
                               evidence="added by repair: not listed by the model"))
            placed[member] = gid
    return result, fixes, ids.map


def repair_objects(objects, inputs):
    """image_direct objects -> (valid objects, fixes, model id -> kept id)."""
    fixes, result = [], []
    ids = _Ids(objects)
    for item in objects:
        gid = ids.assign(item["id"], fixes)
        category = item["category"].strip() or "object"
        if not item["category"].strip():
            fixes.append(f"{gid}: empty category set to 'object'")
        seen, views = [], set()
        for entry in item["seen_in"]:
            if entry["view"] not in inputs:
                fixes.append(f"{gid}: unknown view {entry['view']} removed from seen_in")
            elif entry["view"] in views:
                fixes.append(f"{gid}: repeated view {entry['view']} removed from seen_in (first kept)")
            else:
                views.add(entry["view"])
                seen.append(entry)
        result.append({**item, "id": gid, "category": category, "seen_in": seen})
    return result, fixes, ids.map


def repair_relations(relations, id_map, camera, known_sources=None):
    """Map ids through id_map and drop relations that still cannot be valid; -> (relations, fixes)."""
    fixes, result = [], []
    for index, item in enumerate(relations, 1):
        label = f"relation {index} {item['relation']}({item['source']}, {item['target']})"
        source, target = id_map.get(item["source"]), id_map.get(item["target"])
        if source is None or target is None:
            fixes.append(f"{label} removed: unknown object id")
        elif source == target:
            fixes.append(f"{label} removed: source and target are the same object")
        elif item["basis"] == "camera_inference" and not camera:
            fixes.append(f"{label} removed: camera_inference without camera positions")
        else:
            fixed = {**item, "source": source, "target": target}
            if known_sources is not None and "sources" in item:
                fixed["sources"] = [s for s in item["sources"] if s in known_sources]
                if len(fixed["sources"]) != len(item["sources"]):
                    fixes.append(f"{label}: unknown source relation ids removed")
            result.append(fixed)
    return result, fixes


def make_edges(relations):
    """Model relations -> graph edges with ids; repeated (relation, source, target) kept once."""
    edges, seen = [], set()
    for item in relations:
        key = (item["relation"], item["source"], item["target"])
        if key in seen:
            continue
        seen.add(key)
        edge = dict(id=f"e{len(edges) + 1}", relation=item["relation"], source=item["source"],
                    target=item["target"], certainty=item["certainty"], basis=item["basis"],
                    evidence=item["evidence"])
        if item.get("sources"):
            edge["sources"] = list(item["sources"])
        edges.append(edge)
    return edges


def full_graph(context, nodes, edges, status="complete"):
    return dict(schema="scene_graph/v1", graph_kind="full_prediction", scene=context.scene,
                reference_view=context.reference_view, input_views=list(context.inputs), n=context.n,
                method=context.method, model=context.model.name, status=status, nodes=nodes, edges=edges)
