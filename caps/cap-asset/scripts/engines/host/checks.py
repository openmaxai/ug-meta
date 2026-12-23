"""What the host layer's doctor checks beyond one pack (engine v0.5.0, final design sections 6 and 8, commit 7). The base
reads no data: it only holds names, so it checks that a name a pack reads is one an installed pack declares it produces;
installing what is missing is zylos's (SKILL.md `dependencies`), never the base's.

  data          each name in host.json `processes[].data.reads` and `tasks[].data.reads`: some installed pack (this one
                included) declares it in `processes[].data.produces` or `tasks[].data.produces`; none: warn
                flow_host_data_no_producer, naming the pack, the process or task and the name.
  dependencies  each name in SKILL.md's `dependencies` is an installed component (zylos's components.json); missing: warn
                flow_host_dependency_missing (install it as the offline install guide orders them).
  runtime       a release with scripts/host-env.json (agent-flow/engine#82, runtime.py): its environment installed (ok),
                else fail with the command that installs it (the pack's command cannot run without it); installed, but the last
                post-install / post-upgrade of this release skipped steps without it (host-install.json `skipped`: the facts,
                the pack's database, the doctor): fail until `runtime` has run them.
  runner        a pack the runner takes (engine 0.5.0 or newer, install.by_runner): `agent-flow` among its dependencies; the
                runner's status (`<home>/components/agent-flow/status.json`) there, its heartbeat no older than
                RUNNER_STALE seconds, this pack not held there (the reason said), each trigger's last result, and a
                warning for a trigger more than one interval late (late_minutes > interval_minutes: busy, skipped_running,
                held, a runner gap; agent-flow/engine#114) in place of its ok line.

  cannot tell   what cannot be read is never a verdict: components.json unreadable is one warning (`installed`) and no
                data or dependency line; an installed pack whose host.json cannot be read makes each name it might produce
                a can't-tell warning, not flow_host_data_no_producer; a check that raises is one warning (`checks`).

    findings(m, host) -> [{check, level, text[, code]}]   never raises
    missing_data(m, host, comps=None) -> [{"where": "process p1" | "task t", "process": id | None, "data": name}]
                  only names that are known missing: [] when anything it would need cannot be read
    dependencies(m) -> [name]          SKILL.md's front matter `dependencies`
    installed(host) -> {name: {skill, doc, unreadable}} | None   components.json (None: it cannot be read), each with
                  its host.json when it has one (a component with no skillDir or no host.json has none)
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from . import install, runtime
from .install import by_runner
from .manifest import Manifest
from .zylos import Host

NO_PRODUCER = "flow_host_data_no_producer"
DEPENDENCY_MISSING = "flow_host_dependency_missing"
RUNNER = "agent-flow"                       # the runner's component (engines/runner)
RUNNER_STALE = 180                          # seconds: three of its scans
FAILED = ("refused", "crashed", "timeout")


def installed(host: Host) -> dict[str, dict] | None:
    path = host.home / ".zylos" / "components.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    out = {}
    for name, c in doc.items():
        raw = c.get("skillDir") if isinstance(c, dict) else None
        skill = Path(raw) if isinstance(raw, str) and raw.strip() else None     # never Path(""): that is the cwd
        hj, unreadable = None, False
        if skill is not None:
            try:
                hj = json.loads((skill / "host.json").read_text(encoding="utf-8"))
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                unreadable = True
            if hj is not None and not isinstance(hj, dict):
                hj, unreadable = None, True
        out[name] = {"skill": skill, "doc": hj, "unreadable": unreadable}
    return out


def _named(doc: dict) -> list[tuple[str, str | None, dict]]:
    out = [(f"process {p.get('id')}", p.get("id"), p.get("data") or {}) for p in doc.get("processes", []) or []
           if isinstance(p, dict)]
    out += [(f"task {t.get('name')}", None, t.get("data") or {}) for t in doc.get("tasks", []) or [] if isinstance(t, dict)]
    return [(w, pid, d) for w, pid, d in out if isinstance(d, dict)]


def produced(doc: dict) -> set[str]:
    return {n for _, _, d in _named(doc) for n in d.get("produces", []) or [] if isinstance(n, str)}


def _reads(m: Manifest, comps: dict) -> list[dict]:
    have = produced(m.doc)
    for c in comps.values():
        if c["doc"]:
            have |= produced(c["doc"])
    return [{"where": w, "process": pid, "data": n} for w, pid, d in _named(m.doc) for n in d.get("reads", []) or []
            if isinstance(n, str) and n not in have]


def _unreadable(m: Manifest, comps: dict) -> list[str]:
    return sorted(n for n, c in comps.items() if c["unreadable"] and c["skill"] != m.root)


def missing_data(m: Manifest, host: Host, comps: dict | None = None) -> list[dict]:
    comps = installed(host) if comps is None else comps
    if comps is None or _unreadable(m, comps):
        return []
    return _reads(m, comps)


def dependencies(m: Manifest) -> list[str]:
    """SKILL.md's front matter `dependencies`: a block list (`- name`) or a flow list (`[a, b]`)."""
    try:
        text = (m.root / "SKILL.md").read_text(encoding="utf-8")
    except OSError:
        return []
    parts = text.split("---\n")
    if not text.startswith("---\n") or len(parts) < 3:
        return []
    lines = parts[1].splitlines()
    for i, line in enumerate(lines):
        head = re.match(r"^dependencies:\s*(.*)$", line)
        if not head:
            continue
        rest = head.group(1).strip()
        if rest.startswith("["):
            return [x.strip().strip("'\"") for x in rest.strip("[]").split(",") if x.strip()]
        out = []
        for nxt in lines[i + 1:]:
            item = re.match(r"^\s+-\s+(.+?)\s*$", nxt)
            if not item:
                break
            out.append(item.group(1).strip("'\""))
        return out
    return []


