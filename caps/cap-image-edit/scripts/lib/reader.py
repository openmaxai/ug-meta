"""Where the text is on a picture: RapidOCR, one picture per call, in its own process.

The child processes of this pack run in `IMAGE_EDIT_PYTHON`, which is this Python unless set. The libraries are pyproject.toml's
runtime dependencies: on a host the engine installs them from uv.lock into the pack's own environment, which the pack's commands run in."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKER = HERE / "reader_worker.py"
HOST = HERE.parent / "host.py"   # the engine's host layer, in a release (not in this repository)
NEED = ("PIL", "numpy", "rapidocr", "onnxruntime")


def python() -> str:
    return os.environ.get("IMAGE_EDIT_PYTHON", "").strip() or sys.executable


def install() -> str:
    """What installs the libraries: on a host, the engine's environment from uv.lock (it says why it was not installed). A set
    IMAGE_EDIT_PYTHON is used instead of that environment, so it goes first."""
    fix = f"python3 {HOST} runtime"
    set_to = os.environ.get("IMAGE_EDIT_PYTHON", "").strip()
    return f"unset IMAGE_EDIT_PYTHON (it is {set_to}; the libraries come in the pack's own environment), then {fix}" if set_to else fix


def missing(need: tuple = NEED) -> list[str]:
    """The libraries among `need` (the reader's own by default) that Python does not have."""
    probe = "import importlib.util as u, json, sys; print(json.dumps([n for n in sys.argv[1:] if u.find_spec(n) is None]))"
    try:
        r = subprocess.run([python(), "-I", "-c", probe, *need], capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout) if r.returncode == 0 else list(need)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return list(need)


def lines(path: Path, max_side: int, min_conf: float) -> list[dict]:
    """Every line of text the reader is sure enough of: [{"box": [x, y, w, h] as shares of the picture, "text"}]. ValueError when the
    reader could not run."""
    cfg = json.dumps({"max_side": max_side, "min_conf": min_conf})
    try:
        r = subprocess.run([python(), "-I", str(WORKER), str(path), cfg], capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ValueError(f"the reader could not run: {type(e).__name__}") from None
    if r.returncode != 0:
        raise ValueError((r.stderr.strip().splitlines() or [f"the reader exited {r.returncode}"])[-1][:200])
    return json.loads(r.stdout)
