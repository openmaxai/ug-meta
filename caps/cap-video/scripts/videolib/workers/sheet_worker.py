"""Rows of labelled pictures with boxes drawn on them, as one JPEG: the sheets `--fit` shows the Agent. Run by the readers' Python
(videolib/readers.py), one call per sheet:

    python -I sheet_worker.py < JOB      {"out": JPEG, "height": H, "grid": bool,
                                          "rows": [{"label": TEXT, "cells": [{"path": PICTURE, "label": TEXT,
                                                    "boxes": [{"box": [left, top, right, bottom], "colour": "#rrggbb"}]}]}]}

Every picture is scaled to H high; a box is in shares of its picture. `grid` draws a line every tenth with its share, so that a box
can be read off the picture by eye. It imports nothing of the pack and reads no environment.
"""

import json
import sys

GAP, HEAD = 8, 30


def main() -> int:
    from PIL import Image, ImageDraw, ImageFont

    job = json.load(sys.stdin)
    height = job["height"]
    font = ImageFont.load_default(size=20)
    rows = []
    for row in job["rows"]:
        cells = []
        for cell in row["cells"]:
            with Image.open(cell["path"]) as found:
                picture = found.convert("RGB").resize((max(1, round(found.width * height / found.height)), height))
            draw = ImageDraw.Draw(picture, "RGBA")
            w, h = picture.size
            if job["grid"]:
                for i in range(1, 10):
                    draw.line((w * i / 10, 0, w * i / 10, h), fill=(255, 255, 255, 90))
                    draw.line((0, h * i / 10, w, h * i / 10), fill=(255, 255, 255, 90))
                    for at in ((w * i / 10 + 2, 2), (2, h * i / 10 + 2)):
                        draw.text(at, f".{i}", font=font, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 255))
            for box in cell["boxes"]:
                left, top, right, bottom = box["box"]
                draw.rectangle((left * w, top * h, max(left * w, right * w - 1), max(top * h, bottom * h - 1)), outline=box["colour"], width=3)
            cells.append((cell["label"], picture))
        rows.append((row["label"], cells))
    wide = max(sum(p.width + GAP for _, p in cells) for _, cells in rows)
    sheet = Image.new("RGB", (wide, len(rows) * (HEAD * 2 + height + GAP)), (30, 30, 30))
    draw = ImageDraw.Draw(sheet)
    y = 0
    for label, cells in rows:
        draw.text((4, y + 3), label, font=font, fill=(255, 255, 0))
        x = 0
        for name, picture in cells:
            draw.text((x + 4, y + HEAD + 3), name, font=font, fill=(255, 255, 255))
            sheet.paste(picture, (x, y + HEAD * 2))
            x += picture.width + GAP
        y += HEAD * 2 + height + GAP
    sheet.save(job["out"], "JPEG", quality=88)
    return 0


if __name__ == "__main__":
    sys.exit(main())
