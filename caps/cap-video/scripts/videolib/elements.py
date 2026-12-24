"""Measure the on-screen text plates of a video: the pure part.

A short ad draws words on a plate (a red rounded box with white words, a white strip with black small print, a card that
fills the picture). The plate's look is reusable; its words are not, and are never kept. Given the picture's pixels and the
box a text reader found for the words, this module measures the look and says what kind of element it is:

    measure_frame(rgb, w, h, box)        one frame: plate colour, word colour, the plate's rectangle, its corner, how sure
    combine(readings)                    several frames of one stretch: the medians, and how far apart the frames were
    classify(reading)                    callout | band | card | legal_strip | side_note | plain (no plate)
                                         (`subtitle` and `platform_ui` are set by subtitles.py, which looks at the stretches of a whole film)
    merge_spans(frames, ...)             the text reader's per-frame lines to one stretch per displayed line (no words kept)

`rgb` is a bytes object, `w * h * 3` long, rows top to bottom. `box` is `[x, y, w, h]` as fractions of the picture, the
reader's own. Every measure carries its spread (how much the pixels disagreed) and a plate's share of the ring around the
words, so a gradient, compression noise or footage showing through is reported as low confidence and never as a number
made up. Colours are `#RRGGBB`; lengths that mean "pixels of a 1080-wide picture" (pad, radius) are scaled to that
canvas, so two videos of different size compare.

Standard library only: no database, no clock, no network. Numbers a host may tune come in as arguments
(`Tol`), read by the caller from limits.json.

From video-creatives-skill-pack@ee2bb571:recipes/lib/elements.py.
"""

from __future__ import annotations

import difflib
import math
import statistics
from dataclasses import dataclass

SCHEMA = "vrec.elements/1"
ENGINE = 4                          # bumped when a measure changes: a finished elements.json of another engine is redone
KINDS = ("callout", "band", "card", "legal_strip", "side_note", "plain", "subtitle", "platform_ui")
CANVAS = 1080                       # pad and radius are in pixels of a picture this wide
RING_SAMPLES = 400                  # at most this many ring pixels are looked at


@dataclass(frozen=True)
class Tol:
    """The numbers a measure uses (the caller reads them from the registry)."""
    plate_dist: float = 40.0        # two colours this near (RGB distance, 0..441) are one plate colour
    ring_share: float = 0.75        # the thin ring just outside the box, when the area test fails (a plate that hugs its words): one colour this share
    plate_share: float = 0.5        # one colour must fill this share of the area round the words, else there is no plate
    low_spread: float = 15.0        # a plate whose pixels spread wider than this (mean RGB distance from its colour) is low confidence
    edge_share: float = 0.85        # a row or column continues the plate while this share of its pixels is the plate's colour
    min_text_share: float = 0.03    # fewer word pixels than this share of the box: no word colour is read
    same_text: float = 0.6          # two readings of a line are the same line when their text is this alike (difflib ratio)
    same_box: float = 0.3           # ... and their boxes overlap by at least this much (intersection over union)


def hexc(c: tuple[int, int, int]) -> str:
    return "#%02X%02X%02X" % tuple(int(round(v)) for v in c)


def unhex(s: str) -> tuple[int, int, int]:
    return int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)


def dist(a, b) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _med(vals) -> float:
    return statistics.median(vals)


def median_colour(samples: list[tuple[int, int, int]]) -> tuple[int, int, int]:
    return tuple(int(round(_med([s[i] for s in samples]))) for i in range(3))     # type: ignore[return-value]


def _px(buf: bytes, w: int, x: int, y: int) -> tuple[int, int, int]:
    i = (y * w + x) * 3
    return buf[i], buf[i + 1], buf[i + 2]


def _rect(box: list[float], w: int, h: int) -> tuple[int, int, int, int]:
    """The reader's fractional box as pixels (x0, y0, x1, y1), x1 and y1 exclusive, inside the picture, at least 1 pixel."""
    x0 = max(0, min(w - 1, int(math.floor(box[0] * w))))
    y0 = max(0, min(h - 1, int(math.floor(box[1] * h))))
    x1 = max(x0 + 1, min(w, int(math.ceil((box[0] + box[2]) * w))))
    y1 = max(y0 + 1, min(h, int(math.ceil((box[1] + box[3]) * h))))
    return x0, y0, x1, y1


