"""`schedule next`: when each of a pack's host tasks runs next, and whether it ran today where something stored says so
(agent-flow/engine#2, split list A6).

Read-only: it schedules, runs and writes nothing. The host's scheduler runs the tasks; this reads their cron lines
(`cron.next_run`) and answers soonest first. The pack passes in what is its own: its task list (`tasks(path)` reads it from
the pack's manifest, a JSON object whose `tasks` are `{name, cron, ...}`; the cadence is the pack's, the engine has none), an
optional `ran_evidence(task)` hook (the pack's own proof that a task ran, e.g. the newest day its first step stored data;
`{what, day}` or None), and optionally the path of the kit's heartbeat file, which is the default proof for a task the hook
does not answer for.

    tasks(path) -> [{name, cron}] of the manifest's task list (every other key of a task is the host's)
    beats(path) -> {task: last good run} of the kit's heartbeat file
    next_doc(task_list, ran_evidence=None, beats_path=None, manifest=None, tz=None, day=None) -> the document
    render_next(doc) -> the lines the verb prints without --json

    {now, zone, day, manifest, tasks [{name, cron, next_at, in_minutes, stored {what, day, at?} | None, ran_today}],
     lines [{task, code, params, text}], warnings, warning_codes, engine}

`next_at` is the next instant the line fires in `tz` (None: the host's zone, the one the scheduler reads its lines in; `zone`
is that zone's offset now), `in_minutes` the whole minutes until then. `day` is the day `ran_today` is about: the pack's
(`day`), else the UTC day of `now`. `ran_today` is shown only where something stored says so, never from the scheduler's own
task state: the pack's hook first, then the heartbeat's last good run (`stored.what` = `heartbeat`, `at` its UTC stamp). A
task neither answers for has `stored: null` and `ran_today: null`, which is "not read", not "did not run".

The heartbeat file is the kit's (`kit.heartbeat`, `<data dir>/heartbeat.json`, version 1: `{"tasks": {TASK: {"first_seen",
"last_ok"}}}`). It is read here, never written: `kit.heartbeat` is the kit's `host` pack, outside what engines/flow may import,
and its `check` arms a task it has not seen (a write). A file that is not there is no beat yet. A file that cannot be read
leaves every task it would have answered for at null and says so once:

    flow_heartbeat_unreadable  the heartbeat file {path} cannot be read ({why}): no task's run is read from it

The document is engine-neutral (split list technical decision 4): it names the engine and its version and carries no data
freshness of the pack's tables; a pack that shows one adds its own key before printing.

Test: tests/test_flow_schedule.py.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Callable, Mapping

from kit import dates
from kit.messages import coded

from . import cron, steplog
from .chain_cli import ENGINE

BEAT_VERSION = 1
Evidence = Callable[[str], "dict | None"]


def _task(t: object, where: str) -> dict:
    if not isinstance(t, Mapping):
        raise ValueError(f"{where}: a task is an object with a name and a cron line, not {t!r}")
    name = steplog._text(t.get("name"), f"{where}: name")
    line = steplog._text(t.get("cron"), f"{name}: cron")
    try:
        cron.parse(line)
    except ValueError as e:
        raise ValueError(f"{name}: {e}") from None
    return {"name": name, "cron": line}


def _checked(items: object, where: str) -> list[dict]:
    if not isinstance(items, list) or not items:
        raise ValueError(f"{where}: the task list is a list of at least one task")
    out = [_task(t, where) for t in items]
    names = [t["name"] for t in out]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise ValueError(f"{where}: a task is listed twice ({', '.join(twice)})")
    return out


def tasks(path: str | Path) -> list[dict]:
    """The `tasks` of the pack's manifest at `path`, each {name, cron}; ValueError for a list that does not read."""
    path = Path(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"{path}: the manifest does not read ({e})") from None
    if not isinstance(doc, dict):
        raise ValueError(f"{path}: the manifest is a JSON object")
    return _checked(doc.get("tasks"), str(path))


