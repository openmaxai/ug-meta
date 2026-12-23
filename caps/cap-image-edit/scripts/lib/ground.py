"""The open model that tells the subject of a photo from what is behind it: BiRefNet, its high-resolution matting version (MIT licence), run on this host by onnxruntime.
Nothing is sent anywhere and nothing is drawn: the person and the clothes stay the photo's own pixels (fit_worker.py `ground`).

It is too big to ship in the pack, so `pull background-model` fetches it once into IMAGE_EDIT_DATA_DIR/models/, by size and sha256."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
import urllib.request
from pathlib import Path

from lib import data
from lib.errors import Refused

NAME = "BiRefNet_HR-matting-epoch_135.onnx"
URL = f"https://github.com/ZhengPeng7/BiRefNet/releases/download/v1/{NAME}"
SIZE = 1098928867
SHA = "45b7d92ce0e2e75e1c8a564a9e84c87ac9da7f4315d2deeef3674864e809aef3"
NEED_BYTES = 10 * 10**9          # free memory the model needs for one photo (measured peak 9.0 GB); less is refused before it is loaded
SOURCE = "background-model"
NEXT = [f"openmax-image-edit pull {SOURCE}"]


def colour(text: str) -> list[int]:
    """`white` or #RRGGBB as [r, g, b]."""
    if text == "white":
        return [255, 255, 255]
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", text):
        raise Refused("ground_invalid", f"--ground is {text!r}; it is white, or one colour as #RRGGBB", value=text)
    return [int(text[i:i + 2], 16) for i in (1, 3, 5)]


def path() -> Path:
    return data.data_dir() / "models" / NAME


def have() -> bool:
    return path().is_file()


def require() -> Path:
    if not have():
        raise Refused("model_missing", "the model that finds the subject of a photo is not on this host yet", NEXT)
    return path()


def pull() -> dict:
    """Fetches the model unless the right one is there. A part of it is never left under its name."""
    to = path()
    if not (to.is_file() and to.stat().st_size == SIZE and _sha(to) == SHA):
        try:
            to.parent.mkdir(parents=True, exist_ok=True)
            fd, part = tempfile.mkstemp(dir=to.parent, suffix=".part")
        except OSError as e:
            raise Refused("out_unwritable", f"{to.parent} cannot be written: {e.__class__.__name__}", file=str(to.parent)) from None
        part = Path(part)
        try:
            with os.fdopen(fd, "wb") as f, urllib.request.urlopen(URL, timeout=60) as r:
                left = SIZE + 1
                while left > 0 and (some := r.read(min(1 << 20, left))):
                    f.write(some)
                    left -= len(some)
            if part.stat().st_size != SIZE or _sha(part) != SHA:
                raise Refused("model_damaged", "what arrived is not the model file that was asked for, so it was thrown away", NEXT)
            part.replace(to)
        except OSError as e:
            raise Refused("model_unreachable", f"the model could not be fetched: {e.__class__.__name__}", NEXT, url=URL) from None
        finally:
            part.unlink(missing_ok=True)
    return {"fetched": [to], "warnings": []}


def _sha(file: Path) -> str:
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
