"""Runs the image reader and keeps what it measured of one picture: its size, colours and text blocks. Which ratio class and layout
class that makes is the core's judgement (tools.json `reader_classify`, protocol 12.22), made on every export from these measures.

The reader runs as a child process of `IMAGE_PYTHON`, which is this Python unless set. Its libraries are pyproject.toml's runtime
dependencies: on a host the engine installs them, as the release lists them, into the pack's own environment, which the pack's commands run in
(engine v0.8.0, agent-flow/engine#82); when they are missing that environment is not installed (`python3 scripts/host.py runtime`).

From ug/shared/image-creatives-skill-pack@6a40c8b7:scripts/_lib/analysis.py and :scripts/_lib/tools.py
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from lib import contracts
from lib.errors import Refused

HERE = Path(__file__).resolve().parent
WORKER = HERE / "reader_worker.py"
NUMBERS = HERE / "reader.json"
PATTERNS = HERE / "chip.patterns.json"
NUMBERS_SCHEMA = HERE.parents[1] / "schemas" / "reader-1.schema.json"
HOST = HERE.parent / "host.py"   # the engine's host layer, in a release (not in this repository)
NEED = ("PIL", "numpy", "cv2", "rapidocr", "onnxruntime")
# What a cached row holds: the reader's measures (0.1.3). Before 0.1.3 a row held the classified analysis, without the size; the
# stamp changes with this name, so such a row is never read as measures and the picture is read again once.
KEPT = b"image.reader measures/1\n"


def numbers() -> dict:
    doc = json.loads(NUMBERS.read_text("utf-8"))
    schema = json.loads(NUMBERS_SCHEMA.read_text("utf-8"))
    found = contracts.contract_check.validate(doc, schema, schema)
    if found:
        raise ValueError(f"{NUMBERS.name}: {'; '.join(found[:3])}")
    return doc


def patterns() -> list[list[str]]:
    return [[p["id"], p["pattern"]] for p in json.loads(PATTERNS.read_text("utf-8"))["patterns"]]


def python() -> str:
    return os.environ.get("IMAGE_PYTHON", "").strip() or sys.executable


def install() -> str:
    """What installs the libraries: on a host, the engine's environment for this release (it says why it was not installed). A set
    IMAGE_PYTHON is used instead of that environment, so it goes first."""
    fix = f"python3 {HOST} runtime"
    set_to = os.environ.get("IMAGE_PYTHON", "").strip()
    return f"unset IMAGE_PYTHON (it is {set_to}; the libraries come in the pack's own environment), then {fix}" if set_to else fix


def missing(need: tuple = NEED) -> list[str]:
    """The libraries among `need` (the reader's own by default) the reader's Python does not have."""
    probe = "import importlib.util as u, json, sys; print(json.dumps([n for n in sys.argv[1:] if u.find_spec(n) is None]))"
    try:
        r = subprocess.run([python(), "-I", "-c", probe, *need], capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout) if r.returncode == 0 else list(need)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return list(need)


def stamp() -> str:
    """Changes when the reader, a measuring number, a pattern or what a row keeps (KEPT) changes: measures made by another reader
    are made again. The classes are not in it: the core makes them on every export, so a change there needs no new reading."""
    return hashlib.sha256(KEPT + WORKER.read_bytes() + NUMBERS.read_bytes() + PATTERNS.read_bytes()).hexdigest()[:12]


def require() -> None:
    gone = missing()
    if gone:
        raise Refused("reader_missing", f"the image reader is not installed: {', '.join(gone)}",
                      [install()], missing=gone)


def read(path: Path) -> dict:
    """What the reader measured of one image ({size, colours, text}), or ValueError whose text says why it could not be read."""
    doc = _run(path)
    return {"size": doc["size"], "colours": doc["colours"], "text": doc["text"]}


def words(path: Path) -> list[str] | None:
    """The text on a picture of our own, one entry per block; [] when the picture holds none; None when some text on it was seen
    but not read (a list with holes would pass for the whole). ValueError when the reader could not run."""
    doc = _run(path, words=True)
    return None if doc["unsure"] else doc["words"]


def _run(path: Path, **more) -> dict:
    n = numbers()
    cfg = {"max_side": n["analyse_max_side"], "min_conf": n["ocr_min_conf"], "merge_gap": n["block_merge_gap"], "tol": n["chip_tol"],
           "bg_share": n["chip_bg_share"], "ring_gap": n["chip_ring_gap"], "ring_delta": n["chip_ring_delta"],
           "colour_min_share": n["colour_min_share"], "patterns": patterns(), **more}
    try:
        r = subprocess.run([python(), "-I", str(WORKER), str(path), json.dumps(cfg)], capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ValueError(f"the reader could not run: {type(e).__name__}") from None
    if r.returncode != 0:
        raise ValueError((r.stderr.strip().splitlines() or [f"the reader exited {r.returncode}"])[-1][:200])
    return json.loads(r.stdout)

