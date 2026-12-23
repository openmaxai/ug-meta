"""A pack's day chain read and evaluated (agent-flow/engine#2, split list A3): its calendar, its checks, its plan of the day.

A day chain is the steps of one run of a day in order, each started on the evidence of the steps before it, not on a clock
minute. The pack declares it in a registry file (TSV, one row per step) and keeps one text per step (`<id>.md`: what the agent
does in it); both stay in the pack, and so does every word in them. The columns the engine reads:

  id     the step, a lower-case word, unique
  when   `daily` or `weekly:<day>` (one of `mon tue wed thu fri sat sun`, ISO 8601's week, Monday first); the old `monday`
         is kept and means `weekly:mon`
  needs  the earlier steps whose output this one reads (`,` between, `-` for none): a step that failed blocks it
  after  the earlier steps that only come first: it waits until they have finished, whatever came of them
  proof  how the step is known done: `mark` (the agent's own word, `chain done`), or the name of one of the pack's evidence
         readers: then it is done only when its mark says done and the reader finds the evidence too
  verb   the command the step runs (the pack's CLI words)

Any other column (the host task that runs the step, why it is there) is the pack's and comes back as it is.

    check_when(when) -> when, or ValueError for a word the engine does not know
    runs_on(when, day) -> whether a step with that `when` runs on `day`
    steps(path) -> the chain's rows in order, `needs` and `after` as lists
    text(folder, step) -> the step's text (`<folder>/<step>.md`)
    step_tasks(rows, tasks, folder) -> [{name, cron, prompt}]: each step as the host task that runs it
    problems(rows, readers, root=None, free=(), texts=None, verbs=None, task_names=None) -> what is wrong, [] when sound
    plan(day, marks, evidence, rows, nothing=()) -> each step with its state of the day

`plan` is pure: the run's day, its marks (`steplog.read`) and the readers' answers in (`{reader: True | False | None}`, None:
the reader cannot tell here, which is no evidence against, so the mark alone decides), one state per step out, in order:

    done        its mark says done, and its reader (if any) found the evidence, or the mark carries one of the pack's
                `nothing` codes (the step ran and had nothing to write, so its output's absence is no missing evidence)
    ready       everything it needs and comes after has finished: it starts now
    waiting     a step it needs or comes after has not finished (`flow_step_waiting`): nothing is read stale
    blocked     a step it needs failed or is blocked (`flow_step_blocked`); steps that do not read that one still run
    failed      its own mark says failed (a step proved by its mark): not tried again in this run
    not_today   the calendar skips it on the run's day; no step waits for it

A step with a reader whose evidence is missing is `ready` again at every tick, whatever its mark says: a mark never stands in
for data that is not there. The pack's rule of a root step (the old pack's first step that every other reads) is two
parameters of `problems`: `root` is that step, `free` the steps that read nothing of it.

Test: tests/test_flow_done.py (calendar), tests/test_flow_next.py (the rest).
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Iterable, Mapping

from kit.registry import read_tsv

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAILY = "daily"
WEEKLY = "weekly:"
OLD = {"monday": "weekly:mon"}
COLUMNS = ("id", "when", "needs", "after", "proof", "verb")
STATES = ("done", "ready", "waiting", "blocked", "failed", "not_today")
MARK = "mark"
NONE = ("", "-")
WORD = re.compile(r"^[a-z0-9][a-z0-9_]*$")
TEXT = ".md"


def _day(day: object) -> date:
    if isinstance(day, date):
        return day
    if isinstance(day, str):
        try:
            return date.fromisoformat(day)
        except ValueError:
            pass
    raise ValueError(f"day must be an ISO date (YYYY-MM-DD), not {day!r}")


def check_when(when: object) -> str:
    """`when` when it is `daily`, `weekly:<day>` or an old word; ValueError otherwise."""
    if isinstance(when, str):
        w = OLD.get(when, when)
        if w == DAILY or (w.startswith(WEEKLY) and w[len(WEEKLY):] in DAYS):
            return when
    raise ValueError(f"a step's when is {DAILY} or {WEEKLY}<{'|'.join(DAYS)}> (or the old monday), not {when!r}")


def runs_on(when: str, day: date | str) -> bool:
    """Whether a step whose calendar says `when` runs on `day`."""
    w, d = OLD.get(check_when(when), when), _day(day)
    return w == DAILY or DAYS.index(w[len(WEEKLY):]) == d.weekday()


def ids(cell: str) -> list[str]:
    """A `needs`/`after` cell as a list: `-` or empty is none, `,` between ids."""
    return [] if cell.strip() in NONE else [i.strip() for i in cell.split(",")]


def steps(path: str | Path) -> list[dict]:
    """The chain in the registry's order (the pack's TSV at `path`, read strictly by kit.registry), `needs`/`after` as lists."""
    return [{**r, "needs": ids(r["needs"]), "after": ids(r["after"])} for r in read_tsv(path, COLUMNS, id_col="id")]


def text(folder: str | Path, step: str) -> str:
    """What the agent does in `step`: the pack's `<folder>/<step>.md`, stripped."""
    return (Path(folder) / f"{step}{TEXT}").read_text(encoding="utf-8").strip()


