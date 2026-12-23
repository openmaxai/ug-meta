"""A per-key circuit breaker for a pack's outbound calls (agent-flow/engine#2, split list B3, the generic part).

The standard reliability pattern, nothing more: after `fail_max` counted failures in a row, calls under the same key are held
until `success_threshold` trial calls in a row show the cause is gone. The engine knows no call, no failure and no key of its
own; the pack supplies each:

  key        an opaque non-empty string the pack derives from a call (`key_of(call)`; None: the call is under no breaker).
             Keys are independent: one key open holds nothing under another.
  failure    the pack decides what counts (`failure(call, answer)` in `wrap`, or its own call of `failed`). The engine never
             reads a code to decide it.
  may_pass   the pack may name calls that pass while their key is open (`may_pass(call)`); such a call is never the trial.
  interval   `interval_hours`, the pack's own value, passed in; the engine has no default (`flow_breaker_param_missing`,
             `flow_breaker_param_bad`).
  thresholds `fail_max`, how many counted failures in a row open a key (a success in between clears the count), and
             `success_threshold`, how many trials in a row must succeed before an open key closes: the pack's values from its
             params, passed in; the engine has no default (split list v2 §2.3: no business value has one). Missing:
             `flow_breaker_param_missing`; anything but a positive integer: `flow_breaker_param_bad`.
  reset      a person may close an open key by hand; who may is the pack's hook `authorized(by)`.
  on_change  optional hook `on_change(key, old, new, state)`, called after a row that opens or closes a key is committed
             (closed -> open, open or half-open -> closed), e.g. to tell a person. A trial, an inconclusive end or a failure
             below the threshold call nothing. The hook's own error is logged (logger `engines.flow.breaker`) and changes
             nothing that was recorded.

States of a key, read back from its log every time (nothing is cached between calls):

  closed     the default, and after `success_threshold` confirmed trials in a row or a reset. Calls pass. Counted failures
             since the last success are listed (`failures`); the `fail_max`-th in a row opens the key. A success while some
             are listed clears them (a `succeeded` row).
  open       since the newest counted failure. Calls are refused (`flow_breaker_open`: the key, since when, when a trial may
             go). Further failures add to the list and restart the interval; while open one counted failure is enough.
  half_open  open, and the interval has passed since the newest failure or another version of the pack is installed than the
             one the failure was recorded under (`version()`, by default the pack's release as the kit reads it), or the
             last trial succeeded and more are needed (`successes` < `success_threshold`), and no trial is out: the next call
             passes as the trial (`sending` records it). One trial at a time: while it is out the key reads open. The
             trial's success counts toward closing; its counted failure opens the key again with a new interval and starts
             the count over; an end that is neither (`inconclusive`) lets the next trial go. A trial that never ends (the call
             raised, or ended unknown and waits for a person) keeps the key open until a reset: the safe side.

A success of a call that is not the trial (it went out before the failure, or passed by `may_pass`) closes nothing. The
thresholds are read when the log is replayed, so a pack that changes them changes how its past rows read.

Use with `runner.Runner`: `gate(key_of, may_pass)` is one of its gates (a refused call keeps its token, nothing is sent), and
`wrap(run, key_of, failure, may_pass)` is the writing step's callable, around the pack's own one. A pack that wraps its
`read_back` too can call `succeeded` / `failed` / `inconclusive` itself.

Rows go to flow.db's append-only `breaker_log` (store.py, version 6): failed, trial, succeeded, trial_ended, reset. A row is
written only when it changes the state, so a closed key that keeps succeeding writes nothing.

    Breaker(path, *, interval_hours, fail_max, success_threshold, authorized, version=None, on_change=None)
    .state(key, now) -> {key, state, since, trial_at, trial_out, successes, failures [{id, at, code, detail}], seen}
    .refusal(key, now) -> Refused (`flow_breaker_open`) or None
    .sending(key, now) / .succeeded(key, now) / .failed(key, now, code=None, detail="") / .inconclusive(key, now)
    .reset(key, by, seen, now, why="")       `seen`: the state's `seen` the person was shown; a newer failure refuses
    .opened(now) -> the state of every key not closed
    .gate(key_of, may_pass=None) -> a Runner gate
    .wrap(run, key_of, failure, may_pass=None) -> a step callable

Refusals: flow_breaker_param_missing, flow_breaker_param_bad, flow_breaker_open, flow_breaker_not_authorized,
flow_breaker_not_open, flow_breaker_changed. Test: tests/test_flow_breaker.py.
"""

