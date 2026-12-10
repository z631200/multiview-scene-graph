"""What every merge method receives (MergeContext) and the JSON pieces the methods share.

Answers are used as the model gave them: no repairs, no retries, no id restrictions."""

from dataclasses import dataclass, field
from pathlib import Path

from scene_graph.core import scene_files
from scene_graph.core.relations import RELATIONS, camera_text
from scene_graph.models.json_call import ask_json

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
    label: str = ""  # name of the model setting
    think: str = "on"
    method: str = ""
    object_list: object = None  # ObjectList for methods that name objects from photos, or None
    _capture: dict = field(default=None, repr=False)

    @property
    def capture(self):
        if self._capture is None:
            self._capture = scene_files.load_capture(self.capture_dir)
        return self._capture

    def capture_record(self, view):
        return scene_files.capture_view(self.capture, scene_files.capture_view_name(self.order, view))

    def image_path(self, view):
        return scene_files.raw_path(self.capture_record(view), "image")

    def image(self, view):
        return scene_files.read_image(self.capture_record(view))

    def description(self, view):
        """The view's s04 description, or None when describing that view failed (no data from it)."""
        if self.describe_dir is None:
            raise ValueError(f"{self.method} needs the s04 descriptions (--describe-dir)")
        folder = Path(self.describe_dir) / view
        if not (folder / scene_files.DESCRIPTION_FILE).is_file():
            if not folder.is_dir():
                raise ValueError(f"No s04 output for {view}: {folder}")
            return None
        return scene_files.load_description(folder)

    def camera_section(self):
        if not self.camera:
            return "No camera positions are given."
        cameras = {view: self.capture_record(view)["camera"] for view in self.inputs}
        return "Camera positions and headings:\n" + camera_text(cameras)

    def ask(self, name, prompt, *, schema, check=None, images=(), task=None):
        return ask_json(self.model, prompt, schema=schema, check=check, images=images,
                        usage_log=self.usage_log, records_dir=self.records_dir, name=name, think=self.think,
                        label=self.label,
                        usage=dict(stage="s05_merge", scene=self.scene, task=task or name, method=self.method,
                                   condition=dict(n=self.n, reference_view=self.reference_view,
                                                  camera=self.camera)))


class MergeMethod:
    """Subclasses set `name` and implement run(context) -> (nodes, edges)."""

    name = ""
    uses_descriptions = False
    uses_object_list = False  # True: categories come from context.object_list when one is given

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


def make_edges(relations):
    """Model relations -> graph edges, kept exactly as given (unknown or repeated ends included);
    only the edge ids e1, e2, ... are added. Scoring counts an edge to an unknown object as wrong."""
    edges = []
    for index, item in enumerate(relations, 1):
        edge = dict(id=f"e{index}", relation=item["relation"], source=item["source"], target=item["target"],
                    certainty=item["certainty"], basis=item["basis"], evidence=item["evidence"])
        if "sources" in item:
            edge["sources"] = list(item["sources"])
        edges.append(edge)
    return edges


def full_graph(context, nodes, edges, status="complete"):
    return dict(schema="scene_graph/v1", graph_kind="full_prediction", scene=context.scene,
                reference_view=context.reference_view, input_views=list(context.inputs), n=context.n,
                method=context.method, model=context.label, status=status, nodes=nodes, edges=edges)
