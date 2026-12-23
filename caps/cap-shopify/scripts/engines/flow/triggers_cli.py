"""`triggers next` and `triggers done`: which waits have ended now and what the host runs for each, and the host's mark that
it ran one (agent-flow/engine#2, split list A8's dispatch and A9).

`triggers next` reads each trigger's event cheaply through the pack's readers and answers with the triggers to fire, each
with the steps and verbs to run (triggers.plan, triggers.expand); and with the waits that ran out, each with what to run
and who to tell. It writes nothing. The pack passes in its registry rows (`triggers.rows`), its readers (`{name: reader(args,
day_marks)}` -> None | {} | {key, files, scope, hold, detail, since}; `args` the registry cell's arguments, `day_marks` the
day chain's marks of `run` when given, else {}), and the chain's rows and text folder for `step:` items. A reader is called
once per trigger that names it; `clock` and `none` read nothing.

    next_doc(con, flow, rows, readers, run=None, steps=(), texts=None) -> the document
    render_next(doc) -> the lines the verb prints without --json

    {flow, day, now, triggers [{id, state, key, scope_of, files, hold, wait_minutes, detail, since, expires_at, deadline,
     on_expire, notify, row, run}], fire [id], expired [id], lines [{trigger, state, code, params, text}],
     summary {state: n}, warnings, warning_codes, engine}

`run` is the list to do for a fired trigger (its `run` cell) and for an expired wait (its `on_expire` cell), else None.
`day` is the run's day when `run` is given, else the UTC day of `now`. The lines:

    flow_trigger_fire     {trigger}: its event arrived; run the items listed now
    flow_trigger_held     {trigger}: the event arrived and nothing is run ({why})
    flow_trigger_expired  {trigger}: the wait has been open since {since}, past its deadline {deadline}; run the items
                          listed and tell {notify}

`triggers done` is the old pack's `triggers done TRIGGER --key KEY [--failed CODE]`, with its storage moved to flow.db
(triggers.py) and the pack's trigger list passed in. The mark is done, or failed with the code a step stopped on; either way
the same event is not listed again (a trigger with a least gap between runs is listed again once the gap has passed, which is
the evaluator's rule; an expired wait is marked under its own key, `expired:<since>`). A mark is the host's word and a record; it changes nothing outside flow.db. `done` refuses:

  flow_trigger_unknown  a trigger the pack's list does not have (`known`: the ids of the pack's trigger registry).

The document is engine-neutral (split list technical decision 4), as `chain_cli.done`'s.

    done(con, flow, trigger, key, known, failed=None, keep_days=KEEP_DAYS) -> the document
    arguments(parser) adds TRIGGER, --key KEY and --failed CODE to the pack's parser for this verb
    render(doc) -> the one line the verb prints without --json

    {flow, day, trigger, key, state: done|failed, at, code, warnings, warning_codes, engine}

`day` is the UTC day of `at` (the mark's own time); a trigger's run is not a run of a day chain, so it has no RunKey.

Test: tests/test_flow_done.py (done), tests/test_flow_next.py (next).
"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Mapping

from kit import dates
from kit.messages import coded

from . import steplog, triggers
from .chain_cli import ENGINE
from .executor import RunKey
from .refusal import Refused


def done(con: sqlite3.Connection, flow: str, trigger: str, key: str, known: Iterable[str], *, failed: str | None = None,
         keep_days: int = steplog.KEEP_DAYS) -> dict:
    """Record that the host ran `trigger` for the event `key` of `flow`; the verb's document. Raises Refused."""
    ids = sorted({steplog._text(t, "trigger id") for t in known})
    if not ids:
        raise ValueError("known is the pack's trigger ids, at least one")
    if trigger not in ids:
        raise Refused("flow_trigger_unknown", f"{trigger!r} is not a trigger ({', '.join(ids)})",
                      {"trigger": trigger, "known": ", ".join(ids)})
    mark = triggers.record(con, flow, trigger, key, "failed" if failed is not None else "done", failed, keep_days)
    doc = {"flow": flow, "day": datetime.fromisoformat(mark["at"]).date().isoformat(), "trigger": trigger, "key": key,
           **mark}
    doc.update(coded("warnings", []))
    doc["engine"] = ENGINE
    return doc


def arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument("trigger", help="the trigger's id (the evaluator's verb lists them)")
    parser.add_argument("--key", required=True, help="the event's key, as the evaluator's verb printed it")
    parser.add_argument("--failed", metavar="CODE", default=None,
                        help="a step stopped: its failure's code (the same event is not run again; the heartbeat decides)")
    return parser


