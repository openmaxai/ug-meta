"""`export vrec.elements/1`: one video to its stretches of on-screen text, each measured and classed. No word of the text is kept.

The text reader is RapidOCR (workers/ocr_worker.py, a subprocess). Stretches that make up a subtitle (one height, changing words,
most of the film) are one element of kind `subtitle` with the track's style; the platform's own marks (a handle, a corner
watermark) are `platform_ui` and not measured; every other stretch is measured over its sampled frames. Without the reader there is
no file: "no words on screen" is never said about a video nobody read.

From video-creatives-skill-pack@ee2bb571:recipes/lib/elements_run.py, recipes/ingest_elements.py.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

from videolib import contracts, db, media, readers
from videolib import elements as el
from videolib import subtitles as st
from videolib.errors import Refused
from videolib.limits import limit, numbers

CONTRACT = "vrec.elements/1"
FILE = "elements.json"
WORKER = Path(__file__).resolve().parent / "workers" / "ocr_worker.py"
READER_BROKEN = 3                       # the worker's exit code for "the reader is installed and does not load"
TOL_KEYS = {"plate_dist": "elements_plate_dist", "plate_share": "elements_plate_share", "low_spread": "elements_low_spread",
            "edge_share": "elements_edge_share", "min_text_share": "elements_min_text_share", "ring_share": "elements_ring_share",
            "same_text": "elements_same_text", "same_box": "elements_same_box"}
SUB_FIELDS = tuple(st.SubTol.__dataclass_fields__)


def limits() -> dict:
    """The numbers a run measures with, by name: every one of numbers.json that is an element or subtitle number."""
    return {k: v for k, v in numbers().items() if k.startswith(("elements_", "subtitle_"))}


def tol() -> el.Tol:
    return el.Tol(**{field: limit(key) for field, key in TOL_KEYS.items()})


def sub_tol() -> st.SubTol:
    return st.SubTol(**{f: limit(f"subtitle_{f}") for f in SUB_FIELDS})


def reader_ready() -> bool:
    return not readers.missing("rapidocr", "onnxruntime")


def _failed(video: Path, why: str) -> Refused:
    return Refused("ocr_failed", f"the text reader did not answer for {media.shown(video.name)} ({why})",
                   file=media.shown(video.name), detail=why)


def parse_frames(doc, video: Path) -> list[dict]:
    """The reader's JSON, checked: a list of {t: number, lines: [{text, conf, box: 4 numbers}]}."""
    if not isinstance(doc, list):
        raise _failed(video, "its output is not a list of frames")
    out = []
    for fr in doc:
        try:
            lines = [{"text": str(ln.get("text") or ""), "conf": None if ln.get("conf") is None else float(ln["conf"]),
                      "box": [float(v) for v in ln["box"]]} for ln in fr.get("lines", [])]
            if any(len(b := ln["box"]) != 4 or not all(math.isfinite(v) for v in b) or b[2] <= 0 or b[3] <= 0
                   or b[0] < -0.05 or b[1] < -0.05 or b[0] + b[2] > 1.05 or b[1] + b[3] > 1.05 for ln in lines) \
                    or not math.isfinite(float(fr["t"])):
                raise ValueError
            out.append({"t": float(fr["t"]), "lines": lines})
        except (AttributeError, KeyError, TypeError, ValueError) as e:
            raise _failed(video, f"a frame is not {{t, lines}} with finite boxes ({type(e).__name__})") from None
    return out


