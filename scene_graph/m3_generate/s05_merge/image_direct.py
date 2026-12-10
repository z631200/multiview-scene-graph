"""image_direct: give the first N photos to one VLM request and ask for the full graph directly.

The answer is used as given; only repeated object ids make the build fail. With an object list
(--object-list) the prompt shows it and the format only accepts categories from it."""

from scene_graph.core.object_list import restrict_categories
from scene_graph.core.registry import register
from scene_graph.core.relations import DEFINITIONS
from scene_graph.models.json_call import duplicate_ids
from scene_graph.m3_generate.s05_merge.base import RELATION_ITEM, RELATION_RULES, MergeMethod, make_edges

OUTPUT_FORMAT = {
    "type": "object", "required": ["objects", "relations"],
    "properties": {
        "objects": {"type": "array", "items": {
            "type": "object", "required": ["id", "category", "color", "parts", "seen_in"],
            "properties": {
                "id": {"type": "string"}, "category": {"type": "string"}, "color": {"type": "string"},
                "parts": {"type": "string"},
                "seen_in": {"type": "array", "items": {
                    "type": "object", "required": ["view", "horizontal", "distance"],
                    "properties": {"view": {"type": "string"}, "horizontal": {"enum": ["left", "center", "right"]},
                                   "distance": {"enum": ["near", "middle", "far"]}}}}}}},
        "relations": {"type": "array", "items": RELATION_ITEM},
    },
}


FREE_CATEGORY = '   - category: a short common noun such as "mug", "cabinet" or "counter top"'
LIST_CATEGORY = """   - category: one name from this object type list, written exactly as listed:
     {types}
     Leave out objects that match none of these names."""


def category_text(object_list):
    return FREE_CATEGORY if object_list is None else LIST_CATEGORY.format(types=object_list.prompt_text())


def images_text(context):
    return "\n".join(f"- Image {index} is view {view}" for index, view in enumerate(context.inputs, 1))


@register("merge", "image_direct")
class ImageDirect(MergeMethod):
    name = "image_direct"
    uses_object_list = True

    def prompt(self, context):
        return f"""The attached photos show the same room from different positions, in this order:
{images_text(context)}

{context.camera_section()}

Build one scene graph of the room as seen from reference view {context.reference_view}.
1. List every physical object once, even if several photos show it. For each give:
   - id: g1, g2, ...
{category_text(context.object_list)}
   - color and parts: visible color and recognizable parts, or ""
   - seen_in: each view that shows it, with its image position (left, center or right third)
     and distance (near, middle or far) in that photo
2. List relations between these objects.
{DEFINITIONS}
{RELATION_RULES}"""

    def run(self, context):
        answer = context.ask("image_merge", self.prompt(context),
                             schema=restrict_categories(OUTPUT_FORMAT, context.object_list),
                             check=lambda answer: duplicate_ids(answer["objects"], "global id"),
                             images=[context.image(view) for view in context.inputs])
        nodes = [dict(id=o["id"], category=o["category"], attributes=dict(color=o["color"], parts=o["parts"]),
                      observations=[dict(view=s["view"], horizontal=s["horizontal"], distance=s["distance"])
                                    for s in o["seen_in"]])
                 for o in answer["objects"]]
        return nodes, make_edges(answer["relations"])
