"""`chain next` and `chain done`: what a run of a day chain says to do now, and the agent's mark that it finished a step
(agent-flow/engine#2, split list A4 and A5).

`chain next` (A4) is read-only: it runs, queues and writes nothing. The host asks it at its first tick of the run's day and
again at each later tick; the agent runs each step that is `ready`, in order, as the step's text says, marks it with `chain
done` and asks again, until nothing is ready. A step that waits or is blocked is told once, as a coded line. The pack passes
in what is its own: the chain's rows (`chain.steps`), its evidence readers (`{name: reader()}` -> True | False | None; only
those a row's proof names are called, once each), the folder of the steps' texts, and an optional resume hook whose answer
(a person's answers taken in since the last tick, in the pack's shape) the document carries as it is. The engine adds no
stop, warning or data freshness of its own; a pack that shows one adds its key before printing.

    next_doc(con, run, rows, readers=None, task=None, texts=None, resume=None, nothing=()) -> the document
    next_arguments(parser) adds --task NAME to the pack's parser for this verb
    render_next(doc) -> the lines the verb prints without --json

    {flow, obj, day, weekday, task, steps [{id, when, verb, proof, state, waits_on, code, mark_code, task, why, text}],
     lines [{step, state, code, params, text}], evidence {reader: true|false|null}, resume, summary {state: n},
     warnings, warning_codes, engine}

    flow_step_waiting  a step waits for {on}: it has not finished in this run, so nothing reads it stale
    flow_step_blocked  a step cannot run: {on} failed ({why}), and it reads what that step makes

`text` is a ready step's own instruction, only for the asking host task (`task`, the row's `task` cell) or every ready step
when no task asks; None elsewhere, and everywhere when the pack gives no folder.

`chain done` (A5) is the old pack's `chain done STEP [--failed CODE] [--note CODE]`, with its storage moved to flow.db
(steplog.py) and every word of the pack passed in. A mark is the agent's word: done, or failed with the code the step stopped
on. A step whose evidence a reader checks is done only when `chain next` also finds that evidence, so a mark never stands in
for data that is not there. `done` refuses, as the old verb did:

  flow_step_unknown     a step the pack's chain does not have (`steps`: {id: when}, the pack's registry);
  flow_step_not_today   a step the calendar skips on the run's day (`chain.runs_on`);
  flow_step_run_failed  `done` for a step whose own verb recorded a run in this run that did not exit 0, or has not
                        finished (`steplog.runs`, rc not 0); that one is recorded with `failed`;
  flow_note_unknown     a note that is not one of the pack's (`notes`: the codes of a step that ran and had nothing to
                        write, which then stands without its file; the old pack had one).

`failed` and `note` are one or the other. The document is engine-neutral (split list technical decision 4): it names the
engine and its version, and carries no data freshness of the pack's tables; a pack that shows one adds its own key to the
document before it prints it.

    done(con, run, step, steps, failed=None, note=None, notes=(), keep_days=KEEP_DAYS) -> the document
    arguments(parser, notes=()) adds STEP, --failed CODE and --note CODE to the pack's parser for this verb
    render(doc) -> the one line the verb prints without --json

    {flow, obj, day, step, state: done|failed, at, code, warnings, warning_codes, engine}

Test: tests/test_flow_done.py (done), tests/test_flow_next.py (next).
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path
from typing import Callable, Iterable, Mapping

from kit.messages import coded

from . import __version__, chain, steplog
from .executor import RunKey
from .refusal import Refused

ENGINE = f"engines/flow {__version__}"


def _steps(steps: Mapping[str, str]) -> dict[str, str]:
    if not isinstance(steps, Mapping) or not steps:
        raise ValueError("steps is the pack's chain as {step id: when}, with at least one step")
    return {steplog._text(k, "step id"): chain.check_when(w) for k, w in steps.items()}


def done(con: sqlite3.Connection, run: RunKey, step: str, steps: Mapping[str, str], *, failed: str | None = None,
         note: str | None = None, notes: Iterable[str] = (), keep_days: int = steplog.KEEP_DAYS) -> dict:
    """Record `step` of `run` done (with an optional note) or failed (with its code); the verb's document. Raises Refused."""
    steplog._key(run)
    rows, notes = _steps(steps), frozenset(notes)
    if failed is not None and note is not None:
        raise ValueError("a step is failed with a code or done with a note, not both")
    if failed is not None:
        steplog._text(failed, "failed")
    if step not in rows:
        known = ", ".join(rows)
        raise Refused("flow_step_unknown", f"{step!r} is not a step of the chain ({known})", {"step": step, "known": known})
    if not chain.runs_on(rows[step], run.day):
        raise Refused("flow_step_not_today", f"{step} is not a step of {run.day}: the calendar says {rows[step]}",
                      {"step": step, "day": run.day, "when": rows[step]})
    if note is not None and note not in notes:
        known = ", ".join(sorted(notes))
        raise Refused("flow_note_unknown", f"{note!r} is not a note this chain takes ({known or 'none'})",
                      {"note": note, "known": known})
    last = None if failed is not None else steplog.runs(con, run).get(step)
    if last is not None and last["rc"] != 0:
        why = last["code"] or "unfinished"
        raise Refused("flow_step_run_failed", f"{step} is not done: its last run in this run did not exit 0 ({why})",
                      {"step": step, "why": why})
    mark = steplog.record(con, run, step, "failed" if failed is not None else "done", failed if failed is not None else note,
                          keep_days)
    doc = {"flow": run.flow, "obj": run.obj, "day": run.day, "step": step, **mark}
    doc.update(coded("warnings", []))
    doc["engine"] = ENGINE
    return doc


