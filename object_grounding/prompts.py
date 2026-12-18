"""Prompts and answer formats of the box questions.

Two questions (default): the first is s04's own (scene_graph.m3_generate.s04_describe.prompts.objects_prompt); the
second is a new request that gets only the photo and the complete first answer, and returns boxes per object id.

One question (--single): s04's object question with one more field per object, its boxes.
"""

import copy
from string import Template

from scene_graph.m3_generate.s04_describe.prompts import object_lines, objects_format, objects_prompt

BOXES = Template("""This photo is view $view of a room. These objects were listed in it earlier:
$objects

For every object in the list, show where it is in the photo. Answer with one entry per object id, in the order of
the list:
- id: the object id from the list
- boxes: one {"$key": $layout} for each object the entry describes, $scale
Draw each box tightly around the visible part. If an entry describes several separate objects, give one box for
each of them. If it describes one object, give one box. If you cannot find it in the photo, give an empty list.""")


def boxes_prompt(view, objects, box_format):
    """objects: the first answer, with every field; box_format: a coordinates.BoxFormat."""
    return BOXES.substitute(view=view, objects=object_lines(objects), key=box_format.key,
                            layout=box_format.layout, scale=box_format.scale_text)


def boxes_schema(box_format):
    """Every box is an object of its own: asked for a plain list of lists, gemma4:12b only returned empty lists."""
    return {"type": "object", "required": ["objects"], "properties": {"objects": {"type": "array", "items": {
        "type": "object", "required": ["id", "boxes"],
        "properties": {"id": {"type": "string"}, "boxes": _box_list(box_format)}}}}}


SINGLE_FIELD = Template("""- boxes: one {"$key": $layout} around the visible part of the object, $scale.
  If the entry describes several separate objects, give one box for each of them; if you cannot place it, give
  an empty list""")


def single_prompt(view, box_format, object_list=None):
    """s04's object question with the boxes field after its last field."""
    return objects_prompt(view, object_list) + "\n" + SINGLE_FIELD.substitute(
        key=box_format.key, layout=box_format.layout, scale=box_format.scale_text)


def _box_list(box_format):
    return {"type": "array", "items": {"type": "object", "required": [box_format.key], "properties": {
        box_format.key: {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}}}}


def single_schema(box_format, object_list=None):
    """s04's object format (with its category list) plus a required boxes list per object."""
    schema = copy.deepcopy(objects_format(object_list))
    item = schema["properties"]["objects"]["items"]
    item["required"] = list(item["required"]) + ["boxes"]
    item["properties"]["boxes"] = _box_list(box_format)
    return schema
