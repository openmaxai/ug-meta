"""Event triggers: the waits of a pack's flows, which have ended now, and the marks of the ones run (agent-flow/engine#2,
split list A7; marks in flow.db, store.py).

An event trigger ends a wait the moment its event arrives instead of at the next tick of the schedule; the scheduled run stays
as the heartbeat and the safety net. The pack lists its waits in a registry file (TSV, one row per trigger); the file and
every word in it stay in the pack. The columns the engine reads:

  id            the trigger, unique
  reader        how the pack tells that the event arrived: the name of one of the pack's readers, its arguments after
                colons (`name:a:b`, as many as the pack registered for it); or one of the engine's two words for a wait
                with no event to read: `clock` (clock-bound by nature: the heartbeat is its trigger) and `none` (one the
                pack cannot observe)
  run           what the host runs when it fires: `chain` (a tick of the day chain), `step:ID` (a step of the chain, as
                its text says), `verb:COMMAND` (`{file}` is each new file); `|` between; `-` for none
  poll_minutes  the least gap between two runs of one trigger, in minutes; 0: once for each event
  heartbeat     what catches the wait when no trigger fires (the pack's words)
  deadline      how long the wait may stay open: an ISO 8601 duration (`PT30M`, `PT12H`, `P2D`, `P1DT6H`), counted from
                when the reader says the wait began; `-` for none
  on_expire     what the host runs when the deadline has passed: the same items as `run` (no `{file}`); `-` for none
  notify        who is told when it has passed: the pack's own recipient words, `,` between; `-` for nobody

The last three are the wait table's (plan 5.3: every wait has a deadline, what happens then and who is told). A registry
without them reads as `-` in each: the heartbeat catches the wait and nobody else is told, as before. Any other column (what
is waited on, the node, who ends it, why) is the pack's and comes back as it is.

    rows(path) -> the triggers in order, the three wait columns `-` where the file has none
    reader_word(row), reader_args(row), items(cell) -> the cells split
    duration(cell) -> a timedelta, or None for `-`
    readers_of({name: argument count}) -> the pack's readers, checked
    problems(rows, readers, step_ids, verbs, recipients=()) -> what is wrong, [] when sound
    plan(rows, seen, marks, now) -> one state per trigger
    expand(cell, files, steps, texts=None) -> the host's list of things to do

`plan` is pure. `seen[id]` is the reader's answer: None (it cannot tell here), or a dict: without `key`, no event (`since`, an
ISO time with its offset, may say when the wait began); with `key` (the event's own key, what `triggers done` marks), `files`,
`scope`, `hold` (a code: the event arrived and its condition does not hold), `detail` and `since`. One state per trigger:

    fire       the event arrived, its condition holds and no run of it is marked (or the least gap has passed): run `run`
    handled    this event was run (its mark is there); with `poll_minutes`, the gap has not passed (`wait_minutes`)
    hold       the event arrived and its condition does not hold (`hold` says why); nothing is run
    quiet      no event
    expired    no event, or one held, and the wait has been open past its deadline: run `on_expire`, tell `notify`; the
               expiry's own key is `expired:<since>`, marked by `triggers done` like an event's
    unread     the reader could not tell: no evidence against, the heartbeat decides
    clock      a wait clock-bound by nature: the heartbeat is the trigger
    heartbeat  a wait nothing observable ends: the heartbeat is the trigger

The marks. When the host has run a fired trigger for one event, it marks it here (`triggers_cli.done`): done, or failed with
the code a step stopped on, so the same event is not run again. A mark is keyed by flow, trigger and the event's key: the old
pack's `ID|KEY` entries of one `triggers.json` per data folder are now rows of `wake_marks`, and several flows share the
file. A mark is the host's word and a record, never a human table: recording one prunes that flow's marks older than
`keep_days` (`KEEP_DAYS` unless the pack gives its own) when the cut's day has moved since the last prune (steplog.cut_moved:
at most once per flow and day; a mark may outlive `keep_days` by less than a day), and a lost mark only runs a trigger once
more. Two writers at once both land (one SQLite transaction each, as in steplog.py).

    marks(con, flow) -> {(trigger, key): {state, at, code}}
    record(con, flow, trigger, key, state, code=None, keep_days=KEEP_DAYS) -> the mark written
    prune(con, flow, keep_days=KEEP_DAYS) -> how many marks went
    from_json(con, flow, path, keep_days=KEEP_DAYS) -> how many marks were taken over

`from_json` is the 0.1.0 way in for the old JSON file ({marks: {"TRIGGER|KEY": {state, at, code}}}): it copies what the table
does not hold yet and never overwrites it, only entries record() would have written, and nothing older than `keep_days`; a
file that does not read is nothing to take over, never an error. Where the file is is the pack's.

Test: tests/test_flow_done.py (marks), tests/test_flow_next.py (the rest).
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, Mapping

from kit import dates
from kit.db import transaction
from kit.registry import read_tsv

from . import chain, steplog
from .steplog import KEEP_DAYS, STATES, _keep, _now, _text, _when
from .store import has_table

COLUMNS = ("id", "reader", "run", "poll_minutes", "heartbeat")
WAIT = ("deadline", "on_expire", "notify")
PLAN = ("fire", "handled", "hold", "quiet", "expired", "unread", "clock", "heartbeat")
NO_EVENT = ("clock", "none")
KINDS = ("chain", "step", "verb")
NONE = ("", "-")
FILE = "{file}"
EXPIRED = "expired:"
DURATION = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?$")
WORD = re.compile(r"^[a-z0-9][a-z0-9_]*$")


# ---- the registry -----------------------------------------------------------------------------------------------------------

def rows(path: str | Path) -> list[dict]:
    """The pack's triggers in order (its TSV at `path`, read strictly by kit.registry); a wait column it lacks reads `-`."""
    return [{**{c: "-" for c in WAIT}, **r} for r in read_tsv(path, COLUMNS, id_col="id")]


