"""What the host layer's doctor checks beyond one pack (engine v0.5.0, final design sections 6 and 8, commit 7). The base
reads no data: it only holds names, so it checks that a name a pack reads is one an installed pack declares it produces;
installing what is missing is zylos's (SKILL.md `dependencies`), never the base's.

  data          each name in host.json `processes[].data.reads` and `tasks[].data.reads`: some installed pack (this one
                included) declares it in `processes[].data.produces` or `tasks[].data.produces`; none: warn
                flow_host_data_no_producer, naming the pack, the process or task and the name.
  dependencies  each name in SKILL.md's `dependencies` is an installed component (zylos's components.json); missing: warn
                flow_host_dependency_missing (install it as the offline install guide orders them).
  files         this install's files against the manifest zylos wrote when it installed or upgraded it
                (`<skill>/.zylos/manifest.json`, `{"files": {<path>: <sha256>}, "generated_at"}`, zylos-core
                cli/lib/manifest.js; compared as its `detectChanges` does, `__pycache__/` and `*.pyc` left out;
                agent-flow/engine#122 gap 4): each kind found a warning listing the first FILES_SHOWN paths, the count
                whole: flow_host_files_changed, flow_host_files_extra (not recorded), flow_host_files_missing. All
                there and the same: ok. A manifest that cannot be read or is in another format: a "cannot verify"
                warning with why. No manifest: info when zylos does not list this install (installed outside zylos: a
                local copy, a test; or components.json cannot be read), a "cannot verify" warning when it does. It
                compares with what zylos installed (zylos upgrade keeps local edits); against the released artifact,
                rebuild the same tag (`python3 -m engines.release build ... --tgz`, the same bytes) and compare.
                MANIFEST.sha256 still covers only the runtime copies in scripts/ (engines/release/bundle.py).
                Not compared during post-upgrade (the hook's `checks`, and the pack's doctor it runs, told by HOOK_ENV):
                zylos-core's upgrade runs the post-upgrade hook (step 7) before it commits the new manifest (step 9,
                last so a failed step 8 rolls back cleanly), so the manifest on disk still lists the previous release
                and every upgrade would read as changed / extra / missing files. One info line says so; host.py doctor
                after the upgrade compares, and so does `host.py runtime` resuming that hook's skipped steps (install.resume: the
                upgrade is over). post-install is compared: zylos add saves the manifest before its hooks.
  runtime       a release with scripts/host-env.json (agent-flow/engine#82, runtime.py): its environment installed (ok),
                else fail with the command that installs it (the pack's command cannot run without it); installed, but the last
                post-install / post-upgrade of this release skipped steps without it (host-install.json `skipped`: the facts,
                the pack's database, the doctor): fail until `runtime` has run them.
  runner        a pack the runner takes (engine 0.5.0 or newer, install.by_runner): `agent-flow` among its dependencies; the
                runner's status (`<home>/components/agent-flow/status.json`) there, its last good scan (`scanned`, what
                `watch` judges; agent-flow/engine#122) no older than RUNNER_STALE seconds (an older runner with no
                `scanned`: its heartbeat), this pack not held there (the reason said), each trigger's last result, and a
                warning for a trigger more than one interval late (late_minutes > interval_minutes: busy, skipped_running,
                held, a runner gap; agent-flow/engine#114) in place of its ok line, and one for a trigger the runner
                marks `overdue` (not done within host.json's tasks[].expect_within, code runner_expect_within;
                agent-flow/engine#122), also in place of its ok line; a warning when the runner had paused this pack and
                can no longer read its paused.json, so it runs again (`paused_unreadable`, #122); a warning when the
                runner's status says the scheduler task agent-flow.watch is missing or paused (`watch_task`, #122:
                runner_watch_task_missing / runner_watch_task_paused).

  feedback      (agent-flow/engine#96) a pack whose skill-pack.toml names a `[feedback] inbox`: the host's feedback token
                set (ok), not set (info flow_host_feedback_no_token), the inbox on another GitLab than the token's issuer
                (warn flow_host_feedback_wrong_host), its recorded expiry EXPIRY_WARN (30) days off or nearer, or past
                (warn flow_host_feedback_token_expiring); skill-pack.toml or the token file unreadable: a warning.

  cannot tell   what cannot be read is never a verdict: components.json unreadable is one warning (`installed`) and no
                data or dependency line; an installed pack whose host.json cannot be read makes each name it might produce
                a can't-tell warning, not flow_host_data_no_producer; a check that raises is one warning (`checks`).

    findings(m, host, now=None, event=None) -> [{check, level, text[, code]}]   never raises; event: the hook running
                  it ("post-install" / "post-upgrade"), or HOOK_ENV for the pack's doctor that hook runs
    files(m, comps, event=None) -> [(check, level, text[, code])]     the `files` check alone (comps: installed(host))
    missing_data(m, host, comps=None) -> [{"where": "process p1" | "task t", "process": id | None, "data": name}]
                  only names that are known missing: [] when anything it would need cannot be read
    dependencies(m) -> [name]          SKILL.md's front matter `dependencies`
    installed(host) -> {name: {skill, doc, unreadable}} | None   components.json (None: it cannot be read), each with
                  its host.json when it has one (a component with no skillDir or no host.json has none)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from . import feedback, install, runtime
from .install import by_runner
from .manifest import Manifest
from .zylos import Host

NO_PRODUCER = "flow_host_data_no_producer"
DEPENDENCY_MISSING = "flow_host_dependency_missing"
RUNNER = "agent-flow"                       # the runner's component (engines/runner)
RUNNER_STALE = 180                          # seconds: three of its scans
FAILED = ("refused", "crashed", "timeout")
FILES_CHANGED = "flow_host_files_changed"
FILES_EXTRA = "flow_host_files_extra"
FILES_MISSING = "flow_host_files_missing"
FILES_SHOWN = 20                            # paths listed per kind, the count always whole (as upgrade_hold.SHOWN, install.TAIL)
FILES_IGNORED_DIRS = ("__pycache__",)       # what Python writes as the pack runs: never in a release, never a change
FILES_IGNORED_SUFFIX = ".pyc"
ZYLOS_MANIFEST = Path(".zylos") / "manifest.json"
UPGRADE = "post-upgrade"                    # the hook event whose files are not compared (zylos saves its manifest after it)
HOOK_ENV = "AGENT_FLOW_HOST_HOOK"           # set to the event for the pack's doctor the hook runs (install.doctor)
ZYLOS_SKIP = (".git", ".zylos", "node_modules", ".backup")   # zylos-core cli/lib/manifest.js collectFiles' exclude
SHA256 = re.compile(r"[0-9a-f]{64}")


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


def findings(m: Manifest, host: Host, now: datetime | None = None, event: str | None = None) -> list[dict]:
    try:
        return _findings(m, host, now or datetime.now(timezone.utc), event)
    except Exception as e:                                  # a doctor line, never a failed install
        return [{"check": "checks", "level": "warn", "text": f"the host's checks could not run: {type(e).__name__}: {e}"}]


def _runner_key(m: Manifest, comps: dict) -> str:
    """The component name the runner keys this pack by (components.json's, which zylos chose), else the install name."""
    root = m.root.resolve()
    for name, c in comps.items():
        if c["skill"] is not None and c["skill"].resolve() == root:
            return name
    return m.install_name


def _findings(m: Manifest, host: Host, now: datetime, event: str | None = None) -> list[dict]:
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
    for f in files(m, comps, event):
        put(*f)
    for f in feedback_token(m, host, now):
        put(*f)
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
    by = "scanned" if "scanned" in st else "heartbeat"     # #122 (0T R2 P3-R2-2): the last good scan, as watch judges it;
    try:                                                  # an older runner writes no `scanned`: its heartbeat
        age = (now - datetime.fromisoformat(str(st.get(by)).replace("Z", "+00:00"))).total_seconds()
    except ValueError:
        age = None
    if by == "scanned" and (age is None or age > RUNNER_STALE):
        put("runner", "warn", f"the runner's last good scan is {st.get('scanned')} (heartbeat {st.get('heartbeat')}): its "
            f"scans fail, or it is not running (pm2 zylos-{RUNNER}; runner.py status names the scan's warning); nothing "
            "runs this pack on time")
    elif age is None or age > RUNNER_STALE:
        put("runner", "warn", f"the runner's last heartbeat is {st.get('heartbeat')}: it is not running (pm2 "
            f"zylos-{RUNNER}); nothing runs this pack on time")
    else:
        put("runner", "ok", f"the runner's {'last good scan' if by == 'scanned' else 'heartbeat'} is {st.get(by)}")
    if st.get("watch_task") in ("missing", "paused"):     # #122 (0T R1 P3-1): the watch that tells the runner stopped
        put("runner", "warn", f"the scheduler task {RUNNER}.watch is {st['watch_task']}: nobody is told when the runner "
            f"stops (runner_down). In a terminal: python3 ~/zylos/.claude/skills/{RUNNER}/runner.py watch --register "
            "(it adds the task, or resumes a paused one)", f"runner_watch_task_{st['watch_task']}")
    key = _runner_key(m, comps or {})
    mine = (st.get("packs") or {}).get(key)
    if mine is None:
        put("runner", "warn", f"the runner has not taken {key} yet (it scans every minute)")
        return out
    if mine.get("held"):
        put("runner", "warn", f"the runner holds {key}: {mine['held']} (python3 "
            f"~/zylos/.claude/skills/{RUNNER}/runner.py status)", mine["held"])
    if mine.get("paused_unreadable"):                     # #122: the pause it had is not read, so it runs again
        put("runner", "warn", f"{key} was paused, but the runner cannot read its paused.json, so {key} runs again: "
            f"{mine['paused_unreadable']} (fix or remove ~/zylos/components/{RUNNER}/paused.json, then pause it again)",
            "runner_paused_unreadable")
    for tid, t in sorted((mine.get("triggers") or {}).items()):
        last = t.get("last") or {}
        late = _late(tid, t)
        if t.get("held") and t["held"] != mine.get("held"):  # the pack's own hold: said once, by the pack's line above
            put("runner", "warn", f"trigger {tid} is held: {t['held']}", t["held"])
        elif last.get("result") in FAILED:
            put("runner", "warn", f"trigger {tid}: its last run (planned {last.get('planned')}) {last['result']}"
                + (f" ({last['code']})" if last.get("code") else ""), last.get("code"))
        elif not late and t.get("overdue") is not True and not mine.get("held"):   # a held pack's line above says
            put("runner", "ok", f"trigger {tid}: next {t.get('next')}, last "     # why none of it runs
                + (f"{last['result']} at {last.get('at')}" if last else "none yet"))
        if late:
            put("runner", "warn", late)
        if t.get("overdue") is True:                      # #122: not done within host.json's expect_within
            put("runner", "warn", _overdue(tid, t), "runner_expect_within")
    return out


def feedback_token(m: Manifest, host: Host, now: datetime) -> list[tuple]:
    """The `feedback` check (agent-flow/engine#96), for a pack whose skill-pack.toml names a `[feedback] inbox`: the host's
    feedback token set (ok, its issuer and recorded expiry), not set (info: `host.py feedback` answers
    flow_host_feedback_no_token and the pack keeps what it would send), the inbox on another GitLab than the one that
    issued the token (warn flow_host_feedback_wrong_host: nothing is sent), its recorded expiry feedback.EXPIRY_WARN
    days off or nearer, or past (warn flow_host_feedback_token_expiring: rotate it before then, GitLab removes an expired
    token's bot user). skill-pack.toml or the token file that cannot be read: one warning, and the doctor goes on."""
    try:
        target = feedback.inbox(m)
        if target is None:
            return []
        st = feedback.token_status(host, now.date())
    except ValueError as e:
        return [("feedback", "warn", str(e))]
    fix = f"python3 {m.root / 'scripts' / 'host.py'} feedback-token set --stdin --expires YYYY-MM-DD"
    if not st["set"]:
        return [("feedback", "info", f"no feedback token is set on this host: feedback is kept by the pack, not sent ({fix})",
                 feedback.NO_TOKEN)]
    out = []
    if target.base != st["host"]:
        out.append(("feedback", "warn", f"[feedback] inbox is on {target.base}, and the feedback token was issued by "
                    f"{st['host']}: nothing is sent there (fix the inbox, or set that GitLab's token with --host)",
                    feedback.WRONG_HOST))
    left = st["days_left"]
    if left is not None and left <= feedback.EXPIRY_WARN:
        out.append(("feedback", "warn", f"the feedback token expires {st['expires']} "
                    + (f"({left} days from now)" if left >= 0 else "(already expired)")
                    + f": have a new one issued and set it ({fix})", feedback.EXPIRING))
    return out or [("feedback", "ok", f"a feedback token of {st['host']} is set"
                    + (f", expires {st['expires']}" if st["expires"] else ", no expiry recorded (--expires records it)"))]


def _zylos_files(root: Path, rel: str = "") -> dict[str, str | None]:
    """The files under `root` as zylos-core's manifest takes them (cli/lib/manifest.js `collectFiles`: regular files only,
    no symbolic link, every entry named .git, .zylos, node_modules or .backup skipped at any depth), each with its sha256
    (None: it cannot be read), less what Python writes as it runs (`_ignored`)."""
    out: dict[str, str | None] = {}
    with os.scandir(root / rel if rel else root) as it:
        entries = sorted(it, key=lambda e: e.name)
    for e in entries:
        if e.name in ZYLOS_SKIP:
            continue
        path = f"{rel}/{e.name}" if rel else e.name
        if e.is_dir(follow_symlinks=False):
            out.update(_zylos_files(root, path))
        elif e.is_file(follow_symlinks=False) and not _ignored(path):
            try:
                out[path] = hashlib.sha256(Path(e.path).read_bytes()).hexdigest()
            except OSError:
                out[path] = None
    return out


def _ignored(path: str) -> bool:
    parts = path.split("/")
    return parts[-1].endswith(FILES_IGNORED_SUFFIX) or any(p in FILES_IGNORED_DIRS for p in parts[:-1])


def _listed(m: Manifest, comps: dict | None) -> bool:
    root = m.root.resolve()
    return any(c["skill"] is not None and c["skill"].resolve() == root for c in (comps or {}).values())


def _shown(paths: list[str]) -> str:
    """The first FILES_SHOWN paths, each printable as UTF-8: a name that is not UTF-8 (os.fsdecode's lone surrogates)
    is shown escaped (\\udcff), so json.dumps(ensure_ascii=False) and print do not raise (engine!177 R1)."""
    more = len(paths) - FILES_SHOWN
    shown = (p.encode("utf-8", "backslashreplace").decode("utf-8") for p in paths[:FILES_SHOWN])
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def files(m: Manifest, comps: dict | None, event: str | None = None) -> list[tuple]:
    """The `files` check (agent-flow/engine#122 gap 4): this install's files against the manifest zylos wrote when it
    installed or upgraded it (`<skill>/.zylos/manifest.json`, `{"files": {<path>: <sha256>}, "generated_at"}`, as
    zylos-core's `detectChanges` compares them), `__pycache__/` and `*.pyc` left out. [(check, level, text[, code])].
    event "post-upgrade" (the hook, or the pack's doctor it runs: HOOK_ENV): one info line, nothing compared."""
    path = m.root / ZYLOS_MANIFEST
    if event == UPGRADE:                                  # engine!177 R1 P2: zylos commits this release's manifest last
        return [("files", "info", f"not compared during post-upgrade: zylos writes {path} for this release only after "
                 "this hook (zylos-core upgrade.js: the post-upgrade hook is step 7, the baseline commit step 9), so it "
                 f"still lists the previous release's files; run python3 {m.root / 'scripts' / 'host.py'} doctor once "
                 "the upgrade has finished")]
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        if _listed(m, comps):
            return [("files", "warn", f"cannot verify this install's files: zylos lists {m.install_name} as installed, "
                     f"and {path} is not there (zylos could not save it at install or upgrade, or it was removed); "
                     "nothing to compare its files with")]
        if comps is None:                                 # the `installed` warning says components.json cannot be read
            return [("files", "info", f"{path} is not there, and components.json cannot be read: cannot tell whether "
                     f"zylos installed {m.install_name}; nothing to compare its files with")]
        return [("files", "info", f"{path} is not there: {m.install_name} was not installed by zylos add / upgrade "
                 "(a local copy, a test), so there is nothing to compare its files with")]
    except OSError as e:
        return [("files", "warn", f"cannot verify this install's files: {path} cannot be read ({type(e).__name__}: {e})")]
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as e:
        return [("files", "warn", f"cannot verify this install's files: {path} is not UTF-8 JSON ({type(e).__name__}: "
                 f"{e})")]
    saved = doc.get("files") if isinstance(doc, dict) else None
    bad = ("it is not an object with `files`" if not isinstance(saved, dict) else
           next((f"`files` maps {k!r} to {v!r}, not a sha256" for k, v in saved.items()
                 if not isinstance(v, str) or not SHA256.fullmatch(v)), None))
    if bad:
        return [("files", "warn", f"cannot verify this install's files: {path} is not in a format this host layer knows "
                 f"({bad}; zylos-core's is {{\"files\": {{<path>: <sha256>}}, \"generated_at\": ...}})")]
    saved = {k: v for k, v in saved.items() if not _ignored(k)}
    try:
        now = _zylos_files(m.root)
    except OSError as e:
        return [("files", "warn", f"cannot verify this install's files: {m.root} cannot be walked ({type(e).__name__}: "
                 f"{e})")]
    since = f"since zylos installed or upgraded {m.install_name} ({doc.get('generated_at')})"
    hint = (f": zylos upgrade keeps local edits, so to compare with the released artifact rebuild the tag "
            f"(python3 -m engines.release build <pack checkout> v{m.version} <dir> --tgz: the same tag gives the same "
            "bytes) and compare")
    out = []
    for what, code, got in (
            ("changed " + since, FILES_CHANGED, sorted(p for p, h in now.items() if p in saved and h and h != saved[p])),
            ("not recorded by zylos, added " + since, FILES_EXTRA, sorted(p for p in now if p not in saved)),
            ("recorded by zylos and missing now, removed " + since, FILES_MISSING, sorted(p for p in saved if p not in now))):
        if got:
            out.append(("files", "warn", f"{len(got)} file(s) {what}: {_shown(got)}{hint}", code))
    blind = sorted(p for p, h in now.items() if p in saved and h is None)
    if blind:
        out.append(("files", "warn", f"cannot verify {len(blind)} file(s), they cannot be read: {_shown(blind)}"))
    if not out:
        out.append(("files", "ok", f"the {len(saved)} file(s) zylos recorded are unchanged {since}, none added"))
    return out


def _overdue(tid: str, t: dict) -> str:
    """A trigger the runner marks overdue (status.json `overdue`, agent-flow/engine#122): its last done older than its
    host.json expect_within (seconds), or never done since the runner first saw it."""
    ew = t.get("expect_within")
    try:
        within = _span(int(ew))
    except (TypeError, ValueError):
        within = f"its expect_within ({ew!r})"
    return (f"trigger {tid} has not been done within {within}: "
            + (f"last done {t['last_done']}" if t.get("last_done") else "never done since the runner first saw it")
            + " (its recipients were told once; python3 ~/zylos/.claude/skills/agent-flow/runner.py status)")


def _span(seconds: int) -> str:
    for unit, n in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= n and seconds % n == 0:
            return f"{seconds // n} {unit}{'s' if seconds // n != 1 else ''}"
    return f"{seconds // 60} minutes" if seconds >= 600 else f"{seconds} seconds"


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
