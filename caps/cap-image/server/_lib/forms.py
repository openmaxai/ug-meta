"""From the analyses of a set of images to the forms of an `image.recipe/1`.

An image's signature is its layout class, its ratio class and its blocks in reading order, each as its cell of the 3 by 3 grid and
whether it stands on a chip. Two images with one signature are one form; its id is `f-` and ten hex digits of the signature's hash,
so a later set that shows the same form lands on the same id. Block i of the form's images (those with the commonest block count)
is slot i: the commonest kind, the median box as fractions of each size's safe zone, moved inside it. Every share has both counts.
A recipe carries structure only: never a source's words, faces, logos or pictures.

Core (protocol 12.22): reached only through the tool `image_recipe` (server/image_recipe.py).

From ug/shared/image-creatives-skill-pack@6a40c8b7:scripts/_lib/forms.py, :scripts/_lib/words.py, :scripts/_lib/recipe_contract.py
"""

from __future__ import annotations

import hashlib
import json
import statistics
from collections import Counter

SIZES = ("4x5", "9x16")
KINDS = ("claim", "price", "cta", "social_proof")
LAYOUTS = {"no_text": "Picture only", "photo_labels": "Photo with labels on chips", "photo_headline": "Photo with a headline line",
           "grid_cards": "Grid of cards", "text_poster": "Text poster", "photo_caption": "Photo with a caption"}
RATIOS = {"1x1": "square, 1:1", "4x5": "portrait, 4:5", "9x16": "full screen, 9:16", "16x9": "landscape, 16:9",
          "1.91x1": "wide, 1.91:1", "other": "another ratio"}
KIND_WORDS = {"claim": "claim", "price": "price", "cta": "call to action", "social_proof": "social proof"}
WHERE = {"r0c0": "top left", "r0c1": "top centre", "r0c2": "top right", "r1c0": "middle left", "r1c1": "centre",
         "r1c2": "middle right", "r2c0": "bottom left", "r2c1": "bottom centre", "r2c2": "bottom right"}


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def to_zone(box: list[float], zone: dict, align: str) -> tuple[list[float], float, bool]:
    """A block's box (fractions of the picture) as (the corner `at`, the width, moved) in fractions of the safe zone. The corner is
    the top left, or the top right when `align` is right; `moved` when the block had to be moved inside."""
    x0, x1, y0, y1 = zone["side"], 1 - zone["side"], zone["top"], 1 - zone["bottom"]
    zw, zh = x1 - x0, y1 - y0
    bx, by, bw, bh = box
    width = _clamp(bw / zw, 0.01, 1.0)
    x = (bx - x0) / zw if align == "left" else (bx + bw - x0) / zw
    y = (by - y0) / zh
    nx = _clamp(x, 0.0, 1.0 - width) if align == "left" else _clamp(x, width, 1.0)
    ny = _clamp(y, 0.0, _clamp(1.0 - bh / zh, 0.0, 1.0))
    moved = abs(nx - x) > 1e-9 or abs(ny - y) > 1e-9 or bw / zw > 1.0
    return [round(nx, 3), round(ny, 3)], round(width, 3), moved


def signature(a: dict) -> list:
    return [a["layout"], a["ratio"], [[b["cell"], bool(b["chip"])] for b in a["text"]["blocks"]]]


def form_id(sig: list) -> str:
    return "f-" + hashlib.sha256(json.dumps(sig, sort_keys=True).encode()).hexdigest()[:10]


def _common(values: list, order: tuple = ()):
    """The commonest value; a tie goes to the one listed first in `order`, else the smaller."""
    c = Counter(values)
    top = max(c.values())
    tied = [v for v in c if c[v] == top]
    return sorted(tied, key=(lambda v: order.index(v)) if order else None)[0]


def _align(box: list[float]) -> str:
    return "left" if box[0] + box[2] / 2 <= 0.5 else "right"


