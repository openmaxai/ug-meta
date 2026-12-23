"""An approval bound to its content, as Terraform's saved plan is: what a person approves is frozen, and the write writes that.

A card a person approves before a write (`asks.asked(path, shape, plan=..., fingerprint=..., expires_minutes=...,
resend_limit=..., labels=...)`, a runner.Approval) renders, before it is first told, what it asks about with the pack's own
hook (`plan(call)`: a JSON object in the RFC 8785 subset `canonical` takes, else flow_approval_plan_bad). That is frozen
as the ask's snapshot in `flow_approvals` (flow.db 15, a new table: no column is added to an older one) with its digest
(`sha256:` + the sha256 of its JCS form), the ask's code, round and `since`, the digest of the outside state's
fingerprint (`fingerprint(call)`, optional), when it was frozen and expires, how often it was sent again. The ask and its
notice carry the snapshot; the card's body is the host layer's, made from it only (engines/host/role.py card_body).

  states    open (asked) -> approved (answered and the pack's `approves(call, answer)` says yes: the answer's id kept)
            -> used (written); declined (answered and `approves` says no), superseded (sent again with a new code),
            expired.
  approves  the pack's one rule for whether an answer approves (zylos0t R1 P1-1): the card's own answer and the answer to
            the card asked again on a write are judged by it alike. A card a write is approved_by must name it (load
            refuses one that does not). On the card a no is kept `declined` and the card's step answers as the pack
            shapes it (its gateway routes the no); on the write a no writes nothing and stops the run for a person
            (flow_approval_declined): there is no gateway at the write, and a settle retry asks again.
  waiting   each time the run moves while the card waits, the plan is rendered again; another digest supersedes the
            ask and sends it again with a new code (`fresh_since`: a new `since`, a second later than the last one
            when not later, a second more while its code was used in the run, CODE_TRIES at most:
            flow_approval_code_exhausted); an answer to the old code is refused (flow_answer_superseded). How often is
            the pack's `resend_limit` (past it flow_approval_resend_exhausted; none given: flow_approval_resend_limit_
            missing before any card). Not answered by `expires`: the run stops (flow_approval_expired).
  valid     an approval holds only when all three hold (an upgrade, a rollback): it is approved in the run's round now;
            the answer it names is the newest at its task; that answer is to its wait (the same `since`).
  writing   a write registered `approved_by=<the card's task id>` checks, before its gates and in order: (1) a valid
            approval (flow_approval_missing); (2) not expired (flow_approval_expired); (3) the plan's digest now the
            approved one (flow_approval_changed); (4) the fingerprint's digest as it was (flow_approval_stale). Any failing:
            nothing is written and an approval is asked again on the write itself (a wait of kind `approval` there, a new
            snapshot, code and card; the same resend_limit; told to and answered by the card's lane, with the card's
            name and words: it is the card). That ask supersedes the card's approval (zylos0t R2 P2-A): whatever comes of
            it (a no, a stop, an expiry) the write never falls back on the card's earlier yes, even when the content and
            the outside state come back to what it approved; a retry asks again (flow_approval_missing). Let through, the write is called with the approved snapshot
            (`Call.approved`) and the approval is used.

Which content, which outside state and how long an approval holds are the pack's; the engine keeps what was shown and
compares it. A pack that names no `plan` and no `approved_by` runs as before.

    canonical(value) -> str (RFC 8785 subset)    digest(value) -> "sha256:<hex>"    code(run, node, since) -> the ask's code
    plan_problem(plan) -> why it cannot be a snapshot | None      fresh_since(con, run, node, t) -> since | None
    issue(con, run, node, since, round, snapshot, fingerprint, expires, now, why=None, resends=0) -> row
    for_wait / latest / answered / last_answer / approve / valid / mark / supersede / superseded / resent / card_sent
    shown(con, run) -> [row without its snapshot]   every approval of a run, oldest first, as `runs show` prints them
                                                    (the snapshot may hold what is not for a log: its digest only)

    row: {id, flow, obj, day, node, since, code, round, snapshot (the value), digest, fingerprint (its digest or None),
          frozen, expires, state, why, resends, answer_id, card_sha256}

Test: tests/test_flow_approval.py.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Iterable

from . import store
from .executor import RunKey

MISSING = "flow_approval_missing"
RESEND_EXHAUSTED = "flow_approval_resend_exhausted"
RESEND_LIMIT_MISSING = "flow_approval_resend_limit_missing"
EXPIRED = "flow_approval_expired"
CHANGED = "flow_approval_changed"
STALE = "flow_approval_stale"
PLAN_BAD = "flow_approval_plan_bad"
CODE_EXHAUSTED = "flow_approval_code_exhausted"
SUPERSEDED = "flow_answer_superseded"
DECLINED = "flow_approval_declined"
OPEN, APPROVED, GONE, USED, EXPIRED_STATE = "open", "approved", "superseded", "used", "expired"
DECLINED_STATE = "declined"
CODE_LEN = 6
CODE_TRIES = 16
COLUMNS = ("id, flow, obj, day, node, since, code, round, snapshot, digest, fingerprint, frozen, expires, state, why, "
           "resends, answer_id, card_sha256")


def canonical(value: Any) -> str:
    """The canonical JSON of a value, RFC 8785 (JCS), on the subset an approval takes (final design 5): objects, arrays,
    strings, booleans, null and integers no larger than 2^53 in size. Members sorted by their names' UTF-16 code units, no
    whitespace, strings escaped as ECMAScript's JSON.stringify does. A float, NaN, an integer out of range, a set, an
    object or a key that is no string is refused (ValueError, TypeError): an amount is a whole number of its smallest unit."""
    if value is None or isinstance(value, bool):
        return json.dumps(value)
    if isinstance(value, int):
        if abs(value) > 2 ** 53:
            raise ValueError(f"{value} is larger than 2^53: not exact as an RFC 8785 number")
        return str(value)
    if isinstance(value, float):
        raise ValueError(f"{value!r} is a float: an approval's content holds whole numbers only (RFC 8785 subset)")
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(canonical(v) for v in value) + "]"
    if isinstance(value, dict):
        if not all(isinstance(k, str) for k in value):
            raise TypeError("an object's member names are strings")
        keys = sorted(value, key=lambda k: k.encode("utf-16-be"))
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + canonical(value[k]) for k in keys) + "}"
    raise TypeError(f"{type(value).__name__} is not JSON")


def digest(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def code(run: RunKey, node: str, since: str) -> str:
    """An ask's short code: lower-case base32 of a hash of the run, the node and when its wait opened (asks.code)."""
    h = hashlib.sha256("\0".join((run.flow, run.obj, run.day, node, since)).encode()).digest()
    return base64.b32encode(h).decode().lower()[:CODE_LEN]