def reader_word(row: Mapping) -> str:
    return row["reader"].split(":")[0]


def reader_args(row: Mapping) -> list[str]:
    return row["reader"].split(":")[1:]


def items(cell: str) -> list[tuple[str, str]]:
    """A `run` or `on_expire` cell as [(kind, text)]: `chain` (text ''), `step` (a step id) or `verb` (a command)."""
    if cell.strip() in NONE:
        return []
    return [(kind.strip(), text.strip()) for kind, _, text in (part.partition(":") for part in cell.split("|"))]


def duration(cell: str) -> timedelta | None:
    """A `deadline` cell: None for `-`; an ISO 8601 duration of days, hours and minutes (`P2D`, `PT12H`, `P1DT30M`) as a
    timedelta; ValueError for anything else (years, months, weeks and seconds are not taken: a month has no fixed length)."""
    if cell.strip() in NONE:
        return None
    m = DURATION.match(cell.strip())
    if not m or not any(m.groups()) or cell.strip().endswith("T"):
        raise ValueError(f"a deadline is an ISO 8601 duration of days, hours and minutes (P2D, PT12H) or -, not {cell!r}")
    d, h, mi = (int(g or 0) for g in m.groups())
    if not d and not h and not mi:
        raise ValueError(f"a deadline of nothing is no deadline: {cell!r}")
    return timedelta(days=d, hours=h, minutes=mi)


def recipients(cell: str) -> list[str]:
    return [] if cell.strip() in NONE else [w.strip() for w in cell.split(",")]


def readers_of(readers: Mapping[str, int]) -> dict[str, int]:
    """The pack's readers as {name: how many arguments}, checked: lower-case words, not the engine's own, counts 0 or more."""
    if not isinstance(readers, Mapping):
        raise ValueError("readers is the pack's {name: argument count}")
    bad = sorted(str(n) for n, k in readers.items()
                 if not isinstance(n, str) or not WORD.match(n) or n in NO_EVENT
                 or not isinstance(k, int) or isinstance(k, bool) or k < 0)
    if bad:
        raise ValueError(f"a reader is a lower-case word other than {' and '.join(NO_EVENT)}, with a count of arguments: {bad}")
    return dict(readers)


