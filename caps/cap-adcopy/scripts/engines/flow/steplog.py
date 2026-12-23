"""The step log and the event log in flow.db (agent-flow/engine#2, split list A2 and C4; tables in store.py).

Step marks (A2). A mark is the agent's own word that it ran a step of a run: `done`, or `failed` with the failure's code. One
mark per run and step, the newest wins. Beside the marks, `runs`: what the step's own verb last exited with (`rc` None: it has
started and not finished), written by the verb itself where one does, so the executor can refuse `done` after a run that did
not exit 0. A run is plan 5.3's key, flow + object + day (`executor.RunKey`): what was one file per day of one chain is now
rows keyed by flow, so several flows share the file. The log is a record of the day, rebuilt by running the steps again, never
a human table: recording a mark prunes that flow's marks and runs older than `keep_days` (`KEEP_DAYS` unless the pack gives
its own). Two writers at once both land: every write is one SQLite transaction (store.BUSY_MS of waiting for the lock).

Recording prunes only when the cut has moved (`cut_moved`): the cut is the run's day less `keep_days`, kept per flow in
`prune_cuts`, so the prune runs at most once per flow and day, not inside every write's transaction (it holds the file's one
write lock while it scans the flow's rows, and between two days it finds nothing new). A day is removed on the first record
of a later day, which is when the old code removed it too; `prune()` called by hand always runs.

    read(con, run) -> {step: {state, at, code}}
    runs(con, run) -> {step: {rc, at, code}}
    record(con, run, step, state, code=None, keep_days=KEEP_DAYS) -> the mark written
    ran(con, run, step, rc, code=None, keep_days=KEEP_DAYS) -> the run written
    prune(con, flow, day, keep_days=KEEP_DAYS) -> how many rows went
    cut_moved(con, flow, log, cut) -> whether a write's prune is due (and the new cut kept)
    from_json(con, run, path) -> how many marks and runs were taken over

`from_json` is the 0.1.0 way in for marks kept as JSON files before flow.db ({day, steps {id: {state, at, code}}, runs {id:
{rc, at, code}}}): it copies what the log does not hold yet and never overwrites it, and only entries record() and ran()
would have written (a known state, a time with its zone, no code or a non-empty one, an integer exit code or none); a file
that does not read is nothing to take over, never an error. Where those files are and what they are called is the pack's.

Event log (C4). One append-only row per event of a flow on an object: when, which event, a JSON object of detail, who (`by`),
optionally the approval-queue row and a reference of the pack's. Only an event name the pack registered is taken: `names()`
checks the pack's list once, `write()` refuses a name not on it. Which events exist is the pack's (its own table of them);
the engine's own names are `ENGINE_EVENTS` (upgrade_hold.py's `plan_kept` and `upgrade_ack`, runner.py's `step_settled`,
`call_overwrote`, `run_cancelled`, `model_repinned`, `write_paused` and `write_resumed`, engines/host's `reply_heard`
and `work_submitted`), which a pack's list may not reuse, so a pack's rows and the engine's never mix under one name.

    names(words) -> the registered names
    write(con, known, flow, obj, event, detail, by, queue_id=None, ref=None) -> the row's id
    rows(con, flow, obj, since=None, event=None) -> [{id, at, event, queue_id, ref, detail, by}], oldest first

Reads take a read-only connection too: a file older than a table reads as nothing. Times are `kit.dates.now()`, ISO 8601 with
the UTC offset, to the second; `since` is compared as text against them, so give it in the same form.

Test: tests/test_flow_steplog.py.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable

from kit import dates
from kit.db import transaction

from .executor import RunKey
from .store import has_table

def _cols(con: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in con.execute(f'PRAGMA table_info("{table}")')}


STATES = ("done", "failed")
KEEP_DAYS = 14
NAME = re.compile(r"^[a-z][a-z0-9_]*$")
ENGINE_EVENTS = frozenset({"plan_kept", "upgrade_ack",         # upgrade_hold.py's rows
                           "step_settled",                      # runner.py's: a person settled a stopped step
                           "call_overwrote",                    # runner.py's: a called run's value over the caller's
                           "run_cancelled",                     # runner.py's: a person cancelled a run
                           "reply_heard",                       # engines/host's: where a person's answer or settle came from
                           "work_submitted",                    # engines/host's: the agent handed in its own step's result (#46)
                           "model_repinned",                    # runner.py's: a run moved onto a new model (#34)
                           "write_paused", "write_resumed"})    # runner.py's: a gate held a write, then let it (#36)


def _now() -> str:
    return dates.now().isoformat(timespec="seconds")


def _text(value: object, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{what} must be a non-empty string, not {value!r}")
    return value


def _day(day: object) -> str:
    try:
        return date.fromisoformat(_text(day, "day")).isoformat()
    except ValueError:
        raise ValueError(f"day must be an ISO date (YYYY-MM-DD), not {day!r}") from None


def _key(run: RunKey) -> tuple[str, str, str]:
    if not isinstance(run, RunKey):
        raise TypeError(f"a run is an executor.RunKey, not {type(run).__name__}")
    return _text(run.flow, "flow"), _text(run.obj, "obj"), _day(run.day)


def _when(value: object) -> bool:
    """An ISO 8601 time with its UTC offset."""
    try:
        return isinstance(value, str) and datetime.fromisoformat(value).utcoffset() is not None
    except ValueError:
        return False


def _keep(keep_days: object) -> int:
    if not isinstance(keep_days, int) or isinstance(keep_days, bool) or keep_days < 1:
        raise ValueError(f"keep_days must be a whole number of days, 1 or more, not {keep_days!r}")
    return keep_days


# ---- step marks and verb runs (A2) ----------------------------------------------------------------------------------------

def read(con: sqlite3.Connection, run: RunKey) -> dict[str, dict]:
    """{step: {state, at, code[, round]}} of the run (`round` when the mark knows its pass of a loop, store.py version
    10); empty for a run with no mark."""
    if not has_table(con, "step_marks"):
        return {}
    cols = _cols(con, "step_marks")
    rnd = "round" if "round" in cols else "NULL"
    return {s: {"state": st, "at": at, "code": code, **({"round": r} if r is not None else {})}
            for s, st, at, code, r in con.execute(
        f"SELECT step, state, at, code, {rnd} FROM step_marks WHERE flow=? AND obj=? AND day=? ORDER BY step", _key(run))}


def runs(con: sqlite3.Connection, run: RunKey) -> dict[str, dict]:
    """{step: {rc, at, code[, round]}}: the last run of each step's verb that recorded itself in this run."""
    if not has_table(con, "step_runs"):
        return {}
    rnd = "round" if "round" in _cols(con, "step_runs") else "NULL"
    return {s: {"rc": rc, "at": at, "code": code, **({"round": r} if r is not None else {})}
            for s, rc, at, code, r in con.execute(
        f"SELECT step, rc, at, code, {rnd} FROM step_runs WHERE flow=? AND obj=? AND day=? ORDER BY step", _key(run))}