def _row(r: tuple | None) -> dict | None:
    if r is None:
        return None
    keys = [k.strip() for k in COLUMNS.split(",")]
    d = dict(zip(keys, r))
    d["snapshot"] = json.loads(d["snapshot"])
    return d


def plan_problem(snapshot: Any) -> str | None:
    """Why a plan cannot be an approval's snapshot (flow_approval_plan_bad), or None: it must be a JSON object in the
    RFC 8785 subset `canonical` takes."""
    if not isinstance(snapshot, dict):
        return f"the plan is {type(snapshot).__name__}, not a JSON object"
    try:
        canonical(snapshot)
    except (ValueError, TypeError) as e:
        return str(e)
    return None


def issue(con: sqlite3.Connection, run: RunKey, node: str, since: str, round_: int, snapshot: Any, fingerprint: Any,
          expires: str | None, now: str, why: str | None = None, resends: int = 0) -> dict:
    """Freeze the snapshot (and the fingerprint's digest) of the ask opening at `since`, once per wait: a second issue for
    the same wait returns the one kept. The caller holds the transaction."""
    had = for_wait(con, run, node, since)
    if had is not None:
        return had
    con.execute(f"INSERT INTO flow_approvals ({COLUMNS}) VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                (run.flow, run.obj, run.day, node, since, code(run, node, since), round_, canonical(snapshot),
                 digest(snapshot), digest(fingerprint) if fingerprint is not None else None, now, expires, OPEN, why,
                 resends))
    return for_wait(con, run, node, since)


