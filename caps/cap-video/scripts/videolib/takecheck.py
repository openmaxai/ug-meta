"""Two looks at a generated take, right after it is made: did the model draw text into the picture, and does the mouth move while
the voice sounds. Each answers `passed`, `failed` or `not_checked`; a look that could not be made is never a pass.

`burned_text` reads strokes, not letters (ffmpeg and the standard library): a short run of rows crossing many strong light/dark
steps, wide, calm above and below, held on two sampled frames, in the top strip or the lower part of the picture. A line the still
itself has in the same rows is the room's, not the model's. A busy background can look like a line; the middle of the picture is
looked at by the text reader (RapidOCR) alone, where it is installed. `mouth_moves` finds the face (OpenCV's frontal Haar box) and measures how much its lower half changes in the frames
where the voice sounds (OpenCV in the readers' Python, workers/face_worker.py). It does not measure a small lag between voice and mouth.

The measures are video-creatives-skill-pack@0d4fefe2:tools/take_burned_text.py (lines, grouping, constants),
vidc/mouthcheck.py (speech intervals, mouth region, motion, floor) and tools/take_framing.py (the face); the comparison with the
still is new.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from videolib import elements_run, media, readers
from videolib.errors import Refused
from videolib.limits import limit

W = 320                                 # px the text is read at
FPS_TEXT, MAX_FRAMES = 2.0, 16
BANDS = (("top", 0.0, 0.16), ("lower", 0.55, 1.0))
EDGE, ROW_MIN, GAP, FLANK, CALM = 40, 8, 2, 3, 0.3
MIN_H, MAX_H, MIN_SPAN, MIN_DENSITY, SAME_ROWS, NEED_FRAMES = 0.012, 0.09, 0.2, 0.1, 0.5, 2

OCR_FPS = 2                             # frames a second the text reader reads
STILL_FPS = 25                          # and of a still: ffmpeg takes a picture for 1/25 s, and any slower rate gives no frame

FPS_MOUTH, SIZE = 25, 48
NOISE_DB, PAUSE_S = -35, 0.12
PAD = 0.08
FACE_W = 480                            # px the face is looked for at
FACE_WORKER = Path(__file__).resolve().parent / "workers" / "face_worker.py"


class Unread(Exception):
    """A take (or a still) that could not be read: why."""


def result(check: str, outcome: str, detail: str = "") -> dict:
    return {"check": check, "result": outcome, "detail": detail}


def _gray(path: Path, vf: str, w: int, h: int, frames: int | None = None) -> list[bytes]:
    """The grey pictures (`w` x `h` bytes each) the filter `vf` cuts from `path`."""
    cut = ["-frames:v", str(frames)] if frames else []
    try:
        done = subprocess.run([media.need_tool("ffmpeg"), "-v", "error", "-i", str(path), "-an", "-vf", vf, *cut, "-f", "rawvideo",
                               "-pix_fmt", "gray", "-"], capture_output=True, timeout=300)
    except subprocess.TimeoutExpired:
        raise Unread("ffmpeg ran too long") from None
    got = [done.stdout[i:i + w * h] for i in range(0, len(done.stdout) - w * h + 1, w * h)]
    if done.returncode != 0 or not got:
        raise Unread("ffmpeg could not read it: " + media.tail(done.stderr.decode("utf-8", "replace"), 1)[:120])
    return got


# ---------- text the model drew ----------

def lines_in(frame: bytes, w: int, h: int) -> list[dict]:
    """The text-like lines of one grey picture, each {band, y0, y1, x0, x1} in fractions of the picture."""
    out: list[dict] = []
    lo, hi = max(1, round(MIN_H * h)), max(2, round(MAX_H * h))
    for band, a, b in BANDS:
        r0, r1 = int(h * a), int(h * b)
        first = max(0, r0 - FLANK)
        steps = []
        for y in range(first, min(h, r1 + FLANK)):
            row = frame[y * w:(y + 1) * w]
            steps.append([i for i, (p, q) in enumerate(zip(row, row[1:])) if abs(p - q) >= EDGE])
        hot = [len(s) >= ROW_MIN for s in steps]
        y, n = 0, len(steps)
        while y < n:
            if not hot[y]:
                y += 1
                continue
            end, quiet = y, 0
            for k in range(y + 1, n):
                if hot[k]:
                    end, quiet = k, 0
                elif (quiet := quiet + 1) > GAP:
                    break
            rows = steps[y:end + 1]
            xs = [x for s in rows for x in s]
            height, mean = end - y + 1, sum(len(s) for s in rows) / (end - y + 1)
            span = (max(xs) - min(xs)) if xs else 0
            side = [len(steps[k]) for k in [*range(max(0, y - FLANK), y), *range(end + 1, min(n, end + 1 + FLANK))]]
            if (lo <= height <= hi and span >= MIN_SPAN * w and mean / max(1, span) >= MIN_DENSITY
                    and (not side or sum(side) / len(side) <= CALM * mean) and r0 <= first + y < r1):
                out.append({"band": band, "y0": (first + y) / h, "y1": (first + end + 1) / h, "x0": min(xs) / w, "x1": (max(xs) + 1) / w})
            y = end + 1
    return out


def same_line(a: dict, b: dict) -> bool:
    rows = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
    return (a["band"] == b["band"] and rows >= SAME_ROWS * min(a["y1"] - a["y0"], b["y1"] - b["y0"])
            and min(a["x1"], b["x1"]) > max(a["x0"], b["x0"]))


def held(per_frame: list[list[dict]], need: int = NEED_FRAMES) -> list[dict]:
    """The lines that sit in the same rows on `need` frames or more; one frame is a flicker."""
    items: list[dict] = []
    for found in per_frame:
        for line in found:
            item = next((i for i in items if same_line(i, line)), None)
            if item is None:
                items.append({**line, "frames": 1})
                continue
            item.update(x0=min(item["x0"], line["x0"]), y0=min(item["y0"], line["y0"]), x1=max(item["x1"], line["x1"]),
                        y1=max(item["y1"], line["y1"]), frames=item["frames"] + 1)
    return [i for i in items if i["frames"] >= need]


def burned_text(take: Path, stills: list[Path], facts: dict) -> dict:
    """`stills`: the pictures it was made from; a line any of them has is not the model's."""
    h = max(2, round(W * facts["height"] / facts["width"] / 2) * 2)
    fps = min(FPS_TEXT, MAX_FRAMES / facts["duration_s"])
    try:
        frames = _gray(take, f"scale={W}:{h}:flags=area,fps={fps:.4f}", W, h, MAX_FRAMES)
        own = [line for still in stills
               for line in lines_in(_gray(still, f"scale={W}:{h}:force_original_aspect_ratio=increase:flags=area,crop={W}:{h}", W, h, 1)[0], W, h)]
    except Unread as e:
        return result("burned_text", "not_checked", str(e))
    drawn = [i for i in held([lines_in(f, W, h) for f in frames]) if not any(same_line(i, o) for o in own)]
    if not drawn:
        try:
            read = read_text(take, stills)
        except Refused as e:
            return result("burned_text", "not_checked", f"no line low or high in the picture; the text reader failed: {e.error}")
        if read:
            return result("burned_text", "failed", f"text the picture it was made from does not have: {', '.join(read[:3])}")
        return result("burned_text", "passed")
    where = "; ".join(f"{'top' if i['band'] == 'top' else 'lower part'}, {i['y0']:.0%}-{i['y1']:.0%} of the height" for i in drawn[:3])
    return result("burned_text", "failed", f"text-like marks the picture it was made from does not have ({where}): a caption "
                                           "the model drew, or a busy background; look at it")


