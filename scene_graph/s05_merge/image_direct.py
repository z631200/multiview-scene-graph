"""image_direct: give the first N photos to one VLM request and ask for the full graph directly."""

from scene_graph.core.registry import register
from scene_graph.core.relations import DEFINITIONS
from scene_graph.s05_merge.base import (RELATION_ITEM, RELATION_RULES, GLOBAL_ID, MergeMethod, check_relations,
                                        make_edges, repair_objects, repair_relations, restrict)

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


def images_text(context):
    return "\n".join(f"- Image {index} is view {view}" for index, view in enumerate(context.inputs, 1))


@register("merge", "image_direct")
class ImageDirect(MergeMethod):
    name = "image_direct"

    def prompt(self, context):
        return f"""The attached photos show the same room from different positions, in this order:
{images_text(context)}

{context.camera_section()}

Build one scene graph of the room as seen from reference view {context.reference_view}.
1. List every physical object once, even if several photos show it. For each give:
   - id: g1, g2, ...
   - category: a short common noun such as "mug", "cabinet" or "counter top"
   - color and parts: visible color and recognizable parts, or ""
   - seen_in: each view that shows it, with its image position (left, center or right third)
     and distance (near, middle or far) in that photo
2. List relations between these objects.
{DEFINITIONS}
{RELATION_RULES}"""

    def run(self, context):
        inputs = set(context.inputs)

        def check(answer):
            errors, ids = [], [o["id"] for o in answer["objects"]]
            errors += [f"object id {i} must look like g1, g2, ..." for i in ids if not GLOBAL_ID.fullmatch(i)]
            errors += [f"object id {i} is used twice" for i in {i for i in ids if ids.count(i) > 1}]
            for o in answer["objects"]:
                if not o["category"].strip():
                    errors.append(f"{o['id']}: category must not be empty")
                views = [s["view"] for s in o["seen_in"]]
                errors += [f"{o['id']}: unknown view {v}" for v in views if v not in inputs]
                if len(views) != len(set(views)):
                    errors.append(f"{o['id']}: list each view once in seen_in")
            return errors + check_relations(answer["relations"], set(ids), context.camera)

        def repair(answer):
            objects, fixes, id_map = repair_objects(answer["objects"], inputs)
            relations, more = repair_relations(answer["relations"], id_map, context.camera)
            return dict(answer, objects=objects, relations=relations), fixes + more

        schema = restrict(OUTPUT_FORMAT, (("properties", "objects", "items", "properties", "seen_in", "items",
                                           "properties", "view"), list(context.inputs)))
        answer = context.ask("image_merge", self.prompt(context), schema=schema, check=check, repair=repair,
                             images=[context.image(view) for view in context.inputs])
        nodes = [dict(id=o["id"], category=o["category"], attributes=dict(color=o["color"], parts=o["parts"]),
                      observations=[dict(view=s["view"], horizontal=s["horizontal"], distance=s["distance"])
                                    for s in o["seen_in"]])
                 for o in answer["objects"]]
        return nodes, make_edges(answer["relations"])
