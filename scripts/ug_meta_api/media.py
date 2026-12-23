"""The size and length of a picture or video file, and whether they fit a placement table.

probe(path) reads the file; check(info, table) compares; lay(info, frames) says how the file lies in each placement's frame. The table is the caller's: no platform number lives here. Standard
library only. A video is walked box by box, never read whole.

A table has one section per kind the caller checks:

    {"image": {"require": RULE, "placements": [{"name": "...", ...RULE}]}, "video": {...the same}}

RULE may hold min_w, min_h (pixels), ratio [low, high] as "width:height" texts (with 1% of room at both ends) and, for a video,
min_s, max_s (seconds). `require` and `placements` may be left out; any other key is refused, so a misspelt rule never passes.
"""

from __future__ import annotations

import os
import struct
from collections.abc import Iterator
from typing import BinaryIO

__all__ = ["BadTable", "Unreadable", "check", "lay", "probe"]


class Unreadable(Exception):
    """The file's size or length cannot be read; `reason` says why, in words for a person."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class BadTable(ValueError):
    """The placement table is not the shape check() reads."""


CUT_OFF = "文件不完整"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
FIRST_BOXES = (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot")   # how an MP4 or MOV file may start


def probe(path: str | os.PathLike[str]) -> dict:
    """{"kind": "image"|"video", "width", "height", "duration_s" (None for a picture), "bytes"} of a JPG, PNG, MP4 or MOV file.

    Width and height are as the file is shown (JPEG EXIF orientation, video track rotation). The format is told by the content,
    not the name. Raises Unreadable.
    """
    duration = None
    try:
        with open(path, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            head = f.read(8)
            if head == PNG_SIGNATURE:
                kind, (width, height) = "image", _png(f, size)
            elif head.startswith(b"\xff\xd8\xff"):
                kind, (width, height) = "image", _jpeg(f)
            elif head[4:8] in FIRST_BOXES:
                kind, (width, height, duration) = "video", _movie(f, size)
            else:
                raise Unreadable("不是 JPG、PNG、MP4 或 MOV 文件")
    except OSError:
        raise Unreadable("文件打不开") from None
    if width < 1 or height < 1:
        raise Unreadable("读不到画面尺寸")
    return {"kind": kind, "width": width, "height": height, "duration_s": duration, "bytes": size}


def _read(f: BinaryIO, count: int) -> bytes:
    data = f.read(count)
    if len(data) != count:
        raise Unreadable(CUT_OFF)
    return data


def _unpack(f: BinaryIO, layout: str) -> tuple:
    return struct.unpack(layout, _read(f, struct.calcsize(layout)))


# --------------------------------------------------------------------------------------------------------------------- PNG


def _png(f: BinaryIO, size: int) -> tuple[int, int]:
    length, kind, width, height = _unpack(f, ">I4sII")
    if kind != b"IHDR" or length != 13:
        raise Unreadable("PNG 文件头不对")
    end = len(PNG_SIGNATURE)
    while True:   # walk the chunks to IEND: a cut-off file has none
        f.seek(end)
        length, kind = _unpack(f, ">I4s")
        end += 12 + length
        if end > size:
            raise Unreadable(CUT_OFF)
        if kind == b"IEND":
            return width, height


# --------------------------------------------------------------------------------------------------------------------- JPEG


def _jpeg(f: BinaryIO) -> tuple[int, int]:
    f.seek(2)
    frame = orientation = None
    while True:
        if _read(f, 1) != b"\xff":
            raise Unreadable("JPEG 文件结构不对")
        marker = _read(f, 1)[0]
        while marker == 0xFF:   # fill bytes
            marker = _read(f, 1)[0]
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:   # no length
            continue
        if marker == 0xDA:   # the picture data starts
            break
        length = _unpack(f, ">H")[0]
        if marker == 0xD9 or length < 2:
            raise Unreadable("JPEG 文件结构不对")
        end = f.tell() + length - 2
        if marker == 0xE1 and orientation is None:
            data = _read(f, length - 2)
            if data.startswith(b"Exif\0\0"):
                orientation = _exif_orientation(data[6:])
        elif 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):   # a frame header (SOFn)
            _, height, width = _unpack(f, ">BHH")
            frame = width, height
        f.seek(end)
    if frame is None:
        raise Unreadable("读不到画面尺寸")
    _expect_end_of_image(f)
    width, height = frame
    return (height, width) if orientation in (5, 6, 7, 8) else (width, height)


def _expect_end_of_image(f: BinaryIO) -> None:
    """The end-of-image marker somewhere after the picture data (some cameras append more after it)."""
    last = b""
    while chunk := f.read(1 << 16):
        if b"\xff\xd9" in last + chunk:
            return
        last = chunk[-1:]
    raise Unreadable(CUT_OFF)


def _exif_orientation(tiff: bytes) -> int:
    """IFD0's Orientation; 1 (upright) when the EXIF block cannot be read, as picture viewers do."""
    order = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    if order is None:
        return 1
    try:
        (at,) = struct.unpack_from(order + "I", tiff, 4)
        (count,) = struct.unpack_from(order + "H", tiff, at)
        for entry in range(at + 2, at + 2 + 12 * count, 12):
            tag, kind = struct.unpack_from(order + "HH", tiff, entry)
            if tag == 0x0112:
                return struct.unpack_from(order + ("H" if kind == 3 else "I"), tiff, entry + 8)[0]
    except struct.error:
        pass
    return 1


