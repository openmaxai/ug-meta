"""What the installed packs declare, as the runner reads it.

    packs(components_json, skip=NAME) -> [Pack]     every installed component with a host.json of agent-flow.host/1
    Pack.taken                                       engine 0.5.0 or newer: the runner runs its schedule
    Pack.triggers() -> ([Trigger], [warning])        its schedule triggers and tasks; a trigger it cannot read is a warning
                                                     and skipped (an unknown kind, a field missing, a cron line that does
                                                     not read, a timeout that is no number): the others run

A task's `expect_within` (seconds, host.json tasks[] only) is read into Trigger.expect_within; one
that is no number above 0 is a warning and not checked, the task still runs.

A trigger's id: `<process id>.<n>` (its place in the process's `triggers`), `task.<name>` for a task. A task has no `tz`
in host.json: its cron is read in the host's zone as before (None), and it catches up on its latest missed time.
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

from engines.flow import cron, schedule_fields

FORMAT = "agent-flow.host/1"
TAKES_FROM = (0, 5, 0)                    # host.json `engine` from which the runner runs a pack's schedule
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
CHECK_COMMAND = "python3 -m engines.host.check"
CHECK_HINT = f"({CHECK_COMMAND})"


def version(text: object) -> tuple[int, int, int] | None:
    m = VERSION.fullmatch(str(text))
    return None if m is None else (int(m.group(1)), int(m.group(2)), int(m.group(3)))


@dataclasses.dataclass(frozen=True)
class Trigger:
    id: str
    cron: str
    tz: object                       # an IANA name, {"verb": ...}, or None (the host's zone: a task)
    catchup: str
    timeout_minutes: float | None
    notify: tuple[str, ...]
    argv: tuple[str, ...]            # what follows the pack's command; a process's `--day` is added at its time
    process: str | None = None       # a process trigger's process id
    obj: str | None = None
    requires: tuple[str, ...] = ()   # a task's connections that must be set (host.json tasks[].requires)
    expect_within: float | None = None   # seconds a task's last done may be old before it is told (tasks[].expect_within).
                                         # None: never (no default)


@dataclasses.dataclass(frozen=True)
class Pack:
    name: str                        # components.json's key
    skill: Path
    data: Path
    doc: dict

    @property
    def install_name(self) -> str:
        return str(self.doc.get("install_name") or self.name)

    @property
    def bin(self) -> str | None:
        return (self.doc.get("cli") or {}).get("bin")

    @property
    def engine(self) -> tuple[int, int, int] | None:
        return version(self.doc.get("engine"))

    @property
    def taken(self) -> bool:
        """engine 0.5.0 or newer; a host.json with no engine (an older capability) is not taken."""
        return self.engine is not None and self.engine >= TAKES_FROM

    @property
    def settles(self) -> tuple[str, ...]:
        return tuple(r["word"] for r in self.doc.get("recipients", []) if isinstance(r, dict) and r.get("settles"))

    @property
    def scheduled(self) -> bool:
        """Whether it declares anything to run on time (tasks, or a schedule trigger)."""
        return bool(self.doc.get("tasks")) or any(t.get("kind") == "schedule" for p in self.doc.get("processes", [])
                                                  if isinstance(p, dict) for t in p.get("triggers", [])
                                                  if isinstance(t, dict))

    def triggers(self) -> tuple[list[Trigger], list[str]]:
        out, warn = [], []
        for p in self.doc.get("processes", []):
            if not isinstance(p, dict):
                continue
            for n, t in enumerate(p.get("triggers", []) or []):
                tid = f"{p.get('id')}.{n}"
                kind = t.get("kind") if isinstance(t, dict) else None
                if kind == "manual":
                    continue
                if kind != "schedule":
                    warn.append(f"{self.name}: trigger {tid} has kind {kind!r}, which this runner does not run: skipped")
                    continue
                why = schedule_fields.schedule_fields_problem(t) or _unreadable(t["cron"], t["timeout_minutes"])
                if why:
                    warn.append(f"{self.name}: trigger {tid} {why}: skipped {CHECK_HINT}")
                    continue
                out.append(Trigger(id=tid, cron=t["cron"], tz=t["tz"], catchup=t["catchup"],
                                   timeout_minutes=float(t["timeout_minutes"]),
                                   notify=_notify(t, f"{self.name}: trigger {tid}", warn),
                                   argv=("start", str(p.get("id")), t["object"]), process=str(p.get("id")),
                                   obj=t["object"]))
        for t in self.doc.get("tasks", []) or []:
            if not isinstance(t, dict) or not t.get("name") or not isinstance(t.get("run"), list):
                warn.append(f"{self.name}: a task with no name or run: skipped")
                continue
            tid = f"task.{t['name']}"
            tm = t.get("timeout_minutes")
            why = schedule_fields.string_list_problem(t, "requires") or _unreadable(t.get("cron"), tm)
            if why:
                warn.append(f"{self.name}: trigger {tid} {why}: skipped {CHECK_HINT}")
                continue
            ew = t.get("expect_within")
            why = schedule_fields.expect_within_problem(ew)
            if why:
                warn.append(f"{self.name}: trigger task.{t['name']} {why}: it runs, and how long since it was done is "
                            f"not checked ({CHECK_COMMAND} names it)")
                ew = None
            out.append(Trigger(id=tid, cron=t["cron"], tz=None, catchup="latest",
                               timeout_minutes=float(tm) if tm is not None else None,
                               notify=_notify(t, f"{self.name}: trigger {tid}", warn),
                               argv=tuple(str(x) for x in t["run"]),
                               requires=tuple(t.get("requires", [])),
                               expect_within=ew))
        return out, warn


def _notify(trigger: dict, where: str, warnings: list[str]) -> tuple[str, ...]:
    if why := schedule_fields.notify_problem(trigger):
        warnings.append(f"{where} {why} ({CHECK_COMMAND} names it)")
        return ()
    return tuple(trigger.get("notify", []))


def _unreadable(line: object, timeout: object) -> str | None:
    """Why a trigger's cron line or timeout cannot be run (one pack's typo never stops the host's
    runner), or None. A line that reads and never fires (Feb 31) is the runner's to hold (core.plan)."""
    if why := schedule_fields.cron_type_problem(line):
        return why
    try:
        cron.parse(line)
    except ValueError as e:
        return f"has a cron line {schedule_fields.value_repr(line)} {schedule_fields.cron_error(e)}"
    return schedule_fields.timeout_problem(timeout)


def packs(components: Path, skip: str = "") -> tuple[list[Pack], list[str]]:
    """The installed packs with a host.json of agent-flow.host/1; ([], [why]) when components.json cannot be read."""
    try:
        doc = json.loads(Path(components).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [], [f"{components}: cannot be read ({e})"]
    out, warn = [], []
    for name, c in sorted(doc.items()) if isinstance(doc, dict) else []:
        if name == skip or not isinstance(c, dict) or not c.get("skillDir"):
            continue
        skill = Path(c["skillDir"])
        try:
            host = json.loads((skill / "host.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue                                          # not an agent-flow pack
        except (OSError, ValueError) as e:
            warn.append(f"{name}: host.json cannot be read ({e})")
            continue
        if not isinstance(host, dict) or host.get("format") != FORMAT:
            continue
        data = Path(c.get("dataDir") or skill.parent.parent.parent / "components" / name)
        out.append(Pack(name=name, skill=skill, data=data, doc=host))
    return out, warn