def fresh_since(con: sqlite3.Connection, run: RunKey, node: str, t: datetime) -> str | None:
    """When a new wait for an approval opens (final design 5, a new code): now in seconds, or one second after the last
    one at this task when now is not later; a second more while the code it gives was used in this run before (an
    approval's or an answer's), up to CODE_TRIES times; None past that (flow_approval_code_exhausted)."""
    last = [r[0] for r in con.execute("SELECT since FROM flow_approvals WHERE flow=? AND obj=? AND day=? AND node=? "
                                      "UNION SELECT since FROM flow_answers WHERE flow=? AND obj=? AND day=? AND node=?",
                                      (run.flow, run.obj, run.day, node) * 2)] if store.has_table(con, "flow_answers") \
        and store.has_table(con, "flow_approvals") else []
    at = t.replace(microsecond=0)
    if last:
        newest = max(datetime.fromisoformat(x) for x in last)
        if at <= newest:
            at = newest + timedelta(seconds=1)
    used = {r[0] for r in con.execute("SELECT code FROM flow_approvals WHERE flow=? AND obj=? AND day=? UNION "
                                      "SELECT code FROM flow_answers WHERE flow=? AND obj=? AND day=?",
                                      (run.flow, run.obj, run.day) * 2)} if store.has_table(con, "flow_answers") \
        and store.has_table(con, "flow_approvals") else set()
    for _ in range(CODE_TRIES):
        since = at.isoformat(timespec="seconds")
        if code(run, node, since) not in used:
            return since
        at += timedelta(seconds=1)
    return None


def for_wait(con: sqlite3.Connection, run: RunKey, node: str, since: str) -> dict | None:
    """The approval frozen for the wait opened at `since` at this task (open or approved), or None."""
    if not store.has_table(con, "flow_approvals"):
        return None
    return _row(con.execute(f"SELECT {COLUMNS} FROM flow_approvals WHERE flow=? AND obj=? AND day=? AND node=? AND since=? "
                            "AND state IN (?, ?) ORDER BY id DESC LIMIT 1",
                            (run.flow, run.obj, run.day, node, since, OPEN, APPROVED)).fetchone())


def shown(con: sqlite3.Connection, run: RunKey) -> list[dict]:
    """Every approval of the run, oldest first, without its snapshot (final design 5: `runs show` shows the digest only);
    [] on a file with no flow_approvals."""
    if not store.has_table(con, "flow_approvals"):
        return []
    rows = [_row(r) for r in con.execute(f"SELECT {COLUMNS} FROM flow_approvals WHERE flow=? AND obj=? AND day=? "
                                         "ORDER BY id", (run.flow, run.obj, run.day))]
    return [{k: v for k, v in r.items() if k not in ("snapshot", "id", "flow", "obj", "day")} for r in rows]


def latest(con: sqlite3.Connection, run: RunKey, node: str) -> dict | None:
    """The newest approval at this task in the run, whatever its state, or None."""
    if not store.has_table(con, "flow_approvals"):
        return None
    return _row(con.execute(f"SELECT {COLUMNS} FROM flow_approvals WHERE flow=? AND obj=? AND day=? AND node=? "
                            "ORDER BY id DESC LIMIT 1", (run.flow, run.obj, run.day, node)).fetchone())