def _sample_points(x0: int, y0: int, x1: int, y1: int, cap: int) -> list[tuple[int, int]]:
    n = max(0, (x1 - x0) * (y1 - y0))
    step = max(1, n // cap)
    return [(x, y) for i, (x, y) in enumerate((x, y) for y in range(y0, y1) for x in range(x0, x1)) if i % step == 0]


def _plate_colour(buf: bytes, w: int, h: int, r: tuple[int, int, int, int], tol: Tol):
    """The colour most of the area around and inside the words' box is: the 16-level colour bin of the box and a margin of half
    its height round it with the most pixels in it and its neighbouring bins (a colour on a bin's edge is split in two and must
    not lose to flat footage), refined to the median of the pixels near it. (The words are the minority of that area; a plate
    is the majority, and an oversized or tight box still leaves it so.) Returns (colour, share of the area that is it, spread:
    the mean distance of those pixels from it)."""
    x0, y0, x1, y1 = r
    m = max(2, (y1 - y0) // 2)
    pts = _sample_points(max(0, x0 - m), max(0, y0 - m), min(w, x1 + m), min(h, y1 + m), RING_SAMPLES * 8)
    pix = [_px(buf, w, x, y) for x, y in pts]
    count: dict[tuple[int, int, int], int] = {}
    for c in pix:
        k = (c[0] >> 4, c[1] >> 4, c[2] >> 4)
        count[k] = count.get(k, 0) + 1
    best = max(count, key=lambda k: sum(count.get((k[0] + a, k[1] + b, k[2] + c), 0)
                                        for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)))
    around = [c for c in pix if abs((c[0] >> 4) - best[0]) <= 1 and abs((c[1] >> 4) - best[1]) <= 1 and abs((c[2] >> 4) - best[2]) <= 1]
    seed = median_colour(around)
    near = [c for c in pix if dist(c, seed) <= tol.plate_dist]
    plate = median_colour(near)
    return plate, len(near) / len(pix), sum(dist(c, plate) for c in near) / len(near)


def _box_share(buf: bytes, w: int, r: tuple[int, int, int, int], plate, tol: Tol) -> float:
    """The share of the words' own box that is the plate's colour. Heavy glyphs (a bold line of Chinese) can cover half of a tight box and
    the footage beyond a thin plate fills the wider area, so neither the wide area nor the ring shows the plate as a majority; the box
    alone still does (the glyphs are the minority of it, or nearly)."""
    x0, y0, x1, y1 = r
    pts = _sample_points(x0, y0, x1, y1, RING_SAMPLES * 8)
    return sum(dist(_px(buf, w, x, y), plate) <= tol.plate_dist for x, y in pts) / max(1, len(pts))


def _ring_colour(buf: bytes, w: int, h: int, r: tuple[int, int, int, int], tol: Tol):
    """The same three numbers from the thin ring just outside the box alone: a plate that hugs its words has too little of
    itself in the wider area, and shows in the ring."""
    x0, y0, x1, y1 = r
    m = max(2, int((y1 - y0) * 0.15))
    ox0, oy0, ox1, oy1 = max(0, x0 - m), max(0, y0 - m), min(w, x1 + m), min(h, y1 + m)
    pts = [(x, y) for y in range(oy0, oy1) for x in range(ox0, ox1) if not (y0 <= y < y1 and x0 <= x < x1)]
    if not pts:
        return None, 0.0, 0.0
    step = max(1, len(pts) // RING_SAMPLES)
    ring = [_px(buf, w, x, y) for x, y in pts[::step]]
    plate = median_colour(ring)
    near = [c for c in ring if dist(c, plate) <= tol.plate_dist]
    return plate, len(near) / len(ring), sum(dist(c, plate) for c in near) / max(1, len(near))


def _glyphs(buf: bytes, w: int, r: tuple[int, int, int, int], plate, tol: Tol):
    """(colour, [x0, y0, x1, y1]) of the words: the pixels inside the box far from the plate (the glyphs, not the plate between
    them); the colour is the median of the farthest 40 percent. (None, None) when too few pixels differ."""
    x0, y0, x1, y1 = r
    far = []
    n = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            n += 1
            c = _px(buf, w, x, y)
            d = dist(c, plate)
            if d > tol.plate_dist * 2:
                far.append((d, c, x, y))
    if not n or len(far) / n < tol.min_text_share:
        return None, None
    far.sort(key=lambda t: -t[0])
    colour = median_colour([c for _, c, _, _ in far[:max(3, len(far) * 4 // 10)]])
    xs, ys = [t[2] for t in far], [t[3] for t in far]
    return colour, (min(xs), min(ys), max(xs) + 1, max(ys) + 1)


def _line_share(buf: bytes, w: int, plate, tol: float, fixed: int, lo: int, hi: int, vertical: bool) -> float:
    """The share of a row (or, `vertical`, a column) from lo to hi that is the plate's colour."""
    ok = tot = 0
    for t in range(lo, hi, 2):
        c = _px(buf, w, fixed, t) if vertical else _px(buf, w, t, fixed)
        tot += 1
        ok += dist(c, plate) <= tol
    return ok / tot if tot else 0.0


def _extend(ok, start: int, lo: int, hi: int, step: int, gap: int) -> int:
    """From `start`, outward by `step` (-1 or 1) inside [lo, hi): the last line for which `ok(line)` held. Up to `gap` failing
    lines are looked past before the plate is found (a glyph column of a box that cuts through the words, a ringing row); once
    it is found, the first failing line ends it."""
    last, pos, miss, found = start, start, 0, False
    while lo <= pos + step < hi:
        pos += step
        if ok(pos):
            last, miss, found = pos, 0, True
        else:
            miss += 1
            if found or miss > gap:               # once the plate is found its first failing line is its edge (a second plate
                break                             # or same-coloured footage past a gap is not part of it)
    return last


def _grow(buf: bytes, w: int, h: int, r: tuple[int, int, int, int], plate, tol: Tol) -> tuple[int, int, int, int]:
    """The plate's rectangle: the words' box pushed out one side at a time while the next row or column is still the plate's
    colour (to within the same tolerance the plate colour was found with, so footage a little off the plate is not taken in),
    looking a few lines past a failing one. The box may cut through glyphs or sit past the plate's edge: the rectangle is
    what the colour says, and is never smaller than the box."""
    x0, y0, x1, y1 = r
    gap = max(4, (y1 - y0) // 2)                # a glyph's stroke is a fraction of the line's height
    t = tol.plate_dist
    vcol = lambda x: _line_share(buf, w, plate, t, x, y0, y1, True) >= tol.edge_share          # noqa: E731
    nx0 = _extend(vcol, x0, 0, w, -1, gap) if x0 > 0 else x0
    nx1 = _extend(lambda x: vcol(x), x1 - 1, 0, w, 1, gap) + 1 if x1 < w else x1
    hrow = lambda y: _line_share(buf, w, plate, t, y, nx0, nx1, False) >= tol.edge_share      # noqa: E731
    ny0 = _extend(hrow, y0, 0, h, -1, gap) if y0 > 0 else y0
    ny1 = _extend(hrow, y1 - 1, 0, h, 1, gap) + 1 if y1 < h else y1
    return nx0, ny0, nx1, ny1


def _radius(buf: bytes, w: int, rect: tuple[int, int, int, int], plate, tol: Tol) -> int:
    """The top-left corner's radius in pixels. The left edge of a rounded plate reaches its full extent k rows below the top;
    for a circle of radius r that is k = r - sqrt(2r - 1) (to within a pixel), which is inverted here. 0 for a plate whose left
    edge is the picture's (a full-width band has square corners) or that is square from its first row."""
    x0, y0, x1, y1 = rect
    if x0 <= 0:
        return 0
    limit = min((y1 - y0) // 2, 120)
    t = tol.plate_dist
    for k in range(limit):
        row_left = next((x for x in range(x0, min(x1, x0 + limit + 2)) if dist(_px(buf, w, x, y0 + k), plate) <= t), None)
        if row_left is not None and row_left <= x0 + 1:
            if k == 0:
                return 0
            r = int(round(((1 + math.sqrt(2 * k)) ** 2 + 1) / 2))
            return (y1 - y0) // 2 if r >= 0.35 * (y1 - y0) else r          # a pill: the corner is half the height
    return min(limit, (y1 - y0) // 2)


def _pad_gap(buf: bytes, w: int, rect, g, plate) -> float:
    """How far the plate's colour moves across its padding outside the glyphs `g`: left to right, and top to bottom. A gradient
    plate has one colour at each end, which a ring around the words does not show. A side with less padding than 5 pixels
    (3 for top and bottom) is not looked at."""
    x0, y0, x1, y1 = rect
    gx0, gy0, gx1, gy1 = g
    gap = 0.0
    if gx0 - x0 >= 5 and x1 - gx1 >= 5:
        ys = range(gy0, gy1, max(1, (gy1 - gy0) // 8))
        left = [_px(buf, w, x, y) for x in range(x0 + 1, gx0 - 1, 2) for y in ys]
        right = [_px(buf, w, x, y) for x in range(gx1 + 1, x1 - 1, 2) for y in ys]
        if left and right:
            gap = dist(median_colour(left), median_colour(right))
    if gy0 - y0 >= 3 and y1 - gy1 >= 3:
        xs = range(gx0, gx1, max(1, (gx1 - gx0) // 16))
        top = [_px(buf, w, x, y) for y in range(y0 + 1, gy0) for x in xs]
        bottom = [_px(buf, w, x, y) for y in range(gy1, y1 - 1) for x in xs]
        if top and bottom:
            gap = max(gap, dist(median_colour(top), median_colour(bottom)))
    return gap


def measure_frame(rgb: bytes, w: int, h: int, box: list[float], tol: Tol = Tol()) -> dict:
    """One frame, one text box. {has_plate, plate, text, rect: [x0, y0, x1, y1] as fractions, box, spread, share, radius_px,
    pad_x, pad_y (1080 canvas, plate minus the glyphs' own extent), size_frac}. `has_plate` is False when no one colour fills
    the area round the words, or when what grows from them does not stand out beyond the glyphs on every side (a flat patch
    of footage): the other keys are then None. ValueError for a buffer of the wrong length or a box that is not four finite
    numbers with a positive size inside the picture."""
    if len(rgb) != w * h * 3:
        raise ValueError(f"rgb holds {len(rgb)} bytes, not {w}x{h}x3")
    if len(box) != 4 or any(not math.isfinite(v) for v in box) or box[2] <= 0 or box[3] <= 0 \
            or box[0] >= 1 or box[1] >= 1 or box[0] + box[2] <= 0 or box[1] + box[3] <= 0:
        raise ValueError(f"box {box!r} is not [x, y, w, h] with a positive size inside the picture")
    r = _rect(box, w, h)
    bh = r[3] - r[1]
    out = {"has_plate": False, "plate": None, "text": None, "rect": None, "box": [round(v, 4) for v in box],
           "spread": None, "share": 0.0, "radius_px": None, "pad_x": None, "pad_y": None,
           "size_frac": round(bh / h, 4)}
    plate, share, spread = _plate_colour(rgb, w, h, r, tol)
    if share < tol.plate_share and _box_share(rgb, w, r, plate, tol) >= tol.plate_share:
        share = max(share, tol.plate_share)            # the plate fills the box itself; the growth check below still has to find it standing out
    if share < tol.plate_share:
        plate, share, spread = _ring_colour(rgb, w, h, r, tol)
        if plate is None or share < tol.ring_share:
            out["share"], out["spread"] = round(share, 3), round(spread, 2)
            return out
    out["share"], out["spread"] = round(share, 3), round(spread, 2)
    text, glyphs = _glyphs(rgb, w, r, plate, tol)
    g = glyphs or r
    rect = _grow(rgb, w, h, r, plate, tol)
    # a plate stands out beyond its glyphs on every side (or runs to the picture's edge); a flat patch of footage grown from the
    # words does not, so it is not one
    grown = [g[0] - rect[0], g[1] - rect[1], rect[2] - g[2], rect[3] - g[3]]
    edge = [rect[0] == 0, rect[1] == 0, rect[2] == w, rect[3] == h]
    if any(v < 2 and not e for v, e in zip(grown, edge)):
        return out
    out["spread"] = round(max(spread, _pad_gap(rgb, w, rect, g, plate)), 2)
    scale = CANVAS / w
    out.update({
        "has_plate": True, "plate": hexc(plate), "text": hexc(text) if text else None,
        "rect": [round(rect[0] / w, 4), round(rect[1] / h, 4), round(rect[2] / w, 4), round(rect[3] / h, 4)],
        "radius_px": round(_radius(rgb, w, rect, plate, tol) * scale, 1),
        "pad_x": round(((rect[2] - rect[0]) - (g[2] - g[0])) * scale, 1),
        "pad_y": round(((rect[3] - rect[1]) - (g[3] - g[1])) * scale, 1)})
    return out


def combine(readings: list[dict], tol: Tol = Tol()) -> dict:
    """Frames of one stretch to one reading: the medians; `spread` also takes in how far apart the frames' plate colours are,
    so a plate that changes colour (or a gradient under moving footage) reads as low confidence. A stretch where fewer than
    half the frames showed a plate has none."""
    if not readings:
        raise ValueError("no frame to combine")
    withp = [r for r in readings if r["has_plate"]]
    first = readings[0]
    if len(withp) * 2 < len(readings):
        return {**first, "has_plate": False, "plate": None, "text": None, "rect": None, "radius_px": None,
                "pad_x": None, "pad_y": None, "frames": len(readings), "conf": "none",
                "spread": max((r["spread"] or 0.0 for r in readings), default=0.0)}
    plates = [unhex(r["plate"]) for r in withp]
    plate = median_colour(plates)
    texts = [unhex(r["text"]) for r in withp if r["text"]]
    frame_gap = max(dist(p, plate) for p in plates)
    spread = max(max(r["spread"] for r in withp), round(frame_gap, 2))

    def m(key):
        return round(_med([r[key] for r in withp]), 4 if key == "size_frac" else 1)

    rect = [round(_med([r["rect"][i] for r in withp]), 4) for i in range(4)]
    out = {"has_plate": True, "plate": hexc(plate), "text": hexc(median_colour(texts)) if texts else None, "rect": rect,
           "box": [round(_med([r["box"][i] for r in withp]), 4) for i in range(4)],
           "spread": round(spread, 2), "share": round(_med([r["share"] for r in withp]), 3),
           "radius_px": m("radius_px"), "pad_x": m("pad_x"), "pad_y": m("pad_y"), "size_frac": m("size_frac"),
           "frames": len(readings)}
    out["flags"] = flags(out)
    out["conf"] = "low" if spread > tol.low_spread or out["text"] is None or out["flags"] else "ok"
    return out


def flags(r: dict) -> list[str]:
    """Why a plate found from one kind of picture may be flat footage rather than a plate: a rectangle that runs to four edges of
    the picture, or to three with more than 30 percent of the height (a flat sky behind words grows to the whole picture or to
    the horizon), or a large plate (over a quarter of the picture) that is not full-width. One frame cannot tell a solid card
    from a flat wall, so such a stretch is reported with `conf: low` and the reason, for a person to look at."""
    x0, y0, x1, y1 = r["rect"]
    touch = sum((x0 <= 0.002, y0 <= 0.002, x1 >= 0.998, y1 >= 0.998))
    out = []
    if touch == 4 or (touch == 3 and (y1 - y0) > 0.3):
        out.append("fills_picture")
    elif (x1 - x0) < 0.97 and (x1 - x0) * (y1 - y0) > 0.25:
        out.append("large_plate")
    return out


def classify(r: dict, *, vertical_text: bool = False) -> str:
    """The element's kind from its measured look (rules, no model). `vertical_text`: the reader's box is much taller than wide."""
    if not r.get("has_plate"):
        return "side_note" if vertical_text else "plain"
    x0, y0, x1, y1 = r["rect"]
    wf, hf, cy = x1 - x0, y1 - y0, (y0 + y1) / 2
    if wf >= 0.97:
        if hf >= 0.8:
            return "card"
        return "legal_strip" if cy >= 0.85 else "band"
    return "callout"


def look(r: dict) -> dict:
    """The part of a reading that is the plate's look (what a style file keeps): colours, size, corner, padding, position."""
    x0, y0, x1, y1 = r["rect"]
    return {"plate": r["plate"], "text": r["text"], "radius_px": r["radius_px"], "pad_x": r["pad_x"], "pad_y": r["pad_y"],
            "w_frac": round(x1 - x0, 4), "h_frac": round(y1 - y0, 4),
            "pos": [round((x0 + x1) / 2, 3), round((y0 + y1) / 2, 3)], "size_frac": r["size_frac"]}


# ---- the text reader's lines to stretches (no word is kept: only the box, the length and when) ----

def _iou(a: list[float], b: list[float]) -> float:
    ax1, ay1, bx1, by1 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw, ih = max(0.0, min(ax1, bx1) - max(a[0], b[0])), max(0.0, min(ay1, by1) - max(a[1], b[1]))
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def merge_spans(frames: list[dict], *, min_conf: float = 0.5, min_span_s: float = 0.4, tol: Tol = Tol(), keep_text: bool = False) -> list[dict]:
    """[{t, lines: [{text, conf, box}]}] (the text reader's output, `t` in seconds) to stretches
    [{t_start, t_end, box, chars, conf, frames}]: a line is the same line in the next frame (or the one after, a missed
    read) when its box overlaps (`same_box`) and its text is alike (`same_text`). A stretch seen in one frame only and shorter
    than `min_span_s` is dropped (a stretch of two or more frames is kept). A line whose box is not four finite numbers with a
    positive size is skipped; a box is clamped into the picture. The words are used to tell lines apart and then thrown away, unless
    `keep_text`: each stretch then carries its last reading as `text`, for the caller to class and drop (a subtitle's highlighted words);
    nothing that writes a document may copy it."""
    open_: list[dict] = []
    done: list[dict] = []
    for fr in sorted(frames, key=lambda f: f["t"]):
        t = float(fr["t"])
        taken: set[int] = set()
        for ln in fr.get("lines", []):
            if ln.get("conf") is not None and ln["conf"] < min_conf:
                continue
            text = (ln.get("text") or "").strip()
            bx = ln.get("box") or []
            if not text or len(bx) != 4 or any(not math.isfinite(v) for v in bx) or bx[2] <= 0 or bx[3] <= 0:
                continue
            x0c, y0c = max(0.0, bx[0]), max(0.0, bx[1])
            ln = {**ln, "box": [x0c, y0c, min(1.0, bx[0] + bx[2]) - x0c, min(1.0, bx[1] + bx[3]) - y0c]}
            if ln["box"][2] <= 0 or ln["box"][3] <= 0:
                continue
            best, score = None, 0.0
            for k, s in enumerate(open_):
                if k in taken:
                    continue
                ov = _iou(s["_box"], ln["box"])
                if ov < tol.same_box:                  # the cheap test first: most pairs are far apart
                    continue
                sim = difflib.SequenceMatcher(None, s["_text"], text).ratio()
                if sim >= tol.same_text and sim + ov > score:
                    best, score = k, sim + ov
            if best is None:
                open_.append({"_text": text, "_box": list(ln["box"]), "boxes": [list(ln["box"])], "t_start": t, "t_end": t,
                              "confs": [ln.get("conf") if ln.get("conf") is not None else 1.0], "frames": 1, "_miss": 0})
                taken.add(len(open_) - 1)
            else:
                s = open_[best]
                s["_text"], s["_box"] = text, list(ln["box"])
                s["boxes"].append(list(ln["box"]))
                s["t_end"] = t
                s["confs"].append(ln.get("conf") if ln.get("conf") is not None else 1.0)
                s["frames"] += 1
                s["_miss"] = 0
                taken.add(best)
        keep = []
        for k, s in enumerate(open_):
            if k not in taken:
                s["_miss"] += 1
            (keep if s["_miss"] <= 1 else done).append(s)
        open_ = keep
    out = []
    for s in done + open_:
        if s["t_end"] - s["t_start"] < min_span_s - 1e-9 and s["frames"] < 2:
            continue
        box = [round(_med([b[i] for b in s["boxes"]]), 4) for i in range(4)]
        row = {"t_start": round(s["t_start"], 2), "t_end": round(s["t_end"], 2), "box": box,
               "chars": len(s["_text"]), "conf": round(sum(s["confs"]) / len(s["confs"]), 3), "frames": s["frames"]}
        if keep_text:
            row["text"] = s["_text"]
        out.append(row)
    out.sort(key=lambda s: (s["t_start"], s["box"][1]))
    return out


def sample_times(t_start: float, t_end: float) -> list[float]:
    """When to look at a stretch: a quarter in, the middle, a quarter from the end (the middle alone for a short one)."""
    d = t_end - t_start
    if d < 0.5:
        return [round((t_start + t_end) / 2, 2)]
    return [round(t_start + d * f, 2) for f in (0.25, 0.5, 0.75)]