from __future__ import annotations

import logging
import math
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from kit.db import transaction

from . import store, upgrade_hold
from .executor import Outcome
from .refusal import Refused
from .runner import Answer, Call

CLOSED, OPEN, HALF_OPEN = "closed", "open", "half_open"
EVENTS = ("failed", "trial", "succeeded", "trial_ended", "reset")

KeyOf = Callable[[Call], "str | None"]
Pass = Callable[[Call], bool]
Change = Callable[[str, str, str, dict], None]

log = logging.getLogger(__name__)


def _time(now: object) -> datetime:
    try:
        t = datetime.fromisoformat(now) if isinstance(now, str) else None
    except ValueError:
        t = None
    if t is None or t.utcoffset() is None:
        raise ValueError(f"now is an ISO 8601 time with its UTC offset, not {now!r}")
    return t


def _key(key: object) -> str:
    if not isinstance(key, str) or not key.strip():
        raise ValueError(f"a breaker key is a non-empty string, not {key!r}")
    return key


def _hours(value: object) -> float:
    if value is None:
        raise Refused("flow_breaker_param_missing", "interval_hours is the pack's own value and has no default: pass it",
                      {"name": "interval_hours"})
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise Refused("flow_breaker_param_bad", f"interval_hours is a positive number of hours, not {value!r}",
                      {"name": "interval_hours", "value": repr(value)})
    return float(value)


def _count(name: str, value: object) -> int:
    if value is None:
        raise Refused("flow_breaker_param_missing", f"{name} is the pack's own value and has no default: pass it",
                      {"name": name})
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise Refused("flow_breaker_param_bad", f"{name} is a whole number of calls, 1 or more, not {value!r}",
                      {"name": name, "value": repr(value)})
    return value


