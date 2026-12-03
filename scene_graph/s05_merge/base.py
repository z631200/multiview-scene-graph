"""What every merge method receives (MergeContext) and shared checks for model answers."""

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

    def ask(self, name, prompt, *, schema, check, images=(), task=None):
        return ask_json(self.model, prompt, schema=schema, check=check, images=images,
                        usage_log=self.usage_log, records_dir=self.records_dir, name=name,
                        retries=self.retries, think=self.think,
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