def read_text(take: Path, stills: list[Path]) -> list[str]:
    """What the text reader reads in the same place on two frames in a row of the take, where no still has text: a shop sign the
    camera passes moves, a caption holds. Nothing when the reader is not installed."""
    if not elements_run.reader_ready():
        return []

    def lines(path: Path, fps: float) -> list[list[dict]]:
        return [[x for x in f["lines"] if len(x["text"].strip()) >= 2 and (x["conf"] or 0) >= limit("elements_min_conf")]
                for f in elements_run.ocr_frames(path, fps)]

    frames = lines(take, OCR_FPS)
    seen = [(n, x) for n, f in enumerate(frames) for x in f]
    held_ = [x for n, x in seen if any(abs(m - n) == 1 and _iou(x["box"], y["box"]) >= 0.3 for m, y in seen)]
    if not held_:
        return []
    own = [x for still in stills for f in lines(still, STILL_FPS) for x in f]
    return list(dict.fromkeys(x["text"].strip()[:20] for x in held_ if not any(_iou(x["box"], o["box"]) > 0.05 for o in own)))


# ---------- the mouth ----------

def speech_intervals(audio: Path, seconds: float) -> list[tuple[float, float]]:
    """The stretches of the first `seconds` of `audio` where it sounds, by ffmpeg silencedetect."""
    try:
        done = media.run([media.need_tool("ffmpeg"), "-hide_banner", "-nostats", "-t", f"{seconds:.3f}", "-i", str(audio),
                          "-af", f"silencedetect=n={NOISE_DB}dB:d={PAUSE_S}", "-f", "null", "-"], 120)
    except subprocess.TimeoutExpired:
        raise Unread("ffmpeg ran too long on the voice") from None
    if done.returncode != 0:
        raise Unread("ffmpeg could not read the voice")
    starts = [float(x) for x in re.findall(r"silence_start: (-?[0-9.]+)", done.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", done.stderr)]
    out, at = [], 0.0
    for i, a in enumerate(starts):
        a, b = max(0.0, a), ends[i] if i < len(ends) else seconds
        if a > at + 1e-3:
            out.append((at, a))
        at = max(at, b)
    if at < seconds - 1e-3:
        out.append((at, seconds))
    return out


def region(box) -> tuple[float, float, float, float]:
    """The mouth region (x, y, w, h as fractions of the picture) of a face box: its lower half, grown a little, inside the picture."""
    x, y, w, h = box
    x0, y0 = max(0.0, x - PAD * w), max(0.0, y + h / 2 - PAD * h)
    x1, y1 = min(1.0, x + w + PAD * w), min(1.0, y + h + PAD * h)
    return x0, y0, x1 - x0, y1 - y0


def _iou(a, b) -> float:
    wide = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    high = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    both = max(0.0, wide) * max(0.0, high)
    return both / (a[2] * a[3] + b[2] * b[3] - both)


def face_box(take: Path, facts: dict) -> list[float]:
    """The presenter's face [x, y, w, h] as fractions of the picture: the biggest face of the first frame that is found again
    in the middle of the take. Unread when OpenCV is not there (in the readers' Python: workers/face_worker.py) or no face is found."""
    h = max(2, round(FACE_W * facts["height"] / facts["width"] / 2) * 2)
    least = max(24, round(limit("mouth_face_min_h") * h))
    try:
        r = readers.run([FACE_WORKER, take, media.need_tool("ffmpeg"), FACE_W, h, least, 0.0, facts["duration_s"] / 2], 700)
    except subprocess.TimeoutExpired:
        raise Unread("ffmpeg ran too long") from None
    try:
        doc = json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        doc = None
    if not isinstance(doc, dict):
        raise Unread("the face reader failed: " + (media.tail(r.stderr, 1) or f"exit {r.returncode}")[:120])
    if "unread" in doc:
        raise Unread(doc["unread"])
    found = doc["found"]
    face = next((a for a in found[0] if any(_iou(a, b) >= 0.3 for b in found[1])), None)
    if face is None:
        raise Unread("no face was found in the take")
    return face


def motion(take: Path, box, seconds: float) -> list[float]:
    """The mean absolute change (0-255) of the mouth region from each frame to the next, 25 frames a second."""
    x, y, w, h = region(box)
    vf = f"fps={FPS_MOUTH},crop=iw*{w:.4f}:ih*{h:.4f}:iw*{x:.4f}:ih*{y:.4f},scale={SIZE}:{SIZE}"
    frames = _gray(take, f"trim=duration={seconds:.3f},{vf}", SIZE, SIZE)
    return [sum(abs(a - b) for a, b in zip(f0, f1)) / (SIZE * SIZE) for f0, f1 in zip(frames, frames[1:])]


def mouth_moves(take: Path, voice: Path, facts: dict, seconds: float) -> dict:
    try:
        talk = speech_intervals(voice, seconds)
        spoken = sum(b - a for a, b in talk)
        if spoken < limit("mouth_min_speech_s"):
            return result("mouth_moves", "not_checked", f"only {spoken:.1f} s of speech: too little to measure")
        series = motion(take, face_box(take, facts), seconds)
    except Unread as e:
        return result("mouth_moves", "not_checked", str(e))
    values = [v for k, v in enumerate(series) if any(a <= (k + 1) / FPS_MOUTH < b for a, b in talk)]
    if not values:
        return result("mouth_moves", "not_checked", "no frame of the take lies where the voice sounds")
    energy, floor = sum(values) / len(values), limit("mouth_static_floor")
    if energy < floor:
        return result("mouth_moves", "failed", f"the mouth stays still while the voice speaks ({energy:.2f}, under {floor})")
    return result("mouth_moves", "passed")


def take_length(facts: dict, seconds: float) -> dict:
    if facts["duration_s"] < seconds - 0.1:
        return result("take_length", "failed", f"the take is {facts['duration_s']} s, shorter than its piece of {seconds} s")
    return result("take_length", "passed")


def look(take: Path, still: Path, voice: Path, seconds: float) -> list[dict]:
    """Every check of one take."""
    facts = media.probe(take)
    return [take_length(facts, seconds), mouth_moves(take, voice, facts, seconds), burned_text(take, [still], facts)]


# ---------- a take that cuts ----------

def one_take(clip: Path, seconds: float) -> dict:
    """Whether the part of the clip that is used goes on without a cut, as it was asked for."""
    try:
        done = media.run([media.need_tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(clip), "-an", "-vf",
                          f"scale={W}:-2,select='gt(scene,{limit('one_take_cut_score')})',metadata=mode=print:file=-", "-f", "null", "-"], 300)
    except subprocess.TimeoutExpired:
        return result("one_take", "not_checked", "ffmpeg took too long to read it")
    if done.returncode != 0:
        return result("one_take", "not_checked", f"ffmpeg could not read it: {media.tail(done.stderr, 1)[:120]}")
    cuts = [t for t in map(float, re.findall(r"pts_time:([0-9.]+)", done.stdout)) if t < seconds]
    if cuts:
        return result("one_take", "failed", f"asked for as one take, it cuts at {', '.join(f'{t:g}' for t in cuts[:3])} s")
    return result("one_take", "passed")
