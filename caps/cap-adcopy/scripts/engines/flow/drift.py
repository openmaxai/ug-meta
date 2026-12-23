"""The look before acting: did anything change that our line did not make? (agent-flow/engine#2, split list v2 note
483510 row C6; plan 5.2: own line / old line / person / unknown, a person and unknown first.)

Before a flow writes, the pack reads the objects it looks after (its snapshot reader) and the platform's recorded changes
(its change reader). This module compares, decides and stops; it reads nothing on the platform itself.

    Drift(path, *, stop_scope, fields, authorized, children=None)
      stop_scope   what a stop holds, the pack's choice and no engine default: `scope` (everything of the scope: the kit's
                   STOP file, which the write guard reads, plus a hold on every object) or `objects` (only the objects
                   that changed). Missing: flow_drift_param_missing; anything else: flow_drift_param_bad.
      fields       {level: [field, ...]}: the fields compared per level (not empty; same refusals). A field not listed is
                   never compared.
      authorized   authorized(by) -> bool: who may start again after a stop (required, same refusals).
      children     {child level: parent level}, optional: a new object of a child level under a known parent is a change
                   (an object added by someone else); both levels must be in `fields`.

    .keep(scope, reading, mark, at, by="")   a reading ({object id: {level, <fields>, parent?}}) kept as `seen`, with
                                             the ledger mark (the kit ledger's newest effect id, `last_effect`)
    .kept(scope, since=None)                 the newest reading that counts: after the newest start and at or after
                                             `since` (e.g. the owner's confirm); {mark, at, objects} or None
    .look(scope, now, mine, *, since=None, changes=(), own=(), old=()) -> {first, found, stop, same}
          `first` when no reading counts (nothing compared: what happened before is not ours to judge). Else `found`:
          snapshot differences not explained by `mine` (the ids our line changed since the reading, `own_since`): a
          listed field that differs, an object gone, a new child under a known parent, each `unknown` (a reading cannot
          say who); and the platform's `changes` (channel.Change) at or after the reading, classified by
          channel.classify against our writes `own` and the old line's `old` (channel.Written): own ones dropped,
          old_line ones listed, human and unknown listed. `stop` is true when anything found is human or unknown.
    .stop(scope, found, at, stop_dir, by="")  a `stop` row naming the objects; for stop_scope `scope` also the kit's
                                             STOP file in `stop_dir` (the pack's data folder)
    .held(scope) -> {objects, at, scope_wide} | None,   .refusal(scope, target) -> Refused flow_drift_held | None
          while a stop has no later start; `refusal` is for the pack's own pre-send check
    .start(scope, by, at, why="")            a person's start again (`authorized`, else flow_drift_not_authorized); the
                                             STOP file is the pack's human gate to remove

    own_since(ledger, market, after) -> ids  the kit ledger's confirmed effects after effect id `after`: their targets
                                             and the `id` a read-back found (the pack's executor's read-back)
    last_effect(ledger) -> int               the ledger's newest effect id (0 when empty)

Rows go to flow.db's append-only `drift_log` (store.py, version 9). Test: tests/test_flow_drift.py.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Callable, Iterable, Mapping

from engines.flow import channel, store
from engines.flow.refusal import Refused
from kit import atomic
from kit.db import transaction
from kit.write_guard import KILL_FILE

SCOPES = ("scope", "objects")
SEEN, STOP, START = "seen", "stop", "start"
STOPPING = (channel.HUMAN, channel.UNKNOWN)


def _missing(param: str) -> Refused:
    return Refused("flow_drift_param_missing", f"{param} is the pack's: the engine has no default", {"param": param})


def _bad(param: str, value: object, want: str) -> Refused:
    return Refused("flow_drift_param_bad", f"{param} is {want}, not {value!r}", {"param": param, "value": repr(value)})


class Drift:
    def __init__(self, path: str | Path, *, stop_scope: str | None, fields: Mapping[str, Iterable[str]] | None,
                 authorized: Callable[[str], bool] | None, children: Mapping[str, str] | None = None):
        if stop_scope is None:
            raise _missing("stop_scope")
        if stop_scope not in SCOPES:
            raise _bad("stop_scope", stop_scope, "scope or objects")
        if fields is None:
            raise _missing("fields")
        if not isinstance(fields, Mapping) or not fields or not all(
                isinstance(k, str) and k and isinstance(v, (list, tuple)) and v
                and all(isinstance(f, str) and f for f in v) for k, v in fields.items()):
            raise _bad("fields", fields, "{level: [field, ...]}, none empty")
        if authorized is None:
            raise _missing("authorized")
        if not callable(authorized):
            raise _bad("authorized", authorized, "a function")
        children = dict(children or {})
        if not all(c in fields and p in fields for c, p in children.items()):
            raise _bad("children", children, "{child level: parent level}, both levels in fields")
        self.path, self.stop_scope, self.authorized = Path(path), stop_scope, authorized
        self.fields = {k: tuple(v) for k, v in fields.items()}
        self.children = children

    # ---- the log ---------------------------------------------------------------------------------------------------

    def _write(self, scope: str, event: str, at: str, detail: dict, by: str) -> None:
        con = store.connect(self.path)
        try:
            with transaction(con):
                con.execute('INSERT INTO drift_log (scope, event, at, detail, "by") VALUES (?, ?, ?, ?, ?)',
                            (scope, event, at, json.dumps(detail, sort_keys=True), by))
        finally:
            con.close()

    def _rows(self, scope: str) -> list[dict]:
        if not self.path.is_file():
            return []
        con = store.connect(self.path, read_only=True)
        try:
            if not store.has_table(con, "drift_log"):
                return []
            return [{"id": i, "event": e, "at": a, "detail": json.loads(d), "by": b} for i, e, a, d, b in con.execute(
                'SELECT id, event, at, detail, "by" FROM drift_log WHERE scope=? ORDER BY id', (scope,))]
        finally:
            con.close()

    # ---- readings ----------------------------------------------------------------------------------------------------

    def keep(self, scope: str, reading: dict, mark: int, at: str, by: str = "") -> None:
        self._write(scope, SEEN, at, {"objects": reading, "mark": int(mark)}, by)

    def kept(self, scope: str, since: str | None = None) -> dict | None:
        rows = self._rows(scope)
        last_start = max((r["id"] for r in rows if r["event"] == START), default=0)
        t0 = channel.when(since) if since else None
        for r in reversed(rows):
            if r["event"] == SEEN and r["id"] > last_start and (t0 is None or channel.when(r["at"]) >= t0):
                return {"mark": r["detail"]["mark"], "at": r["at"], "objects": r["detail"]["objects"]}
        return None

    def look(self, scope: str, now: dict, mine: set, *, since: str | None = None,
             changes: Iterable[channel.Change] = (), own: Iterable[channel.Written] = (),
             old: Iterable[channel.Written] = ()) -> dict:
        got = self.kept(scope, since)
        if got is None:
            return {"first": True, "found": [], "stop": False, "same": False}
        was = got["objects"]
        found = self._snapshot(was, now, {str(m) for m in mine})
        t0, own, old = channel.when(got["at"]), list(own), list(old)
        for c in changes:
            if channel.when(c.at) < t0:
                continue
            src = channel.classify(c, own, old)
            if src != channel.OWN:
                found.append({"object": c.obj.id, "level": c.obj.level, "what": f"event:{c.field}", "was": None,
                              "now": c.after, "source": src})
        return {"first": False, "found": found, "stop": any(f["source"] in STOPPING for f in found),
                "same": was == now}

    def _snapshot(self, was: dict, now: dict, mine: set) -> list[dict]:
        out = []
        for oid, w in sorted(was.items()):
            if oid in mine:
                continue
            n = now.get(oid)
            if n is None:
                out.append({"object": oid, "level": w["level"], "what": "gone", "was": None, "now": None,
                            "source": channel.UNKNOWN})
                continue
            out += [{"object": oid, "level": w["level"], "what": f, "was": w.get(f), "now": n.get(f),
                     "source": channel.UNKNOWN} for f in self.fields.get(w["level"], ()) if w.get(f) != n.get(f)]
        for oid, n in sorted(now.items()):
            parent = n.get("parent")
            if (oid not in was and oid not in mine and n.get("level") in self.children and parent in was
                    and was[parent].get("level") == self.children[n["level"]]):
                first = self.fields[n["level"]][0]
                out.append({"object": oid, "level": n["level"], "what": "new", "was": None, "now": n.get(first),
                            "source": channel.UNKNOWN})
        return out

    # ---- stop and start ----------------------------------------------------------------------------------------------

    def stop(self, scope: str, found: list[dict], at: str, stop_dir: str | Path, by: str = "") -> None:
        objects = sorted({str(f["object"]) for f in found})
        if self.stop_scope == "scope":
            atomic.write_bytes_atomic(Path(stop_dir) / KILL_FILE,
                                      b"stopped by the look before acting: a change our line did not make\n")
        self._write(scope, STOP, at, {"objects": objects, "found": found, "scope_wide": self.stop_scope == "scope"},
                    by)

    def held(self, scope: str) -> dict | None:
        for r in reversed(self._rows(scope)):
            if r["event"] == START:
                return None
            if r["event"] == STOP:
                return {"objects": r["detail"]["objects"], "at": r["at"], "scope_wide": r["detail"]["scope_wide"]}
        return None

    def refusal(self, scope: str, target: str) -> Refused | None:
        h = self.held(scope)
        if h is None or not (h["scope_wide"] or str(target) in h["objects"]):
            return None
        return Refused("flow_drift_held", f"{target}: held since {h['at']}: a change our line did not make was found; "
                       f"a person starts again", {"target": str(target), "since": h["at"]})

    def start(self, scope: str, by: str, at: str, why: str = "") -> None:
        if not self.authorized(by):
            raise Refused("flow_drift_not_authorized", f"{by} may not start {scope} again", {"by": by, "scope": scope})
        self._write(scope, START, at, {"why": why}, by)


def last_effect(ledger: sqlite3.Connection) -> int:
    return ledger.execute("SELECT COALESCE(MAX(id), 0) FROM action_effects").fetchone()[0]


def own_since(ledger: sqlite3.Connection, market: str, after: int) -> set[str]:
    out: set[str] = set()
    for target, resp in ledger.execute(
            "SELECT q.target_ref, e.response FROM action_queue q JOIN action_effects e ON e.queue_id = q.id "
            "WHERE q.market = ? AND e.state = 'confirmed' AND e.id > ?", (market, after)):
        out.add(str(target))
        try:
            found = json.loads(resp).get("found") or {}
        except (ValueError, TypeError, AttributeError):
            continue
        if isinstance(found, dict) and found.get("id"):
            out.add(str(found["id"]))
    return out
