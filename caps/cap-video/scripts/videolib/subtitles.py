"""Subtitles as a kind of on-screen element: find the track and measure its style.

A subtitle is not one plate but a line of words that changes with the speech, stays where it is and is on for most of the
film. `elements.merge_spans` gives one stretch per displayed line; this module turns the stretches into

    split_platform(spans, duration, tol)   the platform's own marks (a watermark, an account handle) set apart, counted, never measured
    find_tracks(spans, duration, tol)      stretches that sit at one height, change, and cover most of the film: one track each
    measure_cue(rgb, w, h, box, ...)       one frame, one subtitle line: fill, stroke, shadow, plate, size, font class, highlight
    combine_cues(cues, ...)                the cues of a track to one `style` and its confidence

**No word is kept.** The text reader's words tell one line from another and are thrown away: a style holds colours,
sizes and positions. `highlight_classes` is left null: nothing here reads what a highlighted word says.
**The font is a class** (`heavy`, `regular`, `serif`), never a name: how heavy the stems are against the height of the glyph and
how thick the horizontal strokes are against the vertical ones. A rounded face or a brush face is not told apart (draft).

How the pixels are read (no model, standard library only). The words' box and a margin are cut out. A pixel is *flat* when its
four neighbours are within `flat_dist` of it: the inside of a glyph, of a stroke, of a plate, never footage grain. The flat pixels
are grouped by colour into clusters. A cluster is **text** when it is thin (`thin_share` of its pixels have a pixel of another
colour next to them): glyphs, outlines and shadows are thin, a wall or a sky is not. The biggest text cluster is the base; a
cluster whose columns lie on the base's columns is attached to it (the stroke and the shadow of the same words), a cluster whose
columns lie elsewhere is a sibling (the highlighted words). Among the attached ones the **fill** is the one the others cover: a
stroke is next to the footage and the fill is not (`shielded_share`). The **stroke** is the cluster round the fill, its width
how far it reaches past the fill on every side; the **shadow** is the copy that reaches past on two sides only, its offset
how far. The highlight is a sibling in another colour, taller than the fill by `highlight_scale`, and its share of the line is
counted by ink (a character grown by s has s squared the ink). Every measure carries what it could not read as a flag, and a
reading with no colour at all is `conf: none`, never a number made up.

Numbers a host may tune come in as arguments (`SubTol`), read by the caller from limits.json.

From video-creatives-skill-pack@ee2bb571:recipes/lib/subtitles.py.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass

from . import elements as el

# the style's keys, all always present (None when not measured)
STYLE_KEYS = ("cues", "measured", "cover", "lines", "chars_per_line", "max_chars",
              "fill", "stroke", "stroke_w", "shadow", "bg", "bg_full_width", "bg_pad_x", "bg_pad_y", "bg_radius",
              "y", "size", "size_frac", "max_w", "font_class",
              "highlight_fill", "highlight_scale", "highlight_share", "highlight_lines", "highlight_classes")
FONT_CLASSES = ("heavy", "regular", "serif")
MAX_CLUSTERS = 6
FULL_WIDTH = 0.97                   # a plate this wide (a share of the picture's) goes across it, as elements.classify has it
_PLATFORM = re.compile(r"^\s*[@＠]|抖音号|小红书号|快手号|视频号|\bID\s*[:：]", re.IGNORECASE)


@dataclass(frozen=True)
class SubTol:
    """The numbers the subtitle measures use (the caller reads them from the registry)."""
    min_cues: int = 4               # a track has at least this many different lines
    min_cover: float = 0.5          # ... and its lines are on for this share of the film
    min_part: float = 0.15          # ... or, when the film changes style, this share of it, the styles together being on for `min_cover`
    min_distinct: float = 0.6       # ... and at least this share of its lines are different words (a ticker that repeats is not speech)
    y_band: float = 0.03            # lines whose centres are this near (share of the picture's height) are at one height
    size_ratio: float = 1.4         # ... and whose word heights are within this ratio
    sample_cues: int = 24           # at most this many lines of a track are measured
    flat_dist: float = 30.0         # a pixel is flat when its four neighbours are within this colour distance
    cluster_dist: float = 40.0      # flat pixels this near one colour are looked at together when its clusters are found
    cluster_tight: float = 14.0     # a pixel belongs to a colour cluster within this distance (ringing and compression stay inside it)
    pure_share: float = 0.7         # a text cluster: this share of the flat pixels near its colour lie within `cluster_tight` of it (footage grain does not)
    cluster_min: float = 0.005      # a cluster has at least this share of the measured area in flat pixels
    thin_share: float = 0.2         # a text cluster has this share of its pixels next to a pixel of another colour
    attach_overlap: float = 0.6     # a cluster is the base's stroke or shadow when this share of its columns are the base's
    sibling_overlap: float = 0.35   # ... a sibling (highlight) when less than this share is
    shielded_share: float = 0.05    # a cluster the footage touches no more than this is covered by another (the fill inside a stroke)
    plate_max_height: float = 3.0   # a plate is at most this many line heights tall (taller is flat footage read as a plate)
    min_stroke_px: float = 1.5      # an outline thinner than this (pixels of a 1080-wide picture) is none
    min_offset_px: float = 2.5      # a shadow offset below this in both directions (pixels of a 1080-wide picture) is none
    heavy_stem: float = 0.12        # stem width over glyph height at or above this is a heavy face
    serif_ratio: float = 0.65       # horizontal strokes this much thinner than the vertical ones: a serif face
    watermark_cover: float = 0.8    # a mark in a corner on this share of the film is the platform's or the account's
    long_share: float = 0.8         # a stretch on for this share of the film is not a line of speech
    stack_x: float = 0.12           # lines of one caption have centres this near across (share of the picture's width)
    stack_gap_min: float = 0.7      # ... and the next line is at least this many line heights away
    stack_gap_max: float = 2.5      # ... and at most this many
    stack_overlap: float = 0.3      # ... and on together for this share of the shorter one's time
    twin_overlap: float = 0.5       # two tracks on together for this share of the shorter one's time are two sets of captions of one film
    corner_x: float = 0.3           # a corner mark's centre is this near a side of the picture (share of its width)
    corner_y: float = 0.12          # ... and this near the top or the foot (share of its height)
    corner_h: float = 0.05          # ... and its words are lower than this (share of the picture's height)
    hl_min_height: float = 0.7      # a highlight's glyphs are at least this many times the fill's height
    hl_max_height: float = 2.0      # ... and at most this many
    hl_min_scale: float = 1.03      # a highlight taller than the fill by less than this is the same size
    plate_max_height: float = 3.0   # a plate is at most this many line heights tall (taller is flat footage read as a plate)
    plate_min_pad: float = 0.5      # a plate's padding (top and bottom together) is at least this share of the glyph height: tighter is an outline
    layer_max: float = 0.3          # an outline wider or a shadow further than this share of the glyph height is not one (footage read as a layer)
    bg_share: float = 0.6           # a colour that fills more than this share of the ring of picture round the words' box is the ground (flat footage), not the words
    touch_share: float = 0.1        # an outline touches at least this share of the fill's pixels
    low_spread: float = 15.0        # colours of the lines more apart than this: low confidence


def _med(v):
    return statistics.median(v)


def _d2(p, q) -> int:
    """The squared RGB distance (no root, no generator: this runs a million times in a frame)."""
    a, b, c = p[0] - q[0], p[1] - q[1], p[2] - q[2]
    return a * a + b * b + c * c


def _pct(v: list[float], q: float) -> float:
    s = sorted(v)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


# ---- the platform's own marks ----

def is_marker(text: str) -> bool:
    """Text that names the platform's account mark (an @ handle, `抖音号`, an id label): the words are looked at here and not kept."""
    return bool(_PLATFORM.search(text or ""))