def _slots(members: list[dict], zones: dict) -> tuple[list[dict], dict[str, int], int]:
    count = _common([len(m["text"]["blocks"]) for m in members])
    same = [m for m in members if len(m["text"]["blocks"]) == count]
    slots, moved = [], {s: set() for s in SIZES}
    for i in range(count):
        blocks = [m["text"]["blocks"][i] for m in same]
        box = [round(statistics.median(b["box"][k] for b in blocks), 4) for k in range(4)]
        align = _align(box)
        kinds = Counter(b["kind"] for b in blocks)
        chips = [b["chip"]["style"] for b in blocks if b["chip"]]
        chip = len(chips) * 2 > len(blocks)
        slot = {"id": f"s{i + 1}", "kind": _common([b["kind"] for b in blocks], KINDS),
                "kinds": [{"kind": k, "n": kinds[k]} for k in KINDS if k in kinds],
                "cell": f"r{min(2, int((box[1] + box[3] / 2) * 3))}c{min(2, int((box[0] + box[2] / 2) * 3))}", "chip": chip, "at": {}}
        if chip:
            slot["style"] = _common(chips, ("dark", "light"))
        for size in SIZES:
            slot["at"][size] = to_zone(box, zones[size], align)[0]
            for m, b in zip(same, blocks):
                if to_zone(b["box"], zones[size], _align(b["box"]))[2]:
                    moved[size].add(m["sha256"])
        # one width for both sizes: the smaller one, so the block fits either zone
        slot["width"] = min(to_zone(box, zones[size], align)[1] for size in SIZES)
        slot["align"] = align
        slot["lines"] = max(1, round(statistics.median(b["lines"] for b in blocks)))
        slots.append(slot)
    return slots, {s: len(v) for s, v in moved.items()}, len(same)


def _varies(members: list[dict], slots: list[dict]) -> list[dict]:
    out = []
    styles = Counter(b["chip"]["style"] for m in members for b in m["text"]["blocks"] if b["chip"])
    if len(styles) > 1:
        out.append({"what": "chip_style", "of": sum(styles.values()), "values": [{"value": k, "n": styles[k]} for k in sorted(styles)]})
    kinds = Counter(b["kind"] for m in members for b in m["text"]["blocks"])
    if any(len(s["kinds"]) > 1 for s in slots):
        out.append({"what": "kinds", "of": sum(kinds.values()), "values": [{"value": k, "n": kinds[k]} for k in KINDS if k in kinds]})
    for what, vals in (("text_area_share", [m["text"]["area_share"] for m in members]),
                       ("colours", [m["colours"]["dominant"] for m in members])):
        if min(vals) != max(vals):
            out.append({"what": what, "of": len(members), "min": round(min(vals), 3), "median": round(statistics.median(vals), 3),
                        "max": round(max(vals), 3)})
    return out


def rules(layout: str, ratio: str, slots: list[dict]) -> list[str]:
    if not slots:
        return ["The picture carries no text."]
    out = [f"Layout: {LAYOUTS[layout]}. Size: {RATIOS[ratio]}. {len(slots)} text block(s), "
           f"{sum(1 for s in slots if s['chip'])} of them on opaque chips."]
    for i, s in enumerate(slots, 1):
        chip = f"; on a {s['style']} chip" if s["chip"] else ""
        out.append(f"Block {i}: {KIND_WORDS[s['kind']]}, {WHERE[s['cell']]}, {s['align']}-aligned, about {round(s['width'] * 100)}% "
                   f"of the safe zone's width{chip}.")
    return out + ["Keep every block inside the safe zone of its size."]