# --------------------------------------------------------------------------------------------------------------------- MP4 / MOV


def _boxes(f: BinaryIO, start: int, end: int) -> Iterator[tuple[bytes, int, int]]:
    """(type, payload start, box end) of the boxes between start and end; only their headers are read."""
    at = start
    while end - at >= 8:
        f.seek(at)
        length, kind = _unpack(f, ">I4s")
        header = 8
        if length == 1:
            length, header = _unpack(f, ">Q")[0], 16
        elif length == 0:   # to the end
            length = end - at
        if length < header:
            raise Unreadable("文件结构不对")
        if at + length > end:
            raise Unreadable(CUT_OFF)
        yield kind, at + header, at + length
        at += length


def _movie(f: BinaryIO, size: int) -> tuple[int, int, float]:
    movie = None
    has_data = in_parts = False
    for kind, start, end in _boxes(f, 0, size):
        if kind == b"moov":
            movie = start, end
        elif kind == b"mdat":
            has_data = True
        elif kind == b"moof":
            in_parts = True
    if movie is None or not has_data:   # also every other file of this family: a HEIC or AVIF photo
        raise Unreadable("读不到视频内容：文件不完整，或不是 MP4、MOV")
    scale = length = fragmented = 0
    pictures = []
    for kind, start, end in _boxes(f, *movie):
        if kind == b"mvhd":
            scale, length = _movie_header(f, start)
        elif kind == b"mvex":
            fragmented = _fragmented_length(f, start, end)
        elif kind == b"trak" and (picture := _picture_track(f, start, end)):
            pictures.append(picture)
    if not pictures:
        raise Unreadable("文件里没有视频画面")
    if in_parts:   # a fragmented file: mvhd covers the first part at most, only mehd says the whole length
        length = fragmented
    if not scale or not length:
        raise Unreadable("读不到时长")
    width, height = max(pictures, key=lambda p: p[0] * p[1])   # the largest: chapter thumbnails are picture tracks too
    return width, height, round(length / scale, 3)


def _movie_header(f: BinaryIO, start: int) -> tuple[int, int]:
    """(time units per second, length in units) of mvhd; length 0 when the file does not say."""
    f.seek(start)
    version = _read(f, 4)[0]
    _, _, scale, length = _unpack(f, ">QQIQ" if version == 1 else ">IIII")
    unknown = 2 ** (64 if version == 1 else 32) - 1
    return scale, 0 if length == unknown else length


def _fragmented_length(f: BinaryIO, start: int, end: int) -> int:
    for kind, at, _ in _boxes(f, start, end):
        if kind == b"mehd":
            f.seek(at)
            version = _read(f, 4)[0]
            return _unpack(f, ">Q" if version == 1 else ">I")[0]
    return 0


