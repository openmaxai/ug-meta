"""ffmpeg and ffprobe: where they are, and what a video file is.

From video-creatives-skill-pack@ee2bb571:recipes/lib/tools.py, recipes/lib/proc.py, recipes/lib/dissect.py (probe),
recipes/lib/elements_run.py (stream facts).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from videolib.errors import Refused

TOOLS = ("ffmpeg", "ffprobe")
# ffprobe's colour_space tag to ffmpeg's in_color_matrix name; a tag not here (and not gbr) is read as untagged
MATRIX = {"bt709": "bt709", "bt470bg": "bt470", "smpte170m": "smpte170m", "smpte240m": "smpte240m", "fcc": "fcc",
          "bt2020nc": "bt2020", "bt2020c": "bt2020"}


def find_tool(name: str) -> str | None:
    """The file `$VIDEO_FFMPEG` / `$VIDEO_FFPROBE` names (set and naming nothing is not skipped over), else the one on PATH."""
    named = os.environ.get(f"VIDEO_{name.upper()}", "").strip()
    if named:
        return named if os.path.isfile(named) and os.access(named, os.X_OK) else None
    return shutil.which(name)


def need_tool(name: str) -> str:
    path = find_tool(name)
    if not path:
        raise Refused("tool_missing", f"{name} was not found (neither $VIDEO_{name.upper()} nor PATH)",
                      [f"install ffmpeg, or export VIDEO_{name.upper()}=/absolute/path/to/{name}"], tool=name)
    return path


def run(cmd: list[str], timeout: float = 900) -> subprocess.CompletedProcess:
    """Run `cmd`, capture its output as text (bad bytes replaced); TimeoutExpired is the caller's to handle."""
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)


def tail(text: str, n: int = 3) -> str:
    """The last `n` non-blank lines of `text`, joined by " | "."""
    lines = [x.strip() for x in (text or "").splitlines() if x.strip()]
    return " | ".join(lines[-n:])


def shown(name: object) -> str:
    """A file name as text that is always valid UTF-8: a byte that is not is written as a backslash escape."""
    return os.fsencode(str(name)).decode("utf-8", "backslashreplace")


def _num(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _fps(rate: str | None) -> float | None:
    try:
        a, _, b = (rate or "").partition("/")
        v = float(a) / float(b or 1)
        return round(v, 3) if v > 0 else None
    except (ValueError, ZeroDivisionError):
        return None


def facts(doc: dict, size: int, name: str, why: str = "") -> dict:
    """What an ffprobe document says of a video, the picture as it is shown (a phone's rotation tag swaps the stored width and
    height): {duration_s, size_bytes, width, height, rotation, matrix, fps, video_codec, audio_codec, has_audio, bit_rate,
    raw_duration, hdr, square}. A file with no picture or no length is refused. A stream with no colour matrix is read as BT.709 when wider
    than 1024 or taller than 576 and BT.601 below, as players decide."""
    streams = doc.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = doc.get("format") or {}
    dur = _num(fmt.get("duration")) or (_num(v.get("duration")) if v else None) or 0.0
    if not v or dur <= 0 or not v.get("width") or not v.get("height"):
        detail = why or ("no picture in the file" if not v else "no length in the file")
        raise Refused("video_unreadable", f"{shown(name)} cannot be read as a video: {detail}", file=shown(name), detail=detail)
    w, h = int(v["width"]), int(v["height"])
    rot = 0
    for side in v.get("side_data_list") or []:
        if "rotation" in side:
            rot = int(round(float(side["rotation"])))
    if not rot and (v.get("tags") or {}).get("rotate"):
        rot = -int(float(v["tags"]["rotate"]))
    if abs(rot) % 180 == 90:
        w, h = h, w
    cs = v.get("color_space")
    matrix = MATRIX.get(cs) if cs else None
    if matrix is None and cs not in ("gbr", "rgb"):
        matrix = "bt709" if w > 1024 or h > 576 else "smpte170m"
    return {"duration_s": round(dur, 2), "size_bytes": int(_num(fmt.get("size")) or size), "width": w, "height": h,
            "rotation": rot, "matrix": matrix, "fps": _fps(v.get("avg_frame_rate")), "video_codec": v.get("codec_name"),
            "audio_codec": a.get("codec_name") if a else None, "has_audio": a is not None,
            "bit_rate": int(_num(fmt.get("bit_rate")) or 0) or None, "raw_duration": dur, "hdr": v.get("color_transfer") in ("arib-std-b67", "smpte2084"),
            "square": v.get("sample_aspect_ratio") in (None, "1:1", "0:1", "N/A")}


def probe(video: Path) -> dict:
    r = run([need_tool("ffprobe"), "-v", "error", "-show_entries",
             "format=duration,size,bit_rate:stream=codec_type,codec_name,width,height,avg_frame_rate,duration,color_space,color_transfer,sample_aspect_ratio"
             ":stream_side_data=rotation:stream_tags=rotate", "-of", "json", str(video)], 120)
    try:
        doc = json.loads(r.stdout) if r.returncode == 0 else {}
    except ValueError:
        doc = {}
    return facts(doc, video.stat().st_size, video.name, tail(r.stderr))


def video_file(raw) -> Path:
    path = Path(raw).expanduser()
    if not path.is_file():
        raise Refused("video_missing", f"{path} is not a file", file=str(path))
    return path.resolve()