def ocr_frames(video: Path, fps: float, seconds: float = 0.0) -> list[dict]:
    """What the reader reads on `fps` frames a second of a video `seconds` long; the time it gets grows with the frames."""
    if not reader_ready():
        raise Refused("ocr_missing", "the text reader (RapidOCR with onnxruntime) is not installed", [readers.install()])
    wait = max(limit("reader_timeout_s"), seconds * fps * limit("reader_frame_timeout_s"))
    try:
        r = readers.run([WORKER, video, fps, media.need_tool("ffmpeg")], wait)
        if r.returncode == READER_BROKEN:
            raise Refused("ocr_missing", f"the text reader (RapidOCR) is installed and does not load: {media.tail(r.stderr, 1)}",
                          [readers.install()])
        if r.returncode != 0:
            raise _failed(video, media.tail(r.stderr, 2) or f"exit {r.returncode}")
        return parse_frames(json.loads(r.stdout), video)
    except subprocess.TimeoutExpired:
        raise _failed(video, f"no answer after {int(wait)} s") from None
    except (OSError, ValueError) as e:
        raise _failed(video, f"{type(e).__name__}: {e}") from None


def frame_size(width: int, height: int, key: str = "elements_frame_w") -> tuple[int, int]:
    """The size a frame is read at: `key` wide (the video's own width when narrower), the height in proportion and even."""
    w = min(int(limit(key)), width)
    return w, max(2, int(round(w * height / width / 2)) * 2)


def grab(video: Path, t: float, w: int, h: int, matrix: str | None = "bt709") -> bytes:
    """The frame at `t` seconds as w x h x 3 bytes of RGB."""
    vf = f"scale={w}:{h}" + (f":in_color_matrix={matrix}" if matrix else "")
    r = subprocess.run([media.need_tool("ffmpeg"), "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                        "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=limit("reader_timeout_s"))
    if r.returncode != 0 or len(r.stdout) != w * h * 3:
        raise Refused("frame_unreadable", f"no frame at {t:.2f} s of {media.shown(video.name)}", file=media.shown(video.name),
                      t=round(t, 2))
    return r.stdout


def _union_box(spans: list[dict]) -> list[float]:
    x0, y0 = min(s["box"][0] for s in spans), min(s["box"][1] for s in spans)
    x1, y1 = max(s["box"][0] + s["box"][2] for s in spans), max(s["box"][1] + s["box"][3] for s in spans)
    return [round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)]


def _persistent(t_start: float, t_end: float, duration_s: float) -> bool:
    return (t_end - t_start) >= 0.8 * duration_s if duration_s else False


def _subtitle_row(video: Path, track: dict, *, facts: dict, t: el.Tol, stol: st.SubTol) -> dict:
    """One subtitle track: up to `sample_cues` of its lines measured, each in one frame (read wider than a plate's), combined."""
    sw, sh = frame_size(facts["width"], facts["height"], "elements_subtitle_w")
    last = max(0.0, facts["duration_s"] - 0.1)
    cues, infos = [], []
    for sp in st.sample_spans(track, stol.sample_cues):
        rgb = grab(video, min((sp["t_start"] + sp["t_end"]) / 2, last), sw, sh, facts["matrix"])
        near = [o["box"] for o in track["spans"] if o is not sp and o["t_start"] < sp["t_end"] and o["t_end"] > sp["t_start"]]
        cues.append(st.measure_cue(rgb, sw, sh, sp["box"], stol, t, near))
        infos.append({"chars": sp["chars"], "box": sp["box"]})
    got = st.combine_cues(cues, infos, track, stol)
    return {"t_start": track["t_start"], "t_end": track["t_end"], "chars": got["style"]["max_chars"] or 0, "kind": "subtitle",
            "conf": got["conf"], "flags": got["flags"], "spread": got["spread"], "frames": len(cues),
            "persistent": _persistent(track["t_start"], track["t_end"], facts["duration_s"]),
            "box": _union_box(track["spans"]), "style": got["style"]}