def _items_problems(i: str, col: str, cell: str, step_ids: frozenset, verbs: frozenset) -> list[str]:
    out = []
    for kind, text in items(cell):
        if kind == "step" and text not in step_ids:
            out.append(f"{i}: {col} step {text!r} is not a step of the chain")
        elif kind == "verb":
            words = text.replace(FILE, "").split()
            if not any(" ".join(words[:n]) in verbs for n in (3, 2, 1) if len(words) >= n):
                out.append(f"{i}: {col} {text!r} names no verb of the pack")
            if col != "run" and FILE in text:
                out.append(f"{i}: {col} {text!r} takes no {FILE}: nothing arrived")
        elif kind not in KINDS:
            out.append(f"{i}: {col} item {kind!r} is not {', '.join(KINDS)}")
    return out


def problems(rows_: list[dict], readers: Mapping[str, int], step_ids: Iterable[str], verbs: Iterable[str],
             recipients_: Iterable[str] = ()) -> list[str]:
    """What is wrong with the registry; [] when it is sound: an id twice; a reader the pack did not register, or with
    another count of arguments; a `poll_minutes` that is no number; a trigger that reads an event and runs nothing, or a
    clock/none wait that runs something; a step the chain lacks, a verb the pack does not answer; no heartbeat (but for
    `none`); a deadline that does not read, on a wait with no reader to say when it began, or that expires into nothing;
    an `on_expire` or `notify` without a deadline; a recipient not of the pack's `recipients_`."""
    names, step_ids, verbs = readers_of(readers), frozenset(step_ids), frozenset(verbs)
    told = frozenset(recipients_)
    out, seen = [], set()
    for r in rows_:
        i, word = r["id"], reader_word(r)
        if i in seen:
            out.append(f"{i}: id repeated")
        seen.add(i)
        if word not in NO_EVENT and word not in names:
            out.append(f"{i}: reader {word!r} is not {' or '.join(NO_EVENT)} or one of the pack's "
                       f"({', '.join(sorted(names)) or 'none'})")
        elif word in names and len(reader_args(r)) != names[word]:
            out.append(f"{i}: reader {word} takes {names[word]} argument(s), not {len(reader_args(r))}")
        if not r["poll_minutes"].isdigit():
            out.append(f"{i}: poll_minutes {r['poll_minutes']!r} is not a number of minutes")
        run = items(r["run"])
        if word in NO_EVENT and run:
            out.append(f"{i}: a {word} wait has no event, so it runs nothing")
        if word not in NO_EVENT and not run:
            out.append(f"{i}: it reads an event and runs nothing")
        out += _items_problems(i, "run", r["run"], step_ids, verbs)
        if word != "none" and not r["heartbeat"].strip():
            out.append(f"{i}: no heartbeat named: the scheduled run is the safety net of every wait")
        try:
            limit = duration(r.get("deadline", "-"))
        except ValueError as e:
            out.append(f"{i}: {e}")
            limit = None
        expire, notify = items(r.get("on_expire", "-")), recipients(r.get("notify", "-"))
        if limit is not None and word in NO_EVENT:
            out.append(f"{i}: a {word} wait has no reader to say when it began, so it cannot have a deadline")
        if limit is not None and not expire and not notify:
            out.append(f"{i}: a deadline that runs nothing and tells nobody is no deadline")
        if limit is None and r.get("deadline", "-").strip() in NONE and (expire or notify):
            out.append(f"{i}: on_expire and notify need a deadline")
        out += _items_problems(i, "on_expire", r.get("on_expire", "-"), step_ids, verbs)
        out += [f"{i}: notify {w!r} is not one of the pack's ({', '.join(sorted(told)) or 'none'})"
                for w in notify if w not in told]
    return out


# ---- the evaluator ----------------------------------------------------------------------------------------------------------

