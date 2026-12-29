"""The width and height of a JPEG or PNG, as it is shown (an EXIF quarter turn swaps them), from its header alone."""

from __future__ import annotations

import struct
from pathlib import Path

from lib.errors import Refused


def _turned(exif: bytes) -> bool:
    if not exif.startswith(b"Exif\0\0"):
        return False
    tiff = exif[6:]
    e = "<" if tiff[:2] == b"II" else ">"
    at = struct.unpack_from(e + "I", tiff, 4)[0]
    for i in range(struct.unpack_from(e + "H", tiff, at)[0]):
        tag, _, _, value = struct.unpack_from(e + "HHIH", tiff, at + 2 + 12 * i)
        if tag == 0x0112:
            return value in (5, 6, 7, 8)
    return False


def _jpeg(data: bytes) -> tuple[int, int]:
    at, turned = 2, False
    while at + 4 <= len(data):
        if data[at] != 0xFF:
            break
        marker = data[at + 1]
        if marker == 0xFF:                                   # a fill byte
            at += 1
            continue
        length = struct.unpack_from(">H", data, at + 2)[0]
        if marker == 0xE1:
            turned = turned or _turned(data[at + 4:at + 2 + length])
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack_from(">HH", data, at + 5)
            return (h, w) if turned else (w, h)
        at += 2 + length
    raise ValueError("no frame header")


def size(path: Path) -> tuple[int, int]:
    try:
        data = path.read_bytes()
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            w, h = struct.unpack_from(">II", data, 16)
        elif data.startswith(b"\xff\xd8"):
            w, h = _jpeg(data)
        else:
            raise ValueError("neither JPEG nor PNG")
        if w < 1 or h < 1:
            raise ValueError("no size")
    except (OSError, ValueError, struct.error) as e:
        raise Refused("picture_unreadable", f"{path} cannot be read as a picture: {e}", file=str(path)) from None
    return w, h