def arguments(parser: argparse.ArgumentParser, notes: Iterable[str] = ()) -> argparse.ArgumentParser:
    """STEP, then --failed CODE or --note CODE (one of `notes`; with none, every --note is refused by the parser)."""
    parser.add_argument("step", help="the step's id (the chain's next verb lists them)")
    one = parser.add_mutually_exclusive_group()
    one.add_argument("--failed", metavar="CODE", default=None,
                     help="the step stopped: its failure's code (a failed step is not tried again in this run)")
    notes = sorted(frozenset(notes))
    one.add_argument("--note", metavar="CODE", choices=notes, default=None,
                     help=f"the step ran and had nothing to write: one of {', '.join(notes) or '(none)'}")
    return parser


def render(doc: dict) -> str:
    return f"chain {doc['day']}: {doc['step']} {doc['state']}" + (f" ({doc['code']})" if doc.get("code") else "")


# ---- chain next (A4) ------------------------------------------------------------------------------------------------------

def _evidence(rows: list[dict], readers: Mapping[str, Callable[[], bool | None]]) -> dict[str, bool | None]:
    names = chain.readers_of(readers)
    out: dict[str, bool | None] = {}
    for r in rows:
        name = r["proof"]
        if name == chain.MARK or name in out:
            continue
        if name not in names:
            known = ", ".join(sorted(names)) or "none"
            raise ValueError(f"step {r['id']}: proof {name!r} is no reader the pack gave ({known})")
        found = readers[name]()
        if found is not None and not isinstance(found, bool):
            raise ValueError(f"reader {name} answered {found!r}: a reader answers True, False or None")
        out[name] = found
    return out


def _line(step: dict, marks: Mapping[str, Mapping]) -> dict:
    """The coded line of a waiting or blocked step."""
    on = ", ".join(step["waits_on"])
    if step["state"] == "blocked":
        failed = next((n for n in step["waits_on"] if (marks.get(n) or {}).get("state") == "failed"), step["waits_on"][0])
        why = (marks.get(failed) or {}).get("code") or "unknown"
        params = {"step": step["id"], "on": on, "why": why}
        text = f"{step['id']} cannot run: {on} failed ({why}), and it reads what that step makes"
    else:
        params = {"step": step["id"], "on": on}
        text = f"{step['id']} waits for {on}: it has not finished in this run, so nothing reads it stale"
    return {"step": step["id"], "state": step["state"], "code": step["code"], "params": params, "text": text}


def next_doc(con: sqlite3.Connection, run: RunKey, rows: list[dict],
             readers: Mapping[str, Callable[[], bool | None]] | None = None, *, task: str | None = None,
             texts: str | Path | None = None, resume: Callable[[], object] | None = None,
             nothing: Iterable[str] = ()) -> dict:
    """The run's plan now (module docstring); reads only. `rows` is `chain.steps()` of the pack's registry."""
    steplog._key(run)
    if not rows:
        raise ValueError("rows is the pack's chain, at least one step")
    if task is not None:
        steplog._text(task, "task")
    marks = steplog.read(con, run)
    evidence = _evidence(rows, readers or {})
    steps = chain.plan(run.day, marks, evidence, rows, nothing)
    for s in steps:
        s["text"] = chain.text(texts, s["id"]) if (texts is not None and s["state"] == "ready"
                                                   and (task is None or s["task"] == task)) else None
    day = chain._day(run.day)
    doc = {"flow": run.flow, "obj": run.obj, "day": day.isoformat(), "weekday": day.strftime("%A"), "task": task,
           "steps": steps, "lines": [_line(s, marks) for s in steps if s["state"] in ("waiting", "blocked")],
           "evidence": evidence, "resume": resume() if resume is not None else None,
           "summary": {k: sum(1 for s in steps if s["state"] == k) for k in chain.STATES}}
    doc.update(coded("warnings", []))
    doc["engine"] = ENGINE
    return doc


def next_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument("--task", default=None,
                        help="the host task that is asking: only a ready step of this task carries its text (default: every "
                             "ready step)")
    return parser


def render_next(doc: dict) -> str:
    s = doc["summary"]
    out = [f"chain {doc['day']} ({doc['weekday']}): {s['done']} done, {s['ready']} ready, {s['waiting']} waiting, "
           f"{s['blocked']} blocked, {s['failed']} failed, {s['not_today']} not today"]
    for st in doc["steps"]:
        on = f" (on {', '.join(st['waits_on'])})" if st["waits_on"] else ""
        out.append(f"  {st['state']:<9} {st['id']}: {st['verb']}{on}")
    out += [f"  line {line['code']}: {line['text']}" for line in doc["lines"]]
    return "\n".join(out)
