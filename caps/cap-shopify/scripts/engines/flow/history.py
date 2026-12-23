"""A region's state history, append-only (agent-flow/engine#2, split list v2 note 483510 row C1).

A pack's statechart (kit.statechart) has regions whose state is one thing at a time. The chart keeps no state of its own:
what a region was in, since when, and what it held before, is read back from this history. Rows live in flow.db's
`state_history` (store.py, version 8), per scope: an opaque key the pack names (the object the chart is about). Its
triggers refuse UPDATE and DELETE.

    History(path, *, regions, is_note=None)
      regions    the pack's regions whose state is recorded, a non-empty list of distinct names; the engine has no
                 default (missing: flow_history_param_missing; anything else: flow_history_param_bad)
      is_note    the pack's, optional: a row that says something and moved nothing (e.g. a person's answer that changed no
                 state); `history` leaves it out, so a state's since, its clocks and held_before read moves only. None:
                 no row is a note.
    .record(scope, plan, at, run) -> int     append the rows `changes` planned, in one transaction; a row of a region
                                             not in `regions` refuses the whole plan (flow_history_region_unknown)
    .rows(scope, region=None)                every row, oldest first, the trigger parsed
    .history(scope, region=None)             the same without the notes

Pure functions over rows (oldest first):

    latest(rows) -> {region: its newest row}
    since(rows, region, state, today) -> {day, source: log|read, event}: the day the region entered the state it is in now
                 (`log`), or today when the log has no row for it yet (`read`)
    held_before(rows, region, state) -> the state the region held before it last entered `state` (for a chart's history
                 move, kit.statechart.Chart.take(held=...)), or None
    changes(rows, now, moves, today, *, regions, transitions=(), skip_event_prefixes=()) -> the rows a record would add:
                 each listed region of `now` ({region: state}) whose state is not its newest row's. `moves` is {region:
                 [{from, to, event, trigger}]}, the moves the chart took this run, in order: when they lead from the
                 logged state to the state now, each is a row; moves that pass through the logged state give only the
                 part after it; when the first move does not start where the log is, the state table moved the region
                 first and one row says so, its event the first `move` of `transitions` (kit Chart.transitions rows:
                 region, from, to, kind, event) between the two states whose event starts with none of
                 `skip_event_prefixes` (events nobody raised, the pack's), else `state_table`; moves that do not lead to
                 the state now give one row with the event of the last move that entered it. A region seen for the first
                 time gets one `first_read` row.

Test: tests/test_flow_history.py.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Callable, Iterable

from engines.flow import store
from engines.flow.refusal import Refused
from kit.db import transaction

TABLE = "state_history"
COLS = ("id", "region", "from_state", "to_state", "event", "trigger", "day", "at", "run")
FIRST = "first_read"                    # the event of a region's first row: nothing earlier is known
TABLE_MOVED = "state_table"             # the state table moved it and no transition names the move

IsNote = Callable[[dict], bool]


def _regions(regions: object) -> tuple[str, ...]:
    if regions is None:
        raise Refused("flow_history_param_missing", "regions is the pack's: the engine has no default",
                      {"param": "regions"})
    ok = (isinstance(regions, (list, tuple)) and regions
          and all(isinstance(r, str) and r for r in regions) and len(set(regions)) == len(regions))
    if not ok:
        raise Refused("flow_history_param_bad", f"regions is a non-empty list of distinct names, not {regions!r}",
                      {"param": "regions", "value": repr(regions)})
    return tuple(regions)


class History:
    def __init__(self, path: str | Path, *, regions: Iterable[str] | None, is_note: IsNote | None = None):
        self.regions = _regions(regions)
        if is_note is not None and not callable(is_note):
            raise Refused("flow_history_param_bad", f"is_note is a function, not {is_note!r}",
                          {"param": "is_note", "value": repr(is_note)})
        self.path, self.is_note = Path(path), is_note

    def record(self, scope: str, plan: list[dict], at: str, run: str) -> int:
        bad = sorted({c["region"] for c in plan} - set(self.regions))
        if bad:
            raise Refused("flow_history_region_unknown", f"region(s) {', '.join(bad)} are not among the pack's regions "
                          f"{', '.join(self.regions)}: nothing recorded", {"regions": ", ".join(bad)})
        rows = [(scope, c["region"], c["from"], c["to"], c["event"],
                 json.dumps(c["trigger"], sort_keys=True) if c.get("trigger") else "", c["day"], at, run) for c in plan]
        con = store.connect(self.path)
        try:
            with transaction(con):
                con.executemany(f"INSERT INTO {TABLE} (scope, region, from_state, to_state, event, trigger, day, at, "
                                f"run) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        finally:
            con.close()
        return len(rows)

    def rows(self, scope: str, region: str | None = None) -> list[dict]:
        if not self.path.is_file():
            return []
        con = store.connect(self.path, read_only=True)
        try:
            if not store.has_table(con, TABLE):
                return []
            sql, args = f"SELECT {', '.join(COLS)} FROM {TABLE} WHERE scope=?", [scope]
            if region:
                sql, args = sql + " AND region=?", [*args, region]
            out = []
            for r in con.execute(sql + " ORDER BY id", args):
                d = dict(zip(COLS, r))
                d["trigger"] = json.loads(d["trigger"]) if d["trigger"] else None
                out.append(d)
            return out
        finally:
            con.close()

    def history(self, scope: str, region: str | None = None) -> list[dict]:
        rows = self.rows(scope, region)
        return rows if self.is_note is None else [r for r in rows if not self.is_note(r)]


def latest(rows: list[dict]) -> dict[str, dict]:
    return {r["region"]: r for r in rows}


def since(rows: list[dict], region: str, state: str, today: str) -> dict:
    got = latest(rows).get(region)
    if got is not None and got["to_state"] == state:
        return {"day": got["day"], "source": "log", "event": got["event"]}
    return {"day": today, "source": "read", "event": None}


def held_before(rows: list[dict], region: str, state: str) -> str | None:
    for r in reversed([x for x in rows if x["region"] == region]):
        if r["to_state"] == state:
            return r["from_state"] or None
    return None


def _how(transitions: Iterable[dict], skip: tuple[str, ...], region: str, frm: str, to: str) -> dict:
    """The event of a move the state table made (no move of this run did)."""
    if not frm:
        return {"event": FIRST, "trigger": None}
    for t in transitions:
        if (t["region"], t["from"], t["kind"], t["to"]) == (region, frm, "move", to) \
                and not any(t["event"].startswith(p) for p in skip):
            return {"event": t["event"], "trigger": None}
    return {"event": TABLE_MOVED, "trigger": None}


def _last(moves: list[dict], state: str) -> dict:
    mv = next((m for m in reversed(moves) if m["to"] == state), moves[-1])
    return {"event": mv["event"], "trigger": mv["trigger"]}


def changes(rows: list[dict], now: dict[str, str], moves: dict[str, list[dict]], today: str, *,
            regions: Iterable[str] | None, transitions: Iterable[dict] = (),
            skip_event_prefixes: Iterable[str] = ()) -> list[dict]:
    regions = _regions(regions)
    transitions, skip = tuple(transitions), tuple(skip_event_prefixes)
    got = latest(rows)
    out: list[dict] = []
    for region in regions:
        state = now.get(region)
        if state is None or (region in got and got[region]["to_state"] == state):
            continue
        frm = got[region]["to_state"] if region in got else ""
        chain, at = [], frm
        steps = list(moves.get(region) or ())
        off = bool(frm and steps and steps[0]["from"] != frm)
        reached = next((i for i, m in enumerate(steps) if m["to"] == frm), None) if off else None
        if reached is not None:                 # the run's moves pass through the logged state: the log has the first part
            steps = steps[reached + 1:]
        elif off:                               # the state table moved the region before the run's moves did
            chain.append({"from": frm, "to": steps[0]["from"], **_how(transitions, skip, region, frm, steps[0]["from"])})
            at = steps[0]["from"]
        for m in steps:
            if m["from"] == at:
                chain.append(m)
                at = m["to"]
        if frm and chain and at == state:
            out += [{"region": region, "from": m["from"], "to": m["to"], "day": today, "event": m["event"],
                     "trigger": m["trigger"]} for m in chain]
        else:
            seen = _last(moves[region], state) if moves.get(region) else _how(transitions, skip, region, frm, state)
            out.append({"region": region, "from": frm, "to": state, "day": today,
                        "event": seen["event"] if frm else FIRST, "trigger": seen["trigger"]})
    return out
