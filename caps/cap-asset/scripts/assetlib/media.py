"""What a picture or a video measures, read from its header with the standard library alone. Nothing is decoded.

From asset-skill-pack@3c0559c2:scripts/_lib/imageinfo.py and scripts/_lib/videoinfo.py.
"""

from __future__ import annotations

import io
import struct
from pathlib import Path

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
SOF = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}   # not DHT, JPG, DAC
STANDALONE = frozenset({0x01, *range(0xD0, 0xD8)})        # TEM, RSTn: no length
SWAPS = frozenset({5, 6, 7, 8})


def _orientation(tiff: bytes) -> int:
    """Tag 0x0112 of the first IFD of an Exif TIFF block, 1 when absent or unreadable."""
    try:
        end = {b"II": "<", b"MM": ">"}[tiff[:2]]
        if struct.unpack(end + "H", tiff[2:4])[0] != 42:
            return 1
        at = struct.unpack(end + "I", tiff[4:8])[0]
        (count,) = struct.unpack(end + "H", tiff[at:at + 2])
        for i in range(min(count, 256)):
            e = tiff[at + 2 + 12 * i: at + 14 + 12 * i]
            if len(e) < 12:
                break
            if struct.unpack(end + "H", e[:2])[0] == 0x0112:
                value = struct.unpack(end + "H", e[8:10])[0]
                return value if 1 <= value <= 8 else 1
    except (KeyError, struct.error):
        pass
    return 1


def _jpeg(f) -> tuple[int, int] | None:
    orient = 1
    while True:
        b = f.read(1)
        if not b:
            return None
        if b != b"\xff":
            return None
        m = f.read(1)
        while m == b"\xff":                        # fill bytes
            m = f.read(1)
        if not m:
            return None
        marker = m[0]
        if marker == 0x00 or marker in STANDALONE:
            continue
        if marker in (0xD9, 0xDA):                 # EOI, SOS: no size came before the data
            return None
        head = f.read(2)
        if len(head) != 2:
            return None
        n = struct.unpack(">H", head)[0] - 2
        if n < 0:
            return None
        if marker in SOF:
            body = f.read(5)
            if len(body) != 5:
                return None
            height, width = struct.unpack(">HH", body[1:5])
            if not width or not height:
                return None
            return (height, width) if orient in SWAPS else (width, height)
        if marker == 0xE1 and n >= 6:
            body = f.read(n)
            if len(body) != n:
                return None
            if body[:6] == b"Exif\x00\x00":
                orient = _orientation(body[6:])
        else:
            f.seek(n, io.SEEK_CUR)


def _png(f) -> tuple[int, int] | None:
    """f stands just after the 8 signature bytes."""
    head = f.read(8)
    if len(head) != 8 or head[4:8] != b"IHDR":
        return None
    dims = f.read(8)
    if len(dims) != 8:
        return None
    width, height = struct.unpack(">II", dims)
    return (width, height) if width and height else None


def picture_size(f) -> tuple[int, int] | None:
    """(width, height) as a viewer shows the picture, or None."""
    try:
        magic = f.read(8)
        if magic[:2] == b"\xff\xd8":
            f.seek(2)
            return _jpeg(f)
        if magic == PNG_MAGIC:
            return _png(f)
    except (OSError, ValueError):
        pass
    return None


MAX_MOOV = 64 << 20
CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"edts"}


def _boxes(data: bytes, start: int = 0, end: int | None = None):
    """(type, body start, body end) of each box in data[start:end]."""
    end = len(data) if end is None else end
    i = start
    while i + 8 <= end:
        size, kind = struct.unpack(">I4s", data[i:i + 8])
        head = 8
        if size == 1:
            if i + 16 > end:
                return
            size = struct.unpack(">Q", data[i + 8:i + 16])[0]
            head = 16
        elif size == 0:
            size = end - i
        if size < head or i + size > end:
            return
        yield kind, i + head, i + size
        i += size


def _child(data: bytes, start: int, end: int, kind: bytes):
    return next(((s, e) for k, s, e in _boxes(data, start, end) if k == kind), None)


def _find_moov(f) -> bytes | None:
    f.seek(0, 2)
    total = f.tell()
    pos = 0
    while pos + 8 <= total:
        f.seek(pos)
        head = f.read(16)
        if len(head) < 8:
            return None
        size, kind = struct.unpack(">I4s", head[:8])
        hl = 8
        if size == 1:
            if len(head) < 16:
                return None
            size, hl = struct.unpack(">Q", head[8:16])[0], 16
        elif size == 0:
            size = total - pos
        if size < hl:
            return None
        if kind == b"moov":
            if size > MAX_MOOV:
                return None
            f.seek(pos)
            body = f.read(size)
            return body if len(body) == size else None
        pos += size
    return None


def _full(data: bytes, s: int) -> int:
    return data[s]                                           # the version byte of a full box


def _mvhd(data: bytes, s: int, e: int):
    v = _full(data, s)
    if v == 1:
        scale, dur = struct.unpack(">IQ", data[s + 20:s + 32])
    else:
        scale, dur = struct.unpack(">II", data[s + 12:s + 20])
    return (dur / scale) if scale else None


