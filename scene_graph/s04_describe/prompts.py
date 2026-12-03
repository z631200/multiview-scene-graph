"""Prompt and JSON output format for describing one photo."""

from string import Template

from scene_graph.core.relations import DEFINITIONS, RELATIONS

DESCRIBE = Template("""This photo is view $view of a room. Describe it on its own.

1. List every object you can recognize, including furniture, appliances and small items.
   Give separate ids to similar objects (two chairs are two objects).
   For each object give:
   - id: ${view}_o1, ${view}_o2, ... (numbered in any order)
   - category: a short common noun such as "mug", "cabinet" or "counter top"; no colors or adjectives
   - color: main visible color, or "" if unclear
   - parts: recognizable parts, shapes, counts or markings that tell it apart, or ""
   - horizontal: where it is in the image: left, center or right third
   - distance: near, middle or far from the camera compared with the other objects
   - occlusion: what hides part of it, or "" if fully visible
   - description: one short sentence
2. List relations between the listed objects that the photo supports.
   $definitions
   For each relation give:
   - id: ${view}_r1, ${view}_r2, ...
   - subject and object: object ids from your list (two different objects)
   - relation: one of $relations
   - certainty: confirmed when clearly visible, tentative when partly hidden or unclear
   - evidence: what in the photo shows it
   Leave out relations you cannot judge. Here the reference image is this photo and the
   reference camera is this camera.""")


def describe_prompt(view):
    return DESCRIBE.substitute(view=view, definitions=DEFINITIONS.replace("\n", "\n   "),
                               relations=", ".join(RELATIONS))


OUTPUT_FORMAT = {
    "type": "object",
    "required": ["objects", "relations"],
    "properties": {
        "objects": {"type": "array", "items": {
            "type": "object",
            "required": ["id", "category", "color", "parts", "horizontal", "distance", "occlusion", "description"],
            "properties": {
                "id": {"type": "string"}, "category": {"type": "string"}, "color": {"type": "string"},
                "parts": {"type": "string"}, "horizontal": {"enum": ["left", "center", "right"]},
                "distance": {"enum": ["near", "middle", "far"]}, "occlusion": {"type": "string"},
                "description": {"type": "string"}}}},
        "relations": {"type": "array", "items": {
            "type": "object",
            "required": ["id", "subject", "relation", "object", "certainty", "evidence"],
            "properties": {
                "id": {"type": "string"}, "subject": {"type": "string"}, "relation": {"enum": list(RELATIONS)},
                "object": {"type": "string"}, "certainty": {"enum": ["confirmed", "tentative"]},
                "evidence": {"type": "string"}}}},
    },
}
