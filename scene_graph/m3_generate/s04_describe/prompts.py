"""Prompts and JSON output formats for describing one photo in two requests.

1. objects: the photo only; list as many objects as possible. The program numbers them
   <view>_o1, <view>_o2, ... in the order the model listed them.
2. relations: the same photo plus that numbered list; write the visible-object scene graph
   using those ids. The program numbers relations <view>_r1, <view>_r2, ...

With an object list (--object-list), request 1 shows the list and its format only accepts
categories from it; objects that match no name are left out.
"""

from string import Template

from scene_graph.core.object_list import restrict_categories
from scene_graph.core.relations import DEFINITIONS, RELATIONS

OBJECTS = Template("""This photo is view $view of a room. Describe it on its own.

List every object you can recognize, as many as you can: furniture, appliances, fixtures and
small items. Give similar objects separate entries (two chairs are two entries).
${category_rule}For each object give:
$category_field
- color: main visible color, or "" if unclear
- parts: recognizable parts, shapes, counts or markings that tell it apart, or ""
- horizontal: where it is in the image: left, center or right third
- distance: near, middle or far from the camera compared with the other objects
- occlusion: what hides part of it, or "" if fully visible
- description: one short sentence""")

RELATIONS_PROMPT = Template("""This photo is view $view of a room. These objects were listed in it:
$objects

Build the scene graph of this photo: list relations between the listed objects that the photo
supports, using the object ids above.
$definitions
For each relation give:
- subject and object: ids from the list above
- relation: one of $relations
- certainty: confirmed when clearly visible, tentative when partly hidden or unclear
- evidence: what in the photo shows it
Leave out relations you cannot judge. Here the reference image is this photo and the
reference camera is this camera.""")


FREE_CATEGORY = '- category: a short common noun such as "mug", "cabinet" or "counter top"; no colors or adjectives'
LIST_CATEGORY = "- category: one name from the object type list, written exactly as listed"
LIST_RULE = """Object types you may use (the category must be one of these names):
$types
Only list objects whose type is one of these names; leave out objects that match none of them."""


def category_lines(object_list):
    """(rule, field) for the category: free naming, or a name from the object list."""
    if object_list is None:
        return "", FREE_CATEGORY
    return Template(LIST_RULE).substitute(types=object_list.prompt_text()) + "\n", LIST_CATEGORY


def objects_prompt(view, object_list=None):
    rule, field = category_lines(object_list)
    return OBJECTS.substitute(view=view, category_rule=rule, category_field=field)


def object_lines(objects):
    return "\n".join(f"- {o['id']}: {o['category']}; color: {o['color'] or '-'}; parts: {o['parts'] or '-'}; "
                     f"image {o['horizontal']}, {o['distance']}; occlusion: {o['occlusion'] or 'none'}; "
                     f"{o['description']}" for o in objects) or "- (none)"


def relations_prompt(view, objects):
    return RELATIONS_PROMPT.substitute(view=view, objects=object_lines(objects),
                                       definitions=DEFINITIONS, relations=", ".join(RELATIONS))


OBJECTS_FORMAT = {
    "type": "object",
    "required": ["objects"],
    "properties": {
        "objects": {"type": "array", "items": {
            "type": "object",
            "required": ["category", "color", "parts", "horizontal", "distance", "occlusion", "description"],
            "properties": {
                "category": {"type": "string"}, "color": {"type": "string"}, "parts": {"type": "string"},
                "horizontal": {"enum": ["left", "center", "right"]},
                "distance": {"enum": ["near", "middle", "far"]}, "occlusion": {"type": "string"},
                "description": {"type": "string"}}}},
    },
}

def objects_format(object_list=None):
    return restrict_categories(OBJECTS_FORMAT, object_list)


RELATIONS_FORMAT = {
    "type": "object",
    "required": ["relations"],
    "properties": {
        "relations": {"type": "array", "items": {
            "type": "object",
            "required": ["subject", "relation", "object", "certainty", "evidence"],
            "properties": {
                "subject": {"type": "string"}, "relation": {"enum": list(RELATIONS)}, "object": {"type": "string"},
                "certainty": {"enum": ["confirmed", "tentative"]}, "evidence": {"type": "string"}}}},
    },
}