class Breaker:
    """The breaker over one flow.db (`path`)."""

    def __init__(self, path: str | Path, *, interval_hours: Any, fail_max: Any, success_threshold: Any,
                 authorized: Callable[[str], bool], version: Callable[[], str] | None = None,
                 on_change: Change | None = None):
        self.interval_hours = _hours(interval_hours)
        self.fail_max = _count("fail_max", fail_max)
        self.success_threshold = _count("success_threshold", success_threshold)
        if not callable(authorized):
            raise TypeError("authorized is the pack's hook: (by) -> bool")
        if version is not None and not callable(version):
            raise TypeError("version is a hook: () -> the installed version")
        if on_change is not None and not callable(on_change):
            raise TypeError("on_change is a hook: (key, old, new, state) -> None")
        self.on_change = on_change
        self.path = Path(path)
        self.authorized = authorized
        self.version = version or upgrade_hold.installed_version

    # ---- reading ------------------------------------------------------------------------------------------------------------

    def _rows(self, con: sqlite3.Connection, key: str) -> list[tuple]:
        if not store.has_table(con, "breaker_log"):
            return []
        return con.execute('SELECT id, event, at, version, code, detail, seen FROM breaker_log WHERE key=? ORDER BY id',
                           (key,)).fetchall()

    def _replay(self, key: str, rows: list[tuple], t: datetime) -> dict:
        st: dict = {"key": key, "state": CLOSED, "since": None, "version": None, "failures": [], "trial_out": False,
                    "successes": 0, "proved_at": None}
        for rid, event, at, version, code, detail, seen in rows:
            if event == "failed":
                st["failures"].append({"id": rid, "at": at, "code": code, "detail": detail or ""})
                if st["state"] == OPEN or len(st["failures"]) >= self.fail_max:
                    st.update(state=OPEN, since=at, version=version, trial_out=False, successes=0, proved_at=None)
            elif st["state"] == CLOSED:
                if event == "succeeded":
                    st["failures"] = []                   # a success clears the count of failures in a row
            elif event == "trial":
                st["trial_out"] = True
            elif event == "trial_ended":
                st["trial_out"] = False
            elif event == "succeeded":
                st.update(trial_out=False, successes=st["successes"] + 1, proved_at=at)
                if st["successes"] >= self.success_threshold:
                    st.update(state=CLOSED, since=at, version=None, failures=[], successes=0, proved_at=None)
            elif event == "reset" and seen == st["failures"][-1]["id"]:
                st.update(state=CLOSED, since=at, version=None, failures=[], trial_out=False, successes=0, proved_at=None)
        st["seen"] = st["failures"][-1]["id"] if st["failures"] else None
        st["trial_at"] = None
        if st["state"] == OPEN:
            due = _time(st["since"]) + timedelta(hours=self.interval_hours)
            st["trial_at"] = st["proved_at"] or due.isoformat(timespec="seconds")
            if not st["trial_out"] and (st["proved_at"] is not None or t >= due or self.version() != st["version"]):
                st["state"] = HALF_OPEN
        del st["version"], st["proved_at"]
        return st

    def _read(self, key: str, t: datetime) -> dict:
        if not self.path.is_file():
            return self._replay(key, [], t)
        con = store.connect(self.path, read_only=True)
        try:
            return self._replay(key, self._rows(con, key), t)
        finally:
            con.close()

    def state(self, key: str, now: str) -> dict:
        return self._read(_key(key), _time(now))

    def refusal(self, key: str, now: str) -> Refused | None:
        st = self.state(key, now)
        if st["state"] != OPEN:
            return None
        why = "a trial call is out and has not ended" if st["trial_out"] else f"a trial call may go from {st['trial_at']}"
        return Refused("flow_breaker_open", f"calls under {key} are held since {st['since']}: the last one failed "
                                            f"({st['failures'][-1]['code']}); {why}",
                       {"key": key, "since": st["since"], "trial_at": st["trial_at"], "trial_out": st["trial_out"],
                        "failures": len(st["failures"]), "seen": st["seen"]})

    def opened(self, now: str) -> list[dict]:
        t = _time(now)
        if not self.path.is_file():
            return []
        con = store.connect(self.path, read_only=True)
        try:
            if not store.has_table(con, "breaker_log"):
                return []
            keys = [r[0] for r in con.execute("SELECT DISTINCT key FROM breaker_log ORDER BY key")]
            found = [self._replay(k, self._rows(con, k), t) for k in keys]
        finally:
            con.close()
        return [s for s in found if s["state"] != CLOSED]

    # ---- writing ------------------------------------------------------------------------------------------------------------

    def _change(self, key: str, now: str, decide: Callable[[dict], "tuple | None"]) -> None:
        """Read the key's state under the write lock and append the row `decide` returns (event, code, detail, by, seen);
        after the commit, tell the pack's `on_change` when the row opened or closed the key."""
        key, t = _key(key), _time(now)
        con = store.connect(self.path)
        try:
            with transaction(con):
                before = self._replay(key, self._rows(con, key), t)
                row = decide(before)
                if row is None:
                    return
                event, code, detail, by, seen = row
                con.execute('INSERT INTO breaker_log (key, event, at, version, code, detail, "by", seen) '
                            "VALUES (?,?,?,?,?,?,?,?)",
                            (key, event, t.isoformat(timespec="seconds"), self.version(), code, detail, by, seen))
                after = self._replay(key, self._rows(con, key), t)
        finally:
            con.close()
        if self.on_change is not None and (before["state"] == CLOSED) != (after["state"] == CLOSED):
            try:
                self.on_change(key, before["state"], after["state"], after)
            except Exception:                             # the row is committed; the pack's hook cannot undo it
                log.warning("breaker %s: the on_change hook failed (%s -> %s); the change is recorded", key,
                            before["state"], after["state"], exc_info=True)

    def _if_open(self, key: str, now: str, decide: Callable[[dict], "tuple | None"]) -> None:
        """A row that only matters while the key is not closed: a closed key (or no file yet) writes nothing."""
        if self.state(key, now)["state"] != CLOSED:
            self._change(key, now, decide)

    def sending(self, key: str, now: str) -> None:
        """The call is about to go out: when the key is half-open it is the trial."""
        self._if_open(key, now, lambda st: ("trial", None, None, None, None) if st["state"] == HALF_OPEN else None)

    def succeeded(self, key: str, now: str) -> None:
        """The call succeeded: when it was the trial it counts toward closing the key; when the key is closed with counted
        failures listed, they are cleared. Any other success writes nothing."""
        def decide(st: dict) -> tuple | None:
            if st["trial_out"] or (st["state"] == CLOSED and st["failures"]):
                return "succeeded", None, None, None, None
            return None
        st = self.state(key, now)
        if st["state"] != CLOSED or st["failures"]:          # a closed key with nothing counted (or no file yet): nothing
            self._change(key, now, decide)

    def inconclusive(self, key: str, now: str) -> None:
        """The call ended neither way: an outstanding trial ends and the next may go."""
        self._if_open(key, now, lambda st: ("trial_ended", None, None, None, None) if st["trial_out"] else None)

    def failed(self, key: str, now: str, code: str | None = None, detail: str = "") -> None:
        """A counted failure: the `fail_max`-th in a row opens the key; an open key stays open with a new interval."""
        self._change(key, now, lambda st: ("failed", code, detail or "", None, None))

    def reset(self, key: str, by: str, seen: int | None, now: str, why: str = "") -> None:
        """Close an open key by hand. `by` must pass the pack's `authorized` hook; `seen` is the newest failure the person was
        shown (the state's `seen`): a failure after it refuses, so a reset covers only what was shown."""
        _key(key)
        if not isinstance(by, str) or not by.strip() or not self.authorized(by):
            raise Refused("flow_breaker_not_authorized", f"{by!r} may not reset a breaker (the pack's hook said no); "
                                                         "nothing was changed", {"key": key, "by": by})

        def decide(st: dict) -> tuple:
            if st["state"] == CLOSED:
                raise Refused("flow_breaker_not_open", f"{key} is not open: nothing to reset", {"key": key})
            if st["seen"] != seen:
                raise Refused("flow_breaker_changed", f"{key} failed again after what was shown: nothing was reset, look "
                                                      "again", {"key": key, "seen": seen, "now": st["seen"]})
            return "reset", None, why or "", by, seen
        self._change(key, now, decide)

    # ---- the runner's side --------------------------------------------------------------------------------------------------

    def gate(self, key_of: KeyOf, may_pass: Pass | None = None) -> Callable[[Call], Refused | None]:
        """A `Runner` gate: refuses a call whose key is open; passes a key-less call and one `may_pass` names."""
        if not callable(key_of) or (may_pass is not None and not callable(may_pass)):
            raise TypeError("key_of is (call) -> key or None; may_pass is (call) -> bool")

        def gate(call: Call) -> Refused | None:
            key = key_of(call)
            if key is None or (may_pass is not None and may_pass(call)):
                return None
            return self.refusal(key, call.now)
        return gate

    def wrap(self, run: Callable[[Call], Answer], key_of: KeyOf, failure: Callable[[Call, Answer], bool],
             may_pass: Pass | None = None) -> Callable[[Call], Answer]:
        """The pack's step `run` with the breaker around it: the trial is recorded before the call goes out; DONE is a
        success; FAILED is a failure when `failure(call, answer)` says so, else inconclusive; WAITING or UNKNOWN, or a raise,
        leave a trial out (the key stays open until a person resets it)."""
        if not all(callable(f) for f in (run, key_of, failure)) or (may_pass is not None and not callable(may_pass)):
            raise TypeError("run, key_of and failure are callables; may_pass is (call) -> bool")

        def step(call: Call) -> Answer:
            key = key_of(call)
            if key is None:
                return run(call)
            passing = may_pass is not None and may_pass(call)
            if not passing:
                self.sending(key, call.now)
            answer = run(call)
            outcome = getattr(answer, "outcome", None)
            if outcome is Outcome.FAILED and failure(call, answer):
                self.failed(key, call.now, answer.code, answer.detail)
            elif passing:
                pass
            elif outcome is Outcome.DONE:
                self.succeeded(key, call.now)
            elif outcome is Outcome.FAILED:
                self.inconclusive(key, call.now)
            return answer
        return step
