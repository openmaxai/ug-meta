"""`python3 -m engines.runner <verb>` (the component's runner.py calls the same):

    serve            the pm2 service (one per host)
    once [--wait]    one scan now (with --wait, until what it started has ended); for a person checking by hand, when
                     the service is not running: it holds runner.lock as serve does, and refuses beside it
                     (runner_already_running)
    status           status.json as the service last wrote it (heartbeat, packs taken, triggers, last results, held)
    pause <pack> [<trigger>] --by WHO --reason WHY
                     pause a whole pack, or one of its triggers (`p1.0`, `task.wake`: the ids `status` lists), from the
                     runner's next scan: held `runner_paused`, its settles words told once who and
                     why (again when the who or why changes). Only a pack this runner runs and a trigger it declares,
                     names exact (else runner_pause_unknown, nothing written; runner_pause_components_unreadable, the
                     file named, when components.json cannot be read); the same who and why again changes nothing. A
                     run going now is not stopped; the pack's verbs still run by hand
    resume <pack> [<trigger>]
                     undo that pause (the whole-pack one without a trigger; a trigger's own pause stays until resumed by
                     name, `still_paused` lists them); any name, so a pack removed meanwhile can be dropped. Nothing is
                     caught up: a time planned while paused (from its `at` until now) is skipped (`skipped_paused`) by
                     whichever scan comes to it, the runner down meanwhile or not; the next one runs. The entry stays,
                     with `resumed`, KEEP_DAYS (a new pause of the same name keeps it in `earlier`)

    watch [--register | --unregister]
                     one look from outside the runner, run every 5 minutes by the zylos scheduler
                     script task `agent-flow.watch`: status.json's `scanned` (the last scan that ended well) older than
                     config.json's watch_stale_minutes (10): each settles word of each pack the runner takes is told
                     once that the runner is down, and once more when it runs again, with how long it was down
                     (watch.json keeps, per word, what was told; a word not sent is tried again with a backoff, given up
                     after 24 hours). Exit 1 only when a notice tried in this run could not be sent (the scheduler then
                     wakes the agent). --register / --unregister add
                     (or resume, when paused) and remove that scheduler task (the component's post-install, post-upgrade,
                     pre-uninstall hooks)

pause and resume write the data folder's paused.json only (whole: a temporary file fsynced and renamed, the folder fsynced,
under its own paused.lock): they never take runner.lock, so they work beside the running service, and they start or tell
nothing themselves. A paused.json they cannot read is never overwritten (runner_paused_unreadable): fix or remove it.

`--home DIR` (default `$ZYLOS_DIR`, else ~/zylos). Every verb prints one JSON document.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

from . import NAME, declared
from .core import (EARLIER_MAX, KEEP_DAYS, PAUSED, POLL, TEXT_MAX, WHOLE, Runner, Where, active, declared_ids, iso, parse,
                   read_paused, watch, watch_task, write_paused)


WAIT_MAX_CONSECUTIVE_ERRORS = 60


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _out(doc: dict) -> int:
    print(json.dumps(doc, ensure_ascii=False, indent=2))
    return 0 if doc.get("ok", True) else 1


def _components(where: Where) -> str | None:
    """Why components.json cannot tell `pause` which packs this runner runs: missing, unreadable, not
    JSON, not an object. A refusal then names the file, never "not a pack this runner runs: none"."""
    try:
        doc = json.loads(where.components.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return f"{where.components} cannot be read ({type(e).__name__}: {str(e)[:200]})"
    return None if isinstance(doc, dict) else f"{where.components} is not a JSON object"


def _unknown(where: Where, pack: str, trigger: str | None) -> str | None:
    """Why `pause` refuses this name: the pack is not in components.json or not run by this runner (engine older than
    0.5.0), or the trigger is not one it declares. The names that can be paused are listed."""
    packs, _ = declared.packs(where.components, skip=NAME)
    taken = {p.name: p for p in packs if p.taken}
    if pack not in taken:
        return (f"{pack!r} is not a pack this runner runs (installed and engine 0.5.0 or newer): "
                f"{', '.join(sorted(taken)) or 'none'}; names are exact (runner.py status lists them)")
    if trigger is not None:
        ids, bad = declared_ids(taken[pack])
        if trigger not in ids | bad:
            return f"{pack} declares no trigger {trigger!r}: {', '.join(sorted(ids | bad)) or 'none'}"
    return None


def _prune(doc: dict, now: datetime) -> None:
    """A resumed pause is kept KEEP_DAYS after its resume (a runner down that long finds its planned times skipped, not
    missed), then dropped; an entry keeps its latest EARLIER_MAX earlier pauses."""
    cut = now - timedelta(days=KEEP_DAYS)
    for pack in list(doc):
        for key, e in list(doc[pack].items()):
            earlier = [w for w in e.get("earlier") or () if parse(w[1]) >= cut][-EARLIER_MAX:]
            if "resumed" in e and parse(e["resumed"]) < cut:
                del doc[pack][key]
                continue
            if earlier:
                e["earlier"] = earlier
            else:
                e.pop("earlier", None)
        if not doc[pack]:
            del doc[pack]


def pause(where: Where, verb: str, names: list[str], by: str | None, reason: str | None) -> int:
    """`pause` / `resume`: paused.json read, changed and written whole under paused.lock (two people pausing at once both
    land); runner.lock never taken. A paused.json that cannot be read is refused, never overwritten (someone's pauses may be
    in it): fix or remove it by hand."""
    bad = lambda e: _out({"ok": False, "verb": verb, "code": "runner_pause_bad", "error": e})   # noqa: E731
    if names[:1] == ["format"]:                           # paused.json's own top-level key
        return bad("\"format\" is paused.json's own key, never a pack's")
    if not 1 <= len(names) <= 2 or not all(n.strip() for n in names) or WHOLE in names[1:]:
        return bad(f"usage: {verb} <pack> [<trigger>]" + (" --by WHO --reason WHY" if verb == "pause" else ""))
    if verb == "pause" and not ((by or "").strip() and (reason or "").strip()):
        return bad("pause needs --by (who pauses it) and --reason (why): the pack's recipients are told both")
    if verb == "pause" and max(len(by.strip()), len(reason.strip())) > TEXT_MAX:
        return bad(f"--by and --reason are {TEXT_MAX} characters at most")
    pack, trigger = names[0], (names[1] if len(names) == 2 else None)
    if verb == "pause":                                   # a typo never "pauses" nothing; resume takes any name
        why = _components(where)
        if why:
            return _out({"ok": False, "verb": verb, "code": "runner_pause_components_unreadable", "file": str(where.components),
                         "error": f"{why}: which packs this runner runs is not known, so nothing is paused; fix it (zylos "
                         "writes it), then run this again"})
        unknown = _unknown(where, pack, trigger)
        if unknown:
            return _out({"ok": False, "verb": verb, "code": "runner_pause_unknown", "error": unknown})
    where.data.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = where.data / PAUSED
    fd = os.open(where.data / "paused.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        doc, warn, ignored = read_paused(path, keep=True)   # a small unknown field is written back as it was
        if warn:
            return _out({"ok": False, "verb": verb, "code": "runner_paused_unreadable", "file": str(path),
                         "error": f"{warn}; it is left as it is: fix it, or remove it to pause nothing, then run this again"})
        now, key = _now(), trigger or WHOLE
        entries = dict(doc.get(pack) or {})
        old = entries.get(key)
        on = old is not None and "resumed" not in old
        if verb == "pause":
            if on:                                        # the pause goes on: a new who or why is told, `at` stays
                entry = {**old, "by": by.strip(), "reason": reason.strip()}
            else:                                         # a resumed pause's times are kept as `earlier`
                earlier = [*(old or {}).get("earlier", ()), [old["at"], old["resumed"]]] if old else []
                entry = {"by": by.strip(), "reason": reason.strip(), "at": iso(now), **({"earlier": earlier} if earlier else {})}
            changed = entry != old
            entries[key] = entry
        else:                                             # kept with `resumed`: what was planned while paused is skipped
            entry = old if on else None                   # by the next scan, even one after the runner was down
            changed = on
            if on:
                entries[key] = {**old, "resumed": iso(now)}
        doc[pack] = entries
        _prune(doc, now)
        if changed:
            write_paused(path, doc)
    finally:
        os.close(fd)
    return _out({"ok": True, "verb": verb, "pack": pack, "trigger": trigger, "changed": changed,
                 ("paused" if verb == "pause" else "was"): entry, "file": str(path),
                 **({"ignored": ignored} if ignored and changed else {}),
                 "still_paused": sorted(active(doc).get(pack) or ()), "next": "the runner reads it at its next scan (within 60 seconds); "
                 "a run going now is not stopped" if verb == "pause" else "the runner reads it at its next scan (within "
                 "60 seconds): the planned times inside the pause were skipped and are not caught up; the next planned time "
                 "runs as usual"})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent-flow runner")
    ap.add_argument("verb", choices=("serve", "once", "status", "pause", "resume", "watch"))
    ap.add_argument("names", nargs="*", help="pause / resume: <pack> [<trigger>]")
    ap.add_argument("--home", default=None)
    ap.add_argument("--wait", action="store_true")
    ap.add_argument("--by", default=None, help="pause: who pauses it")
    ap.add_argument("--reason", default=None, help="pause: why")
    reg = ap.add_mutually_exclusive_group()
    reg.add_argument("--register", action="store_true", help="watch: add the scheduler task agent-flow.watch")
    reg.add_argument("--unregister", action="store_true", help="watch: remove it")
    a = ap.parse_args(argv)
    where = Where.here(a.home)
    if a.verb in ("pause", "resume"):
        return pause(where, a.verb, a.names, a.by, a.reason)
    if a.names:
        ap.error(f"{a.verb} takes no names")
    if (a.register or a.unregister) and a.verb != "watch":
        ap.error("--register / --unregister go with watch")
    if a.verb == "watch":
        rc, doc = watch_task(where, "register" if a.register else "unregister") if a.register or a.unregister else \
            watch(where)
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return rc
    if a.verb == "status":
        try:
            doc = json.loads((where.data / "status.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            doc = {"ok": False, "code": "runner_no_status", "error": f"no status written yet ({e})"}
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return 0 if doc.get("ok", True) else 1
    r = Runner(where)
    if a.verb == "serve":
        return r.serve()
    if r.hold() is None:                                  # the service runs: it scans every minute, never twice
        print(json.dumps({"ok": False, "code": "runner_already_running",
                          "error": "the runner service holds runner.lock and scans every 60 seconds by itself: `once` "
                                   "beside it would run a planned time twice. See `status` for what it ran."},
                         ensure_ascii=False, indent=2))
        return 1
    r.adopt()
    r.scan()
    consecutive_errors = {}
    while a.wait and r.running:
        time.sleep(POLL)
        r.poll()
        consecutive_errors = {key: consecutive_errors.get(key, 0) + 1 for key in r.poll_errors}
        for key, count in consecutive_errors.items():
            if count >= WAIT_MAX_CONSECUTIVE_ERRORS:
                error = f"{key}: {r.running[key].last_poll_error}"
                line = "\\n".join(error.splitlines())
                print(f"agent-flow runner: once --wait: {line} ({count} consecutive errors)", file=sys.stderr)
                return _out({"ok": False, "error": error})
    print(json.dumps({"ok": True, **r.status()}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
