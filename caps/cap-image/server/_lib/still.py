"""The check of one still from what was measured of it. A check that cannot run is `unchecked`, never passed.

From ug/shared/video-creatives-skill-pack@34b95fbe:vidc/stillcheck.py (the verdict; the measuring is scripts/lib/still_worker.py).
The numbers are server/data/draw.json."""

from __future__ import annotations

import re

NOT_EVALUATED = ("hands", "microphones", "likeness", "marks")


def _row(check: str, state: str, detail: str) -> dict:
    return {"check": check, "state": state, "detail": detail}


def _size(size: dict | None, want: dict, n: dict) -> dict:
    if not size:
        return _row("size", "failed", "the file cannot be read as a picture")
    w, h, ratio = size["w"], size["h"], want["width"] / want["height"]
    if abs(w / h - ratio) > ratio * n["aspect_tol"]:
        return _row("size", "failed", f"{w}x{h} is not the shape asked for, {want['width']}x{want['height']}")
    least = min(n["min_width"], want["width"])
    if w < least:
        return _row("size", "failed", f"{w}x{h} is under {least} px wide")
    return _row("size", "passed", f"{w}x{h}")


def _inside(box: list, zone: list) -> bool:
    return (zone[0] - 0.01 <= box[0] and zone[1] - 0.01 <= box[1] and box[0] + box[2] <= zone[2] + 0.01
            and box[1] + box[3] <= zone[3] + 0.01)


def _text(lines: list | None, zone: list | None, n: dict) -> dict:
    """Any line read above the floor fails the still, except one wholly inside the zone the order allows text in."""
    if lines is None:
        return _row("text", "unchecked", "OCR did not run")
    read = [x for x in lines if len(re.sub(r"[\W_]+", "", x["text"])) >= n["text_min_chars"]]
    found = [x for x in read if not (zone and _inside(x["box"], zone)) and (x.get("conf") is None or x["conf"] > n["text_floor"])]
    if not found:
        return _row("text", "passed", "OCR read no text" if not read else
                    f"OCR read {len(read)} line(s), each in the allowed zone or at noise confidence")
    under = sum(1 for x in found if x["box"][1] + x["box"][3] / 2 >= n["caption_from"])
    return _row("text", "failed", f"OCR reads {len(found)} line(s) of text: " + ", ".join(f"'{x['text'][:24]}'" for x in found[:3])
                + (f"; {under} in the lower third, where a caption is painted" if under else ""))


def check(measures: dict, n: dict, *, person: bool, want: dict, zone: list | None = None) -> dict:
    """{verdict: passed|failed|unchecked, checked, failed, not_run, not_evaluated}. `measures`: {bytes, size|None, flat_share|None,
    lines|None, faces|None, eyes|None}. A face and eyes that no detector read do not block; they are listed as not evaluated."""
    rows, left = [], []
    if measures["bytes"] < n["min_bytes"]:
        rows.append(_row("file", "failed", f"{measures['bytes']} bytes, under the {n['min_bytes']} of a picture"))
    else:
        rows += [_row("file", "passed", f"{measures['bytes']} bytes"), _size(measures.get("size"), want, n)]
        if rows[-1]["state"] == "passed":
            flat = measures.get("flat_share")
            rows.append(_row("blank", "unchecked", "the picture could not be measured") if flat is None else
                        _row("blank", "failed" if flat > n["flat_share"] else "passed", f"{flat:.0%} near its dominant colour"))
            size = measures["size"]
            if zone:                                       # the order says pixels, the reader's boxes are fractions
                zone = [zone[0] / size["w"], zone[1] / size["h"], zone[2] / size["w"], zone[3] / size["h"]]
            rows.append(_text(measures.get("lines"), zone, n))
            if person:
                faces, eyes = measures.get("faces"), measures.get("eyes")
                if faces is None:
                    left.append("face_area")
                elif len(faces) != 1:
                    rows.append(_row("face", "failed", f"{len(faces)} faces found, one is expected"))
                else:
                    high = faces[0]["box"][3]
                    rows.append(_row("face", "failed" if high < n["face_min"] else "passed", f"the face is {high:.0%} of the height"))
                if eyes is None:
                    left.append("eyes")
                else:
                    rows.append(_row("eyes", "failed" if eyes < n["eyes_min"] else "passed", f"{eyes} open eye(s) found"))
    by = {s: [{"check": r["check"], "detail": r["detail"]} for r in rows if r["state"] == s]
          for s in ("passed", "failed", "unchecked")}
    return {"verdict": "failed" if by["failed"] else "unchecked" if by["unchecked"] else "passed", "checked": by["passed"],
            "failed": by["failed"], "not_run": by["unchecked"], "not_evaluated": left + list(NOT_EVALUATED)}