def answered(con: sqlite3.Connection, run: RunKey, node: str, since: str) -> dict | None:
    """The newest answer a person gave to the wait opened at `since` at this task (flow_answers), or None."""
    if not store.has_table(con, "flow_answers"):
        return None
    r = con.execute('SELECT id, "by", data, at, code FROM flow_answers WHERE flow=? AND obj=? AND day=? AND node=? AND '
                    "since=? ORDER BY id DESC LIMIT 1", (run.flow, run.obj, run.day, node, since)).fetchone()
    return None if r is None else {"id": r[0], "by": r[1], "data": json.loads(r[2]), "at": r[3], "code": r[4]}


def last_answer(con: sqlite3.Connection, run: RunKey, node: str) -> tuple[int, str] | None:
    """(id, since) of the newest answer at this task in the run (flow_answers has no round: by id), or None."""
    if not store.has_table(con, "flow_answers"):
        return None
    r = con.execute("SELECT id, since FROM flow_answers WHERE flow=? AND obj=? AND day=? AND node=? ORDER BY id DESC LIMIT 1",
                    (run.flow, run.obj, run.day, node)).fetchone()
    return None if r is None else (r[0], r[1])


def approve(con: sqlite3.Connection, row: dict) -> dict:
    """The approval answered: `approved`, with the id of the answer that approved it (the newest to its wait)."""
    said = answered(con, RunKey(row["flow"], row["obj"], row["day"]), row["node"], row["since"])
    con.execute("UPDATE flow_approvals SET state=?, answer_id=? WHERE id=?", (APPROVED, said["id"] if said else None,
                                                                             row["id"]))
    return {**row, "state": APPROVED, "answer_id": said["id"] if said else None}


def valid(con: sqlite3.Connection, row: dict | None, round_: int) -> bool:
    """An approval holds only when all three hold (final design 5, at an upgrade or a rollback): it is `approved` in the
    run's round now; the answer it names is the newest at its task; that answer is to its wait (the same `since`). Else
    it is as if there were no snapshot: asked again, never bound."""
    if row is None or row["state"] != APPROVED or row["round"] != round_ or row["answer_id"] is None:
        return False
    last = last_answer(con, RunKey(row["flow"], row["obj"], row["day"]), row["node"])
    return last is not None and last[0] == row["answer_id"] and last[1] == row["since"]


def mark(con: sqlite3.Connection, row: dict, state: str) -> None:
    con.execute("UPDATE flow_approvals SET state=? WHERE id=?", (state, row["id"]))


def supersede(con: sqlite3.Connection, row: dict) -> None:
    mark(con, row, GONE)


def card_sent(con: sqlite3.Connection, code_: str, sha256: str) -> None:
    """The sha256 of the card body the host sent for this code (what a person read; runs show can check it)."""
    con.execute("UPDATE flow_approvals SET card_sha256=? WHERE code=? AND state IN (?, ?)", (sha256, code_, OPEN, APPROVED))


def superseded(con: sqlite3.Connection, code_: str) -> bool:
    """Whether an ask's code is one an approval was superseded under (its card is dead)."""
    if not store.has_table(con, "flow_approvals"):
        return False
    return con.execute("SELECT 1 FROM flow_approvals WHERE code=? AND state=? LIMIT 1", (code_, GONE)).fetchone() is not None


def resent(con: sqlite3.Connection, run: RunKey, nodes: Iterable[str]) -> int:
    """How many times an approval at these tasks was sent again (a row with a `why`) since it was last asked fresh."""
    nodes = list(nodes)
    if not nodes or not store.has_table(con, "flow_approvals"):
        return 0
    marks = ",".join("?" * len(nodes))
    args = (run.flow, run.obj, run.day, *nodes)
    base = con.execute(f"SELECT COALESCE(MAX(id), 0) FROM flow_approvals WHERE flow=? AND obj=? AND day=? AND node IN ({marks}) "
                       "AND why IS NULL", args).fetchone()[0]
    return con.execute(f"SELECT COUNT(*) FROM flow_approvals WHERE flow=? AND obj=? AND day=? AND node IN ({marks}) "
                       "AND why IS NOT NULL AND id>?", (*args, base)).fetchone()[0]
