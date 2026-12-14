"""text_basic: central text merge (實驗步驟 §4, 基礎方法).

Reads only the per-view descriptions. Two requests to the same model:
1. match_objects: decide which local objects are the same physical object (global ids g1, g2, ...).
2. merge_relations: write relations between global objects for the reference view.
The model decides how to match; no rules are imposed. Both answers are used as given: missing,
repeated or unknown ids stay in the graph and are scored as errors. A view whose description
failed contributes no objects.
"""

import json

from scene_graph.core.registry import register
from scene_graph.core.relations import DEFINITIONS
from scene_graph.models.json_call import duplicate_ids
from scene_graph.m3_generate.s05_merge.base import RELATION_ITEM, RELATION_RULES, MergeMethod, make_edges

MATCH_FORMAT = {
    "type": "object",
    "required": ["objects", "unsure"],
    "properties": {
        "objects": {"type": "array", "items": {
            "type": "object", "required": ["id", "category", "members", "evidence"],
            "properties": {"id": {"type": "string"}, "category": {"type": "string"},
                           "members": {"type": "array", "items": {"type": "string"}},
                           "evidence": {"type": "string"}}}},
        "unsure": {"type": "array", "items": {
            "type": "object", "required": ["local_id", "could_be", "reason"],
            "properties": {"local_id": {"type": "string"},
                           "could_be": {"type": "array", "items": {"type": "string"}},
                           "reason": {"type": "string"}}}},
    },
}

RELATION_FORMAT = {
    "type": "object", "required": ["relations"],
    "properties": {"relations": {"type": "array", "items": {
        **RELATION_ITEM,
        "required": RELATION_ITEM["required"] + ["sources"],
        "properties": {**RELATION_ITEM["properties"], "sources": {"type": "array", "items": {"type": "string"}}},
    }}},
}


def _objects_text(descriptions):
    blocks = []
    for view, description in descriptions.items():
        lines = [f"View {view}:"]
        if description.get("failed"):
            lines.append("- (no description: describing this view failed)")
        for o in description["objects"]:
            lines.append(f"- {o['id']}: {o['category']}; color: {o['color'] or '-'}; parts: {o['parts'] or '-'}; "
                         f"image {o['horizontal']}, {o['distance']}; occlusion: {o['occlusion'] or 'none'}; "
                         f"{o['description']}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _relations_text(descriptions):
    lines = []
    for view, description in descriptions.items():
        for r in description["relations"]:
            lines.append(f"- {r['id']} (seen in {view}): {r['relation']}({r['subject']}, {r['object']}), "
                         f"{r['certainty']}; {r['evidence']}")
    return "\n".join(lines) or "- none"


@register("merge", "text_basic")
class TextBasic(MergeMethod):
    name = "text_basic"
    uses_descriptions = True

    def match_prompt(self, context, descriptions):
        return f"""Several photos of the same room were described separately. Decide which listed objects are
the same physical object seen from different views.

{context.camera_section()}

Objects listed in each view:
{_objects_text(descriptions)}

Give every physical object a global id g1, g2, ... and list its local ids as members.
- Each local id belongs to exactly one global object. An object seen in only one view has one member.
- Two local ids from the same view are always different objects.
- If you cannot decide, keep the local ids in separate objects and add them to "unsure" with the
  global ids they could also be.
- category: a short common noun for the object; evidence: why the members are the same object.
If you used the camera positions to rule a match in or out, say "camera inference" in the evidence."""

    def relation_prompt(self, context, descriptions, groups):
        objects = "\n".join(f"- {g['id']}: {g['category']}; members: {', '.join(g['members'])}" for g in groups)
        return f"""Several photos of the same room were described separately and their objects were matched.
Write the relations between the global objects as seen from reference view {context.reference_view}.

{context.camera_section()}

Global objects and the local ids they came from:
{objects}

Objects as described in each view:
{_objects_text(descriptions)}

Relations reported in each view (local ids):
{_relations_text(descriptions)}

{DEFINITIONS}

Rewrite the reported relations with global ids, and add relations for objects the reference photo
does not show by reasoning from the other views. For image_left_of and closer_to_camera, a relation
seen in another view must be converted to how it looks from view {context.reference_view}.
{RELATION_RULES}
- sources: ids of the reported relations used (for example order2_r1), or [] if none."""

    def run(self, context):
        descriptions = {}
        for view in context.inputs:
            description = context.description(view)
            descriptions[view] = description or dict(objects=[], relations=[], failed=True)
        local = {o["id"]: (view, o) for view, d in descriptions.items() for o in d["objects"]}

        matched = context.ask("match_objects", self.match_prompt(context, descriptions), schema=MATCH_FORMAT,
                              check=lambda answer: duplicate_ids(answer["objects"], "global id"))
        (context.records_dir / "object_matching.json").write_text(
            json.dumps(matched, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        groups = matched["objects"]
        answer = context.ask("merge_relations", self.relation_prompt(context, descriptions, groups),
                             schema=RELATION_FORMAT)
        nodes = []
        for group in groups:
            known = [local[m] for m in group["members"] if m in local]
            node = dict(id=group["id"], category=group["category"], sources=list(group["members"]),
                        observations=[dict(view=view, horizontal=o["horizontal"], distance=o["distance"])
                                      for view, o in known])
            if known:
                first = known[0][1]
                node["attributes"] = dict(color=first["color"], parts=first["parts"],
                                          description=first["description"])
            nodes.append(node)
        return nodes, make_edges(answer["relations"])