def step_tasks(rows: list[dict], tasks: Iterable[Mapping], folder: str | Path) -> list[dict]:
    """The steps as the host tasks that run them, for a reader that finds a verb's task by reading prompts: [{name (the row's
    `task`), cron (that task's, from the pack's `tasks` [{name, cron}]), prompt (the step's text)}]. A step whose task is not
    in `tasks`, or whose text is not there, adds none."""
    cron = {t.get("name"): t.get("cron", "") for t in tasks}
    out = []
    for r in rows:
        try:
            out.append({"name": r["task"], "cron": cron[r["task"]], "prompt": text(folder, r["id"])})
        except (OSError, KeyError):
            continue
    return out


def readers_of(readers: Iterable[str]) -> frozenset[str]:
    """The pack's evidence reader names, checked: lower-case words, never `mark`."""
    names = frozenset(readers)
    bad = sorted(n for n in names if not isinstance(n, str) or not WORD.match(n) or n == MARK)
    if bad:
        raise ValueError(f"a reader's name is a lower-case word other than {MARK}: {bad!r}")
    return names


def problems(rows: list[dict], readers: Iterable[str], *, root: str | None = None, free: Iterable[str] = (),
             texts: str | Path | None = None, verbs: Iterable[str] | None = None,
             task_names: Iterable[str] | None = None) -> list[str]:
    """What is wrong with the chain; [] when it is sound. Each id is a lower-case word and listed once; `when` is known;
    `proof` is `mark` or one of the pack's `readers`; every `needs`/`after` names an EARLIER step (so the order is a sequence
    and nothing waits on itself or on a cycle); each step names a verb (one of `verbs` when given), a task of `task_names`
    when given, and has its text in `texts` when given. With `root`, the first step is `root` and every other step but those
    of `free` needs it."""
    names, free = readers_of(readers), frozenset(free)
    verbs = None if verbs is None else frozenset(verbs)
    tasks = None if task_names is None else frozenset(task_names)
    out: list[str] = []
    seen: list[str] = []
    for r in rows:
        i = r["id"]
        if not WORD.match(i):
            out.append(f"{i}: the id is not a lower-case word")
        try:
            check_when(r["when"])
        except ValueError:
            out.append(f"{i}: when {r['when']!r} is not {DAILY} or {WEEKLY}<day>")
        if r["proof"] != MARK and r["proof"] not in names:
            out.append(f"{i}: proof {r['proof']!r} is not {MARK} or a reader ({', '.join(sorted(names)) or 'none'})")
        for col in ("needs", "after"):
            for n in r[col]:
                if n not in seen:
                    out.append(f"{i}: {col} {n!r} is not an earlier step")
        if root is not None and i != root and i not in free and root not in r["needs"]:
            out.append(f"{i}: it does not need {root}")
        if texts is not None and not (Path(texts) / f"{i}{TEXT}").is_file():
            out.append(f"{i}: no text file {i}{TEXT}")
        if not r["verb"]:
            out.append(f"{i}: names no verb")
        elif verbs is not None and r["verb"] not in verbs:
            out.append(f"{i}: {r['verb']!r} is not a verb of the pack")
        if tasks is not None and r.get("task") not in tasks:
            out.append(f"{i}: the task {r.get('task')!r} is not one of the pack's")
        if i in seen:
            out.append(f"{i}: listed twice")
        seen.append(i)
    if root is not None and rows and rows[0]["id"] != root:
        out.append(f"the first step is not {root}")
    return out


def plan(day: date | str, marks: Mapping[str, Mapping], evidence: Mapping[str, bool | None], rows: list[dict],
         nothing: Iterable[str] = ()) -> list[dict]:
    """The run's steps with their states (module docstring): [{id, when, verb, proof, state, waits_on, code, mark_code,
    task, why}]. `waits_on` lists the steps the state names; `code` is the line's code for waiting and blocked, else None;
    `mark_code` is a failed step's own code. `task` and `why` are the row's cells when it has them."""
    d, nothing = _day(day), frozenset(nothing)
    state: dict[str, str] = {}
    out = []
    for r in rows:
        i = r["id"]
        mark = marks.get(i) or {}
        proof = None if r["proof"] == MARK else evidence.get(r["proof"])
        if not runs_on(r["when"], d):
            st, on, code = "not_today", [], None
        elif mark.get("state") == "done" and (proof is not False or mark.get("code") in nothing):
            st, on, code = "done", [], None
        elif mark.get("state") == "failed" and r["proof"] == MARK:
            st, on, code = "failed", [], None
        else:
            hard = [n for n in r["needs"] if state.get(n) == "failed"]
            blocked = [n for n in r["needs"] if state.get(n) == "blocked"]
            lacking = [n for n in r["needs"] + r["after"] if state.get(n) in ("ready", "waiting")]   # blocked/failed: finished
            if hard or blocked:
                st, on, code = "blocked", hard + blocked, "flow_step_blocked"
            elif lacking:
                st, on, code = "waiting", lacking, "flow_step_waiting"
            else:
                st, on, code = "ready", [], None
        state[i] = st
        out.append({"id": i, "when": r["when"], "verb": r["verb"], "proof": r["proof"], "state": st, "waits_on": on,
                    "code": code, "mark_code": mark.get("code") if st == "failed" else None, "task": r.get("task"),
                    "why": r.get("why")})
    return out
