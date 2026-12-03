"""text_basic: central text merge (實驗步驟 §4, 基礎方法).

Reads only the per-view descriptions. Two requests to the same model:
1. match_objects: decide which local objects are the same physical object (global ids g1, g2, ...).
2. merge_relations: write relations between global objects for the reference view.
The model decides how to match; no rules are imposed.
"""

import json

from scene_graph.core.registry import register
from scene_graph.core.relations import DEFINITIONS
from scene_graph.s05_merge.base import (RELATION_ITEM, RELATION_RULES, MergeMethod, check_groups,
                                        check_relations, make_edges, repair_groups, repair_relations, restrict)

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
- sources: ids of the reported relations used (for example v2_r1), or [] if none."""

    def run(self, context):
        descriptions = {view: context.description(view) for view in context.inputs}
        local = {o["id"]: (view, o) for view, d in descriptions.items() for o in d["objects"]}
        local_views = {lid: view for lid, (view, _) in local.items()}
        relation_ids = {r["id"] for d in descriptions.values() for r in d["relations"]}

        def check_match(answer):
            errors = check_groups(answer["objects"], local_views)
            ids = {g["id"] for g in answer["objects"]}
            for item in answer["unsure"]:
                if item["local_id"] not in local_views:
                    errors.append(f"unsure: unknown local id {item['local_id']}")
                errors += [f"unsure {item['local_id']}: unknown global id {g}" for g in item["could_be"] if g not in ids]
            return errors

        def repair_match(answer):
            groups, fixes, id_map = repair_groups(answer["objects"], local_views,
                                                  {lid: o["category"] for lid, (_, o) in local.items()})
            unsure = []
            for item in answer["unsure"]:
                could_be = [id_map[g] for g in item["could_be"] if g in id_map]
                if item["local_id"] not in local_views or len(could_be) != len(item["could_be"]):
                    fixes.append(f"unsure {item['local_id']}: unknown ids removed")
                if item["local_id"] in local_views:
                    unsure.append({**item, "could_be": could_be})
            return dict(answer, objects=groups, unsure=unsure), fixes

        local_ids = list(local_views)
        match_format = restrict(MATCH_FORMAT,
                                (("properties", "objects", "items", "properties", "members", "items"), local_ids),
                                (("properties", "unsure", "items", "properties", "local_id"), local_ids))
        matched = context.ask("match_objects", self.match_prompt(context, descriptions),
                              schema=match_format, check=check_match, repair=repair_match)
        groups = matched["objects"]
        ids = {g["id"] for g in groups}

        def check_relations_answer(answer):
            return check_relations(answer["relations"], ids, context.camera,
                                   extra=lambda item: [f"unknown source relation {s}"
                                                       for s in item["sources"] if s not in relation_ids])

        def repair_relations_answer(answer):
            relations, fixes = repair_relations(answer["relations"], {i: i for i in ids}, context.camera,
                                                known_sources=relation_ids)
            return dict(answer, relations=relations), fixes

        item = ("properties", "relations", "items", "properties")
        relation_format = restrict(RELATION_FORMAT, (item + ("source",), [g["id"] for g in groups]),
                                   (item + ("target",), [g["id"] for g in groups]),
                                   (item + ("sources", "items"), sorted(relation_ids)))
        answer = context.ask("merge_relations", self.relation_prompt(context, descriptions, groups),
                             schema=relation_format, check=check_relations_answer, repair=repair_relations_answer)
        nodes = []
        for group in groups:
            first = local[group["members"][0]][1]
            nodes.append(dict(id=group["id"], category=group["category"], sources=list(group["members"]),
                              attributes=dict(color=first["color"], parts=first["parts"],
                                              description=first["description"]),
                              observations=[dict(view=local[m][0], horizontal=local[m][1]["horizontal"],
                                                 distance=local[m][1]["distance"]) for m in group["members"]]))
        (context.records_dir / "object_matching.json").write_text(
            json.dumps(matched, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return nodes, make_edges(answer["relations"])