def find(video: Path, frames: list[dict], facts: dict, fps: float) -> dict:
    """The document: every stretch of on-screen text, measured over its sampled frames. `facts` is media.probe of the video."""
    t, stol = tol(), sub_tol()
    width, height, duration_s = facts["width"], facts["height"], facts["duration_s"]
    w, h = frame_size(width, height)
    spans = el.merge_spans(frames, min_conf=limit("elements_min_conf"), min_span_s=limit("elements_min_span_s"), tol=t, keep_text=True)
    spans, marks = st.split_platform(spans, duration_s, stol)
    steps = sorted(b["t"] - a["t"] for a, b in zip(frames, frames[1:]) if b["t"] > a["t"])
    tracks, spans, stats = st.find_tracks(spans, duration_s, stol, step=(steps[len(steps) // 2] if steps else 0.0))
    rows = []
    for sp in spans:
        last = max(0.0, duration_s - 0.1)                    # a reader's last label may be at the end of the film
        reads = [el.measure_frame(grab(video, min(ts, last), w, h, facts["matrix"]), w, h, sp["box"], t)
                 for ts in el.sample_times(sp["t_start"], sp["t_end"])]
        r = el.combine(reads, t)
        vertical = sp["box"][3] > 2.5 * sp["box"][2] * (width / height)
        row = {"t_start": sp["t_start"], "t_end": sp["t_end"], "chars": sp["chars"], "kind": el.classify(r, vertical_text=vertical),
               "conf": r["conf"], "flags": r.get("flags", []), "spread": r["spread"], "frames": r["frames"],
               "persistent": _persistent(sp["t_start"], sp["t_end"], duration_s)}
        if r["has_plate"]:
            row["look"] = el.look(r)
        else:
            row["box"] = sp["box"]
        rows.append(row)
    for m in marks:
        rows.append({"t_start": m["t_start"], "t_end": m["t_end"], "chars": m["chars"], "kind": "platform_ui", "conf": "ok",
                     "flags": [], "spread": 0.0, "frames": m["frames"],
                     "persistent": _persistent(m["t_start"], m["t_end"], duration_s), "box": m["box"]})
    for track in tracks:
        rows.append(_subtitle_row(video, track, facts=facts, t=t, stol=stol))
    rows.sort(key=lambda r: (r["t_start"], (r.get("box") or [0, (r.get("look") or {}).get("pos", [0, 0])[1]])[1]))
    out = [{"id": f"e{n:03d}", **r} for n, r in enumerate(rows, 1)]
    kinds = {k: sum(1 for e in out if e["kind"] == k) for k in el.KINDS}
    return {"schema": CONTRACT, "engine": el.ENGINE,
            "video": {"name": media.shown(video.name), "duration_s": duration_s, "width": width, "height": height,
                      "rotation": facts["rotation"], "matrix": facts["matrix"]},
            "reader": {"name": "rapidocr", "fps": fps, "frames": len(frames), "frame_px": [w, h]},
            "limits": limits(), "elements": out, "counts": {k: v for k, v in kinds.items() if v},
            "subtitles": {"tracks": len(tracks), "lines": sum(len(x["spans"]) for x in tracks), "platform_ui": len(marks),
                          "overlay_dropped": stats["overlay_dropped"]},
            "warnings": []}


def export(video: Path, *, out: Path | None, hub: Path | None) -> dict:
    video = media.video_file(video)
    sha = contracts.file_sha(video)
    work = db.data_dir() / "dissect" / sha
    fps = limit("elements_ocr_fps")
    inputs = {"engine": el.ENGINE, "fps": fps, "reader": "rapidocr"}
    try:
        doc = json.loads((work / FILE).read_text("utf-8"))
    except (OSError, ValueError):
        doc = {}
    if (doc.get("sha256"), doc.get("limits"), doc.get("inputs")) != (sha, limits(), inputs) or doc["video"]["name"] != media.shown(video.name):
        facts = media.probe(video)
        doc = {**find(video, ocr_frames(video, fps, facts["duration_s"]), facts, fps), "sha256": sha, "inputs": inputs}
        contracts.render(CONTRACT, doc)
        contracts.put(work / FILE, (json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    files = contracts.deliver(CONTRACT, doc, out=out, hub=hub, key=sha)
    return {"files": files, "work": str(work), "sha256": sha, "warnings": doc["warnings"]}
