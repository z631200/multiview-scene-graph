"""true_objects: oracle condition with the true object list of every input view (實驗步驟 §5, group 1).

The model gets the photos plus, per view, each visible object's local id, category, image
region, distance band and box. It must decide itself which local objects are the same object
and then write the relations. Simulator ids are never shown to the model.
"""

from scene_graph.core.registry import register
from scene_graph.core.relations import DEFINITIONS
from scene_graph.s05_merge.base import (RELATION_ITEM, RELATION_RULES, MergeMethod, check_groups, check_relations,
                                        make_edges, repair_groups, repair_relations, restrict)
from scene_graph.s05_merge.image_direct import images_text

OUTPUT_FORMAT = {
    "type": "object", "required": ["objects", "relations"],
    "properties": {
        "objects": {"type": "array", "items": {
            "type": "object", "required": ["id", "category", "members"],
            "properties": {"id": {"type": "string"}, "category": {"type": "string"},
                           "members": {"type": "array", "items": {"type": "string"}}}}},
        "relations": {"type": "array", "items": RELATION_ITEM},
    },
}


def _box(box):
    return f"box left {box['left']:.2f} top {box['top']:.2f} right {box['right']:.2f} bottom {box['bottom']:.2f}"


def lists_text(lists):
    blocks = []
    for view, object_list in lists.items():
        lines = [f"View {view} (box values are fractions of image width and height):"]
        for o in object_list["objects"]:
            lines.append(f"- {o['local_id']}: {o['category']}; image {o['horizontal']}, "
                         f"{o['distance'] or 'distance unknown'}; {_box(o['box'])}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


@register("merge", "true_objects")
class TrueObjects(MergeMethod):
    name = "true_objects"
    uses_object_lists = True

    def prompt(self, context, lists):
        return f"""The attached photos show the same room from different positions, in this order:
{images_text(context)}

{context.camera_section()}

These are all the objects visible in each photo, with their correct categories:
{lists_text(lists)}

1. Decide which listed objects are the same physical object. Give each physical object a global id
   g1, g2, ..., its category, and its local ids as members. Each local id belongs to exactly one
   object; two local ids from the same view are always different objects.
2. List relations between the global objects as seen from reference view {context.reference_view}.
{DEFINITIONS}
{RELATION_RULES}"""

    def run(self, context):
        lists = {view: context.object_list(view) for view in context.inputs}
        local = {o["local_id"]: (view, o) for view, ol in lists.items() for o in ol["objects"]}
        local_views = {lid: view for lid, (view, _) in local.items()}

        def check(answer):
            return (check_groups(answer["objects"], local_views)
                    + check_relations(answer["relations"], {o["id"] for o in answer["objects"]}, context.camera))

        def repair(answer):
            groups, fixes, id_map = repair_groups(answer["objects"], local_views,
                                                  {lid: o["category"] for lid, (_, o) in local.items()})
            relations, more = repair_relations(answer["relations"], id_map, context.camera)
            return dict(answer, objects=groups, relations=relations), fixes + more

        schema = restrict(OUTPUT_FORMAT, (("properties", "objects", "items", "properties", "members", "items"),
                                          list(local_views)))
        answer = context.ask("oracle_merge", self.prompt(context, lists), schema=schema, check=check,
                             repair=repair, images=[context.image(view) for view in context.inputs])
        nodes = [dict(id=o["id"], category=o["category"], sources=list(o["members"]),
                      observations=[dict(view=local[m][0], horizontal=local[m][1]["horizontal"],
                                         distance=local[m][1]["distance"]) for m in o["members"]])
                 for o in answer["objects"]]
        return nodes, make_edges(answer["relations"])
