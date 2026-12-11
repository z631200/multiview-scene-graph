"""Draw a model's boxes on the photo, with the numbers and descriptions of the objects below it."""

import io

from PIL import Image, ImageDraw, ImageFont

COLOURS = [(230, 25, 75), (0, 130, 200), (60, 180, 75), (245, 130, 48), (145, 30, 180), (0, 150, 150),
           (240, 50, 230), (128, 90, 0), (170, 0, 60), (0, 0, 160), (90, 120, 0), (80, 80, 80)]


def _label(draw, corner, text, colour, font, size):
    """The object's number above its box; only the label is kept inside the photo, never the box."""
    _, _, right, bottom = draw.textbbox((0, 0), text, font=font)
    width, height = right + 6, bottom + 4
    x = min(max(corner[0], 0), max(size[0] - width, 0))
    y = min(max(corner[1] - height, 0), max(size[1] - height, 0))
    draw.rectangle([x, y, x + width, y + height], fill=colour)
    draw.text((x + 3, y + 1), text, fill="white", font=font)


def _wrap(draw, text, font, width):
    lines, line = [], ""
    for word in text.split():
        longer = f"{line} {word}" if line else word
        if line and draw.textlength(longer, font=font) > width:
            lines.append(line)
            line = word
        else:
            line = longer
    return lines + [line]


def draw_boxes(photo, objects, boxes):
    """photo: PNG bytes; objects: the first answer; boxes: [(object id, [pixel boxes])] -> an image."""
    image = Image.open(io.BytesIO(photo)).convert("RGB")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(max(10, round(image.width * 0.0125)))
    line_width = max(1, round(image.width / 400))
    names = [o["id"] for o in objects]
    names += [i for i in dict.fromkeys(i for i, _ in boxes) if i not in names]  # ids the model made up are shown too
    colours = {name: COLOURS[k % len(COLOURS)] for k, name in enumerate(names)}
    labels = []
    for name, items in boxes:
        for x1, y1, x2, y2 in items:
            draw.line([(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)], fill=colours[name], width=line_width)
            labels.append(((min(x1, x2), min(y1, y2)), name))
    for corner, name in labels:  # after all boxes, so that no line crosses a number
        _label(draw, corner, name.split("_")[-1], colours[name], font, image.size)

    counts = {name: sum(len(items) for i, items in boxes if i == name) for name in names}
    texts = {o["id"]: f"{o['category']}: {o['description']}" for o in objects}
    rows = []
    for name in names:
        note = "" if counts[name] == 1 else f"  ({counts[name] or 'no'} boxes)"
        text = f"{name.split('_')[-1]}  {texts.get(name, '(not in the list)')}{note}"
        rows += [(line, colours[name]) for line in _wrap(draw, text, font, image.width - 20)]
    step = round(font.size * 1.5)
    page = Image.new("RGB", (image.width, image.height + step * len(rows) + 12), "white")
    page.paste(image, (0, 0))
    legend = ImageDraw.Draw(page)
    for k, (line, colour) in enumerate(rows):
        legend.text((10, image.height + 6 + k * step), line, fill=colour, font=font)
    return page
