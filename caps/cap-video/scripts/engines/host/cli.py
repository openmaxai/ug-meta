"""`python3 scripts/host.py <verb>`: the host verbs of a pack (agent-flow/engine#16). The pack's tree holds this as a made file
(generate.py); hooks, the linked command and the scheduler's prompts call it.

    exec -- ARGS                         run the pack's command (host.json cli.entry) with its data folder, the hub root
                                         (the hub root; its exchange/ is the exchange folder) and the connections set (what
                                         bin/<cli.bin> does); a release with scripts/host-env.json runs it with its environment's
                                         python (runtime.py), exit 1 when that is not installed
    configure                            zylos's configure hook: the config values as one JSON object on stdin
    post-install | post-upgrade          install the release's environment when it has one (runtime.py; when that fails,
                                         nothing below runs the pack's command, the record lists it as skipped and
                                         the hook exits 1; `runtime` runs it later), bring a role's facts forward (`<cli.bin> facts migrate`) and the pack's own database
                                         (host.json migrations.database: a copy, its migrate verb, the copy put back when
                                         it fails), reconcile the scheduled tasks, run the pack's doctor, record it; exit 1
                                         when the facts, the database or the doctor fail
                                         (zylos reports a failed hook as a warning and goes on; the role's every verb then
                                         refuses until the facts are brought forward)
    snapshot                             zylos's pre-upgrade hook (agent-flow/engine#122 gap 3): copy the data folder to
                                         host-backups/pre-upgrade/<release>-<UTC time>/ (SQLite through its backup;
                                         host-env/, logs/ left out; the newest 3 kept), for a downgrade to put back; exit 1
                                         on any error, which makes zylos abort the upgrade (install.snapshot)
    pre-uninstall                        remove this install's scheduled tasks (its data folder stays)
                                         (a pack whose engine is 0.5.0 or newer registers none: the host-wide runner runs
                                         its tasks, and the reconcile removes what an older release registered)
    connections set ENV [VALUE|--stdin]  set (or with an empty value, clear) a connection; never printed back
    recipients set WORD CHANNEL ENDPOINT [--members ID,ID]   where a recipient word is told on this host; --members (on a
                                         channel that records who clicked a card: openmax) who may decide on the card a
                                         stopped run is told with (agent-flow/engine#62)
    tasks [--apply]                      the reconcile plan, or with --apply do it
    status                               what this install still needs (connections, recipients, held tasks)
    doctor                               the host's checks of this pack (engines/host/checks.py: data names with no
                                         producer, SKILL.md dependencies not installed, the runner, the environment); every
                                         pack has it, a pack with no engines/flow too; exit 0 (warnings only)
    runtime [--wheels DIR]               install this release's environment (scripts/host-env.json: uv sync of its uv.lock;
                                         engines/host/runtime.py, agent-flow/engine#82) when it is not, as post-install does:
                                         to retry, or on a host that cannot reach the package index, from a folder of wheels;
                                         then, when the last post-install / post-upgrade of this release skipped steps for
                                         want of it, that hook again (`resumed`: facts, the pack's database, tasks, doctor);
                                         exit 1 when either fails
    tell WORD... [--about TEXT]          send stdin to each word's channel (with --about as its first line)
    feedback --title T [--body-file P] [--kind complaint|finding]
                                         one complaint (default) or finding, the body from the file or stdin, to the
                                         inbox of skill-pack.toml `[feedback]`, as one confidential issue at most once
                                         (engines/host/feedback.py, agent-flow/engine#96): `code` flow_host_feedback_sent /
                                         _duplicate (exit 0), _no_inbox, _no_token, _wrong_host, _denied, _unreachable,
                                         _bad (exit 1),
                                         each failure with `retry` true or false; the pack keeps it and sends it again
                                         when `retry` is true
    feedback-token set --stdin [--expires YYYY-MM-DD] [--host https://<GitLab>] | clear | status
                                         the host's one feedback token (all packs share it; 0600 in the runner's data
                                         folder, never in a pack's environment) and the GitLab that issued it (--host,
                                         default the ug GitLab; it is sent nowhere else): set from stdin only, never
                                         printed, a usage error echoes no value; status says whether one is set, its
                                         issuer and its recorded expiry
    generate [--check]                   write the pack's host files from host.json, or (for CI) fail when one is out of date

Every verb prints one JSON document (exec prints what the pack's command prints). Exit 0 ok, 1 refused or failed, 2 usage.
The host is zylos (zylos.py; `$ZYLOS_DIR`, else ~/zylos).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import checks, feedback, generate, install, runtime
from .manifest import ManifestError, load
from .zylos import Host


def _print(doc: object) -> None:
    print(json.dumps(doc, ensure_ascii=False, indent=2))


def _follow(m) -> dict:
    """After a recipient is set: a scheduled task's reply route is its word's address (agent-flow/engine#79), and it
    follows only when the tasks are reconciled again (!134 R1 P3-2)."""
    return {"next": "python3 scripts/host.py tasks --apply: the scheduled tasks' reply routes follow the recipients "
            "only when they are applied again"} if m.tasks else {}


class _Quiet(argparse.ArgumentParser):
    """A parser whose usage error names no argument's value: `feedback-token set --stdin <token>` typed by mistake must
    not print the token (!183 R1 P3-1). The subparsers it makes are of the same class."""

    def error(self, message: str):
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: the arguments are not right (not shown: one may be a token); see --help\n")


def _parser(cls: type[argparse.ArgumentParser] = argparse.ArgumentParser) -> argparse.ArgumentParser:
    ap = cls(prog="host.py", description="the host verbs of this pack (engines/host)")
    sub = ap.add_subparsers(dest="verb", required=True)
    sub.add_parser("exec").add_argument("args", nargs=argparse.REMAINDER)
    sub.add_parser("configure")
    sub.add_parser("post-install")
    sub.add_parser("post-upgrade")
    sub.add_parser("pre-uninstall")
    sub.add_parser("snapshot")
    c = sub.add_parser("connections").add_subparsers(dest="what", required=True).add_parser("set")
    c.add_argument("env")
    c.add_argument("value", nargs="?", default=None)
    c.add_argument("--stdin", action="store_true")
    r = sub.add_parser("recipients").add_subparsers(dest="what", required=True).add_parser("set")
    for a in ("word", "channel", "endpoint"):
        r.add_argument(a)
    r.add_argument("--members", default="", metavar="ID,ID")
    sub.add_parser("tasks").add_argument("--apply", action="store_true")
    sub.add_parser("status")
    sub.add_parser("doctor")
    sub.add_parser("runtime").add_argument("--wheels", type=Path, default=None, metavar="DIR")
    t = sub.add_parser("tell")
    t.add_argument("words", nargs="+")
    t.add_argument("--about", default="")
    f = sub.add_parser("feedback")
    f.add_argument("--title", required=True)
    f.add_argument("--body-file", type=Path, default=None, metavar="PATH")
    f.add_argument("--kind", choices=("complaint", "finding"), default="complaint")
    k = sub.add_parser("feedback-token").add_subparsers(dest="what", required=True)
    k.add_parser("set").add_argument("--expires", default=None, metavar="YYYY-MM-DD")
    k.choices["set"].add_argument("--host", default=None, metavar="https://<GitLab>")   # who issued it: sent nowhere else
    k.choices["set"].add_argument("--stdin", action="store_true", required=True)   # never an argument: argv is visible
    k.add_parser("clear")
    k.add_parser("status")
    sub.add_parser("generate").add_argument("--check", action="store_true")
    return ap


def main(argv: list[str], root: str | Path, host: Host | None = None) -> int:
    if argv[:1] == ["exec"]:                      # the pack's own arguments are not ours to parse
        args = argv[1:]
        args = args[1:] if args[:1] == ["--"] else args
        try:
            m = load(root)
        except ManifestError as e:
            print(f"host.py: {e}", file=sys.stderr)
            return 1
        host = host or Host.here()
        try:
            py = runtime.python(m, host)
        except runtime.EnvError as e:
            print(f"host.py: {e}", file=sys.stderr)
            return 1
        os.execve(py, [py, str(m.entry), *args], runtime.activate(install.environment(m, host), py))
    a = _parser(_Quiet if "feedback-token" in argv else   # anywhere: `host.py --x feedback-token set --stdin <token>` (!183 R2)
                 argparse.ArgumentParser).parse_args(argv)
    try:
        m = load(root)
    except ManifestError as e:
        _print({"ok": False, "error": str(e)})
        return 1
    host = host or Host.here()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        if a.verb == "configure":
            raw = sys.stdin.read().strip()
            doc = install.configure(m, host, json.loads(raw) if raw else {})
            _print({"ok": not doc["bad"], **doc, **(_follow(m) if doc["recipients"] else {})})
            return 1 if doc["bad"] else 0
        if a.verb in ("post-install", "post-upgrade"):
            doc = install.post_install(m, host, now, a.verb)
            ok = install.post_install_ok(doc)
            _print({"ok": ok, **doc})
            return 0 if ok else 1
        if a.verb == "snapshot":
            doc = install.snapshot(m, host)
            _print({"ok": doc["rc"] == 0, **doc})
            return 0 if doc["rc"] == 0 else 1
        if a.verb == "pre-uninstall":
            doc = install.remove_tasks(m, host)
            _print({"ok": not doc["failed"], **doc})
            return 1 if doc["failed"] else 0
        if a.verb == "connections":
            value = sys.stdin.read().strip() if a.stdin else (a.value or "")
            install.set_connection(m, host, a.env, value)
            _print({"ok": True, "env": a.env, "set": bool(value)})
            return 0
        if a.verb == "recipients":
            install.set_recipient(m, host, a.word, a.channel, a.endpoint, a.members.split(",") if a.members else None)
            _print({"ok": True, "word": a.word, "channel": a.channel, "members": bool(a.members), **_follow(m)})
            return 0
        if a.verb == "tasks":
            plan = install.plan_tasks(m, host)
            if a.apply:
                doc = install.apply_tasks(m, host, plan)
                _print({"ok": not doc["failed"], **doc})
                return 1 if doc["failed"] else 0
            _print({"ok": True, "plan": {k: [t["name"] if isinstance(t, dict) and "name" in t else t for t in v]
                                         for k, v in plan.items()}})
            return 0
        if a.verb == "doctor":
            found = checks.findings(m, host)
            _print({"ok": not any(f["level"] == "fail" for f in found), "findings": found})
            return 0
        if a.verb == "runtime":
            doc = runtime.ensure(m, host, a.wheels)
            if doc is None:
                _print({"ok": True, "runtime": None, "note": "this release has no scripts/host-env.json: it runs on the host's "
                        "python3 and installs nothing"})
                return 0
            # installed now: the steps the hook skipped without it (facts, the pack's database, the doctor) run (#82 R1 P2-1)
            resumed = install.resume(m, host, now) if doc["rc"] == 0 else None
            ok = doc["rc"] == 0 and (resumed is None or install.post_install_ok(resumed))
            _print({"ok": ok, "runtime": doc, "resumed": resumed})
            return 0 if ok else 1
        if a.verb == "status":
            _print({"ok": True, **install.status(m, host)})
            return 0
        if a.verb == "tell":
            text = sys.stdin.read().strip()
            text = "\n".join(x for x in (a.about.strip(), text) if x)
            if not text:
                _print({"ok": False, "error": "nothing to tell: give --about or text on stdin"})
                return 1
            sent = install.tell(m, host, a.words, text, about=a.about.strip() or None)
            _print({"ok": all(s["ok"] for s in sent), "sent": sent})
            return 0 if all(s["ok"] for s in sent) else 1
        if a.verb == "feedback":
            body = a.body_file.read_text(encoding="utf-8") if a.body_file else sys.stdin.read()
            doc = install.feedback(m, host, a.title, body, a.kind)
            _print(doc)
            return 0 if doc["ok"] else 1
        if a.verb == "feedback-token":
            if a.what == "set":
                doc = feedback.token_set(host, sys.stdin.read(), a.expires, a.host)
            else:
                doc = feedback.token_clear(host) if a.what == "clear" else feedback.token_status(host)
            _print({"ok": True, **doc})
            return 0
        if a.verb == "generate":
            if a.check:
                stale = generate.check(m)
                _print({"ok": not stale, "out_of_date": stale})
                return 1 if stale else 0
            _print({"ok": True, "written": generate.write(m)})
            return 0
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        _print({"ok": False, "error": f"{type(e).__name__}: {e}" if isinstance(e, (OSError, subprocess.TimeoutExpired))
                else str(e)})
        return 1
    return 2