def prune(con: sqlite3.Connection, flow: str, day: str, keep_days: int = KEEP_DAYS) -> int:
    """Remove `flow`'s marks and runs of days more than `keep_days` before `day`; how many rows went."""
    cut = (date.fromisoformat(_day(day)) - timedelta(days=_keep(keep_days))).isoformat()
    gone = 0
    for table in ("step_marks", "step_runs"):
        gone += con.execute(f"DELETE FROM {table} WHERE flow=? AND day<?", (_text(flow, "flow"), cut)).rowcount
    return gone


def cut_moved(con: sqlite3.Connection, flow: str, log: str, cut: str) -> bool:
    """Whether the prune of `log` for `flow` that a write would run is due: its `cut` (an ISO date, the line before which rows
    go) is later than the one the last prune kept. When it is, the new cut is kept. Call it inside the write's transaction."""
    found = con.execute("SELECT cut FROM prune_cuts WHERE flow=? AND log=?", (flow, log)).fetchone() \
        if has_table(con, "prune_cuts") else None
    if found is not None and found[0] >= cut:
        return False
    if has_table(con, "prune_cuts"):
        con.execute("INSERT INTO prune_cuts (flow, log, cut) VALUES (?,?,?) "
                    "ON CONFLICT (flow, log) DO UPDATE SET cut=excluded.cut", (flow, log, cut))
    return True


