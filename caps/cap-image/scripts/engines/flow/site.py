"""A write goes out only from the data folder this installation declared (agent-flow/engine#2, split list B2).

A data folder holds everything a real write needs (the confirmed mode, the approved rows; the pack reads its token beside
it). A COPY of the folder at another path (a review, a simulation) would therefore write to the live account with the write
switch in its environment. The folder holds a marker, `.site.json`, with its own canonical path and nothing secret; before
any call that is not a read, the pack's writer asks `refusal()` (a dry run) or `ensure()` (a send):

    {"site": 1, "path": "<realpath of the data folder>", "claimed_at": "<ISO time with offset>", "claimed_by": "<who>",
     "previous": "<an older path>" | null}

  * no marker (an installation older than the check): the first write creates it, so an upgrade never breaks the next write;
    the pack's claim verb creates it at once (a person, through the pack's gate);
  * the marker's path is this folder's canonical path (a link or a `..` that lands on the same folder is the same folder):
    the write goes on;
  * another path (a copy; a folder moved or renamed): `flow_site_moved`, nothing is sent; a legitimate move is the pack's
    claim verb, run by a person at the new place;
  * a marker that is not a readable version-1 object with a text path, or a link that leads nowhere: `flow_site_unreadable`,
    nothing is sent; never guessed over.

The pack's own refusals are asked first, in the order it gives them (`checks`: callables that return the pack's refusal or
None; the old pack had a demo folder and a writer-region refusal here). A replica of a production host is not this module's:
the kit's write guard refuses it already (`kit.paths.replica_refusal`, code `replica_read_only`), so the old twin branch is
gone. The folder is the caller's (the pack's data directory): this module reads no environment. Not a defence against
someone who edits the marker by hand; it stops a copy that has no such intent, which is the case it exists for.

    here(folder) -> the folder's canonical path
    read(folder) -> ("none" | "ok" | "bad", the marker or None)
    state(folder) -> (none | match | moved | bad, canonical path, the marker's path or None)
    write(folder, by, previous=None) -> the marker written (over a link, never through it)
    refusal(folder, checks=()) -> the first refusal, or None; writes nothing
    ensure(folder, checks=()) -> raises the refusal; puts the marker when there is none

Test: tests/test_flow_write_safety.py.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable, Iterable

from kit import atomic, dates

from .refusal import Refused

MARKER = ".site.json"
VERSION = 1

Check = Callable[[], "BaseException | None"]


def _folder(folder: str | Path) -> Path:
    if not isinstance(folder, (str, Path)) or not str(folder).strip():
        raise ValueError(f"folder is the pack's data directory, not {folder!r}")
    return Path(folder)


def here(folder: str | Path) -> str:
    """The canonical path of the data folder (links followed)."""
    return os.path.realpath(_folder(folder))


def marker_file(folder: str | Path) -> Path:
    return _folder(folder) / MARKER


def read(folder: str | Path) -> tuple[str, dict | None]:
    """("none", None) with no marker; ("ok", the marker) for a version-1 object with a text path; else ("bad", None)."""
    f = marker_file(folder)
    if not os.path.lexists(f):
        return "none", None
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "bad", None
    if not isinstance(doc, dict) or doc.get("site") != VERSION or not isinstance(doc.get("path"), str) \
            or not doc["path"].strip():
        return "bad", None
    return "ok", doc


def state(folder: str | Path) -> tuple[str, str, str | None]:
    """(state, this folder's canonical path, the marker's path): state is `none`, `match`, `moved` or `bad`."""
    kind, doc = read(folder)
    h = here(folder)
    if kind == "ok":
        return ("match" if doc["path"] == h else "moved"), h, doc["path"]
    return kind, h, None


def write(folder: str | Path, by: str, previous: str | None = None) -> dict:
    """Put the marker for this folder, replacing one; `by` is who claimed it (derived by the caller, never typed)."""
    if not isinstance(by, str) or not by.strip():
        raise ValueError(f"by must say who claimed the folder, not {by!r}")
    doc = {"site": VERSION, "path": here(folder), "claimed_at": dates.now().isoformat(timespec="seconds"),
           "claimed_by": by, "previous": previous}
    f = marker_file(folder)
    if os.path.islink(f):
        f.unlink()                  # a dangling or foreign link is replaced by a plain file, never written through
    atomic.write_json_atomic(f, doc, indent=1)
    return doc


def refusal(folder: str | Path, checks: Iterable[Check] = ()) -> BaseException | None:
    """Why this folder may not write, or None: the pack's checks first, in order, then a marker that names another folder
    or cannot be read. Writes nothing; `ensure` is this plus the first claim, so a dry run never says a folder may write
    that the send refuses."""
    for check in checks:
        no = check()
        if no is not None:
            if not isinstance(no, BaseException):
                raise TypeError(f"a site check returns the pack's refusal (an exception) or None, not {no!r}")
            return no
    st, h, was = state(folder)
    if st == "moved":
        return Refused("flow_site_moved",
                       f"nothing was sent: this data folder ({h}) is not the one this installation declared ({was}); a copy "
                       "or a moved folder cannot write. A person who moved the folder on purpose claims it at the new place",
                       {"here": h, "declared": was})
    if st == "bad":
        f = str(marker_file(folder))
        return Refused("flow_site_unreadable",
                       f"nothing was sent: the data folder's marker ({f}) cannot be read, so it cannot be told whether {h} "
                       "is the declared folder. A person looks at the file and, if this is the right folder, claims it",
                       {"here": h, "file": f})
    return None


def ensure(folder: str | Path, checks: Iterable[Check] = ()) -> None:
    """Before a write: raise the refusal unless this folder is the declared one; put the marker when there is none yet."""
    no = refusal(folder, checks)
    if no is not None:
        raise no
    if state(folder)[0] == "none":
        write(folder, "first write")
