"""flow.db: the engine's own SQLite file (agent-flow/engine#2, plan 5.1), apart from the pack's database.

What it holds so far (each table's own module reads and writes it; nothing else does):

  step_marks   a step of a run marked done or failed, with its code (steplog.py, split list A2); one row per run and step,
               the newest mark wins. A record of the day, rebuilt by running the steps again: old days are pruned.
  step_runs    what a step's own verb last exited with, `rc` NULL while it has not finished (steplog.py, A2); same key.
  flow_events  the flow's event log: one row per event, append-only (steplog.py, split list C4). Its triggers refuse
               UPDATE, DELETE and an INSERT over an existing id, whatever code path writes.
  wake_marks   an event trigger the host ran for one event, marked done or failed (triggers.py, split list A7's marks);
               one row per flow, trigger and event key, the newest wins; a record, pruned after keep_days like the step log.
  prune_cuts   per flow and log (`steps`, `wake`), the line the last prune cut at: a write prunes only when its own line has
               moved past it, so at most once per flow and day (steplog.py, triggers.py). Bookkeeping, never read by a verb.
  params_imports  per capability and role, the sha256 of the role's params override document the capability last accepted
               (`import` answered ok), its file and when. Written by the params seam (seam.py), removed in v0.5.0 with the
               Capability step: nothing writes or reads it; it stays so an older file opens unchanged (tables only gain).
  flow_runs    one row per run (flow + object + day): its state, the tokens on its sequence flows, its data, the step a
               write is out on (runner.py, the executor). A run's row is its whole position: the runner reads it, moves, and
               writes it back in the same transaction as the step's mark. Since version 7 also the digest of the process
               model the run is pinned to (`model`, bpmn.Process.digest) and the row's format (`format`, runner.FORMAT);
               both NULL on a row written before.
  flow_waits   the run's open waits (runner.py, plan 5.3's wait table): per run and flow node, since when, until when (a
               timer's due time; none when the model gives no deadline), what happens then and who is told.
  breaker_log  a circuit breaker's log per key (breaker.py): a counted failure, a trial sent, the trial's success or its
               inconclusive end, a person's reset (who, why, the newest failure it covers). Append-only, like flow_events:
               its triggers refuse UPDATE and DELETE; a key's state is read back from its rows.
  state_history  per scope (an object the pack names) and region, one row per state change: from, to, the event, what
               triggered it, the day, when and which run (history.py, split list v2 C1). Append-only like flow_events;
               a region's state and since when are read back from its rows.
  rounds       (version 10) step_marks.round and step_runs.round: which pass of a loop the mark or the run is of;
               flow_runs.rounds: per task, how many times the run has started it (runner.py). NULL on a row written before.
  parent       (version 11) flow_runs.parent: the run and call activity that called this run ([flow, obj, day, node]
               JSON; NULL for a run the pack started), so the caller moves on when it ends (runner.py).
  flow_answers (version 12) a person's answer to a step's open wait, bound to when the wait opened (asks.py); append-only
               like flow_events.
  flow_notices (version 12) per open ask and recipient, whether the host told them: sent, failed, or handed to another
               thread to deliver (why: which), tries (asks.py).
  shape, pack  (version 13) flow_runs.shape: what the run's model was when it was pinned, as far as writes go (per node its
               kind, default, condition, whether its step writes, its decision's and called process's marks; per flow its
               ends and condition; runner.py, agent-flow/engine#34), so an upgrade can tell whether a write the run may
               reach is new; flow_runs.pack: the pack's version it was pinned under. NULL on a row written before.
  why          (version 14) flow_runs.why: a stopped run's detail, what the person deciding is told with its code (runner.py);
               NULL when the run is not stopped, and on a row written before.
  flow_costs   (version 14) the ledger of v0.4.0's money gate (agent-flow/engine#36): a `sent` row per step that cost money,
               a `void` row naming a sent row a person retried. Unused since 0.5.0, which moved that check out of the engine
               (a pack's write gate holds it, docs/integration-guide.md section 8): nothing writes or reads it. It stays in
               the spec, so a v0.4.0 file opens unchanged and keeps its rows (tables only ever gain columns, below) and a
               new file is the same version 14; append-only like flow_events.
  flow_store   (version 14, read-compatibility marker) key / value rows about the file itself; one key today, `min_reader`:
               the oldest engine VERSION that may read and write the file (below). Not a version bump: a file without the
               table is read as before, and an engine that does not know the table never reads it.
  flow_retries (version 15) per run, step and round, how many times the step asked to be called again (`Answer.retry_at`,
               runner.py, agent-flow/engine#19) and when it last did. A table of its own: version 15 adds no column to an
               older table (final design 8.1: an older engine moving a run after a rollback would leave such a column
               out of step with its row).
  flow_approvals (version 15) what a person was asked to approve before a write, frozen before the card was told
               (approvals.py): the ask's code, the pack's snapshot (canonical JSON) and its digest (`sha256:...`), the
               digest of the outside state's fingerprint, when it was frozen and expires, its state (open, approved,
               declined, superseded, used, expired), why it was asked again, how many times it was sent again, the id of the
               answer that approved it and the sha256 of the card body the host sent; bound to the wait it was asked in (its `since`). A human table:
               rows never go, only a state changes.
  drift_log    per scope, the look before acting (drift.py, split list v2 C6): a reading kept (`seen`), a stop that names
               the objects that changed (`stop`), a person's start again (`start`). Append-only like flow_events.

A run's key is plan 5.3's: flow + object + day (`executor.RunKey`). The tables are declared as a `kit.db.SchemaSpec`, so the
CREATE TABLE statements and the append-only triggers are the kit's own (`kit.db.table_sql`, `kit.db.triggers`); the file is
not opened through `kit.db.connect`, which is bound to the pack's database and its human tables.

Rules of the file:

  * tables only ever gain columns (plan 5.1): a write open creates what is missing (tables, triggers) and adds a column the
    spec has and the file lacks; it never drops or rewrites anything. A column the spec adds must be nullable or have a default;
  * besides its version (`PRAGMA user_version`, the schema it holds) the file records the oldest engine that may read and
    write it: `flow_store` row `min_reader` (daniel's v0.5.0 design review R2, item 1). This engine writes `MIN_READER`
    (14: version 15 only added tables, so a version 14 engine reads and writes its files right) when it creates or brings up a file, or finds one of its own version without the row. A file without
    the row (or with one that is not a positive whole number) has `min_reader` = its version: the old rule;
  * a file whose `min_reader` is above `VERSION` is refused before anything is read or changed (`TooNew`), read-only too;
  * a file stamped above `VERSION` whose `min_reader` is at most `VERSION` (a newer engine that only added tables and
    columns this engine does not know) opens for reading and writing as it is: no copy, no DDL, its stamp and marker are
    never written back; if it lacks a table, column or trigger this engine's spec has, the newer engine broke the promise
    and it is refused (`TooNew`) unchanged. So a newer engine sets `min_reader` to the oldest VERSION whose reads and
    writes stay right on its file: only added tables and columns that are nullable or have a default, nothing this
    engine reads changes meaning. This engine updates rows of its own tables and leaves a column it does not know as it
    was (an update or an upsert, never REPLACE, which deletes the row first; !130 R1 P3-2), so what a newer engine must
    keep in step with a row belongs in a table of its own. Every read of the file names its columns (none takes them all
    by position) and every INSERT names its columns, so an added column does not shift or break them
    (tests/test_flow_steplog.py ReadCompat). Engines from
    before the marker (v0.4.0 and older) do not read it and refuse any newer file by its version: rolling back below
    the first engine that reads it still means putting the copy back;
  * a file stamped below `VERSION` that holds tables is copied first (agent-flow/engine#38), whole and consistent (SQLite's
    backup), to `flow.db.v<found>.bak` beside it (0600; an existing one is kept), so the engine it came from can be put
    back with its file: an older engine refuses the file once it is brought up. A copy that cannot be made leaves the file
    as it was and refuses (`BackupFailed`);
  * a read-only open never creates anything: a missing file raises FileNotFoundError, and a file older than a table reads
    that table as empty (`has_table`);
  * write opens use WAL and wait up to `BUSY_MS` for another writer, so two runs that record at once both land.

Where the file lives is the caller's (the pack's data directory, `FILE`). Test: tests/test_flow_steplog.py.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from kit import db

FILE = "flow.db"
VERSION = 15                    # 1: step_marks, step_runs, flow_events; 2: + wake_marks; 3: + prune_cuts; 4: + params_imports;
                                # 5: + flow_runs, flow_waits; 6: + breaker_log; 7: + flow_runs.model, flow_runs.format;
                                # 8: + state_history; 9: + drift_log; 10: + step_marks.round, step_runs.round,
                                # flow_runs.rounds; 11: + flow_runs.parent; 12: + flow_answers, flow_notices;
                                # 13: + flow_runs.shape, flow_runs.pack; 14: + flow_costs, flow_runs.why;
                                # 15: + flow_retries, flow_approvals (new tables only)
MIN_READER = 14                 # the oldest engine VERSION that may read and write a file this engine writes: raise it
                                # only when an older engine's reads or writes would go wrong on the file (docstring)
MARKER = "flow_store"
BUSY_MS = 10_000

_RUN = {"flow": "TEXT", "obj": "TEXT", "day": "TEXT"}

SPEC = db.SchemaSpec(
    tables={
        "step_marks": {
            "columns": {**_RUN, "step": "TEXT", "state": "TEXT", "at": "TEXT", "code": "TEXT", "round": "INTEGER"},
            "pk": ("flow", "obj", "day", "step"),
            "not_null": ("state", "at"),
            "doc": "a step of a run marked done or failed; the newest mark wins",
        },
        "step_runs": {
            "columns": {**_RUN, "step": "TEXT", "rc": "INTEGER", "at": "TEXT", "code": "TEXT", "round": "INTEGER"},
            "pk": ("flow", "obj", "day", "step"),
            "not_null": ("at",),
            "doc": "what a step's own verb last exited with; rc NULL while it has not finished",
        },
        "flow_events": {
            "columns": {"id": "INTEGER", "flow": "TEXT", "obj": "TEXT", "at": "TEXT", "event": "TEXT",
                        "queue_id": "INTEGER", "ref": "TEXT", "detail": "TEXT", "by": "TEXT"},
            "pk": ("id",),
            "not_null": ("flow", "obj", "at", "event", "detail", "by"),
            "doc": "the flow's event log, append-only",
        },
        "wake_marks": {
            "columns": {"flow": "TEXT", "trigger_id": "TEXT", "event_key": "TEXT", "state": "TEXT", "at": "TEXT",
                        "code": "TEXT"},
            "pk": ("flow", "trigger_id", "event_key"),
            "not_null": ("state", "at"),
            "doc": "an event trigger run for one event, marked done or failed; the newest mark wins",
        },
        "prune_cuts": {
            "columns": {"flow": "TEXT", "log": "TEXT", "cut": "TEXT"},
            "pk": ("flow", "log"),
            "not_null": ("cut",),
            "doc": "the day before which a flow's log was last pruned",
        },
        "params_imports": {
            "columns": {"cap": "TEXT", "role": "TEXT", "sha256": "TEXT", "file": "TEXT", "at": "TEXT"},
            "pk": ("cap", "role"),
            "not_null": ("sha256", "file", "at"),
            "doc": "the params override document a capability last accepted from a role, by sha256",
        },
        "flow_runs": {
            "columns": {**_RUN, "state": "TEXT", "tokens": "TEXT", "data": "TEXT", "sent": "TEXT", "at": "TEXT",
                        "code": "TEXT", "model": "TEXT", "format": "INTEGER", "rounds": "TEXT", "parent": "TEXT",
                        "shape": "TEXT", "pack": "TEXT", "why": "TEXT"},
            "pk": ("flow", "obj", "day"),
            "not_null": ("state", "tokens", "data", "at"),
            "doc": "a run's state, the tokens on its sequence flows, its data, the step a write is out on, the model it is "
                   "pinned to and its row format",
        },
        "flow_waits": {
            "columns": {**_RUN, "node": "TEXT", "kind": "TEXT", "since": "TEXT", "until": "TEXT", "on_expire": "TEXT",
                        "notify": "TEXT"},
            "pk": ("flow", "obj", "day", "node"),
            "not_null": ("kind", "since"),
            "doc": "a run's open wait at a flow node: since, until (none: no deadline in the model), on expiry, who is told",
        },
        "breaker_log": {
            "columns": {"id": "INTEGER", "key": "TEXT", "event": "TEXT", "at": "TEXT", "version": "TEXT", "code": "TEXT",
                        "detail": "TEXT", "by": "TEXT", "seen": "INTEGER"},
            "pk": ("id",),
            "not_null": ("key", "event", "at"),
            "doc": "a circuit breaker's changes per key: failed, trial, succeeded, trial_ended, reset; append-only",
        },
        "state_history": {
            "columns": {"id": "INTEGER", "scope": "TEXT", "region": "TEXT", "from_state": "TEXT", "to_state": "TEXT",
                        "event": "TEXT", "trigger": "TEXT", "day": "TEXT", "at": "TEXT", "run": "TEXT"},
            "pk": ("id",),
            "not_null": ("scope", "region", "to_state", "event", "day", "at"),
            "doc": "a region's state changes per scope: from, to, event, trigger, day; append-only",
        },
        MARKER: {
            "columns": {"key": "TEXT", "value": "TEXT"},
            "pk": ("key",),
            "not_null": ("value",),
            "doc": "rows about the file itself: min_reader, the oldest engine version that may read and write it",
        },
        "drift_log": {
            "columns": {"id": "INTEGER", "scope": "TEXT", "event": "TEXT", "at": "TEXT", "detail": "TEXT", "by": "TEXT"},
            "pk": ("id",),
            "not_null": ("scope", "event", "at", "detail"),
            "doc": "the look before acting per scope: seen (a reading), stop, start; append-only",
        },
        "flow_answers": {
            "columns": {"id": "INTEGER", **_RUN, "node": "TEXT", "since": "TEXT", "code": "TEXT", "by": "TEXT",
                        "data": "TEXT", "at": "TEXT"},
            "pk": ("id",),
            "not_null": ("flow", "obj", "day", "node", "since", "code", "by", "data", "at"),
            "doc": "a person's answer to a step's open wait (bound to when it opened): who, the data, when; append-only",
        },
        "flow_notices": {
            "columns": {**_RUN, "node": "TEXT", "since": "TEXT", "recipient": "TEXT", "state": "TEXT", "at": "TEXT",
                        "why": "TEXT", "tries": "INTEGER"},
            "pk": ("flow", "obj", "day", "node", "since", "recipient"),
            "not_null": ("state", "at"),
            "doc": "whether a recipient was told of an open ask: sent, failed (why; told again), or handed to another thread "
                   "to deliver (why: which; not told again); tries counted",
        },
        "flow_retries": {
            "columns": {**_RUN, "step": "TEXT", "round": "INTEGER", "n": "INTEGER", "at": "TEXT"},
            "pk": ("flow", "obj", "day", "step", "round"),
            "not_null": ("n", "at"),
            "doc": "how many times a step asked to be called again in a round (Answer.retry_at), and when it last did",
        },
        "flow_approvals": {
            "columns": {"id": "INTEGER", **_RUN, "node": "TEXT", "since": "TEXT", "code": "TEXT", "round": "INTEGER",
                        "snapshot": "TEXT", "digest": "TEXT", "fingerprint": "TEXT", "frozen": "TEXT", "expires": "TEXT",
                        "state": "TEXT", "why": "TEXT", "resends": "INTEGER", "answer_id": "INTEGER",
                        "card_sha256": "TEXT"},
            "pk": ("id",),
            "not_null": ("flow", "obj", "day", "node", "since", "code", "snapshot", "digest", "frozen", "state"),
            "doc": "what a person was asked to approve, frozen before the card was told (bound to when its wait opened): "
                   "the ask's code, the pack's snapshot and its digest, the outside state's fingerprint, when it expires, "
                   "open or superseded, why it was asked again",
        },
        "flow_costs": {
            "columns": {"id": "INTEGER", "kind": "TEXT", "ref": "INTEGER", **_RUN, "step": "TEXT", "round": "INTEGER",
                        "card": "TEXT", "amount_minor": "INTEGER", "currency": "TEXT", "at": "TEXT", "why": "TEXT"},
            "pk": ("id",),
            "not_null": ("kind", "flow", "obj", "day", "step", "card", "amount_minor", "currency", "at"),
            "doc": "v0.4.0's money gate ledger (agent-flow/engine#36), unused since 0.5.0: kept so a v0.4.0 file opens "
                   "unchanged with its rows; nothing writes or reads it; append-only",
        },
    },
    human_tables=("flow_events", "breaker_log", "state_history", "drift_log", "flow_answers", "flow_costs",
                  "flow_approvals"),
    version=VERSION,
    append_only={"flow_events": ("UPDATE", "DELETE"), "breaker_log": ("UPDATE", "DELETE"),
                 "state_history": ("UPDATE", "DELETE"), "drift_log": ("UPDATE", "DELETE"),
                 "flow_answers": ("UPDATE", "DELETE"), "flow_costs": ("UPDATE", "DELETE")},
)


class TooNew(ValueError):
    """The file was written by a newer engine that this one may not read (its `min_reader` is above VERSION), or one whose
    marker names this engine but that lacks what this engine reads (`missing`): nothing here reads or changes it."""

    def __init__(self, path: Path, found: int, min_reader: int | None = None, missing: list[str] | None = None):
        self.path, self.found = path, found
        self.min_reader = found if min_reader is None else min_reader
        self.missing = list(missing or [])
        if self.missing:
            why = (f"it says engines from version {self.min_reader} read it, but it lacks what this engine reads: "
                   + "; ".join(self.missing))
        elif self.min_reader != found:
            why = f"it needs an engine of version {self.min_reader} or later to read it"
        else:
            why = "it needs an engine of that version or later to read it"
        super().__init__(f"{path} is flow.db version {found}; this engine knows up to {VERSION} and {why}: "
                         "update the engine first")


class BackupFailed(OSError):
    """The copy of an older file could not be made before it was brought up: nothing was changed."""

    def __init__(self, path: Path, found: int, why: str):
        super().__init__(f"{path} is flow.db version {found}: its copy {backup_path(path, found).name} could not be made "
                         f"before bringing it to {VERSION} ({why}); nothing was changed")
        self.path, self.found = path, found


def backup_path(path: str | Path, found: int) -> Path:
    """Where the copy of a version `found` file is kept before it is brought up: beside it, `flow.db.v<found>.bak`."""
    path = Path(path)
    return path.with_name(f"{path.name}.v{found}.bak")


def _backup(con: sqlite3.Connection, path: Path, found: int) -> Path | None:
    """Copy an older file that holds tables before it is brought up (agent-flow/engine#38); None when there is nothing to
    keep (no table yet) or the copy is already there."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone():
        return None
    out = backup_path(path, found)
    if out.exists():
        return None
    tmp = out.with_name(f".{out.name}.{os.getpid()}")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.close(fd)
        dest = sqlite3.connect(tmp)
        try:
            con.backup(dest)
        finally:
            dest.close()
        os.chmod(tmp, 0o600)
        if out.exists():                          # another open copied it first: theirs is the same file
            tmp.unlink()
            return None
        os.replace(tmp, out)
    except (OSError, sqlite3.Error) as e:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise BackupFailed(path, found, f"{type(e).__name__}: {e}") from None
    return out


def has_table(con: sqlite3.Connection, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def min_reader(con: sqlite3.Connection) -> int:
    """The oldest engine VERSION that may read and write the file: its `flow_store` row `min_reader`, or its version when
    there is no such row or the value is not a positive whole number (a file from before the marker)."""
    found = con.execute("PRAGMA user_version").fetchone()[0]
    if not has_table(con, MARKER):
        return found
    row = con.execute(f'SELECT value FROM "{MARKER}" WHERE key=?', ("min_reader",)).fetchone()
    value = None if row is None else str(row[0])
    return int(value) if value is not None and value.isdecimal() and value.isascii() and int(value) > 0 else found


def _has_marker(con: sqlite3.Connection) -> bool:
    return has_table(con, MARKER) and \
        con.execute(f'SELECT 1 FROM "{MARKER}" WHERE key=?', ("min_reader",)).fetchone() is not None


def _columns(con: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]


def _literal(v: object) -> str:
    return str(v) if isinstance(v, (int, float)) else "'" + str(v).replace("'", "''") + "'"


def _work(con: sqlite3.Connection) -> list[str]:
    """The statements that bring the file up to the spec: missing tables, columns the spec added, missing triggers."""
    out = [db.table_sql(SPEC, t) for t in SPEC.tables if not has_table(con, t)]
    for t in SPEC.tables:
        if has_table(con, t):
            cols = _columns(con, t)
            for c, ty in SPEC.tables[t]["columns"].items():
                if c not in cols:
                    default = SPEC.tables[t]["defaults"].get(c)
                    tail = "" if default is None else f" DEFAULT {_literal(default)}"
                    out.append(f'ALTER TABLE "{t}" ADD COLUMN "{c}" {ty}{tail}')
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
    return out + [sql for name, sql in db.triggers(SPEC).items() if name not in have]


def _bootstrap(con: sqlite3.Connection, path: Path) -> None:
    """Bring a file of this version or older up to the spec in one transaction, the marker with it; nothing (no DDL, no
    stamp, no marker) when nothing differs. A file of this version keeps the marker it has."""
    if not _work(con) and con.execute("PRAGMA user_version").fetchone()[0] == VERSION and _has_marker(con):
        return
    with db.transaction(con):                     # BEGIN IMMEDIATE: read again under the write lock, another open may have done it
        found = con.execute("PRAGMA user_version").fetchone()[0]
        if found > VERSION:                       # a newer engine brought it up since connect looked: never stamp it down
            raise TooNew(path, found, min_reader(con))
        for sql in _work(con):
            con.execute(sql)
        if found < VERSION or not _has_marker(con):
            con.execute(f'INSERT INTO "{MARKER}" (key, value) VALUES (?, ?) '
                        "ON CONFLICT (key) DO UPDATE SET value=excluded.value", ("min_reader", str(MIN_READER)))
        con.execute(f"PRAGMA user_version = {VERSION}")


def connect(path: str | Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Open flow.db at `path` (autocommit; group writes with `kit.db.transaction`). Write mode creates the file and its
    directory when missing and brings the tables up to the spec; read-only mode changes nothing."""
    path = Path(path)
    if read_only:
        if not path.is_file():
            raise FileNotFoundError(f"no flow.db at {path}")
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(path, isolation_level=None)
    try:
        con.execute(f"PRAGMA busy_timeout = {BUSY_MS}")
        found = con.execute("PRAGMA user_version").fetchone()[0]
        oldest = min_reader(con)
        if oldest > VERSION:
            raise TooNew(path, found, oldest)
        if found > VERSION:                       # a newer file that names this engine as a reader: opened as it is
            missing = _work(con)
            if missing:
                raise TooNew(path, found, oldest, missing)
            if not read_only:
                con.execute("PRAGMA journal_mode = WAL")
            return con
        if not read_only:
            if found < VERSION:                   # an older file: keep a copy the engine it came from can read (#38)
                _backup(con, path, found)
            con.execute("PRAGMA journal_mode = WAL")
            _bootstrap(con, path)
    except BaseException:
        con.close()
        raise
    return con
