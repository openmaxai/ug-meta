"""A rehearsal's own copy of the database (agent-flow/engine#2, split list v2 note 483510 row A10).

A rehearsal runs the steps of a write (queue, approve, plan, send) to show what they would do, without touching the live
database. `scratch` gives it a copy it may write:

    with rehearse.scratch(con) as copy:            # copy: a sqlite3 connection, open for writing
        ...                                        # the rehearsal writes here; the live file never changes

  * The copy is SQLite's own backup of `con` (`Connection.backup`), so it holds what `con` has committed. A `con` inside an
    open transaction is refused (flow_rehearse_live_in_transaction): its backup would wait on its own lock for ever, and
    what it has not committed is not the live state yet.
  * It lives in a private temporary folder, removed with the copy when the block ends, raised or not; the copy's
    connection is closed first.
  * `open_copy(path) -> sqlite3.Connection`, optional: the pack's own opener for the copy (its pragmas, row factory,
    schema checks); by default `sqlite3.connect(path)`. The connection it returns is closed after the block too.
  * A `con` that is not a sqlite3 connection, or an `open_copy` that is not callable, is refused (flow_rehearse_param_bad).

`folder_of(copy)` is the folder a copy lives in (read from SQLite's own `database_list`), for a rehearsal that writes files
beside it. The write steps' structure and what a rehearsal shows stay in the write-safety spec and the pack; the variables
a rehearsal sets only for itself are the pack's to put back afterwards (the engine reads no environment).

Test: tests/test_flow_rehearse.py.
"""

from __future__ import annotations

import contextlib
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Callable, Iterator

from engines.flow.refusal import Refused

COPY_NAME = "copy.db"
OpenCopy = Callable[[Path], sqlite3.Connection]


@contextlib.contextmanager
def scratch(con: sqlite3.Connection, open_copy: OpenCopy | None = None) -> Iterator[sqlite3.Connection]:
    """A writable copy of `con`'s database for the block; it and its folder are gone afterwards."""
    if not isinstance(con, sqlite3.Connection):
        raise Refused("flow_rehearse_param_bad", f"scratch copies a sqlite3 connection, not {con!r}",
                      {"param": "con", "value": repr(con)})
    if open_copy is not None and not callable(open_copy):
        raise Refused("flow_rehearse_param_bad", f"open_copy is a function, not {open_copy!r}",
                      {"param": "open_copy", "value": repr(open_copy)})
    if con.in_transaction:
        raise Refused("flow_rehearse_live_in_transaction", "the live connection is inside an open transaction: commit "
                      "or roll it back before a rehearsal copies it", {})
    folder = Path(tempfile.mkdtemp(prefix="flow-rehearse-"))
    try:
        path = folder / COPY_NAME
        dst = sqlite3.connect(path)
        try:
            con.backup(dst)
        finally:
            dst.close()
        copy = (open_copy or sqlite3.connect)(path)
        try:
            yield copy
        finally:
            copy.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def folder_of(copy: sqlite3.Connection) -> Path:
    """The folder the main database of `copy` lives in."""
    for _, name, file in copy.execute("PRAGMA database_list"):
        if name == "main":
            return Path(file).parent
    raise ValueError("the connection has no main database file")