def _stamp(s: object) -> datetime:
    return datetime.strptime(steplog._text(s, "a heartbeat stamp"), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def beats(path: str | Path) -> dict[str, str]:
    """{task: last good run, UTC stamp} of the kit's heartbeat file, {} when it is not there; ValueError when it cannot be
    read (another version or shape, a stamp that does not parse, an OSError)."""
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise ValueError(e.strerror or str(e)) from None
    try:
        doc = json.loads(raw)
        if not isinstance(doc, dict) or doc.get("version") != BEAT_VERSION or not isinstance(doc.get("tasks"), dict):
            raise ValueError(f"not version {BEAT_VERSION} with a task table")
        out = {}
        for name, rec in doc["tasks"].items():
            if not isinstance(rec, dict):
                raise ValueError(f"{name}: not an object")
            for k in ("first_seen", "last_ok"):
                if k in rec:
                    _stamp(rec[k])
            if "last_ok" in rec:
                out[name] = rec["last_ok"]
        return out
    except (ValueError, TypeError) as e:
        raise ValueError(f"{type(e).__name__}: {e}") from None


def _answer(task: str, found: object) -> dict | None:
    """The hook's answer, checked: None, or {what, day, ...} with a text `what` and an ISO `day`."""
    if found is None:
        return None
    if not isinstance(found, dict):
        raise ValueError(f"ran_evidence of {task} answered {found!r}: None or a dict")
    steplog._text(found.get("what"), f"{task}: what")
    try:
        found = {**found, "day": date.fromisoformat(steplog._text(found.get("day"), f"{task}: day")).isoformat()}
    except ValueError as e:
        raise ValueError(f"ran_evidence of {task} answered day {found.get('day')!r}: {e}") from None
    return found


def next_doc(task_list: list[dict], ran_evidence: Evidence | None = None, *, beats_path: str | Path | None = None,
             manifest: str | None = None, tz: tzinfo | None = None, day: str | None = None) -> dict:
    """When each task runs next and whether it ran today (module docstring); reads only."""
    rows = _checked(task_list, "tasks")
    if manifest is not None:
        steplog._text(manifest, "manifest")
    now = dates.now()
    today = steplog._day(day) if day is not None else now.astimezone(timezone.utc).date().isoformat()
    lines = []
    seen: dict[str, str] | None = None
    if beats_path is not None:
        try:
            seen = beats(beats_path)
        except ValueError as e:
            lines.append({"task": None, "code": "flow_heartbeat_unreadable", "params": {"path": str(beats_path),
                          "why": str(e)}, "text": f"the heartbeat file {beats_path} cannot be read ({e}): no task's run "
                                              f"is read from it"})
    out = []
    for t in rows:
        nxt = cron.next_run(t["cron"], now, tz)
        st = _answer(t["name"], ran_evidence(t["name"])) if ran_evidence is not None else None
        if st is None and seen and t["name"] in seen:
            at = _stamp(seen[t["name"]])
            st = {"what": "heartbeat", "day": at.date().isoformat(), "at": seen[t["name"]]}
        out.append({"name": t["name"], "cron": t["cron"], "next_at": nxt.isoformat(timespec="minutes"),
                    "in_minutes": int((nxt - now) / timedelta(minutes=1)), "stored": st,
                    "ran_today": None if st is None else st["day"] == today, "_at": nxt})
    out.sort(key=lambda t: (t["_at"], t["name"]))
    for t in out:
        del t["_at"]
    local = now.astimezone(tz) if tz is not None else now.astimezone()
    doc = {"now": now.isoformat(timespec="minutes"), "zone": local.strftime("%z"), "day": today, "manifest": manifest,
           "tasks": out, "lines": lines}
    doc.update(coded("warnings", []))
    doc["engine"] = ENGINE
    return doc


def render_next(doc: dict) -> str:
    out = [f"{doc['now']} (zone {doc['zone']}; today is {doc['day']})"]
    for t in doc["tasks"]:
        seen = "" if t["ran_today"] is None else \
            f"; ran today: {'yes' if t['ran_today'] else 'no'} ({t['stored']['what']} {t['stored']['day']})"
        out.append(f"  {t['name']}: next {t['next_at']} (in {t['in_minutes']} min){seen}")
    out += [f"  line {line['code']}: {line['text']}" for line in doc["lines"]]
    return "\n".join(out)