def findings(m: Manifest, host: Host, now: datetime | None = None) -> list[dict]:
    try:
        return _findings(m, host, now or datetime.now(timezone.utc))
    except Exception as e:                                  # a doctor line, never a failed install
        return [{"check": "checks", "level": "warn", "text": f"the host's checks could not run: {type(e).__name__}: {e}"}]


def _runner_key(m: Manifest, comps: dict) -> str:
    """The component name the runner keys this pack by (components.json's, which zylos chose), else the install name."""
    root = m.root.resolve()
    for name, c in comps.items():
        if c["skill"] is not None and c["skill"].resolve() == root:
            return name
    return m.install_name


def _findings(m: Manifest, host: Host, now: datetime) -> list[dict]:
    comps = installed(host)
    out: list[dict] = []

    def put(check: str, level: str, text: str, code: str | None = None) -> None:
        out.append({"check": check, "level": level, "text": text, **({"code": code} if code else {})})

    env = runtime.status(m, host)                         # a release with scripts/host-env.json (#82)
    fix = f"python3 {m.root / 'scripts' / 'host.py'} runtime"
    left = install.skipped(m, host)
    if env is not None and env["ready"] and not left:
        put("runtime", "ok", f"this release's dependencies are installed ({env['env']})")
    elif env is not None and env["ready"]:
        put("runtime", "fail", f"this release's dependencies are installed, but the {m.install_name} {m.version} install or "
            f"upgrade did not run {', '.join(left)} without them (host-install.json `skipped`): the pack's database may be at "
            f"an older release. Run `{fix}`: it runs them")
    elif env is not None:
        put("runtime", "fail", f"this release's dependencies (uv.lock) are not installed ({env['env']}): the "
            f"pack's command cannot run. Run `{fix}`; it says why when it fails (uv not fetched, no network)"
            + (f", and then runs what the install or upgrade skipped ({', '.join(left)})" if left else ""))
    deps = dependencies(m)
    if comps is None:
        put("installed", "warn", f"{host.home / '.zylos' / 'components.json'} cannot be read: cannot tell which packs are "
            "installed, so data names and dependencies are not judged")
    else:
        blind = _unreadable(m, comps)
        for x in _reads(m, comps):
            if blind:
                put("data", "warn", f"{m.install_name}: {x['where']} reads {x['data']}: cannot tell whether {x['data']} "
                    f"is produced, the host.json of {', '.join(blind)} cannot be read")
            else:
                put("data", "warn", f"{m.install_name}: {x['where']} reads {x['data']}, and no installed pack declares "
                    "producing it (host.json data.produces): install the pack that produces it, as the offline install "
                    "guide orders them", NO_PRODUCER)
        for d in deps:
            if d not in comps:
                put("dependencies", "warn", f"{d} is in SKILL.md's dependencies and not installed: install it (zylos add, "
                    "in a terminal) as the offline install guide orders them", DEPENDENCY_MISSING)
        if deps and all(d in comps for d in deps):
            put("dependencies", "ok", f"installed: {', '.join(deps)}")
    if not by_runner(m):
        return out
    if RUNNER not in deps:
        put("runner", "warn", f"engine {m.doc.get('engine')}: the runner ({RUNNER}) runs this pack's schedule; SKILL.md's "
            f"dependencies should name {RUNNER}, so it is not uninstalled while this pack is")
    try:
        st = json.loads((host.home / "components" / RUNNER / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        put("runner", "warn", f"the runner ({RUNNER}) has written no status: it is not installed or not running, and "
            "nothing runs this pack's triggers and tasks on time (install it in a terminal: zylos add)")
        return out
    try:
        age = (now - datetime.fromisoformat(str(st.get("heartbeat")).replace("Z", "+00:00"))).total_seconds()
    except ValueError:
        age = None
    if age is None or age > RUNNER_STALE:
        put("runner", "warn", f"the runner's last heartbeat is {st.get('heartbeat')}: it is not running (pm2 "
            f"zylos-{RUNNER}); nothing runs this pack on time")
    else:
        put("runner", "ok", f"the runner's heartbeat is {st.get('heartbeat')}")
    key = _runner_key(m, comps or {})
    mine = (st.get("packs") or {}).get(key)
    if mine is None:
        put("runner", "warn", f"the runner has not taken {key} yet (it scans every minute)")
        return out
    if mine.get("held"):
        put("runner", "warn", f"the runner holds {key}: {mine['held']} (python3 "
            f"~/zylos/.claude/skills/{RUNNER}/runner.py status)", mine["held"])
    for tid, t in sorted((mine.get("triggers") or {}).items()):
        last = t.get("last") or {}
        late = _late(tid, t)
        if t.get("held") and t["held"] != mine.get("held"):  # the pack's own hold: said once, by the pack's line above
            put("runner", "warn", f"trigger {tid} is held: {t['held']}", t["held"])
        elif last.get("result") in FAILED:
            put("runner", "warn", f"trigger {tid}: its last run (planned {last.get('planned')}) {last['result']}"
                + (f" ({last['code']})" if last.get("code") else ""), last.get("code"))
        elif not late and not mine.get("held"):           # a held pack's line above says why none of it runs
            put("runner", "ok", f"trigger {tid}: next {t.get('next')}, last "
                + (f"{last['result']} at {last.get('at')}" if last else "none yet"))
        if late:
            put("runner", "warn", late)
    return out


def _late(tid: str, t: dict) -> str | None:
    """A trigger more than one interval late (the runner's status.json, agent-flow/engine#114): late_minutes above
    interval_minutes. None when it is not, or the runner wrote no such fields (an older runner)."""
    lm, iv = t.get("late_minutes"), t.get("interval_minutes")
    if not isinstance(lm, int) or not isinstance(iv, int) or isinstance(lm, bool) or lm <= iv:
        return None
    miss = t.get("missed_in_row")
    return (f"trigger {tid} is {lm} minutes late: due since {t.get('due_since')}, more than one interval "
            f"({iv} minutes)" + (f", {miss} planned time(s) in a row that can no longer run" if miss else "")
            + (f"; why: {t['why']}" if t.get("why") else "") + _reasons(t) + " (the runner's ledger.jsonl has each line)")


def _reasons(t: dict) -> str:
    """Every reason of the streak when there was more than one (status.json `reasons`, zylos0t R1 P3-3)."""
    rs = t.get("reasons")
    return f" ({', then '.join(map(str, rs))})" if isinstance(rs, list) and len(rs) > 1 else ""