def split_platform(spans: list[dict], duration_s: float, tol: SubTol = SubTol()) -> tuple[list[dict], list[dict]]:
    """(the rest, the platform's marks). A mark is a stretch of an account's handle or id label (by its words), or small words in a
    corner of the picture that are on for most of the film (a watermark). They are set apart and counted, never measured as a style."""
    rest, marks = [], []
    for s in spans:
        x, y, bw, bh = s["box"]
        cx, cy = x + bw / 2, y + bh / 2
        corner = (cx < tol.corner_x or cx > 1 - tol.corner_x) and (cy < tol.corner_y or cy > 1 - tol.corner_y) and bh < tol.corner_h
        long = duration_s > 0 and (s["t_end"] - s["t_start"]) >= tol.watermark_cover * duration_s
        (marks if is_marker(s.get("text", "")) or (corner and long) else rest).append(s)
    return rest, marks


# ---- the track ----

def _cy(s):
    return s["box"][1] + s["box"][3] / 2


def _cx(s):
    return s["box"][0] + s["box"][2] / 2


def _ivals(spans: list[dict], step: float = 0.0) -> list[tuple[float, float]]:
    """The seconds any of the stretches is on, as sorted separate intervals. A stretch ends at the last frame the reader saw it in, so it
    is on for one reading's step more than `t_end` says (`step`, the reader's own)."""
    out: list[list[float]] = []
    for s in sorted(spans, key=lambda s: s["t_start"]):
        a, b = s["t_start"], s["t_end"] + step
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _len(iv: list[tuple[float, float]]) -> float:
    return sum(b - a for a, b in iv)


