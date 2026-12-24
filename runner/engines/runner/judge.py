"""A run's result as the runner reads it, and what is kept of its output (agent-flow.runner-cli/1).

    last_object(text) -> dict | None          the last JSON object on stdout (a verb may print one indented over many lines)
    result(stdout) -> (result, code)          done | busy | refused | crashed, by the JSON, never by the exit status
                                              crashed: no object, or failure with a log key and no string code
                                              busy:
                                              refused with BUSY_CODE, the pack's flow.db lock held by another of its
                                              runs (nothing ran: tried again, not a failure)
    tail(path) -> str                         the last TAIL bytes of a file, as text
    redact(text, values) -> str               each connection value replaced by `<its name>`
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

TAIL = 64 * 1024
DONE, REFUSED, CRASHED, TIMEOUT = "done", "refused", "crashed", "timeout"
SKIPPED_RUNNING, ORPHAN_ENDED, MISSED, HELD = "skipped_running", "orphan_ended", "missed", "held"
BUSY, DEFERRED = "busy", "deferred"
SKIPPED_PAUSED = "skipped_paused"     # planned times passed while a person paused it: skipped, never missed
BUSY_CODE = "flow_run_busy"             # engines/flow: another run of the pack holds its flow.db lock; nothing was done
FAILED = (REFUSED, CRASHED, TIMEOUT)


def last_object(text: str) -> dict | None:
    dec, found, i = json.JSONDecoder(), None, text.find("{")
    while i != -1:
        try:
            obj, end = dec.raw_decode(text, i)
        except ValueError:
            i = text.find("{", i + 1)
            continue
        if isinstance(obj, dict):
            found = obj
        i = text.find("{", end)
    return found


def result(stdout: str) -> tuple[str, str | None]:
    obj = last_object(stdout)
    if obj is None:
        return CRASHED, None
    code = obj.get("code") if isinstance(obj.get("code"), str) else None
    if code is None and "log" in obj and (obj.get("ok") is False or ("ok" not in obj and "error" in obj)):
        return CRASHED, None
    if isinstance(obj.get("ok"), bool):
        return (DONE, None) if obj["ok"] else (BUSY if code == BUSY_CODE else REFUSED, code)
    if "error" in obj:
        return REFUSED, code
    return DONE, None


def tail(path: Path) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - TAIL))
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def redact(text: str, values: Mapping[str, str]) -> str:
    for name, value in sorted(values.items(), key=lambda kv: -len(str(kv[1] or ""))):
        if value:
            text = text.replace(str(value), f"<{name}>")
    return text
