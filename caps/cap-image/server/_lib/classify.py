"""An image's ratio class and layout class, from what the reader measured (scripts/lib/reader_worker.py, outside server/).

Core (protocol 12.22): reached only through the tool `reader_classify` (server/reader_classify.py). The numbers are
server/data/classify.json (its schema beside it).

From ug/shared/image-creatives-skill-pack@6a40c8b7:scripts/_lib/analysis.py
"""

from __future__ import annotations

import json
from pathlib import Path

NUMBERS = Path(__file__).resolve().parents[1] / "data" / "classify.json"
RATIOS = {"1x1": 1.0, "4x5": 0.8, "9x16": 9 / 16, "16x9": 16 / 9, "1.91x1": 1.91}


def numbers() -> dict:
    return json.loads(NUMBERS.read_text("utf-8"))


def ratio_class(w: int, h: int, tol: float) -> str:
    best = min(RATIOS, key=lambda k: abs(w / h - RATIOS[k]) / RATIOS[k])
    return best if abs(w / h - RATIOS[best]) / RATIOS[best] <= tol else "other"


def layout_class(a: dict, n: dict) -> str:
    """The layout class of the measures, by these rules in this order."""
    blocks = a["text"]["blocks"]
    count = len(blocks)
    if count == 0:
        return "no_text"
    chips = sum(1 for b in blocks if b.get("chip"))
    flat = a["colours"]["dominant"] <= n["flat_max_colours"] and a["colours"]["largest_share"] >= n["flat_largest_share"]
    rows, cols = {b["cell"][1] for b in blocks}, {b["cell"][3] for b in blocks}
    if not flat and chips >= n["labels_min_chips"] and chips * 2 >= count:
        return "photo_labels"
    if count >= n["grid_min_blocks"] and len(rows) >= 2 and len(cols) >= 2:
        return "grid_cards"
    if flat and a["text"]["area_share"] >= n["poster_text_share"]:
        return "text_poster"
    if count <= n["headline_max_blocks"] and any(b["box"][2] >= n["headline_min_width"] and b["cell"][1] in "02" for b in blocks):
        return "photo_headline"
    return "photo_caption"


def classes(doc: dict, n: dict) -> dict:
    """{ratio, layout} of one picture's measures."""
    return {"ratio": ratio_class(doc["size"]["w"], doc["size"]["h"], n["ratio_tolerance"]), "layout": layout_class(doc, n)}
