"""`import channels/1`: where the channel's interface covers a picture, so a recipe's text blocks stay out of it (protocol 12.4:
platform specs are the channel role's, never this pack's)."""

from __future__ import annotations

from pathlib import Path

from lib import contracts, db
from lib.errors import Refused

CONTRACT = "channels/1"
SIZES = ("4x5", "9x16")


def margins(boxes: list[list[float]]) -> tuple[float, float, float]:
    """(side, top, bottom) kept clear so that no box is inside what is left: each box is cut off by the edge that costs least."""
    cut = {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0}
    for x0, y0, x1, y1 in boxes:
        if x1 <= x0 or y1 <= y0:
            continue
        edge, depth = min((("top", y1), ("bottom", 1 - y0), ("left", x1), ("right", 1 - x0)), key=lambda c: c[1])
        cut[edge] = max(cut[edge], depth)
    return round(max(cut["left"], cut["right"]), 4), round(cut["top"], 4), round(cut["bottom"], 4)


def take(path: Path) -> dict:
    body, sha = contracts.read(path, CONTRACT)
    sizes = []
    with db.session() as con:
        for size in SIZES:
            boxes = [z["box"] for z in body.get("zones", []) if z["size"] == size]
            if not boxes:
                continue
            side, top, bottom = margins(boxes)
            if side >= 0.5 or top + bottom >= 1:
                raise Refused("zones_cover_all", f"{path}: the zones of {size} leave no room for text", size=size)
            con.execute("INSERT OR REPLACE INTO channel_zones VALUES (?,?,?,?,?)", (size, side, top, bottom, body["produced_at"]))
            sizes.append(size)
    return {"file": {"path": str(path), "sha256": sha}, "sizes": sizes}


def safe_zones(con) -> dict[str, dict]:
    out = {r["size"]: {"side": r["side"], "top": r["top"], "bottom": r["bottom"]} for r in con.execute("SELECT * FROM channel_zones")}
    gone = [s for s in SIZES if s not in out]
    if gone:
        raise Refused("channels_missing", f"no safe zone for {', '.join(gone)}: import the channel role's channels/1 with zones",
                      ["python3 scripts/image.py import channels/1 FILE"], sizes=gone)
    return {s: out[s] for s in SIZES}