def _prune_due(con: sqlite3.Connection, flow: str, day: str, keep_days: int) -> None:
    if cut_moved(con, flow, "steps", (date.fromisoformat(day) - timedelta(days=_keep(keep_days))).isoformat()):
        prune(con, flow, day, keep_days)


def record(con: sqlite3.Connection, run: RunKey, step: str, state: str, code: str | None = None,
           keep_days: int = KEEP_DAYS, round: int | None = None) -> dict:
    """Mark `step` of `run` done or failed (with the failure's code), over any earlier mark of it; the mark written."""
    key, step = _key(run), _text(step, "step")
    if state not in STATES:
        raise ValueError(f"a mark is one of {', '.join(STATES)}, not {state!r}")
    if code is not None:
        _text(code, "code")
    mark = {"state": state, "at": _now(), "code": code}
    with transaction(con):
        con.execute("INSERT INTO step_marks (flow, obj, day, step, state, at, code, round) VALUES (?,?,?,?,?,?,?,?) "
                    "ON CONFLICT (flow, obj, day, step) DO UPDATE SET state=excluded.state, at=excluded.at, "
                    "code=excluded.code, round=excluded.round", (*key, step, mark["state"], mark["at"], code, round))
        _prune_due(con, key[0], key[2], keep_days)
    return mark


def ran(con: sqlite3.Connection, run: RunKey, step: str, rc: int | None, code: str | None = None,
        keep_days: int = KEEP_DAYS, round: int | None = None) -> dict:
    """Keep what `step`'s verb exited with in `run` (`rc` None: it has started and not finished); the run written."""
    key, step = _key(run), _text(step, "step")
    if rc is not None and (not isinstance(rc, int) or isinstance(rc, bool)):
        raise ValueError(f"rc is an exit code or None, not {rc!r}")
    if code is not None:
        _text(code, "code")
    done = {"rc": rc, "at": _now(), "code": code}
    with transaction(con):
        con.execute("INSERT INTO step_runs (flow, obj, day, step, rc, at, code, round) VALUES (?,?,?,?,?,?,?,?) "
                    "ON CONFLICT (flow, obj, day, step) DO UPDATE SET rc=excluded.rc, at=excluded.at, "
                    "code=excluded.code, round=excluded.round", (*key, step, rc, done["at"], code, round))
        _prune_due(con, key[0], key[2], keep_days)
    return done


def _part(doc: dict, key: str) -> dict[str, dict]:
    part = doc.get(key)
    return {k: v for k, v in part.items() if isinstance(k, str) and k.strip() and isinstance(v, dict)} \
        if isinstance(part, dict) else {}


def from_json(con: sqlite3.Connection, run: RunKey, path: str | Path) -> int:
    """Take over the marks and runs of a JSON marks file for `run` that the log does not hold yet; how many rows were added.
    A file that does not read, or that is about another day, adds nothing."""
    key = _key(run)
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(doc, dict) or doc.get("day") != key[2]:
        return 0
    def kept(v: dict) -> bool:
        """What record() and ran() would have written: a time with its zone, no code or a non-empty one."""
        code = v.get("code")
        return _when(v.get("at")) and (code is None or isinstance(code, str) and bool(code.strip()))

    marks = [(s, v["state"], v["at"], v.get("code")) for s, v in _part(doc, "steps").items()
             if v.get("state") in STATES and kept(v)]
    done = [(s, v.get("rc"), v["at"], v.get("code")) for s, v in _part(doc, "runs").items()
            if (v.get("rc") is None or type(v.get("rc")) is int) and kept(v)]
    added = 0
    with transaction(con):
        for row in marks:
            added += con.execute("INSERT OR IGNORE INTO step_marks (flow, obj, day, step, state, at, code) "
                                 "VALUES (?,?,?,?,?,?,?)", (*key, *row)).rowcount
        for row in done:
            added += con.execute("INSERT OR IGNORE INTO step_runs (flow, obj, day, step, rc, at, code) "
                                 "VALUES (?,?,?,?,?,?,?)", (*key, *row)).rowcount
    return added