def _picture_track(f: BinaryIO, start: int, end: int) -> tuple[int, int] | None:
    """(width, height) as shown of a video track; None for a sound or other track."""
    header = None
    is_picture = False
    for kind, at, stop in _boxes(f, start, end):
        if kind == b"tkhd":
            header = at
        elif kind == b"mdia":
            for inner, handler, _ in _boxes(f, at, stop):
                if inner == b"hdlr":
                    f.seek(handler + 8)
                    is_picture = _read(f, 4) == b"vide"
    if not is_picture or header is None:
        return None
    f.seek(header)
    version = _read(f, 4)[0]
    f.seek(header + 4 + (32 if version == 1 else 20) + 16)   # past the times, ids, layer and volume
    a, b, _, c, d, *_ = _unpack(f, ">9i")   # the display matrix
    width, height = _unpack(f, ">II")
    one = 1 << 32   # matrix and size are both 16.16 fixed point
    return round((abs(a) * width + abs(c) * height) / one), round((abs(b) * width + abs(d) * height) / one)


# --------------------------------------------------------------------------------------------------------------------- check

NEAR = 0.03               # how far a file may be from a wanted size and still count as that size
TOLERANCE = 0.01
COMMON_RATIOS = ("9:16", "2:3", "3:4", "4:5", "1:1", "5:4", "4:3", "3:2", "16:9", "1.91:1")
RULE_KEYS = {"image": ("min_w", "min_h", "ratio"), "video": ("min_w", "min_h", "ratio", "min_s", "max_s")}


def check(info: dict, table: dict) -> dict:
    """{"blocked": [reason, ...], "missing": [{"placement": name, "reasons": [...]}]} for what probe() returned.

    `blocked`: what fails the table's `require` (the ad must not be made). `missing`: the placements the file does not fit.
    Raises BadTable, also when the table has no section for the file's kind.
    """
    kind = info["kind"]
    section = table.get(kind) if isinstance(table, dict) else None
    if not isinstance(section, dict):
        raise BadTable(f"表里没有 {kind} 这一节")
    if extra := sorted(set(section) - {"require", "placements"}):
        raise BadTable(f"{kind} 里有不认识的键：{', '.join(extra)}")
    placements = section.get("placements", [])
    if not isinstance(placements, list) or not all(isinstance(p, dict) and isinstance(p.get("name"), str) and p["name"]
                                                   for p in placements):
        raise BadTable(f"{kind}.placements 要是一个列表，每一项有 name")
    blocked = _failures(info, section.get("require", {}), f"{kind}.require")
    missing = []
    for placement in placements:
        rule = {key: value for key, value in placement.items() if key != "name"}
        if reasons := _failures(info, rule, f"{kind} 版位 {placement['name']}"):
            missing.append({"placement": placement["name"], "reasons": reasons})
    return {"blocked": blocked, "missing": missing}


HOWS = ("whole", "bars", "cut")          # the best first


def lay(info: dict, frames: list) -> list[dict]:
    """[{"placement": name, "how": "whole" | "bars" | "cut"}], in the order of `frames`, for what probe() returned.

    A frame is {"name": "...", "whole": [low, high], "bars": [low, high]}: the shapes the placement shows uncut, and those it shows
    uncut with something beside them ("bars" may be left out). Any other shape is cut there. Raises BadTable.
    """
    if not isinstance(frames, list):
        raise BadTable("版位画幅表要是一个列表")
    out = []
    for frame in frames:
        if not isinstance(frame, dict) or not isinstance(frame.get("name"), str) or "whole" not in frame or set(frame) - {"name", "whole", "bars"}:
            raise BadTable("版位画幅表的每一项要有 name 和 whole，可以有 bars，别的键不认识")
        hows = (how for how in ("whole", "bars") if how in frame
                and not _failures({**info, "duration_s": None}, {"ratio": frame[how]}, f"版位 {frame['name']} 的 {how}"))
        out.append({"placement": frame["name"], "how": next(hows, "cut")})
    return out


