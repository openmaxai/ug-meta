"""`show files`: what the shelf recognises, one row per picture or video: finished creative or raw material, its aspect ratio,
which product, and its mark. The marks are the roles' words (meta p3): 可直接投 is a finished creative that is ready in
handoff.batch/1, 待做创意 is raw material in handoff.originals/1. A finished creative held back and a file the shelf cannot tell
have no mark and say why. This is for the agent; roles read the two contracts.
"""

from __future__ import annotations

from math import gcd

from assetlib import batch, channels, folder, originals, shelf, store
from assetlib.core import Refusal

PLACE_NOW, TO_MAKE = "可直接投", "待做创意"


def ratio_of(row: dict, sizes: dict) -> str | None:
    """The usual size whose shape the file has (4x5, 9x16 ...), else its own reduced ratio; None when it was not measured."""
    w, h = row["width"], row["height"]
    if not w or not h:
        return None
    for name, (value, tolerance) in sizes.items():
        if abs((w / h) / value - 1) <= tolerance:
            return name
    d = gcd(w, h)
    return f"{w // d}x{h // d}"


def recognise(params: dict) -> dict:
    con = store.open_db()
    try:
        rows = folder.rows(con, shelf.SOURCE)
        sizes = batch.size_ratios(channels.rows(con))
        said = store.records(con, "rights")
        read = shelf.read(rows, folder.notes(con, shelf.SOURCE))["creatives"]
        got = originals.collect(con, params) if rows else {"items": []}
    finally:
        con.close()
    if not rows:
        raise Refusal("shelf_not_read", "the shelf has not been read", ["asset pull shelf --dir <folder>"])
    held = {r["sha256"] for one in got["items"] if one["doc"]["status"] == "held" for r in one["entry"]["shelf"] + one["entry"]["clips"]}
    creatives = {c["family"]: c for c in batch.build(params)["creatives"]}
    # which creative a file is in: a name alone does not say it (a lone 9:16 joins another, a replaced creative is in none)
    creative_of = {f["path"]: shelf.family_id(c["creative"]) for c in read for f in c["files"]}
    out = []
    for r in rows:
        where = shelf.place(r["path"])
        if not where:
            continue
        row = {"path": r["path"], "sha256": r["sha256"], "media": shelf.kind_of(r["path"]), "product": where["product"],
               "ratio": ratio_of(r, sizes), "mark": None}
        if where["what"] == "unclear":
            row.update(kind="unclear", why=[where["why"]])
        elif where["what"] == "creative":
            family = creative_of.get(r["path"])
            c = creatives[family] if family else None
            row.update(kind="finished", creative=family or shelf.family_id(where["creative"]))
            if c is None:
                row["why"] = ["replaced"]
            elif c["status"] == "ready":
                row["mark"] = PLACE_NOW
            else:
                row["why"] = sorted({f["check"] for f in c.get("findings", []) if f["severity"] == "block"})
        else:
            row.update(kind="raw", **({"from_creator": True} if where["creator"] else {}))
            history = said.get(r["sha256"], [])
            if history and originals._latest(history) == "not_cleared":
                row["why"] = ["rights_not_cleared"]
            elif row["media"] == "image" and not (r["width"] and min(r["width"], r["height"]) >= params["photo_min_side_px"]):
                row["why"] = ["photo_too_small" if r["width"] else "file_unreadable"]
            else:
                row["mark"] = TO_MAKE
                if r["sha256"] in held:
                    row["why"] = ["photos_not_enough"]
        out.append(row)
    return {"files": out, "counts": {word: sum(1 for f in out if f["mark"] == word) for word in (PLACE_NOW, TO_MAKE)}
            | {"unclear": sum(1 for f in out if f["kind"] == "unclear")}}