# ---- the event log (C4) ---------------------------------------------------------------------------------------------------

def names(words: Iterable[str]) -> frozenset[str]:
    """The pack's event names, checked: each a lower-case word (`[a-z][a-z0-9_]*`), none twice, at least one, none of the
    engine's own (`ENGINE_EVENTS`)."""
    words = list(words)
    bad = [w for w in words if not isinstance(w, str) or not NAME.match(w)]
    if bad:
        raise ValueError(f"an event name is a lower-case word ([a-z][a-z0-9_]*): {bad!r}")
    twice = sorted({w for w in words if words.count(w) > 1})
    if twice:
        raise ValueError(f"event names listed twice: {twice}")
    if not words:
        raise ValueError("no event name: a pack that logs registers its events")
    taken = sorted(ENGINE_EVENTS.intersection(words))
    if taken:
        raise ValueError(f"event names the engine keeps for itself: {taken}")
    return frozenset(words)


def write(con: sqlite3.Connection, known: frozenset[str], flow: str, obj: str, event: str, detail: dict, by: str,
          queue_id: int | None = None, ref: str | None = None) -> int:
    """Append one event of `flow` on `obj`; the row's id. `known` is what `names()` returned for the pack's list."""
    if not isinstance(known, frozenset):
        raise TypeError("known is the frozenset names() returns")
    if event not in known:
        raise ValueError(f"unknown event {event!r}: not one the pack registered")
    if not isinstance(detail, dict):
        raise ValueError(f"detail is a JSON object, not {type(detail).__name__}")
    if queue_id is not None and (not isinstance(queue_id, int) or isinstance(queue_id, bool)):
        raise ValueError(f"queue_id is a row id or None, not {queue_id!r}")
    if ref is not None:
        _text(ref, "ref")
    cur = con.execute('INSERT INTO flow_events (flow, obj, at, event, queue_id, ref, detail, "by") VALUES (?,?,?,?,?,?,?,?)',
                      (_text(flow, "flow"), _text(obj, "obj"), _now(), event, queue_id, ref,
                       json.dumps(detail, sort_keys=True, ensure_ascii=False, allow_nan=False), _text(by, "by")))
    return cur.lastrowid


def rows(con: sqlite3.Connection, flow: str, obj: str, since: str | None = None, event: str | None = None) -> list[dict]:
    """The log's rows of `flow` on `obj`, oldest first, from `since` on and of one `event` when given; [] on a file older
    than the table."""
    if not has_table(con, "flow_events"):
        return []
    sql = 'SELECT id, at, event, queue_id, ref, detail, "by" FROM flow_events WHERE flow=? AND obj=?'
    args: list = [_text(flow, "flow"), _text(obj, "obj")]
    if since is not None:
        if not _when(since):
            raise ValueError(f"since is an ISO 8601 time with its UTC offset, not {since!r}")
        sql, args = sql + " AND at >= ?", [*args, since]
    if event is not None:
        sql, args = sql + " AND event = ?", [*args, event]
    return [{"id": i, "at": at, "event": ev, "queue_id": q, "ref": ref, "detail": json.loads(d), "by": by}
            for i, at, ev, q, ref, d, by in con.execute(sql + " ORDER BY id", args)]