def _mehd(data: bytes, s: int, e: int, scale: int | None):
    """A fragmented file's whole duration (moov/mvex/mehd), in the movie's timescale."""
    mx = _child(data, s, e, b"mvex")
    mh = _child(data, *mx, b"mehd") if mx else None
    if not mh or not scale:
        return None
    dur = struct.unpack(">Q" if _full(data, mh[0]) == 1 else ">I", data[mh[0] + 4:mh[0] + (12 if _full(data, mh[0]) == 1 else 8)])[0]
    return dur / scale or None


def _mvhd_scale(data: bytes, s: int) -> int:
    return struct.unpack(">I", data[s + 20:s + 24] if _full(data, s) == 1 else data[s + 12:s + 16])[0]


def _tkhd(data: bytes, s: int, e: int):
    v = _full(data, s)
    m = s + (4 + 8 + 8 + 4 + 4 + 8 if v == 1 else 4 + 4 + 4 + 4 + 4 + 4) + 8 + 2 + 2 + 2 + 2
    if m + 44 > e:
        return None
    a, b, _u, c, d = struct.unpack(">iiiii", data[m:m + 20])
    w, h = struct.unpack(">II", data[m + 36:m + 44])
    w, h = round(w / 65536), round(h / 65536)
    if not w or not h:
        return None
    quarter = a == 0 and d == 0 and abs(b) == 65536 and abs(c) == 65536
    return (h, w) if quarter else (w, h)


def _track(data: bytes, s: int, e: int) -> dict | None:
    tk = _child(data, s, e, b"tkhd")
    md = _child(data, s, e, b"mdia")
    if not tk or not md:
        return None
    hd = _child(data, *md, b"hdlr")
    mh = _child(data, *md, b"mdhd")
    if not hd or hd[0] + 12 > hd[1]:
        return None
    out = {"handler": data[hd[0] + 8:hd[0] + 12], "size": _tkhd(data, *tk), "enabled": bool(data[tk[0] + 3] & 1)}
    if mh:
        v = _full(data, mh[0])
        if v == 1:
            scale, dur = struct.unpack(">IQ", data[mh[0] + 20:mh[0] + 32])
        else:
            scale, dur = struct.unpack(">II", data[mh[0] + 12:mh[0] + 20])
        out["seconds"] = dur / scale if scale else None
    minf = _child(data, *md, b"minf")
    stbl = _child(data, *minf, b"stbl") if minf else None
    stts = _child(data, *stbl, b"stts") if stbl else None
    if stts and stts[0] + 8 <= stts[1]:
        n = struct.unpack(">I", data[stts[0] + 4:stts[0] + 8])[0]
        if stts[0] + 8 + 8 * n <= stts[1]:
            rows = [struct.unpack(">II", data[stts[0] + 8 + 8 * i:stts[0] + 16 + 8 * i]) for i in range(n)]
            out["samples"] = sum(r[0] for r in rows)
            out["deltas"] = {r[1] for r in rows if r[0]}
    return out


def _info(f) -> dict | None:
    try:
        moov = _find_moov(f)
        if moov is None:
            return None
        top = next(((s, e) for k, s, e in _boxes(moov) if k == b"moov"), None)
        if not top:
            return None
        mv = _child(moov, *top, b"mvhd")
        tracks = [t for t in (_track(moov, s, e) for k, s, e in _boxes(moov, *top) if k == b"trak") if t]
        videos = [t for t in tracks if t["handler"] == b"vide" and t["size"]]
        videos = [t for t in videos if t["enabled"]] or videos              # a disabled track is a preview or a spare
        if not videos:
            return None
        video = max(videos, key=lambda t: t["size"][0] * t["size"][1])     # the main picture, not a thumbnail track
        secs = video.get("seconds") or None
        samples = video.get("samples") or 0
        fps = round(samples / secs, 3) if secs and samples else None
        cfr = (len(video["deltas"]) == 1) if samples and video.get("deltas") else None   # unknown, not "variable"
        duration = (_mvhd(moov, *mv) if mv else None) or (_mehd(moov, *top, _mvhd_scale(moov, mv[0])) if mv else None) or secs
        return {"width": video["size"][0], "height": video["size"][1],
                "duration_s": round(duration, 3) if duration else None,
                "fps": fps, "cfr": cfr,
                "audio": any(t["handler"] == b"soun" for t in tracks)}
    except (OSError, struct.error, IndexError, ValueError, ZeroDivisionError):
        return None

VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v", ".qt")


def video_info(f) -> dict | None:
    """{width, height, duration_s, fps, cfr, audio} of an MP4 or MOV, or None."""
    return _info(f)


def measure(path: Path) -> dict:
    """{width, height, duration_s, audio} of a file; every value None when the file cannot be read as a picture or a video."""
    out = {"width": None, "height": None, "duration_s": None, "audio": None}
    try:
        with open(path, "rb") as f:
            if path.suffix.lower() in VIDEO_EXTENSIONS:
                got = video_info(f)
                if got:
                    out.update({k: got[k] for k in out})
            else:
                dims = picture_size(f)
                if dims:
                    out["width"], out["height"] = dims
    except OSError:
        pass
    return out
