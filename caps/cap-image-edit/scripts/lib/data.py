"""The pack's own folder, $IMAGE_EDIT_DATA_DIR: the background model and the drafts of `--fit`."""

from __future__ import annotations

import os
from pathlib import Path

from lib.errors import Refused

PACK = Path(__file__).resolve().parents[2]
ENV = "IMAGE_EDIT_DATA_DIR"


def data_dir() -> Path:
    raw = os.environ.get(ENV, "").strip()
    if not raw or not Path(raw).expanduser().is_absolute():
        raise Refused("data_dir_missing", f"{ENV} is not set to an absolute path", [f"export {ENV}=/absolute/path"])
    return Path(raw).expanduser()