def _form(sig: list, members: list[dict], lib: dict[str, dict], zones: dict) -> dict:
    layout, ratio = sig[0], sig[1]
    slots, moved, same = _slots(members, zones)
    n = len(members)
    rows = [lib[m["sha256"]] for m in members]
    linked = [r for r in rows if r["link"]]
    kinds = Counter(s["kind"] for s in slots)
    shares = []
    if same < n:
        shares.append({"what": "images with this many blocks", "n": same, "of": n})
    shares += [{"what": f"a block stood outside the safe zone of {size} and was moved in", "n": moved[size], "of": same}
               for size in SIZES if moved[size]]
    shares.append({"what": "has a public link", "n": len(linked), "of": n})
    return {"id": form_id(sig), "layout": layout, "ratio": ratio,
            "name": f"{LAYOUTS[layout]}, {RATIOS[ratio]}" + (f", {len(slots)} block(s)" if slots else ""),
            "slots": slots,
            "text_chips": {"blocks": len(slots), "on_chips": sum(1 for s in slots if s["chip"]),
                           "kinds": [{"kind": k, "slots": kinds[k]} for k in KINDS if k in kinds]},
            "varies": _varies(members, slots), "rules": rules(layout, ratio, slots),
            "evidence": {"images": n, "linked": len(linked), "advertisers": len({r["advertiser"] for r in rows})},
            "posts": sorted({r["link"] for r in linked}),
            "window": {"first_seen": min(r["first_seen"] for r in rows), "last_seen": max(r["last_seen"] for r in rows)},
            "shares": shares}


def build(analyses: dict[str, dict], lib: dict[str, dict], *, niche: str, zones: dict, min_images: int, unread: int,
          produced_at: str) -> dict:
    """The recipe document over the analyses {sha256: analysis}, each joined to its library row. A layout fewer than
    `min_images` images share is a single: counted, not written."""
    groups: dict[str, tuple[list, list[dict]]] = {}
    for sha in sorted(analyses):
        sig = signature(analyses[sha])
        groups.setdefault(form_id(sig), (sig, []))[1].append({**analyses[sha], "sha256": sha})
    forms = [_form(sig, ms, lib, zones) for sig, ms in groups.values() if len(ms) >= min_images]
    forms.sort(key=lambda f: (-f["evidence"]["images"], f["id"]))
    covered = sum(f["evidence"]["images"] for f in forms)
    rows = [lib[s] for s in analyses]
    doc = {"producer": "image", "produced_at": produced_at, "niche": niche, "sizes": list(SIZES), "safe_zone": zones,
           "coverage": {"taken": len(analyses), "covered": covered, "singles": len(analyses) - covered, "unread": unread,
                        "linked": sum(1 for r in rows if r["link"])},
           "forms": forms}
    if rows:
        doc["platforms"] = sorted({r["medium"] for r in rows})
        doc["window"] = {"first_seen": min(r["first_seen"] for r in rows), "last_seen": max(r["last_seen"] for r in rows)}
    return doc


def problems(doc: dict) -> list[str]:
    """The contract's cross-field rules no keyword can say; [] when the document keeps them."""
    out = []
    ids = [f["id"] for f in doc["forms"]]
    if len(set(ids)) != len(ids):
        out.append("a form id is given twice")
    for f in doc["forms"]:
        who = f"form {f['id']}"
        if f["evidence"]["images"] < 2:
            out.append(f"{who}: a form needs two images or more")
        if [s["id"] for s in f["slots"]] != [f"s{i}" for i in range(1, len(f["slots"]) + 1)]:
            out.append(f"{who}: the slots are s1, s2 … in reading order")
        for s in f["slots"]:
            for size, (x, _) in s["at"].items():
                if not (x + s["width"] <= 1.0001 if s["align"] == "left" else x - s["width"] >= -0.0001):
                    out.append(f"{who}/{s['id']}: reaches outside the safe zone of {size}")
        out += [f"{who}: a share has n above of" for sh in f.get("shares", []) if sh["n"] > sh["of"]]
        out += [f"{who}: a post link carries a query or a fragment" for p in f.get("posts", []) if "?" in p or "#" in p]
    if doc["coverage"]["covered"] != sum(f["evidence"]["images"] for f in doc["forms"]):
        out.append("coverage.covered is not the sum of the forms' images")
    return out
