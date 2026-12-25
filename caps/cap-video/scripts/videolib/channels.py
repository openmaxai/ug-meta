"""`import channels/1`: what the channel role says a video must be. A delivery that does not fit is said, never blocked, and the
numbers are the channel role's, never this pack's (protocol 12.4)."""

from __future__ import annotations

import json
from pathlib import Path

from videolib import contracts, db
from videolib.errors import warning

CONTRACT = "channels/1"
MEGABYTE = 1 << 20
RATIO_TOLERANCE = 0.02
EDGE = 0.97                             # a box that reaches here touches the edge of the frame


def take(path: Path) -> dict:
    """Keep the video rows; a producer's newest document replaces what it said before (one document per role)."""
    body, sha = contracts.read(path, CONTRACT)
    rows = [r for r in body["channels"] if r["medium"] == "video"]
    with db.session() as con:
        con.execute("DELETE FROM channel_rows WHERE producer = ?", (body["producer"],))
        con.executemany("INSERT OR REPLACE INTO channel_rows VALUES (?,?,?,?,?)",
                        [(body["producer"], r["channel"], r["size"], json.dumps(r, ensure_ascii=False), body["produced_at"]) for r in rows])
        con.execute("DELETE FROM zone_rows WHERE producer = ?", (body["producer"],))
        con.executemany("INSERT INTO zone_rows VALUES (?,?,?,?)",
                        [(body["producer"], z["channel"], z["size"], json.dumps(z, ensure_ascii=False)) for z in body.get("zones", [])])
    return {"file": {"path": str(path), "sha256": sha}, "rows": len(rows)}


def rows(con, platform: str) -> list[dict]:
    """The video rows of a platform's channels (a channel is `<platform>_<placement>`), or of that one channel."""
    docs = [json.loads(r["doc"]) for r in con.execute("SELECT doc FROM channel_rows ORDER BY producer, channel, size")]
    return [r for r in docs if _of(platform, r["channel"])]


def _of(platform: str, channel: str) -> bool:
    return platform in (channel, channel.replace("-", "_").split("_")[0])


def room(platform: str, size: str) -> dict:
    """The part of a video's frame the platform's interface leaves free, {top, bottom, side} in fractions: `top` and `bottom` are
    heights from the top, `side` is how far in from each side. A box that touches an edge of the frame covers that edge: one at
    least half the frame wide its top or bottom, a narrower one its side."""
    free = {"top": 0.0, "bottom": 1.0, "side": 0.0}
    with db.session() as con:
        found = [json.loads(r["doc"]) for r in con.execute("SELECT doc FROM zone_rows ORDER BY rowid")]
    for zone in found:
        if not _of(platform, zone["channel"]) or zone["size"].removesuffix("v") != size:
            continue
        x0, y0, x1, y1 = zone["box"]
        if x1 - x0 >= 0.5:
            if y1 >= EDGE:
                free["bottom"] = min(free["bottom"], y0)
            elif y0 <= 1 - EDGE:
                free["top"] = max(free["top"], y1)
        elif x1 >= EDGE:
            free["side"] = max(free["side"], 1 - x0)
        elif x0 <= 1 - EDGE:
            free["side"] = max(free["side"], x1)
    if free["bottom"] - free["top"] < 0.4 or free["side"] > 0.3:        # boxes that leave no room to write in: not used
        return {"top": 0.0, "bottom": 1.0, "side": 0.0}
    return free


def ratio(text: str) -> float | None:
    a, _, b = text.partition(":")
    try:
        value = float(a) / float(b)
    except (ValueError, ZeroDivisionError):
        return None
    return value if value > 0 else None


def fits_ratio(width: int, height: int, value: float, tolerance: float = RATIO_TOLERANCE) -> bool:
    return abs((width / height) / value - 1) <= tolerance


def spec(facts: dict, ext: str, placements: list[dict]) -> dict:
    """The check `channel_spec` of one video: passed when at least one of the platform's rows takes it, not_checked when no row
    of the platform was imported. Its sound is another check."""
    if not placements:
        return {"check": "channel_spec", "result": "not_checked", "detail": "channels_missing"}
    broken = [{w["code"] for w in judge(facts, ext, [p])} - {"no_sound", "long_for_some_placements"} for p in placements]
    if not all(broken):
        return {"check": "channel_spec", "result": "passed"}
    near = [b for b in broken if b != {"ratio_no_channel"}] or broken
    return {"check": "channel_spec", "result": "failed", "detail": ", ".join(sorted(set().union(*near)))}


def judge(facts: dict, ext: str, placements: list[dict]) -> list[dict]:
    """Warnings for one video against a platform's rows: no row of its shape, or what it breaks of each row of its shape."""
    if not placements:
        return [warning("channels_missing")]
    shaped = [p for p in placements if (v := ratio(p["ratio"])) and fits_ratio(facts["width"], facts["height"], v,
                                                                              p.get("ratio_tol", RATIO_TOLERANCE))]
    if not shaped:
        return [warning("ratio_no_channel", width=str(facts["width"]), height=str(facts["height"]),
                        takes=" ".join(sorted({p["ratio"] for p in placements})))]
    out = []
    for p in shaped:
        broken = []
        secs = facts["duration_s"]
        if secs < p.get("min_s", 0):
            broken.append(("too_short", f"{p['min_s']:g}"))
        if "max_s" in p and secs > p["max_s"]:
            broken.append(("too_long", f"{p['max_s']:g}"))
        elif "warn_s" in p and secs > p["warn_s"]:
            broken.append(("long_for_some_placements", f"{p['warn_s']:g}"))
        if "max_mb" in p and facts["size_bytes"] > p["max_mb"] * MEGABYTE:
            broken.append(("file_too_big", f"{p['max_mb']:g}"))
        if facts["width"] < p.get("min_w", 0) or facts["height"] < p.get("min_h", 0):
            broken.append(("too_small", f"{p.get('min_w', 0)}x{p.get('min_h', 0)}"))
        if p.get("audio_required") and not facts["has_audio"]:
            broken.append(("no_sound", "audio"))
        if p.get("containers") and ext.lstrip(".") not in p["containers"]:
            broken.append(("container_not_taken", " ".join(p["containers"])))
        out += [warning(code, channel=p["channel"], limit=limit_) for code, limit_ in broken]
    return out
