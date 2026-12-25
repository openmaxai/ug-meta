"""What every verb shares: the refusal, the data folder and the clock.

From ug/capabilities/asset@3556ccd:scripts/assetlib/core.py.
"""

from __future__ import annotations

import fcntl

import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import ug_protocol  # the protocol package: scripts/ug_protocol in a release, .venv (uv.lock) in a checkout

PACK = "kb"
PROTOCOL = ug_protocol.ROOT
ug_protocol.tools_on_path()

import contract_check  # noqa: E402  (the protocol's validator: the one reader of its schemas)
import contract_rules  # noqa: E402  (the rules a schema cannot say)


class Refusal(Exception):
    """A refusal the caller can branch on: a message code, words for a person and the command that fixes it."""

    def __init__(self, code: str, error: str, next_: list[str] | None = None, **params):
        super().__init__(error)
        self.code, self.error, self.next, self.params = code, error, next_ or [], params


def data_dir() -> Path:
    value = os.environ.get("KB_DATA_DIR")
    if not value:
        raise Refusal("data_dir_unset", "KB_DATA_DIR is not set: the folder this capability keeps its database in", ["export KB_DATA_DIR=<folder>"])
    path = Path(value).expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def alone(name: str, busy: str):
    """One of a kind at a time on this host: the lock file `name` in the data folder, refused with `busy` while another holds it."""
    with open(data_dir() / name, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refusal("busy", busy, ["try again in a few minutes"]) from None
        yield


@contextmanager
def in_turn(name: str):
    """One at a time on this host, the others wait: the lock file `name` in the data folder."""
    with open(data_dir() / name, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def now() -> datetime:
    """UTC now; KB_NOW (ISO 8601) fixes it for a replay or a test."""
    fixed = os.environ.get("KB_NOW")
    value = datetime.fromisoformat(fixed.replace("Z", "+00:00")) if fixed else datetime.now(timezone.utc)
    return value.astimezone(timezone.utc).replace(microsecond=0)


def stamp() -> str:
    return now().isoformat().replace("+00:00", "Z")
