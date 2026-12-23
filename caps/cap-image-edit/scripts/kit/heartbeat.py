"""A scheduled task that did not run, told to a person (the dead-man signal).

A host's scheduler skips a late run and only logs it, so a task that
stopped running looks the same as a task with nothing to report. Two verbs
close that gap, for any skill pack and any host:

    <cli> heartbeat beat TASK                     a run finished well
    <cli> heartbeat check --expect TASK=SECONDS…  which tasks are overdue

`beat` is the last step of a task's run, after its work exited 0. `check`
reads the beats and names every watched task whose last good run is older
than its SECONDS, or that has never run for that long. It prints one
`line` (English, with the task names) for the person, or none when
nothing is overdue; posting that line to the owner is the host's job
(the host adapter posts it to the owner's channel). The expected age
lives with the host's task declaration, not here: this module knows no
schedule.

State: `<data dir>/heartbeat.json`, written whole and atomically,
`{"version": 1, "tasks": {TASK: {"first_seen", "last_ok"}}}`, UTC stamps.
A watched task `check` has never seen is recorded as first seen now and is
overdue only once SECONDS have passed since, so registering a task does
not alarm at once and a task that never starts does. A task nobody
watches is never reported. A beat file that cannot be read is a refusal
(code heartbeat_unreadable), never "nothing overdue": the check that
cannot see must not say all is well.

Not a stop signal and not a health check of the host: it says only that a
declared task did not finish well in time. If `check` itself stops
running, nothing here notices; that is the host's own health check.

Test: kit/tests/test_heartbeat.py.
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Any, Mapping

from kit import atomic, contract, dates, paths
from kit.config import config
from kit.contract import SkillPackError
from kit.messages import msg

FILE = "heartbeat.json"
VERSION = 1
TASK = re.compile(r"^[a-z0-9][a-z0-9-]*$")
MAX_SECONDS = 366 * 86400


def _path() -> Path:
    return paths.data_dir() / FILE


def _stamp(t: datetime.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s: str) -> datetime.datetime:
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=datetime.timezone.utc)


def _task(name: str) -> str:
    if not isinstance(name, str) or not TASK.match(name):
        raise SkillPackError(
            msg("heartbeat_bad_task",
                f"{name!r} is not a task name (a-z, 0-9, -)", task=str(name)),
            [f"{config().cli} heartbeat beat <task>"])
    return name


def _load(path: Path) -> dict:
    """The beat file, or an empty one when it is not there yet."""
    try:
        raw = path.read_text("utf-8")
    except FileNotFoundError:
        return {"version": VERSION, "tasks": {}}
    except OSError as e:
        raise _unreadable(path, e.strerror or str(e)) from e
    try:
        doc = json.loads(raw)
        tasks = doc["tasks"]
        if doc["version"] != VERSION or not isinstance(tasks, dict):
            raise ValueError("another version or shape")
        for name, rec in tasks.items():
            _task(name)
            for k in ("first_seen", "last_ok"):
                if k in rec:
                    _parse(rec[k])
    except (ValueError, KeyError, TypeError, SkillPackError) as e:
        raise _unreadable(path, f"{type(e).__name__}: {e}") from e
    return doc


def _unreadable(path: Path, why: str) -> SkillPackError:
    return SkillPackError(
        msg("heartbeat_unreadable",
            f"{path} cannot be read ({why}), so no one can say whether a task "
            f"ran. Nothing was changed", path=str(path), detail=why),
        [f"inspect {path}; move it aside to start the record over (every "
         f"watched task then counts as first seen now)"])


def beat(task: str, *, now: datetime.datetime | None = None) -> dict:
    """Record that `task` just finished well."""
    task = _task(task)
    path = _path()
    doc = _load(path)
    t = _stamp(now or dates.now())
    rec = doc["tasks"].setdefault(task, {"first_seen": t})
    rec["last_ok"] = t
    atomic.write_json_atomic(path, doc, indent=1)
    return {"task": task, "last_ok": t}


def check(expect: Mapping[str, int], *,
          now: datetime.datetime | None = None) -> dict[str, Any]:
    """`expect` = {task: the most seconds its last good run may be old}.
    Returns {"checked", "overdue": [{task, expect_within, age, last_ok,
    reason}], "line"}: reason `late` (it ran, not lately) or `never` (it
    has not run since first seen); age in whole seconds, from last_ok or,
    for `never`, from first seen; "line" is None when nothing is overdue."""
    for name, secs in expect.items():
        _task(name)
        if not isinstance(secs, int) or isinstance(secs, bool) \
                or not 60 <= secs <= MAX_SECONDS:
            raise SkillPackError(
                msg("heartbeat_bad_expect",
                    f"{name}: the expected age must be whole seconds from 60 "
                    f"to {MAX_SECONDS}, got {secs!r}", task=name,
                    value=str(secs)),
                [f"{config().cli} heartbeat check --expect {name}=7200"])
    t = now or dates.now()
    path = _path()
    doc = _load(path)
    armed = [n for n in expect if n not in doc["tasks"]]
    for n in armed:
        doc["tasks"][n] = {"first_seen": _stamp(t)}
    if armed:
        atomic.write_json_atomic(path, doc, indent=1)
    overdue = []
    for name in sorted(expect):
        rec = doc["tasks"][name]
        since = rec.get("last_ok") or rec["first_seen"]
        age = int((t - _parse(since)).total_seconds())
        if age > expect[name]:
            overdue.append({"task": name, "expect_within": expect[name],
                            "age": age, "last_ok": rec.get("last_ok"),
                            "reason": "late" if "last_ok" in rec else "never"})
    return {"checked": len(expect), "overdue": overdue,
            "line": _line(overdue) if overdue else None}


def _hours(secs: int) -> str:
    return f"{secs / 3600:.1f}h" if secs >= 5400 else f"{max(secs // 60, 1)}min"


def _line(overdue: list[dict]) -> str:
    parts = [f"{o['task']} {'last ran ' + _hours(o['age']) + ' ago' if o['reason'] == 'late' else 'has not run since it was first watched ' + _hours(o['age']) + ' ago'}"
             f" (expected within {_hours(o['expect_within'])})"
             for o in overdue]
    return "Heartbeat: " + "; ".join(parts)


def _expect(items: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for item in items:
        name, eq, secs = item.partition("=")
        if not eq or not secs.isdigit():
            raise SkillPackError(
                msg("heartbeat_bad_expect",
                    f"--expect wants TASK=SECONDS, got {item!r}", task=name,
                    value=item),
                [f"{config().cli} heartbeat check --expect {name or 'task'}=7200"])
        if name in out:
            raise SkillPackError(
                msg("heartbeat_bad_expect",
                    f"--expect names {name} twice", task=name, value=item),
                [f"{config().cli} heartbeat check --expect {name}=7200"])
        out[name] = int(secs)
    return out


def main(argv: list[str] | None = None) -> int:
    """`<cli> heartbeat beat TASK | check --expect TASK=SECONDS… [--json]`.
    check exits 0 whether or not a task is overdue (the document says);
    a refusal exits like any verb's."""
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    cfg = config()
    p = contract.Parser(prog=f"{cfg.cli} heartbeat",
                        description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="what", required=True, parser_class=contract.Parser)
    b = sub.add_parser("beat", help="a run of TASK finished well")
    b.add_argument("task")
    contract.add_json_arg(b)
    c = sub.add_parser("check", help="which watched tasks are overdue")
    c.add_argument("--expect", action="append", default=[], metavar="TASK=SECONDS",
                   required=True,
                   help="a watched task and the most seconds its last good run may be old")
    contract.add_json_arg(c)

    def run(argv: list[str]) -> Any:
        a = p.parse_args(argv)
        if a.what == "beat":
            return beat(a.task)
        return check(_expect(a.expect))

    return contract.run_main(run, argv, cmd=[cfg.cli, "heartbeat", *argv])
