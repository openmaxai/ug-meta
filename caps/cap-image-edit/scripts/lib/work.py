"""Runs the pixel work (fit_worker.py) in its own process."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from lib import ground, reader
from lib.errors import Refused

WORKER = Path(__file__).resolve().parent / "fit_worker.py"
MOST = 1200                                                         # seconds for one photo on the large model
NEED = ("PIL", "numpy", "cv2", "onnxruntime")


def require() -> None:
    gone = reader.missing(NEED)
    if gone:
        raise Refused("editor_missing", f"the libraries the picture work needs are not installed: {', '.join(gone)}",
                      [reader.install()], missing=gone)


def same(out: Path, path: Path) -> bool:
    """By the file system's word: case, links. One that is not there, or cannot be looked at, is no source; writing it says why."""
    try:
        return out.samefile(path)
    except OSError:
        return False


def run(source: Path, out: Path, cfg: dict) -> dict | None:
    """What the worker printed, None when it did not finish."""
    model = cfg["op"] in ("ground", "alone") and cfg.get("model")      # the large model needs minutes, and a free host's memory
    if model:
        cfg = {**cfg, "need": ground.NEED_BYTES}
    try:
        r = subprocess.run([reader.python(), "-I", str(WORKER), str(source), str(out), json.dumps(cfg)], capture_output=True,
                           text=True, timeout=MOST if model else 300)
        got = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if got and "short" in got:
        raise Refused("memory_short", f"this host has {got['short'] / 1e9:.1f} GB of free memory and cutting out a subject needs about "
                      f"{ground.NEED_BYTES / 1e9:.0f} GB, so it was not started (it would be ended half way)",
                      ["free memory on this host (close other programs) and run it again, or run it on a host with 16 GB or more"],
                      free_bytes=got["short"], needed_bytes=ground.NEED_BYTES)
    return got