def _time(text: object, what: str) -> datetime:
    if not _when(text):
        raise ValueError(f"{what} is an ISO 8601 time with its UTC offset, not {text!r}")
    return datetime.fromisoformat(text)


def plan(rows_: list[dict], seen: Mapping[str, dict | None], marks: Mapping[tuple[str, str], Mapping],
         now: datetime) -> list[dict]:
    """One state for each trigger (module docstring): [{id, state, key, scope_of, files, hold, wait_minutes, detail,
    since, expires_at, deadline, on_expire, notify, row}], `row` the registry's row as it is."""
    if now.utcoffset() is None:
        raise ValueError("now is a time with its UTC offset")
    out = []
    for r in rows_:
        word, limit = reader_word(r), duration(r.get("deadline", "-"))
        base = {"id": r["id"], "state": None, "key": None, "scope_of": None, "files": [], "hold": None,
                "wait_minutes": None, "detail": None, "since": None, "expires_at": None,
                "deadline": r.get("deadline", "-"), "on_expire": r.get("on_expire", "-"),
                "notify": recipients(r.get("notify", "-")), "row": dict(r)}
        if word in NO_EVENT:
            out.append({**base, "state": "clock" if word == "clock" else "heartbeat"})
            continue
        ev = seen.get(r["id"])
        if ev is None:
            out.append({**base, "state": "unread"})
            continue
        if ev.get("since") is not None:
            since = _time(ev["since"], f"{r['id']}: since")
            base["since"] = ev["since"]
            if limit is not None:
                base["expires_at"] = (since + limit).isoformat(timespec="seconds")
        if ev.get("key") is not None:
            base.update({"key": _text(ev["key"], f"{r['id']}: key"), "scope_of": ev.get("scope"),
                         "files": list(ev.get("files") or []), "detail": ev.get("detail"), "hold": ev.get("hold")})
        if (ev.get("key") is None or ev.get("hold")) and base["expires_at"] and now >= _time(base["expires_at"], "expiry"):
            key = EXPIRED + base["since"]
            mark = marks.get((r["id"], key))
            if mark:
                out.append({**base, "state": "handled", "key": key,
                            "hold": mark.get("code") if mark.get("state") == "failed" else base["hold"]})
            else:
                out.append({**base, "state": "expired", "key": key, "files": []})
            continue
        if ev.get("key") is None:
            out.append({**base, "state": "quiet"})
            continue
        if ev.get("hold"):
            out.append({**base, "state": "hold"})
            continue
        mark = marks.get((r["id"], base["key"]))
        gap = int(r["poll_minutes"])
        at = _time(mark["at"], "a mark's at") if mark else None
        if mark and mark.get("state") == "done" and gap == 0:
            out.append({**base, "state": "handled"})
        elif mark and gap and now < at + timedelta(minutes=gap):
            left = int((at + timedelta(minutes=gap) - now).total_seconds() // 60) + 1
            out.append({**base, "state": "handled", "wait_minutes": left})
        elif mark and mark.get("state") == "failed" and gap == 0:
            out.append({**base, "state": "handled", "hold": mark.get("code")})
        else:
            out.append({**base, "state": "fire"})
    return out


def expand(cell: str, files: list[str], steps: list[dict], texts: str | Path | None = None) -> list[dict]:
    """A `run` or `on_expire` cell as the host's list of things to do: {kind: chain}, {kind: step, id, verb, text} (`steps`
    the chain's rows, `texts` the folder of their texts; text None without one), {kind: verb, command}; an item with
    `{file}` is repeated for each file, oldest first."""
    verb_of = {s["id"]: s["verb"] for s in steps}
    out: list[dict] = []
    for kind, text in items(cell):
        if kind == "chain":
            out.append({"kind": "chain"})
        elif kind == "step":
            if text not in verb_of:
                raise ValueError(f"step {text!r} is not a step of the chain")
            out.append({"kind": "step", "id": text, "verb": verb_of[text],
                        "text": chain.text(texts, text) if texts is not None else None})
        else:
            for f in (files if FILE in text else [None]):
                out.append({"kind": "verb", "command": text.replace(FILE, f) if f else text})
    return out


# ---- the marks --------------------------------------------------------------------------------------------------------------


def _cut(keep_days: int) -> datetime:
    return dates.now() - timedelta(days=_keep(keep_days))


def marks(con: sqlite3.Connection, flow: str) -> dict[tuple[str, str], dict]:
    """{(trigger, key): {state, at, code}} of `flow`; empty on a file older than the table."""
    if not has_table(con, "wake_marks"):
        return {}
    return {(t, k): {"state": st, "at": at, "code": code} for t, k, st, at, code in con.execute(
        "SELECT trigger_id, event_key, state, at, code FROM wake_marks WHERE flow=? ORDER BY trigger_id, event_key",
        (_text(flow, "flow"),))}


def prune(con: sqlite3.Connection, flow: str, keep_days: int = KEEP_DAYS) -> int:
    """Remove `flow`'s marks set more than `keep_days` before now; how many went. Times are compared as times, not text,
    so a mark written under another UTC offset is aged right."""
    cut = _cut(keep_days)
    old = [(t, k) for t, k, at in con.execute("SELECT trigger_id, event_key, at FROM wake_marks WHERE flow=?",
                                              (_text(flow, "flow"),))
           if not _when(at) or datetime.fromisoformat(at) < cut]
    for t, k in old:
        con.execute("DELETE FROM wake_marks WHERE flow=? AND trigger_id=? AND event_key=?", (flow, t, k))
    return len(old)


def record(con: sqlite3.Connection, flow: str, trigger: str, key: str, state: str, code: str | None = None,
           keep_days: int = KEEP_DAYS) -> dict:
    """Mark that the host ran `trigger` for the event `key` of `flow`: done, or failed with the code; the mark written."""
    flow, trigger, key = _text(flow, "flow"), _text(trigger, "trigger"), _text(key, "key")
    if state not in STATES:
        raise ValueError(f"a mark is one of {', '.join(STATES)}, not {state!r}")
    if code is not None:
        _text(code, "code")
    _keep(keep_days)
    mark = {"state": state, "at": _now(), "code": code}
    with transaction(con):
        con.execute("INSERT INTO wake_marks (flow, trigger_id, event_key, state, at, code) VALUES (?,?,?,?,?,?) "
                    "ON CONFLICT (flow, trigger_id, event_key) DO UPDATE SET state=excluded.state, at=excluded.at, "
                    "code=excluded.code", (flow, trigger, key, state, mark["at"], code))
        if steplog.cut_moved(con, flow, "wake", _cut(keep_days).date().isoformat()):
            prune(con, flow, keep_days)
    return mark


def from_json(con: sqlite3.Connection, flow: str, path: str | Path, keep_days: int = KEEP_DAYS) -> int:
    """Take over the marks of an old `triggers.json` for `flow` that the table does not hold yet; how many were added."""
    flow, cut = _text(flow, "flow"), _cut(keep_days)
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    found = doc.get("marks") if isinstance(doc, dict) else None
    if not isinstance(found, dict):
        return 0
    rows = []
    for name, v in found.items():
        trigger, bar, key = name.partition("|") if isinstance(name, str) else ("", "", "")
        code = v.get("code") if isinstance(v, dict) else None
        if (bar and trigger.strip() and key.strip() and isinstance(v, dict) and v.get("state") in STATES
                and _when(v.get("at")) and datetime.fromisoformat(v["at"]) >= cut
                and (code is None or isinstance(code, str) and bool(code.strip()))):
            rows.append((flow, trigger, key, v["state"], v["at"], code))
    added = 0
    with transaction(con):
        for row in rows:
            added += con.execute("INSERT OR IGNORE INTO wake_marks (flow, trigger_id, event_key, state, at, code) "
                                 "VALUES (?,?,?,?,?,?)", row).rowcount
    return added