def judge(files: list, table: dict, ratios) -> dict:
    """One creative, whatever files it comes in, the one its ad shows first. `table`: as check() takes it, with "frames" for lay() beside the
    sections; `ratios`: the sizes wanted, "4:5", ...

    blocked: why no ad may be made of it. missing: as check() gives it, of the first file. read: False when a file could not be read; then
    nothing is said to be absent. absent: the ratios no file has. size, seconds: the first file's. can_make: its short side reaches the least
    width of the table, so that a size may be made from it. places: as lay() gives them, the best of the files for each placement.
    gains: {absent ratio: [the placements a file of it would be whole in, and none is now]}."""
    out = {"blocked": [], "missing": [], "read": True, "absent": [], "size": None, "seconds": None, "can_make": False, "places": [], "gains": {}}
    infos = []
    for n, path in enumerate(files):
        try:
            infos.append(info := probe(path))
        except Unreadable:
            out["read"] = False
            continue
        got = check(info, table)
        out["blocked"] += got["blocked"]
        out["missing"] = got["missing"] if n == 0 else out["missing"]
    if not infos:
        return out
    first, frames = infos[0], table["frames"]
    laid = [lay(info, frames) for info in infos]
    places = [min(row, key=lambda x: HOWS.index(x["how"])) for row in zip(*laid, strict=True)]
    if out["read"]:
        out["absent"] = [x for x in ratios if all(abs(i["width"] / i["height"] / _ratio(x, "要的尺寸") - 1) > NEAR for i in infos)]
    for text in out["absent"]:
        width, height = (float(x) for x in text.split(":"))
        then = lay({**first, "width": width, "height": height}, frames)
        out["gains"][text] = [new["placement"] for now, new in zip(places, then, strict=True) if new["how"] == "whole" != now["how"]]
    least = table[first["kind"]].get("require", {}).get("min_w", 0)
    return {**out, "size": [first["width"], first["height"]], "seconds": first["duration_s"], "can_make": min(first["width"], first["height"]) >= least, "places": places}


def film(path) -> tuple | None:
    """(seconds, width, height) of a video; None for a picture and for a file that does not say."""
    try:
        got = probe(path)
    except Unreadable:
        return None
    return (got["duration_s"], got["width"], got["height"]) if got["kind"] == "video" else None


def _failures(info: dict, rule: object, where: str) -> list[str]:
    """Why `info` fails one rule, in words; [] when it does not."""
    kind, width, height, seconds = info["kind"], info["width"], info["height"], info["duration_s"]
    if not isinstance(rule, dict):
        raise BadTable(f"{where} 要是一个对象")
    if extra := sorted(set(rule) - set(RULE_KEYS[kind])):
        raise BadTable(f"{where} 里有不认识的键：{', '.join(extra)}")
    for key, value in rule.items():
        if key != "ratio" and (isinstance(value, bool) or not isinstance(value, int | float)):
            raise BadTable(f"{where}.{key} 要是数字")
    out = []
    if width < rule.get("min_w", 0):
        out.append(f"宽 {width}，要求至少 {_number(rule['min_w'])}")
    if height < rule.get("min_h", 0):
        out.append(f"高 {height}，要求至少 {_number(rule['min_h'])}")
    if "ratio" in rule:
        texts = rule["ratio"]
        if not isinstance(texts, list) or len(texts) != 2:
            raise BadTable(f"{where}.ratio 要是两项：从低到高的“宽:高”")
        low, high = (_ratio(text, where) for text in texts)
        if low > high:
            raise BadTable(f"{where}.ratio 要从低到高")
        if not low * (1 - TOLERANCE) <= width / height <= high * (1 + TOLERANCE):
            wanted = texts[0] if low == high else f"{texts[0]} 到 {texts[1]}"
            out.append(f"画幅 {_ratio_name(width / height, where)}，要求 {wanted}")
    shortest, longest = rule.get("min_s"), rule.get("max_s")
    if (shortest is not None and seconds < shortest) or (longest is not None and seconds > longest):
        if shortest is None:
            wanted = f"最多 {_number(longest)} 秒"
        elif longest is None:
            wanted = f"至少 {_number(shortest)} 秒"
        else:
            wanted = f" {_number(shortest)}–{_number(longest)} 秒"
        out.append(f"时长 {_number(seconds)} 秒，要求{wanted}")
    return out


def _ratio(text: object, where: str) -> float:
    try:
        width, height = (float(part) for part in text.split(":"))
    except (AttributeError, ValueError):
        width = height = 0.0
    if not (0 < width < float("inf") and 0 < height < float("inf")):
        raise BadTable(f"{where}.ratio 里的 {text!r} 不是“宽:高”")
    return width / height


def _ratio_name(ratio: float, where: str) -> str:
    for name in COMMON_RATIOS:
        if abs(ratio / _ratio(name, where) - 1) <= TOLERANCE:
            return name
    return f"{ratio:.2f}:1"


def _number(value: float) -> str:
    """At most three decimals, no trailing zeros: 32.0 is 32, 15.04 is 15.04."""
    return f"{value:.3f}".rstrip("0").rstrip(".")