def _inter(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    """Seconds two interval lists are both on (two pointers over the sorted lists)."""
    i = j = 0
    tot = 0.0
    while i < len(a) and j < len(b):
        tot += max(0.0, min(a[i][1], b[j][1]) - max(a[i][0], b[j][0]))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return tot


def _lines(spans: list[dict]) -> int:
    """The most stretches on at one moment."""
    ev = sorted([(s["t_start"], 1) for s in spans] + [(s["t_end"], -1) for s in spans], key=lambda e: (e[0], -e[1]))
    best = cur = 0
    for _, d in ev:
        cur += d
        best = max(best, cur)
    return max(1, best)


def find_tracks(spans: list[dict], duration_s: float, tol: SubTol = SubTol(), step: float = 0.0) -> tuple[list[dict], list[dict], dict]:
    """(tracks, the stretches that are not in one, {overlay_dropped}). Stretches at one height (`y_band`, `size_ratio`) are a line of
    words; lines stacked one over the other at one place and on together are one subtitle of several lines; a line set that has
    `min_cues` different stretches (and not one phrase on a loop) and is on for `min_cover` of the film is a track. A track that is on
    together with a clearer one (more of the film, surer reading) is the other set of captions of a film that has two: it is dropped
    and counted, the clearer one carries the flag `overlay`. A film with no such track but several line sets that each cover
    `min_part` of the film, one after the other (no two on together) and together `min_cover`, has a track for each (a change of style).
    Stretches seen for most of the film (`long_share`) are not lines of speech; the stretches of a set that is not kept stay in the rest.
    `step` is the seconds between two readings of the text reader (a stretch is on for one more step than its `t_end`)."""
    pool = [s for s in spans if duration_s <= 0 or (s["t_end"] - s["t_start"]) < tol.long_share * duration_s]
    groups: list[dict] = []
    for s in sorted(pool, key=_cy):
        for g in groups:
            if abs(_cy(s) - g["cy"]) <= tol.y_band and max(s["box"][3], g["h"]) / max(1e-9, min(s["box"][3], g["h"])) <= tol.size_ratio:
                g["m"].append(s)
                g["sy"] += _cy(s)
                g["sh"] += s["box"][3]
                g["cy"], g["h"] = g["sy"] / len(g["m"]), g["sh"] / len(g["m"])
                break
        else:
            groups.append({"m": [s], "cy": _cy(s), "h": s["box"][3], "sy": _cy(s), "sh": s["box"][3]})
    groups = [g for g in groups if len(g["m"]) >= 2]
    for g in groups:
        g["iv"] = _ivals(g["m"], step)
        g["on"] = _ivals(g["m"])
        g["cx"] = _med([_cx(x) for x in g["m"]])
    # stacked lines of one caption: the same place across, the next line one line height away, on together
    parent = list(range(len(groups)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, a in enumerate(groups):
        for j in range(i + 1, len(groups)):
            b = groups[j]
            gap = abs(a["cy"] - b["cy"]) / max(1e-9, min(a["h"], b["h"]))
            if (abs(a["cx"] - b["cx"]) <= tol.stack_x and tol.stack_gap_min <= gap <= tol.stack_gap_max
                    and max(a["h"], b["h"]) / max(1e-9, min(a["h"], b["h"])) <= tol.size_ratio
                    and _inter(a["on"], b["on"]) >= tol.stack_overlap * min(_len(a["on"]), _len(b["on"]))):
                parent[root(j)] = root(i)
    merged: dict[int, list[dict]] = {}
    for i, g in enumerate(groups):
        merged.setdefault(root(i), []).append(g)
    cands = []
    for parts in merged.values():
        members = sorted((s for g in parts for s in g["m"]), key=lambda s: (s["t_start"], s["box"][1]))
        primary = max(parts, key=lambda g: len(g["m"]))["m"]
        iv = _ivals(members, step)
        on = _ivals(members)
        cover = min(1.0, _len(iv) / duration_s) if duration_s > 0 else 0.0
        texts = [s["text"] for s in primary if "text" in s]
        distinct = len(set(texts)) / len(texts) if texts else 1.0
        if len(primary) < tol.min_cues or distinct < tol.min_distinct:
            continue
        cands.append({"spans": members, "cues": len(primary), "lines": _lines(members), "cover": round(cover, 3), "iv": iv, "on": on,
                      "t_start": min(s["t_start"] for s in members), "t_end": max(s["t_end"] for s in members),
                      "y": round(sum(g["cy"] for g in parts) / len(parts), 4), "flags": [],
                      "conf": sum(s["conf"] for s in members) / len(members)})
    # the sets that cover most of the film, clearest first; one on together with a clearer one is the other captions of the film
    kept: list[dict] = []
    dropped = 0
    whole = sorted((t for t in cands if t["cover"] >= tol.min_cover), key=lambda t: -(t["cover"] * t["conf"]))
    gone: list[dict] = []
    for t in whole:
        twin = next((k for k in kept if _inter(k["on"], t["on"]) >= tol.twin_overlap * min(_len(k["on"]), _len(t["on"]))), None)
        if twin is None:
            kept.append(t)
        else:
            dropped += 1
            gone.append(t)
            if "overlay" not in twin["flags"]:
                twin["flags"].append("overlay")
    if not whole and duration_s > 0:
        # a film that changes style: sets that each cover part of it, one after the other, and together most of it
        chosen: list[dict] = []
        for t in sorted((t for t in cands if t["cover"] >= tol.min_part), key=lambda t: -(t["cover"] * t["conf"])):
            if all(_inter(c["on"], t["on"]) < 0.1 * _len(t["on"]) for c in chosen):
                chosen.append(t)
        if len(chosen) > 1 and _len(_ivals([s for c in chosen for s in c["spans"]], step)) / duration_s >= tol.min_cover:
            kept = chosen
    kept.sort(key=lambda t: t["t_start"])
    taken = {id(s) for t in [*kept, *gone] for s in t["spans"]}
    for t in kept:
        t.pop("iv", None)
        t.pop("on", None)
    return kept, [s for s in spans if id(s) not in taken], {"overlay_dropped": dropped}


def sample_spans(track: dict, n: int) -> list[dict]:
    """At most `n` of a track's lines, evenly through the film (all when there are fewer)."""
    sp = track["spans"]
    if len(sp) <= n:
        return list(sp)
    return [sp[round(i * (len(sp) - 1) / (n - 1))] for i in range(n)] if n > 1 else [sp[len(sp) // 2]]


# ---- one frame: clusters of colour ----

def _grid(rgb: bytes, w: int, r: tuple[int, int, int, int]):
    x0, y0, x1, y1 = r
    rw = x1 - x0
    pix: list[tuple[int, int, int]] = []
    for y in range(y0, y1):
        row = rgb[(y * w + x0) * 3:(y * w + x1) * 3]
        pix.extend(zip(row[0::3], row[1::3], row[2::3]))
    return rw, y1 - y0, pix


def _flat(pix, rw: int, rh: int, d: float) -> bytearray:
    """1 for a pixel that is flat along a line: both its left and right neighbours, or both its upper and lower ones, are within `d`
    of it (the inside of a stroke two pixels thick is flat up and down and not across; footage grain is neither)."""
    d2 = d * d
    out = bytearray(rw * rh)

    def same(p, q):
        return (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2 <= d2
    for y in range(1, rh - 1):
        for x in range(1, rw - 1):
            i = y * rw + x
            p = pix[i]
            if (same(p, pix[i - 1]) and same(p, pix[i + 1])) or (same(p, pix[i - rw]) and same(p, pix[i + rw])):
                out[i] = 1
    return out


def _clusters(pix, flat, tol: SubTol) -> list[tuple[int, int, int]]:
    """The colours of the flat pixels, biggest first (a 16-level bin and its neighbours, refined to the median)."""
    left = [i for i in range(len(pix)) if flat[i]]
    need = max(6, int(tol.cluster_min * len(pix)))
    dd = tol.cluster_dist ** 2
    out: list[tuple[int, int, int]] = []
    tt = tol.cluster_tight ** 2
    for _ in range(3 * MAX_CLUSTERS):
        if len(out) >= MAX_CLUSTERS or len(left) < need:
            break
        count: dict[tuple[int, int, int], int] = {}
        for i in left:
            p = pix[i]
            k = (p[0] >> 4, p[1] >> 4, p[2] >> 4)
            count[k] = count.get(k, 0) + 1
        best = max(count, key=lambda k: sum(count.get((k[0] + a, k[1] + b, k[2] + c), 0)
                                            for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)))
        near = [i for i in left if abs((pix[i][0] >> 4) - best[0]) <= 1 and abs((pix[i][1] >> 4) - best[1]) <= 1
                and abs((pix[i][2] >> 4) - best[2]) <= 1]
        if len(near) < need:
            break
        seed = el.median_colour([pix[i] for i in near])
        mine = [i for i in left if _d2(pix[i], seed) <= dd]
        col = el.median_colour([pix[i] for i in mine])
        left = [i for i in left if _d2(pix[i], col) > dd]
        if any(el.dist(col, o) <= tol.cluster_dist / 2 for o in out):
            continue
        if sum(1 for i in mine if _d2(pix[i], col) <= tt) < tol.pure_share * len(mine):
            continue                                             # footage, a spread of values: it does not take a place among the colours of words
        out.append(col)
    return out


def _pure(pix, flat, cols, tol: SubTol) -> list[float]:
    """For each cluster colour, the share of the flat pixels within `cluster_dist` of it that are within `cluster_tight` of it: a text colour
    is one value (ringing aside), the grain of footage is a spread of values."""
    fl = [p for i, p in enumerate(pix) if flat[i]]
    dd, tt = tol.cluster_dist ** 2, tol.cluster_tight ** 2
    out = []
    for c in cols:
        near = tight = 0
        for p in fl:
            d = _d2(p, c)
            if d <= dd:
                near += 1
                tight += d <= tt
        out.append(tight / near if near else 0.0)
    return out


def _label(pix, cols, dist_max: float) -> list[int]:
    """The cluster each pixel is in (the nearest colour within `dist_max`), -1 for none."""
    lim = dist_max * dist_max
    lab = [-1] * len(pix)
    cache: dict[tuple[int, int, int], int] = {}
    for i, p in enumerate(pix):
        k = cache.get(p)
        if k is None:
            bd, k = lim, -1
            for n, c in enumerate(cols):
                d = _d2(p, c)
                if d <= bd:
                    bd, k = d, n
            cache[p] = k
        lab[i] = k
    return lab


_RIM = tuple((ex, ey) for ex in range(-2, 3) for ey in range(-2, 3) if (ex, ey) != (0, 0))
_N8 = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1))


def _thin(lab, rw: int, rh: int, k: int, idx: list[int]) -> float:
    """The share of cluster `k`'s pixels with a pixel of another label within two pixels (a glyph or an outline is thin, a wall is not)."""
    hit = 0
    for i in idx:
        y, x = divmod(i, rw)
        for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            nx, ny = x + dx, y + dy
            if not (0 <= nx < rw and 0 <= ny < rh) or lab[ny * rw + nx] != k:
                hit += 1
                break
    return hit / len(idx) if idx else 0.0


def _exposed(lab, rw: int, rh: int, k: int, idx: list[int]) -> float:
    """The share of cluster `k`'s pixels that touch something that is not text: footage, a plate, or a clean edge. A pixel between two text
    colours (the anti-aliased rim of a glyph inside its outline) has a neighbour of another text colour itself and is not that."""
    hit = 0
    for i in idx:
        y, x = divmod(i, rw)
        for dx, dy in _N8:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < rw and 0 <= ny < rh):
                hit += 1                                         # past the area looked at: the outside
                break
            j = ny * rw + nx
            if lab[j] >= 0:
                continue                                         # a text colour: a layer on this one (or itself), not the outside
            if any(0 <= nx + ex < rw and 0 <= ny + ey < rh and lab[(ny + ey) * rw + nx + ex] not in (-1, k) for ex, ey in _RIM):
                continue                                         # the rim between two text colours (a compressed film blurs it over two pixels)
            hit += 1
            break
    return hit / len(idx) if idx else 0.0


def _coords(idx: list[int], rw: int):
    return [i % rw for i in idx], [i // rw for i in idx]


def _bbox(idx: list[int], rw: int) -> tuple[float, float, float, float]:
    """The box of a cluster: the columns and rows that hold at least 3 of its pixels (a stray pixel of footage is not an edge)."""
    cx: dict[int, int] = {}
    cy: dict[int, int] = {}
    for i in idx:
        cx[i % rw] = cx.get(i % rw, 0) + 1
        cy[i // rw] = cy.get(i // rw, 0) + 1
    xs = [x for x, n in cx.items() if n >= 3] or list(cx)
    ys = [y for y, n in cy.items() if n >= 3] or list(cy)
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def _cols(idx: list[int], rw: int) -> set[int]:
    c: dict[int, int] = {}
    for i in idx:
        c[i % rw] = c.get(i % rw, 0) + 1
    return {x for x, n in c.items() if n >= 2}


def _runs(mask: set[int], rw: int, rh: int, vertical: bool) -> list[int]:
    out = []
    if not vertical:
        for y in range(rh):
            n = 0
            for x in range(rw + 1):
                if x < rw and y * rw + x in mask:
                    n += 1
                elif n:
                    out.append(n)
                    n = 0
    else:
        for x in range(rw):
            n = 0
            for y in range(rh + 1):
                if y < rh and y * rw + x in mask:
                    n += 1
                elif n:
                    out.append(n)
                    n = 0
    return out


def _extents(base: tuple, layer: tuple, scale: float) -> list[float]:
    """How far `layer`'s box reaches past `base`'s on the left, right, top and bottom (pixels of a 1080-wide picture)."""
    return [(base[0] - layer[0]) * scale, (layer[2] - base[2]) * scale, (base[1] - layer[1]) * scale, (layer[3] - base[3]) * scale]


def _edge_fix(ext: list[float], layer: tuple, rw: int, rh: int) -> list[float]:
    """A layer cannot be seen past the edge of the area looked at (the picture's edge, or a reader's box smaller than its words): the sides it is
    cut at are unknown. When the sides that are not cut are outside the base and agree, it is an outline, and the cut sides are their value
    (an outline is one width all round, not a shadow)."""
    cut = [layer[0] <= 0, layer[2] >= rw, layer[1] <= 0, layer[3] >= rh]
    rest = [v for v, c in zip(ext, cut) if not c]
    if not any(cut) or len(rest) < 2 or min(rest) < 0.5 or max(rest) - min(rest) > 1.0:
        return ext
    return [sum(rest) / len(rest) if c else v for v, c in zip(ext, cut)]


def _stroke_shadow(ext: list[float], tol: SubTol) -> tuple[float, tuple[float, float] | None]:
    """(stroke width, shadow offset or None) from how far one cluster reaches past what it lies on. All four sides alike: an outline.
    Two sides only (the others inside the base): a shadow behind the words, its offset half the spread. All sides outside but two more
    than the other two: an outline of one colour with its shadow, the offset the difference."""
    l, r, t, b = ext
    if min(ext) < -0.5:
        dx, dy = (r - l) / 2, (b - t) / 2
        return 0.0, ((round(dx, 1), round(dy, 1)) if max(abs(dx), abs(dy)) >= tol.min_offset_px else None)
    s = min(ext)
    dx, dy = r - l, b - t
    sh = (round(dx, 1), round(dy, 1)) if max(abs(dx), abs(dy)) >= tol.min_offset_px else None
    if sh is None:
        s = sum(ext) / 4
    return (round(s, 1) if s >= tol.min_stroke_px else 0.0), sh


def measure_cue(rgb: bytes, w: int, h: int, box: list[float], tol: SubTol = SubTol(), plate_tol: el.Tol = el.Tol(),
                neighbours: list[list[float]] | None = None) -> dict:
    """One frame, one line of subtitle words. {fill, stroke, stroke_w, shadow: {dx, dy, color}|None, plate: the plate's look or None,
    size (pixels of a 1080-wide picture), size_frac, font_class, stem, highlight: {fill, scale, ink, runs} | None, flags, spread, ok}.
    `ok` is False when no word colour could be read (nothing is made up). `neighbours`: the boxes of other lines on at the same time: the
    area looked at stops half way to a line above or below, so that the line next to it is not read as a layer of this one."""
    pl = el.measure_frame(rgb, w, h, box, plate_tol)
    r = el._rect(box, w, h)
    m = max(4, (r[3] - r[1]) // 3)
    reg = [max(0, r[0] - m), max(0, r[1] - m), min(w, r[2] + m), min(h, r[3] + m)]
    for nb in neighbours or []:
        n = el._rect(nb, w, h)
        if n[2] <= r[0] or n[0] >= r[2]:
            continue                                             # not over or under this line
        if n[1] >= r[3]:
            reg[3] = min(reg[3], (r[3] + n[1]) // 2)
        elif n[3] <= r[1]:
            reg[1] = max(reg[1], (n[3] + r[1] + 1) // 2)
    reg = tuple(reg)
    rw, rh, pix = _grid(rgb, w, reg)
    flags: list[str] = []
    out = {"ok": False, "fill": None, "stroke": None, "stroke_w": 0.0, "shadow": None, "plate": None, "size": None, "size_frac": None,
           "font_class": None, "stem": None, "highlight": None, "flags": flags, "spread": 0.0, "box": [round(v, 4) for v in box]}
    flat = _flat(pix, rw, rh, tol.flat_dist)
    cols = _clusters(pix, flat, tol)
    bg_k = None
    if pl["has_plate"]:
        near = [(el.dist(el.unhex(pl["plate"]), c), k) for k, c in enumerate(cols)]
        if near and min(near)[0] <= tol.cluster_dist:
            bg_k = min(near)[1]
    lab = _label(pix, cols, tol.cluster_tight)
    members = {k: [i for i, v in enumerate(lab) if v == k] for k in range(len(cols))}
    pure = _pure(pix, flat, cols, tol)
    need = max(6, int(tol.cluster_min * len(pix)))
    bx0, by0, bx1, by1 = r[0] - reg[0], r[1] - reg[1], r[2] - reg[0], r[3] - reg[1]
    ring = [i for i in range(len(pix)) if not (bx0 <= i % rw < bx1 and by0 <= i // rw < by1)]
    ring_set = set(ring)
    ring_share = {k: (sum(1 for i in members[k] if i in ring_set) / len(ring) if ring else 0.0) for k in members}

    def text_clusters(skip):
        return [k for k in members if k != skip and len(members[k]) >= need and ring_share[k] <= tol.bg_share and pure[k] >= tol.pure_share
                and _thin(lab, rw, rh, k, members[k]) >= tol.thin_share]
    text_k = text_clusters(bg_k)
    plate_look = None
    if pl["has_plate"]:
        plate_look = el.look(pl)
        if (pl["rect"][3] - pl["rect"][1]) > tol.plate_max_height * pl["size_frac"]:       # flat footage behind the words, not a plate round them
            plate_look, bg_k = None, None
            flags.append("plate_is_footage")
            text_k = text_clusters(None)
        # an outline hugging the words is not a plate: a plate stands out past the words by more than an outline's width and is one solid colour
        glyph_px = pl["size_frac"] * h * el.CANVAS / w
        if min(pl["pad_x"], pl["pad_y"]) < tol.plate_min_pad * glyph_px and pl["rect"][2] - pl["rect"][0] < FULL_WIDTH:
            plate_look, bg_k = None, None
            flags.append("plate_or_outline")
            text_k = text_clusters(None)
    if not text_k:
        flags.append("no_word_colour")
        out["plate"] = plate_look
        return out
    lab_t = [v if v in text_k else -1 for v in lab]
    tc = {k: cols[k] for k in text_k}
    scale = el.CANVAS / w
    expo = {k: _exposed(lab_t, rw, rh, k, members[k]) for k in text_k}
    covered = [k for k in text_k if expo[k] <= tol.shielded_share] if len(text_k) >= 2 else []
    stroke_k = shadow_k = None
    siblings: list[int] = []
    def touching(k, targets):
        """The share of cluster `k`'s pixels next to a pixel of one of `targets`: an outline or a shadow is on the words, footage is not."""
        n = sum(1 for i in members[k] if any(0 <= (i % rw + dx) < rw and 0 <= (i // rw + dy) < rh
                                             and lab_t[(i // rw + dy) * rw + i % rw + dx] in targets for dx, dy in _N8))
        return n / max(1, len(members[k]))
    if covered:
        # an outline: the colours it covers (the footage does not touch them) are the words, the fill and the highlight; the rest are its layers.
        # The fill is the words' colour of the smaller glyphs (a highlight is taller, never shorter), the bigger ink among alike heights
        hs = {k: (lambda b: b[3] - b[1])(_bbox(members[k], rw)) for k in covered}
        alike = [k for k in covered if hs[k] <= min(hs.values()) * 1.05]
        fill = max(alike, key=lambda k: len(members[k]))
        if len(alike) > 1 and sorted(len(members[k]) for k in alike)[-1] < 2 * sorted(len(members[k]) for k in alike)[-2]:
            flags.append("roles_unsure")                         # two word colours of one height, about as much of each: which is the fill is a guess
        cset = {k: _cols(members[k], rw) for k in covered}
        siblings = []
        for k in covered:
            if k != fill:
                if len(cset[k] & cset[fill]) / max(1, len(cset[k])) < tol.sibling_overlap:
                    siblings.append(k)                           # on other columns than the fill: other words
                else:
                    flags.append("cluster_unplaced")
        rest = sorted((k for k in text_k if k not in covered), key=lambda k: -touching(k, [fill, *siblings]))
    else:
        # nothing covers the words: the biggest colour is the fill; a colour on its columns is a shadow (or an outline too thin to cover), a colour
        # on other columns is another set of words, the highlight
        fill = max(text_k, key=lambda k: len(members[k]))
        cset = {k: _cols(members[k], rw) for k in text_k}
        rest = []
        for k in text_k:
            if k == fill:
                continue
            ov = len(cset[k] & cset[fill]) / max(1, len(cset[k]))
            if ov >= tol.attach_overlap:
                rest.append(k)
            elif ov < tol.sibling_overlap:
                siblings.append(k)
            else:
                flags.append("cluster_unplaced")
    on_words, kept_layers = [fill, *siblings], []
    for k in rest:                                               # an outline is next to the words, a shadow next to the words or the outline; a wall behind them is neither
        if touching(k, on_words + (kept_layers if kept_layers else [])) >= tol.touch_share:
            kept_layers.append(k)
        else:
            flags.append("layer_not_on_words")
    rest = kept_layers
    if rest:
        stroke_k = rest[0]                                       # told an outline from a shadow by how it reaches past the words
        if len(rest) > 1:
            shadow_k = rest[1]
            flags.append("layers_many")
    fb = _bbox(members[fill], rw)
    gh = max(1.0, fb[3] - fb[1])
    # the highlighted words: a sibling in another colour, about the fill's height, inside the line, shielded as the fill is
    hl, hl_k, hl_mk = None, None, []
    lo, hi = (r[0] - reg[0]) - m // 2, (r[2] - reg[0]) + m // 2             # the line's own columns: footage beside it is not the line's
    for k in sorted(siblings, key=lambda k: -len(members[k])):
        mk = [i for i in members[k] if lo <= i % rw < hi]
        if len(mk) < max(6, int(tol.cluster_min * len(pix))):
            continue
        bb = _bbox(mk, rw)
        hh = bb[3] - bb[1]
        if not tol.hl_min_height * gh <= hh <= tol.hl_max_height * gh:
            continue
        xs = sorted(_cols(mk, rw))
        runs, gap = [], max(3, int(0.5 * gh))
        for x in xs:
            if runs and x - runs[-1][1] <= gap:
                runs[-1][1] = x
            else:
                runs.append([x, x])
        hl_k, hl_mk = k, mk
        hl = {"fill": el.hexc(tc[k]), "scale": round(hh / gh, 2), "ink": [len(mk), len(members[fill])],
              "runs": [[round((a + reg[0]) / w, 4), round((b + 1 + reg[0]) / w, 4)] for a, b in runs], "x0": round(r[0] / w, 4),
              "w": round((r[2] - r[0]) / w, 4)}
        if len(siblings) > 1:
            flags.append("highlight_many")
        break
    out["ok"] = True
    out["fill"] = el.hexc(tc[fill])
    out["size"] = round(gh * scale, 1)
    out["size_frac"] = round(gh / h, 4)
    words = members[fill] + (hl_mk if hl_k is not None else [])          # the highlighted words are inside the outline too
    base_box = _bbox(words, rw)
    under = base_box
    if stroke_k is not None:
        sbox = _bbox(members[stroke_k], rw)
        s, sh = _stroke_shadow(_edge_fix(_extents(base_box, sbox, scale), sbox, rw, rh), tol)
        if s <= 0 and sh is not None and shadow_k is None:           # no outline: this cluster is the shadow
            out["shadow"] = {"dx": sh[0], "dy": sh[1], "color": el.hexc(tc[stroke_k])}
        else:
            out["stroke"], out["stroke_w"] = el.hexc(tc[stroke_k]), s
            if sh is not None and shadow_k is None:
                out["shadow"] = {"dx": sh[0], "dy": sh[1], "color": el.hexc(tc[stroke_k])}
            if s <= 0:
                out["stroke"] = None
                flags.append("stroke_not_measured")
            under = _bbox(members[stroke_k] + words, rw)
    if shadow_k is not None:
        dbox = _bbox(members[shadow_k], rw)
        s2, sh2 = _stroke_shadow(_edge_fix(_extents(under, dbox, scale), dbox, rw, rh), tol)
        if sh2 is not None:
            out["shadow"] = {"dx": sh2[0], "dy": sh2[1], "color": el.hexc(tc[shadow_k])}
        else:
            flags.append("shadow_not_measured")
    if stroke_k is not None and out["shadow"] is None and out["stroke_w"] and out["stroke_w"] < tol.min_stroke_px * 2:
        flags.append("stroke_or_shadow")                         # a thin dark rim: an outline and a shadow look alike at this size
    if out["shadow"] and max(abs(out["shadow"]["dx"]), abs(out["shadow"]["dy"])) > tol.layer_max * out["size"]:
        out["shadow"] = None
        flags.append("shadow_too_far")
    if out["stroke_w"] > tol.layer_max * out["size"]:
        out["stroke"], out["stroke_w"] = None, 0.0
        flags.append("outline_too_wide")
    # the font's class from the fill's own strokes
    fmask = set(members[fill])
    hr, vr = _runs(fmask, rw, rh, False), _runs(fmask, rw, rh, True)
    if hr and vr:
        stem, ratio = _med(hr), _med(vr) / max(1.0, _med(hr))
        out["stem"] = round(stem / gh, 3)
        out["font_class"] = "serif" if ratio <= tol.serif_ratio else ("heavy" if stem / gh >= tol.heavy_stem else "regular")
    out["highlight"] = hl
    out["plate"] = plate_look
    out["spread"] = pl["spread"] if plate_look else 0.0
    if plate_look and pl["spread"] and pl["spread"] > 0:
        out["spread"] = pl["spread"]
    return out


# ---- the cues of a track to one style ----

def _hexmed(vals: list[str]) -> str | None:
    vals = [v for v in vals if v]
    return el.hexc(el.median_colour([el.unhex(v) for v in vals])) if vals else None


def _vote(vals: list):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return max(set(vals), key=lambda v: (vals.count(v), str(v)))


def combine_cues(cues: list[dict], infos: list[dict], track: dict, tol: SubTol = SubTol()) -> dict:
    """`cues` (measure_cue of each sampled line) and `infos` (the lines' own {chars, box}) to one style:
    {style: {every key of STYLE_KEYS}, conf, spread, flags}. A property is the median or the majority of the lines that show it;
    a stroke, a plate or a highlight is reported only when most lines show it (a highlight: when at least two do)."""
    good = [c for c in cues if c["ok"]]
    seen = [f for c in cues for f in c["flags"]]
    own = sorted(f for f in set(seen) if seen.count(f) * 2 >= max(1, len(cues)))        # a flag most of the lines carry is the style's; one line's is not
    flags = sorted(set(own) | set(track.get("flags", [])))
    n = max(1, len(good))
    st: dict = {k: None for k in STYLE_KEYS}
    st.update({"cues": track["cues"], "measured": len(cues), "cover": track["cover"], "lines": track["lines"]})
    boxes = [i["box"] for i in infos]
    chars = [i["chars"] for i in infos]
    st["chars_per_line"] = round(_med(chars), 1) if chars else None
    st["max_chars"] = int(_pct([float(c) for c in chars], 0.95)) if chars else None
    st["max_w"] = round(_pct([b[2] for b in boxes], 0.95), 4) if boxes else None
    st["y"] = track["y"]
    spread = 0.0
    if good:
        fills = [c["fill"] for c in good]
        st["fill"] = _hexmed(fills)
        spread = max(el.dist(el.unhex(f), el.unhex(st["fill"])) for f in fills)
        withs = [c for c in good if c["stroke"]]
        if len(withs) * 2 > n:
            st["stroke"] = _hexmed([c["stroke"] for c in withs])
            st["stroke_w"] = round(_med([c["stroke_w"] for c in withs]), 1)
        else:
            st["stroke_w"] = 0.0
        sh = [c["shadow"] for c in good if c["shadow"]]
        if len(sh) * 2 > n:
            st["shadow"] = {"dx": round(_med([s["dx"] for s in sh]), 1), "dy": round(_med([s["dy"] for s in sh]), 1),
                            "color": _hexmed([s["color"] for s in sh])}
        st["size"] = round(_med([c["size"] for c in good]), 1)
        if len(good) >= 3 and (max(c["size"] for c in good) - min(c["size"] for c in good)) > 0.25 * st["size"]:
            flags.append("size_unstable")                        # the glyph height differs a lot between lines: footage was read as words in some
            own = sorted({*own, "size_unstable"})
        st["size_frac"] = round(_med([c["size_frac"] for c in good]), 4)
        st["font_class"] = _vote([c["font_class"] for c in good])
        pl = [c["plate"] for c in good if c["plate"]]
        if len(pl) * 2 > n:
            st["bg"] = _hexmed([p["plate"] for p in pl])
            st["bg_pad_x"] = round(_med([p["pad_x"] for p in pl]), 1)
            st["bg_pad_y"] = round(_med([p["pad_y"] for p in pl]), 1)
            st["bg_radius"] = round(_med([p["radius_px"] for p in pl]), 1)
            st["bg_full_width"] = _med([p["w_frac"] for p in pl]) >= FULL_WIDTH
            spread = max(spread, max(el.dist(el.unhex(p["plate"]), el.unhex(st["bg"])) for p in pl))
        hls = [c["highlight"] for c in good if c["highlight"]]
        if len(hls) >= 2:
            st["highlight_fill"] = _hexmed([h["fill"] for h in hls])
            st["highlight_scale"] = round(_med([h["scale"] for h in hls]), 2)
            if st["highlight_scale"] < tol.hl_min_scale:
                st["highlight_scale"] = 1.0
        if st["highlight_fill"]:
            per = []
            for h in hls:
                s = max(1.0, h["scale"])
                a = h["ink"][0] / (s * s)
                per.append(a / (a + h["ink"][1]))
            st["highlight_share"] = round(_med(per), 3)             # of the characters of a line that has a highlight
            st["highlight_lines"] = round(len(hls) / len(good), 3)
    low = not good or spread > tol.low_spread or len(good) * 2 < len(cues)
    conf = "none" if not good else ("low" if low or own else "ok")
    return {"style": st, "conf": conf, "spread": round(spread, 2), "flags": flags}
