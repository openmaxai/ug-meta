"""`sync`, the hourly task: the write orders that wait are applied and receipted, then the folder is looked through. In that order and
in one command, so that a look never meets a file of ours half written.

An order waits until each step of its newest document was done, skipped or held (held is for the role to decide, until it sends a new
document) or can never be done (too large). A step that failed is tried again every hour for a week, alone: the others keep what was
said of them. A step whose page or file a later step already wrote is skipped: an old order tried again never writes over a newer one.
A receipt that did not get out is written by a later run.

Nothing to do is quiet. What keeps failing for a day is told to the operator, at most once a day, by leaving with a non-zero exit."""

from __future__ import annotations

import time
from contextlib import closing
from datetime import date

from kblib import apply, changes, openmax, orders, receipts, scan, store
from kblib.core import Refusal, alone, now, stamp

DAYS = 7                    # an order older than this is not looked at again
BUDGET = 15 * 60            # seconds: no further order is begun after this, so the look has its half of the task's time
STREAK = "*sync"            # the key of the failures of this task among the roots' own (a root's name has no *)


def _writes(con) -> tuple[list[dict], list[str], bool]:
    """(what was applied, what went wrong, whether orders were left for the next hour)."""
    applied, problems, held = [], [], []
    today = now().date()
    for of, path in orders.newest().items():
        name = orders.key(*of)
        try:
            if (today - date.fromisoformat(path.stem[:10])).days > DAYS:
                continue
            doc = orders.read(path)[0]
            held.append((orders.made(doc["produced_at"]), name, doc, path))
        except Refusal as r:
            problems.append(f"{name}: {r.code}")
        except ValueError:
            problems.append(f"{name}: its file name or produced_at is not a date")
    held.sort(key=lambda x: x[:2])
    began = time.monotonic()
    for _, name, doc, path in held:
        if not apply.waiting(con, doc):
            continue
        if time.monotonic() - began > BUDGET:
            return applied, problems, True
        try:
            out = apply.apply(None, str(path), retry=True)
        except Refusal as r:
            if r.code == "busy":                                  # somebody applies by hand: next hour
                return applied, problems, True
            problems.append(f"{name}: {r.code}")
            continue
        except OSError as e:
            problems.append(f"{name}: {type(e).__name__}")
            continue
        applied.append({"request": doc["request"], "counts": out["counts"]})
        problems += [f"{name} {r['op']}: {r['code']}" for r in out["results"] if r["status"] == "failed" and r["code"] not in apply.NEVER]
    return applied, problems, False


def _hand_out() -> list[str]:
    """Every receipt that is not out yet, however the order was run and whatever cut the hand-over off."""
    problems = []
    for producer, request in receipts.waiting():
        try:
            receipts.export(request, producer=producer)
        except Refusal as r:
            if r.code != "busy":
                problems.append(f"{producer}/{request}: {r.code}")
        except OSError as e:
            problems.append(f"{producer}/{request}: the receipt was not written ({type(e).__name__})")
    return problems


def _due(con, problems: list[str], partial: bool) -> list[str]:
    """The problems to tell the operator now: they have gone on for a day, and nothing was said in the last day."""
    since = (store.failing(con, STREAK).get("all") or {}).get("since")
    row = con.execute("SELECT told FROM reminded WHERE root = ? ORDER BY rowid DESC LIMIT 1", (STREAK,)).fetchone()
    told = row[0] if row else None
    with con:
        if not problems:
            if since and not partial:
                store.add(con, "failing", (STREAK, "all", None, None, None))
                store.add(con, "reminded", (STREAK, None))
            return []
        if not since:
            store.add(con, "failing", (STREAK, "all", problems[0], "failing", stamp()))
            return []
        if not scan.day_old(since) or (told and not scan.day_old(told)):
            return []
        store.add(con, "reminded", (STREAK, stamp()))
    return problems


def _run() -> dict:
    code, words = openmax.switches()
    if code in openmax.STOPPED:                                   # a person stopped it: nothing to tell them
        return {"mode": "stopped", "why": words}
    out: dict = {"mode": "ran", "writes": {"mode": "off" if code else "applied", "orders": []}}
    problems, partial = [], False
    with closing(store.open_db()) as con:
        if code is None:
            out["writes"]["orders"], problems, partial = _writes(con)
        problems += _hand_out()
        try:
            with alone(*scan.LOCK):
                out.update(scan.scan(remind=True))
                out["files"] = changes.export()[0]
        except Refusal as r:
            if r.code == "busy":
                out["scan"], partial = "busy", True
            else:
                problems.append(f"scan: {r.code}")
        except OSError as e:
            problems.append(f"scan: {type(e).__name__}")
        out["failing"] = _due(con, problems, partial)
    return out


def sync() -> dict:
    try:
        with alone("sync.lock", "the hourly task is running"):
            return _run()
    except Refusal as r:
        if r.code != "busy":
            raise
        return {"mode": "busy"}
