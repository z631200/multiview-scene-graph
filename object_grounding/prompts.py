"""Prompt and answer format of the second question: where is each object of the first answer?

The first question is s04's own (scene_graph.m3_generate.s04_describe.prompts.objects_prompt). The second one is a
new request that gets only the photo and the complete first answer.
"""

from string import Template

from scene_graph.m3_generate.s04_describe.prompts import object_lines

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
    box = {"type": "object", "required": [box_format.key], "properties": {
        box_format.key: {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}}}
    return {"type": "object", "required": ["objects"], "properties": {"objects": {"type": "array", "items": {
        "type": "object", "required": ["id", "boxes"],
        "properties": {"id": {"type": "string"}, "boxes": {"type": "array", "items": box}}}}}}