def render(doc: dict) -> str:
    return f"triggers {doc['day']}: {doc['trigger']} {doc['state']}" + (f" ({doc['code']})" if doc.get("code") else "")


# ---- triggers next ---------------------------------------------------------------------------------------------------------

Reader = Callable[[list, dict], "dict | None"]


def _answer(trigger: str, found: object) -> dict | None:
    """A reader's answer, checked: None, or a dict whose key (when there) is text and whose files are a list of text."""
    if found is None:
        return None
    if not isinstance(found, dict):
        raise ValueError(f"the reader of {trigger} answered {found!r}: None or a dict")
    if found.get("key") is not None:
        steplog._text(found["key"], f"{trigger}: key")
    files = found.get("files") or []
    if not isinstance(files, list) or not all(isinstance(f, str) and f for f in files):
        raise ValueError(f"the reader of {trigger} answered files {files!r}: a list of paths")
    if found.get("hold") is not None:
        steplog._text(found["hold"], f"{trigger}: hold")
    return found


def _line(t: dict) -> dict:
    if t["state"] == "hold":
        code, params = "flow_trigger_held", {"trigger": t["id"], "why": t["hold"]}
        text = f"{t['id']}: the event arrived and nothing is run ({t['hold']})"
    elif t["state"] == "expired":
        told = ", ".join(t["notify"]) or "nobody"
        code, params = "flow_trigger_expired", {"trigger": t["id"], "since": t["since"], "deadline": t["deadline"],
                                                "notify": told}
        text = f"{t['id']}: the wait has been open since {t['since']}, past its deadline {t['deadline']}; run the items " \
               f"listed and tell {told}"
    else:
        code, params = "flow_trigger_fire", {"trigger": t["id"]}
        text = f"{t['id']}: its event arrived; run the items listed now"
    return {"trigger": t["id"], "state": t["state"], "code": code, "params": params, "text": text}


def next_doc(con: sqlite3.Connection, flow: str, rows: list[dict], readers: Mapping[str, Reader], *,
             run: RunKey | None = None, steps: list[dict] | tuple = (), texts: str | Path | None = None) -> dict:
    """Which of `flow`'s waits have ended now (module docstring); reads only. `rows` is `triggers.rows()` of the pack."""
    flow = steplog._text(flow, "flow")
    if not rows:
        raise ValueError("rows is the pack's trigger registry, at least one trigger")
    day_marks = steplog.read(con, run) if run is not None else {}
    seen: dict[str, dict | None] = {}
    for r in rows:
        word = triggers.reader_word(r)
        if word in triggers.NO_EVENT:
            continue
        if word not in readers:
            raise ValueError(f"{r['id']}: reader {word!r} is not one the pack gave ({', '.join(sorted(readers)) or 'none'})")
        seen[r["id"]] = _answer(r["id"], readers[word](triggers.reader_args(r), day_marks))
    now = dates.now()
    found = triggers.plan(rows, seen, triggers.marks(con, flow), now)
    for t in found:
        cell = t["row"]["run"] if t["state"] == "fire" else t["on_expire"] if t["state"] == "expired" else None
        t["run"] = triggers.expand(cell, t["files"], list(steps), texts) if cell is not None else None
    doc = {"flow": flow, "day": run.day if run is not None else now.astimezone(timezone.utc).date().isoformat(),
           "now": now.isoformat(timespec="seconds"), "triggers": found,
           "fire": [t["id"] for t in found if t["state"] == "fire"],
           "expired": [t["id"] for t in found if t["state"] == "expired"],
           "lines": [_line(t) for t in found if t["state"] in ("fire", "hold", "expired")],
           "summary": {k: sum(1 for t in found if t["state"] == k) for k in triggers.PLAN}}
    doc.update(coded("warnings", []))
    doc["engine"] = ENGINE
    return doc


def render_next(doc: dict) -> str:
    s = doc["summary"]
    out = [f"triggers {doc['day']}: {s['fire']} to fire, {s['expired']} expired, {s['handled']} handled, {s['hold']} held, "
           f"{s['quiet']} quiet, {s['unread']} unread, {s['clock'] + s['heartbeat']} on the heartbeat"]
    for t in doc["triggers"]:
        if t["state"] in ("fire", "expired", "hold", "handled"):
            extra = f" ({t['hold']})" if t["hold"] else ""
            out.append(f"  {t['state']:<8} {t['id']}: {t['row'].get('wait') or t['key'] or ''}{extra}".rstrip())
    out += [f"  line {line['code']}: {line['text']}" for line in doc["lines"]]
    return "\n".join(out)
