"""The runner: every SCAN seconds it reads what the packs declare and starts what is due; every POLL
seconds it watches what it started.

Its data folder (`<home>/components/agent-flow/`, 0700, every file 0600):

  config.json   the runner's own operating values (CONFIG; a pack's business values are never here)
  state.json    per trigger the last planned time it handled (the key against running a planned time twice, a pm2
                restart included), the planned time still to run (`pending`: held back behind another run of its pack,
                or found the pack busy), the failures told, the notices told once, the zone cache, when each trigger was
                last done (`done_at`) and first seen (`seen`)
  status.json   the heartbeat, whether the scheduler task WATCH_TASK is there (`watch_task`: ok, missing, paused, None
                when the scheduler cannot be read; missing or paused is warned), when a scan last ended well (`scanned`: what `watch` judges; a scan that raises writes the
                heartbeat and its warning, never `scanned`), the packs taken and their triggers, the last result, why
                held, how late (STATUS_FORMAT; a pack's doctor reads it)
  ledger.jsonl  one line per start, end, skip, miss and hold start / end; lines older than KEEP_DAYS dropped once a day
  paused.json   what a person paused (`runner.py pause`): {pack: {"*" | trigger: {by, reason, at}}}
                and "format": PAUSED_FORMAT (none: 1; a newer one: unreadable) (by, reason: text of at most TEXT_MAX
                characters; at: an ISO time, when the pause started; another shape of them: the file is unreadable; a
                field not known: ignored, warned); a resumed pause stays KEEP_DAYS with `resumed` (when) and the trigger's earlier
                pauses in `earlier` ([[at, resumed]]), so the times it covered are skipped by a later scan,
                written by the `pause` / `resume` verbs only (read_paused, write_paused), read by every scan; a name in
                it that this runner does not run is warned and kept (a pack paused, removed and added again stays paused)
  watch.json    what `runner.py watch` told: written by `watch` only, never by the service (watch, below)
  tails/<day>/  each run's last 64 KiB of stdout and stderr, the pack's connection values replaced by their names; folders
                older than KEEP_DAYS removed
  locks/        `<pack>.<trigger>.lock` held by the child, `.pid` beside it (locks.py)
  running/      a running child's stdout and stderr

Held and told once (a notice to the pack's own recipient words, through its `host.py tell`, never through the agent):

  runner_paused                 a person paused the pack (paused.json "*": none of its triggers or tasks starts, held as
                                a whole as runner_stale_scheduler_tasks is) or one trigger (held alone, as
                                runner_task_requires is); the notice names who and why, once per pack or trigger and
                                who-and-why, cleared on resume (nothing is told then). A run going when it is paused is not
                                stopped; a person can still run the pack's verbs by hand. Time paused is a stop, not a
                                fault: a planned time from the pause's `at` until its `resumed` is `skipped_paused` in the
                                ledger, not late, not missed, never caught up, whenever a scan comes to it (the runner down
                                meanwhile, a resume between two scans); one planned before the pause started is judged as
                                always (a runner gap is missed), one at or after the resume runs as usual (_paused_skip,
                                windows). A paused.json that cannot be read is warned in status.json and pauses nothing
  runner_paused_unreadable      paused.json cannot be read while it had paused the pack: it runs again; told once, and
                                status.json's `paused_unreadable` says so (the pack's doctor warns) until it reads again
  runner_stale_scheduler_tasks  a taken pack still has scheduler prompts `<install_name>.<task>` (an install from a
                                conversation runs no hook; a failed post-upgrade): none of its triggers or tasks run here,
                                they run once, by the prompts, until `node hooks/post-install.js` removes them
  runner_scheduler_list_failed  the scheduler's `list --json` failed: nothing new starts this scan (late, never twice)
  runner_unscheduled_pack       a pack not taken (engine older than 0.5.0) that has something to run on time and no prompt
                                (rolled back with `add --json`): nothing runs it; the same fix
  runner_tz_unavailable         a zone verb failed and no cached zone younger than tz_stale_max_minutes: the trigger waits
  runner_tz_stale               a zone verb failed, a cached zone is used (warned once)
  runner_tz_changed             the zone verb gave another zone: it is used from the old zone's next midnight
  runner_lock_unknown           a trigger's lock is held by a process this runner cannot match to its pid file
A trigger that fails (refused, crashed, timeout) is told on its first failure only and told again when it is done again.

Not done for too long: a task whose host.json names `expect_within` (seconds; no default)
is overdue when now - the latest of its last done (`done_at`, set by finish() on done), when this runner first saw it
(`seen`, set by plan()) and the latest resume paused.json keeps for it or its pack (`resumed`) is above it: told once, `runner_expect_within` tagged with the trigger, to its notify words (else
the pack's settles, one word at a time; a word not sent is tried again alone with watch's backoff and given up after 24
hours, _overdue), and cleared by
its next done with a recovered notice (one notice with a failure's recovery; none when the overdue one was never sent). A
trigger paused by a person (runner_paused), or a pack its old scheduler prompts still run (runner_stale_scheduler_tasks),
is not judged and its held time is not counted (`seen` is set to the first scan after the resume; a pause no scan saw
counts from its `resumed`); "paused" is always a pause still on (active()), never a resumed entry kept KEEP_DAYS; one held by runner_task_requires is judged and told
(a cleared connection is how a task stops quietly). status.json says per trigger `last_done`, `expect_within` and
`overdue` (true / false; None when not judged). A missed planned time is never told on its own: this covers it.

The runner stopped: `watch()` is run from outside the service, by the zylos scheduler script task
WATCH_TASK every 5 minutes (`runner.py watch`; the component's hooks register and remove it, watch_task()): status.json's
`scanned` (the last scan that ended well; a scan that raises freshens only the heartbeat) older than config.json's
watch_stale_minutes (WATCH_STALE, 10), or none, tells each pack the runner takes
once (`runner_down`, its settles words, through tell() as the runner's own notices go) and once more when it is fresh
again (`runner_recovered`, how long it was down); watch.json keeps what was told, a notice not sent is tried again at the
next run and makes the run exit 1, so the scheduler wakes the agent. The whole host down is out of its reach.

One pack, one run at a time: a pack's triggers share its flow.db and its one lock, which never waits. A
trigger due while another run of its pack is going is held back (`deferred`) and started by a later scan once the pack is
free; a run that found the lock held anyway (by the agent's own `answer`, say: `flow_run_busy`, judge.BUSY) did nothing
and is no failure: its planned time is tried again each scan until the trigger's next planned time, nobody told while it
waits. Either way the planned time runs once, late at worst; when the next planned time comes first it is `missed` in
the ledger, and for a flow's planned start told once, naming the run it waited behind (`behind` in state.json), with
its recovery once; a task's (catchup latest) is not told: its next time does the same work.
No run goes unlimited: a trigger that names no timeout_minutes (a task: host.json leaves it optional)
is ended after config.json's task_timeout_minutes (TASK_TIMEOUT, 60), as a timeout, told; so a task that hangs holds its
pack's other triggers that long at most.
A trigger whose cron line, zone or timeout cannot be used is warned in status.json and held; the other triggers and
packs run, and a scan that raises leaves the service running.

How late each trigger is (recorded only, with no change to starting, skipping, retrying or telling).
A trigger's streak starts at the first planned time it did not start on time and ends when a run of it ends having done
its work (any result but busy and skipped_running): state.json `late` keeps the streak's oldest planned time, the
latest reason and how many of its planned times are counted up to which one (`counted`: each scan steps on from there,
never again from due_since). Each trigger in status.json says
  last_started      when a run of it last started (a busy one included)
  due_since         the streak's oldest planned time; None when it is not late
  late_minutes      now - due_since, whole minutes (0 when not late)
  missed_in_row     planned times in the streak that can no longer start (the ledger's `missed` count, plus those dropped
                    as skipped_running); a planned time that may still start (pending, running now, or the latest of a
                    held trigger that catch-up would still run) is not counted. None when the trigger's zone is not known
  interval_minutes  the cron interval after due_since: one interval late is late_minutes > interval_minutes (the
                    doctor's warning, engines/host/checks.py)
  why               the latest reason: runner_gap (planned times passed while no scan saw them: the runner not running,
                    the host asleep; not when a hold ends, that is the hold's code), busy, deferred, skipped_running,
                    crashed (it could not be started), or the hold's code
  reasons           each reason of the streak in order, a repeat of the last one not added again (the last REASONS);
                    [] when it is not late
A pause neither starts nor ends a streak: a time planned while paused, or held back and skipped by the pause
(`late.skipped`), is not counted; a streak from before the pause is kept as it was and goes on after the resume.
A hold (a pack's: runner_paused, runner_stale_scheduler_tasks, runner_scheduler_list_failed, runner_unscheduled_pack; a
trigger's: runner_paused, runner_task_requires, runner_tz_unavailable, runner_tz_bad, runner_trigger_bad) is a `held`
ledger line when it starts (`hold: start`; runner_paused's with `by` and `reason`) and when it ends or changes (`hold:
end`, with `since`), once per change, not per scan. A skipped_running
line names the lock's holder: this runner's own child, else the trigger's pid file and the processes that have the lock
file open (locks.holders).
"""

from __future__ import annotations

import dataclasses
import json
import os
import signal
import subprocess
import sys
import time
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from engines.flow import cron

from . import NAME, STATUS_FORMAT, child_env, declared, judge, locks

SCAN = 60                       # seconds between reads of components.json and the packs' host.json
POLL = 1                        # seconds between looks at the running children
REASONS = 20                    # a streak's reasons kept in state.json `late` and status.json
ON_TIME = 2 * SCAN              # a planned time this close to now is run now, whatever `catchup` says
MINUTE = 60                     # seconds in a timeout minute (a test shortens it)
KEEP_DAYS = 7
CALL_TIMEOUT = 60               # a zone verb's or a notice's own time limit, seconds
TASK_TIMEOUT = 60               # minutes: a task that names no timeout_minutes is held to this (config task_timeout_minutes)
WATCH_STALE = 10                # minutes: `watch` calls the runner down when status.json's `scanned` is older
CONFIG = {"kill_grace_seconds": 30, "task_timeout_minutes": TASK_TIMEOUT, "tz_cache_minutes": 1440, "tz_stale_max_minutes": 10080, "tz_retry_minutes": 60,
          "lock_mode": locks.FCNTL, "flock_conflict_exit": 200, "watch_stale_minutes": WATCH_STALE}


def _reason(late: dict, why: str) -> dict:
    """A streak's latest reason (`why`) and its reasons in order (`reasons`: a repeat of the last one not added again, the
    last REASONS kept)."""
    rs = list(late.get("reasons") or ([late["why"]] if late.get("why") else []))
    if not rs or rs[-1] != why:
        rs.append(why)
    return {"why": why, "reasons": rs[-REASONS:]}


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def task_timeout(cfg: dict) -> float:
    """The runner's limit, in minutes, on a run whose trigger names no timeout_minutes (a task: host.json leaves it
    optional; a process trigger must name one): config.json's task_timeout_minutes when it is a number above 0 and below
    10^6 (host.json's own bounds), else TASK_TIMEOUT. One run of a pack at a time means a run that hangs holds every
    trigger of its pack: no run goes unlimited."""
    return _config_number(cfg, "task_timeout_minutes")


def _config_number(cfg: dict, key: str) -> float:
    value = cfg.get(key)
    try:
        number = float(value) if not isinstance(value, bool) else 0
        if 0 < number < 10 ** 6:
            return number
    except (TypeError, ValueError, OverflowError):
        pass
    return float(CONFIG[key])


def call(argv: list[str], extra: dict[str, str] | None = None, **kw) -> subprocess.CompletedProcess:
    """A short call the runner waits for (the scheduler's `list --json`, a notice, a zone verb), in child_env(extra); a run
    is started by locks.launch with child_env too."""
    return subprocess.run(argv, env=child_env(extra), **kw)


def parse(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _private(path: Path, doc: object) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _config(where: "Where") -> dict:
    """config.json over CONFIG (a key missing, or the file unreadable: the default)."""
    try:
        cfg = json.loads((where.data / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    return {k: cfg.get(k, v) if isinstance(cfg, dict) else v for k, v in CONFIG.items()}


def connections(data: str | Path) -> dict:
    """A pack's connection values ({env: value}, the set ones), to be replaced by their names in what is kept or told."""
    try:
        doc = json.loads((Path(data) / "connections.json").read_text(encoding="utf-8"))
        return {k: str(v) for k, v in doc.items() if v} if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def tell(where: "Where", skill: str | Path, data: str | Path, words, about: str, body: str = "") -> dict:
    """The pack's own `host.py tell` (no agent turn); the pack's connection values replaced by their names first. Used by
    the runner's notices and by `watch` alike."""
    words = [w for w in dict.fromkeys(words or ())]
    if not words:
        return {"ok": False, "detail": "no recipient word to tell"}
    vals = connections(data)
    argv = [where.python, str(Path(skill) / "scripts" / "host.py"), "tell", *words, "--about", judge.redact(about, vals)]
    try:
        p = call(argv, input=judge.redact(body, vals), capture_output=True, text=True, cwd=str(skill), timeout=CALL_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "detail": f"{type(e).__name__}: {e}"[-300:]}
    return {"ok": p.returncode == 0, "detail": (p.stdout or p.stderr).strip()[-300:]}


def span(seconds: float) -> str:
    """A number of seconds as a person reads it: `45 minutes`, `2 hours`, `8 days` (whole units only, else the smaller)."""
    s = int(seconds)
    for unit, n in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if s >= n and s % n == 0:
            return f"{s // n} {unit}{'s' if s // n != 1 else ''}"
    return f"{s // 60} minutes" if s >= 600 else f"{s} seconds"


def _safe(text: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in text)


PAUSED = "paused.json"
WHOLE = "*"                     # paused.json's key for a whole pack
TEXT_MAX = 200                  # paused.json's by and reason: characters at most (the verb refuses longer)
PAUSED_FORMAT = 1               # paused.json's top-level "format": a reader refuses a newer one, a file without it is 1
FIELDS = ("by", "reason", "at", "resumed", "earlier")   # an entry's fields this runner knows; any other is ignored
UNKNOWN_DEPTH, UNKNOWN_BYTES, UNKNOWN_MAX = 4, 1024, 16  # an unknown field a verb keeps (_small): 4 containers deep,
                                                        # 1024 bytes, 16 an entry (the first by name) at most
EARLIER_MAX = 20                # paused.json: an entry's earlier pauses kept (each [at, resumed]), the latest


def _small(name: str, value: object) -> bool:
    """An unknown field small enough for a verb to keep: its value nested UNKNOWN_DEPTH containers deep at most (a
    string or number is 0, {"a": 1} is 1; looked at without recursion, so a value nested 1400 deep never raises), and
    {name: value} UNKNOWN_BYTES at most as compact JSON (separators "," and ":", ensure_ascii False) in UTF-8 bytes."""
    todo, seen = [(value, 0)], 0
    while todo:
        v, d = todo.pop()
        seen += 1
        if seen > UNKNOWN_BYTES:                          # each item is a byte of JSON at least
            return False
        if isinstance(v, (dict, list)):
            if d + 1 > UNKNOWN_DEPTH:
                return False
            todo += [(x, d + 1) for x in (v.values() if isinstance(v, dict) else v)]
    return len(json.dumps({name: value}, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) <= UNKNOWN_BYTES


def read_paused(path: Path, keep: bool = False) -> tuple[dict, str | None, str | None]:
    """paused.json as {pack: {"*" | trigger: {by, reason, at[, resumed, earlier]}}} (active() the pauses still on), a
    warning when it cannot be read, and one when it named fields this runner does not know.
    No file: nothing paused, no warning. Not JSON, or not that shape anywhere in it: nothing paused (no half of it is
    trusted), and the warning says so. Its top-level "format" (PAUSED_FORMAT, versioned as a Kubernetes
    object's apiVersion is): none is format 1, a newer one than this runner reads (a runner
    rolled back after a newer one wrote it) is unreadable. An entry's field this runner does not know (a newer runner's)
    is never part of a pause (it changes nothing) and the known ones are checked as ever. A scan (keep False) drops every
    unknown field, so none reaches state.json or status.json, and the third value names them; a verb (keep True) keeps a
    small one (_small; UNKNOWN_MAX an entry, the first in sorted name order) to write back, as protobuf (3.5 on) keeps unknown fields when it writes a
    message back, so an older runner's pause or resume does not delete a newer runner's field; the third value then names
    the ones dropped as too big."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {}, None, None
    except OSError as e:
        return {}, f"{PAUSED} cannot be read ({type(e).__name__}): nothing is paused until it can", None
    try:                                                  # not UTF-8 (a hand edit saved in another encoding), not JSON,
        doc = json.loads(raw.decode("utf-8"))             # nested past the parser's depth: never raised
    except (ValueError, RecursionError) as e:
        return {}, (f"{PAUSED} is not UTF-8 JSON ({type(e).__name__}: {str(e)[:120]}): nothing is paused until it is "
                    "fixed or removed"), None
    fmt = doc.pop("format", 1) if isinstance(doc, dict) else 1
    if type(fmt) is not int or fmt < 1:
        return {}, (f"{PAUSED}'s format is not a whole number from 1 ({str(fmt)[:40]!r}): nothing is paused until it is "
                    "fixed or removed"), None
    if fmt > PAUSED_FORMAT:
        return {}, (f"{PAUSED} is format {fmt}, newer than this runner reads (format {PAUSED_FORMAT}; a newer runner wrote "
                    "it): nothing is paused until it is removed or the newer runner is back"), None
    if not isinstance(doc, dict) or not all(
            isinstance(p, str) and isinstance(ts, dict) and all(isinstance(t, str) and t and _entry_ok(e)
                                                                for t, e in ts.items())
            for p, ts in doc.items()):
        return {}, (f"{PAUSED} is not {{pack: {{\"*\" | trigger: {{by, reason, at[, resumed, earlier]}}}}}} (by and reason "
                    f"text of at most {TEXT_MAX} characters, at and resumed ISO times): nothing is paused until it is fixed "
                    "or removed"), None
    unknown, dropped, out = [], [], {}
    for p, ts in doc.items():
        out[p] = {}
        for t, e in ts.items():
            out[p][t] = {k: e[k] for k in FIELDS if k in e}
            kept = 0
            for k in sorted(k for k in e if k not in FIELDS):
                unknown.append(f"{p}/{t}: {k}"[:80])
                if kept < UNKNOWN_MAX and _small(k, e[k]):
                    kept += 1
                    if keep:
                        out[p][t][k] = e[k]
                else:
                    dropped.append(unknown[-1])
    said = lambda xs: f"{'; '.join(xs[:10])}{'; ...' if len(xs) > 10 else ''}"   # noqa: E731
    if keep:
        return out, None, (f"{PAUSED}: fields this runner does not know dropped as too big to keep (nested over "
                           f"{UNKNOWN_DEPTH}, over {UNKNOWN_BYTES} bytes, over {UNKNOWN_MAX} an entry): {said(dropped)}"
                           if dropped else None)
    return out, None, (f"{PAUSED} names fields this runner does not know, ignored (a newer runner's?): {said(unknown)}"
                       + (f"; too big to keep, a pause or resume drops: {said(dropped)}" if dropped else "")
                       if unknown else None)


def _iso_ok(x: object) -> bool:
    if not isinstance(x, str) or len(x) > 40:
        return False
    try:
        return parse(x).tzinfo is not None
    except ValueError:
        return False


def _entry_ok(e: object) -> bool:
    """One paused.json entry: by, reason (text, 1..TEXT_MAX characters) and at (an ISO time with its zone, when the pause
    started); once resumed, `resumed` (an ISO time); `earlier`, the same trigger's earlier pauses [[at, resumed], ...] (at
    most EARLIER_MAX). Any of them otherwise (a number, a list, a value nested 1400 deep that the scan's state.json or
    status.json could not be written with) makes the whole file unreadable, never raised; a field not
    among them is not looked at here (read_paused drops it)."""
    return (isinstance(e, dict) and {"by", "reason", "at"} <= set(e)
            and _iso_ok(e["at"]) and all(isinstance(e[k], str) and 0 < len(e[k]) <= TEXT_MAX for k in ("by", "reason"))
            and ("resumed" not in e or _iso_ok(e["resumed"]))
            and ("earlier" not in e or isinstance(e["earlier"], list) and len(e["earlier"]) <= EARLIER_MAX and all(
                isinstance(w, list) and len(w) == 2 and all(_iso_ok(x) for x in w) for w in e["earlier"])))


def active(doc: dict) -> dict:
    """paused.json's pauses still on: {pack: {"*" | trigger: entry}}, a resumed entry left out (it is kept only for the
    times it covered, windows())."""
    out = {p: {t: e for t, e in ts.items() if "resumed" not in e} for p, ts in doc.items() if isinstance(ts, dict)}
    return {p: ts for p, ts in out.items() if ts}


def windows(doc: dict, pack: str, trigger: str) -> list[tuple[datetime, datetime | None, str]]:
    """The times a trigger was paused, by its pack's pause and its own: [(from, until or None while on, by)], from `at`
    (the pause) until `resumed` (a planned time is skipped by when it was planned, never by when a scan
    saw it)."""
    out = []
    for k in (WHOLE, trigger):
        e = (doc.get(pack) or {}).get(k)
        if e:
            out += [(parse(a), parse(b), e["by"]) for a, b in e.get("earlier") or ()]
            out.append((parse(e["at"]), parse(e["resumed"]) if e.get("resumed") else None, e["by"]))
    return out


def paused_by(wins: list, planned: datetime) -> str | None:
    """Who had paused it at that planned time (a window's from <= planned < until), else None."""
    for a, b, by in wins:
        if a <= planned and (b is None or planned < b):
            return by
    return None


def write_paused(path: Path, doc: dict) -> None:
    """paused.json written whole: a temporary file, fsynced, renamed over it, the folder fsynced (a power cut
    leaves the old file or the new one, never an empty one), with its "format" (PAUSED_FORMAT). 0600. The caller holds paused.lock (one temporary name)."""
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({**doc, "format": PAUSED_FORMAT}, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    d = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(d)
    finally:
        os.close(d)


def declared_ids(pack: declared.Pack) -> tuple[set[str], set[str]]:
    """(the trigger ids the runner plans, those it holds as written badly): what `pause` accepts for a pack."""
    trigs, warn = pack.triggers()
    bad = {w[len(pack.name) + 10:].split(" ", 1)[0] for w in warn
           if w.startswith(f"{pack.name}: trigger ") and w.endswith(declared.CHECK_HINT)}
    return {t.id for t in trigs}, bad


def _digest(entry: dict) -> str:
    """Who and why of a pause, short: a notice is told again when either changes."""
    import hashlib
    return hashlib.sha256(json.dumps([entry.get("by"), entry.get("reason")], ensure_ascii=False).encode()).hexdigest()[:12]


@dataclasses.dataclass(frozen=True)
class Where:
    home: Path
    data: Path
    components: Path
    scheduler: tuple[str, ...]
    python: str = "python3"

    @classmethod
    def here(cls, home: str | Path | None = None) -> "Where":
        h = Path(home or os.environ.get("ZYLOS_DIR") or Path.home() / "zylos")
        return cls(home=h, data=h / "components" / NAME, components=h / ".zylos" / "components.json",
                   scheduler=("node", str(h / ".claude" / "skills" / "scheduler" / "scripts" / "cli.js")))


@dataclasses.dataclass
class Run:
    key: str
    pack: str
    trigger: str
    planned: str
    started: datetime
    deadline: datetime | None
    pid: int
    start: str | None
    lock: Path
    out: Path
    err: Path
    skill: str
    data: str
    words: list
    popen: subprocess.Popen | None = None
    term_at: datetime | None = None
    killed: bool = False
    kept: Path | None = None
    recorded: bool = False
    last_poll_error: str | None = None


class Runner:
    def __init__(self, where: Where, clock: Callable[[], datetime] | None = None):
        self.w = where
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        for d in (where.data, where.data / "locks", where.data / "running", where.data / "tails"):
            d.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(d, 0o700)
        self.cfg = _config(where)
        try:
            self.state = json.loads((where.data / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.state = {}
        for k in ("last", "failing", "told", "tz", "results", "pending", "behind", "started", "late", "holds", "done_at",
                  "seen", "unjudged"):
            self.state.setdefault(k, {})
        self.running: dict[str, Run] = {}
        self.packs: dict[str, dict] = {}
        self.warnings: list[str] = []
        self.poll_errors: dict[str, tuple[str, str]] = {}  # signature and redacted diagnostic
        self.poll_failure: str | None = None
        self.watch_task: str | None = None                # the scheduler task WATCH_TASK: ok, missing, paused
        self.scanned: datetime | None = None              # when a scan last ended well (status.json `scanned`)
        self.paused: dict[str, dict] = {}                 # this scan's pauses still on
        self.judged: set[str] = set()                     # this scan's triggers that declare expect_within
        self.pause_doc: dict[str, dict] = {}              # this scan's paused.json, resumed entries too (windows())

    # ---- files

    def save(self) -> None:
        _private(self.w.data / "state.json", self.state)

    def ledger(self, doc: dict) -> None:
        now = self.clock()
        day = now.date().isoformat()
        path = self.w.data / "ledger.jsonl"
        if self.state.get("ledger_day") != day:
            self._trim(path, now)
            self.state["ledger_day"] = day
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": iso(now), **doc}, ensure_ascii=False, sort_keys=True) + "\n")

    def _trim(self, path: Path, now: datetime) -> None:
        cut = iso(now - timedelta(days=KEEP_DAYS))
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        keep = [x for x in lines if _at(x) >= cut]
        if len(keep) != len(lines):
            _write_lines(path, keep)
        for d in (self.w.data / "tails").iterdir():
            if d.is_dir() and d.name < cut[:10]:
                for f in d.iterdir():
                    f.unlink(missing_ok=True)
                d.rmdir()

    def status(self) -> dict:
        warnings = self.warnings + [f"{key}: poll raised {error}" for key, (_, error) in self.poll_errors.items()]
        if self.poll_failure is not None:
            warnings.append(f"the poll raised {self.poll_failure}")
        doc = {"format": STATUS_FORMAT, "heartbeat": iso(self.clock()), "scanned": iso(self.scanned) if self.scanned else None,
               "watch_task": self.watch_task, "pid": os.getpid(), "config": self.cfg,
               "packs": self.packs, "warnings": warnings,
               "running": [{"pack": r.pack, "trigger": r.trigger, "planned": r.planned, "started": iso(r.started),
                            "pid": r.pid, "adopted": r.popen is None} for r in self.running.values()]}
        _private(self.w.data / "status.json", doc)
        return doc

    # ---- notices

    def connections(self, data: str | Path) -> dict:
        return connections(data)

    def tell(self, skill: str | Path, data: str | Path, words, about: str, body: str = "") -> dict:
        return tell(self.w, skill, data, words, about, body)

    def once(self, pack: declared.Pack, code: str, text: str, words=None, tag: str = "") -> None:
        """Tell a pack's words once per (pack, code[, tag]) until cleared."""
        k = f"{pack.name}|{code}{'|' + tag if tag else ''}"
        if k in self.state["told"]:
            return
        sent = self.tell(pack.skill, pack.data, words if words is not None else pack.settles,
                         f"agent-flow runner: {code}", text)
        self.state["told"][k] = {"at": iso(self.clock()), "ok": sent["ok"]}
        self.ledger({"pack": pack.name, "result": "told", "code": code, "ok": sent["ok"], "detail": sent["detail"]})
        self.save()

    def clear(self, pack: declared.Pack, code: str) -> None:
        gone = [k for k in self.state["told"] if k == f"{pack.name}|{code}" or k.startswith(f"{pack.name}|{code}|")]
        for k in gone:
            del self.state["told"][k]
        if gone:
            self.save()

    # ---- the scan

    def scheduled(self) -> list[str] | None:
        """The scheduler's task names (`list --json`), None when it cannot be read; self.watch_task says how the watch's
        own task WATCH_TASK is there: ok, missing, paused (each of that name paused), None (not read)."""
        self.watch_task = None
        try:
            p = call([*self.w.scheduler, "list", "--json"], capture_output=True, text=True, timeout=CALL_TIMEOUT)
            if p.returncode != 0:
                return None
            tasks = [t for t in json.loads(p.stdout or "[]") if isinstance(t, dict)]
        except (OSError, ValueError, subprocess.TimeoutExpired, AttributeError, TypeError):
            return None
        mine = [t for t in tasks if t.get("name") == WATCH_TASK]
        self.watch_task = "missing" if not mine else "paused" if all(t.get("status") == "paused" for t in mine) else "ok"
        return [str(t.get("name") or "") for t in tasks]

    def scan(self) -> dict:
        now = self.clock()
        packs, self.warnings = declared.packs(self.w.components, skip=NAME)
        self.pause_doc, bad, ignored = read_paused(self.w.data / PAUSED)
        self.paused = active(self.pause_doc)
        if bad or ignored:
            self.warnings.append(bad or ignored)
        run_here = {p.name for p in packs if p.taken}
        for name in sorted(set(self.paused) - run_here):  # kept: a pack paused, then removed and added again (a rollback)
            self.warnings.append(f"{PAUSED} pauses {name}, which is not installed or not run by this runner: kept, it holds "
                                 f"{name} again once installed; `runner.py resume {name}` drops it")
        names = self.scheduled()
        if self.watch_task in ("missing", "paused"):
            self.warnings.append(f"the scheduler task {WATCH_TASK} is {self.watch_task}: nobody is told when this runner "
                                 f"stops (runner_down). In a terminal: python3 ~/zylos/.claude/skills/{NAME}/runner.py "
                                 "watch --register (it adds the task, or resumes a paused one)")
        self.packs = {}
        self.judged = set()
        holds: dict[str, dict] = {}                       # this scan's holds, by pack or pack|trigger
        for pack in packs:
            st = {"taken": pack.taken, "held": None, "triggers": {}}
            self.packs[pack.name] = st
            prefix = f"{pack.install_name}."
            if not pack.taken:
                if names is not None and pack.scheduled and not any(n.startswith(prefix) for n in names):
                    st["held"] = "runner_unscheduled_pack"
                    self.once(pack, "runner_unscheduled_pack", f"{pack.name} (engine {pack.doc.get('engine')}) is older "
                              "than 0.5.0, so this runner does not run its schedule, and the scheduler holds no prompt of "
                              "it either: nothing runs it on time. In a terminal, in its folder, run `node "
                              "hooks/post-install.js` (it registers its prompts), then its doctor.")
                elif names is not None:
                    self.clear(pack, "runner_unscheduled_pack")
                continue
            paused = self.paused.get(pack.name) or {}
            self._resumed(pack, paused)
            self._unreadable(pack, st, bad)
            if WHOLE in paused:                           # a person paused it: whatever else holds it, this says why
                st["held"] = "runner_paused"
                st["paused"] = paused[WHOLE]
                stale = sorted(n for n in names or () if n.startswith(prefix))
                if stale:                                 # the old prompts are not the runner's to pause
                    self.warnings.append(f"{pack.name} is paused, but its scheduler prompts ({', '.join(stale)}) still run "
                                         "its tasks: in a terminal, in its folder, `node hooks/post-install.js` removes them")
                self.once(pack, "runner_paused", self._paused_text(pack.name, None, paused[WHOLE], stale),
                          tag=f"{WHOLE}|{_digest(paused[WHOLE])}")
                self._pack_held(pack, st, now, holds, paused[WHOLE])
                continue
            if names is None:
                st["held"] = "runner_scheduler_list_failed"
                self.once(pack, "runner_scheduler_list_failed", "The scheduler's `list --json` failed, so this runner "
                          "cannot tell whether an older prompt of this pack would run it too: nothing of it starts until "
                          "the list reads again (late, never twice).")
                self._pack_held(pack, st, now, holds)
                continue
            self.clear(pack, "runner_scheduler_list_failed")
            stale = sorted(n for n in names if n.startswith(prefix))
            if stale:
                st["held"] = "runner_stale_scheduler_tasks"
                self.once(pack, "runner_stale_scheduler_tasks", f"{pack.name} still has scheduler prompts "
                          f"({', '.join(stale)}): they run its tasks, not this runner, so nothing runs twice. To hand them "
                          "to the runner, in a terminal, in its folder, run `node hooks/post-install.js` (it removes "
                          "them); the next scan takes the pack.")
                self._pack_held(pack, st, now, holds)
                continue
            self.clear(pack, "runner_stale_scheduler_tasks")
            trigs, warn = pack.triggers()
            self.warnings += warn
            for w in warn:                                # skipped as written: held, so the pack's doctor says so
                if w.startswith(f"{pack.name}: trigger ") and w.endswith(declared.CHECK_HINT):
                    tid = w[len(pack.name) + 10:].split(" ", 1)[0]
                    key = f"{pack.name}|{tid}"            # `why` here is the warning itself
                    st["triggers"][tid] = {**self._lateness(key, None, None, False, now, None), "held": "runner_trigger_bad",
                                           "why": w, **self._expect(pack, None, key, now, "runner_trigger_bad")}
                    holds[key] = {"code": "runner_trigger_bad"}
            for tid in sorted(set(paused) - {WHOLE} - {t.id for t in trigs} - set(st["triggers"])):
                self.warnings.append(f"{pack.name}: {PAUSED} pauses trigger {tid}, which the pack does not declare: "
                                     "nothing is paused by it (runner.py status lists the pack's triggers)")
            for t in trigs:
                try:
                    got = self.plan(pack, t, now)
                except Exception as e:                    # one trigger's own (a cron line that never fires): held alone
                    self.warnings.append(f"{pack.name}: trigger {t.id} cannot be planned ({type(e).__name__}: {e}): held "
                                         f"{declared.CHECK_HINT}")
                    got = {"held": "runner_trigger_bad"}
                key = f"{pack.name}|{t.id}"
                if got.get("held"):
                    holds[key] = {"code": got["held"], **({"missing": got["missing"]} if got.get("missing") else {}),
                                  **({k: got["paused"].get(k) for k in ("by", "reason")} if got.get("paused") else {})}
                tz, known = self._known_zone(pack, t)
                st["triggers"][t.id] = {**got, "last": self.state["results"].get(key),
                                        **({"pending": self.state["pending"][key]} if key in self.state["pending"] else {}),
                                        **self._lateness(key, t, tz, known, now, got.get("held")),
                                        **self._expect(pack, t, key, now, got.get("held"), got.get("missing"))}
        for pack in packs:                                # a pack not taken has no trigger here: its hold is the pack's
            if not pack.taken and self.packs[pack.name]["held"]:
                holds[pack.name] = {"code": self.packs[pack.name]["held"]}
        self._holds(holds, now)
        self._forget([p for p in packs if p.taken])
        self._forget_gone(run_here)
        self.save()
        self.scanned = now                                # a scan that ended well: what `watch` judges
        return self.status()

    # ---- how late (recorded only)

    def _paused_text(self, pack: str, trigger: str | None, entry: dict, stale: list[str] = ()) -> str:
        what = f"{trigger} of {pack}" if trigger else f"{pack} (all its triggers and tasks)"
        verb = f"runner.py resume {pack}" + (f" {trigger}" if trigger else "")
        return (f"{what} is paused by {entry.get('by')} at {entry.get('at')}: {entry.get('reason')}. Nothing of it starts "
                f"on time until `{verb}`; a run already going is not stopped. The planned times passed while paused are "
                "skipped, not caught up: after the resume the next planned time runs as usual."
                + (f" Its old scheduler prompts ({', '.join(stale)}) still run its tasks, which this pause cannot stop: in "
                   "a terminal, in its folder, `node hooks/post-install.js` removes them." if stale else ""))

    def _resumed(self, pack: declared.Pack, paused: dict) -> None:
        """The runner_paused notices of what is no longer paused, or paused by another person or for another reason,
        cleared: a new pause, or a new who or why, is told again (nothing is told on resume: the ledger's `held` end line
        and status say it)."""
        live = {f"{pack.name}|runner_paused|{t}|{_digest(e)}" for t, e in paused.items()}
        gone = [k for k in self.state["told"] if k not in live and
                (k == f"{pack.name}|runner_paused" or k.startswith(f"{pack.name}|runner_paused|"))]
        for k in gone:
            del self.state["told"][k]

    def _unreadable(self, pack: declared.Pack, st: dict, bad: str | None) -> None:
        """paused.json cannot be read, so nothing is paused (fail-open, note 560977): a pack it had paused (a
        runner_paused hold of the pack or of a trigger) is told once that it runs again, and status says so while the
        file stays unreadable (the pack's doctor warns); cleared once it reads again."""
        k = f"{pack.name}|runner_paused_unreadable"
        if bad is None:
            self.clear(pack, "runner_paused_unreadable")
            return
        was = any(v.get("code") == "runner_paused" for h, v in self.state["holds"].items()
                  if h == pack.name or h.startswith(f"{pack.name}|"))
        if was or k in self.state["told"]:
            st["paused_unreadable"] = bad
            self.once(pack, "runner_paused_unreadable", f"{pack.name} was paused, but this runner cannot read its "
                      f"{PAUSED} now ({bad}), so nothing is paused: {pack.name} runs again on its schedule. Fix the file "
                      "or remove it, then pause it again (`runner.py pause`) if it should stay paused.")

    def _pack_held(self, pack: declared.Pack, st: dict, now: datetime, holds: dict, paused: dict | None = None) -> None:
        """A taken pack held as a whole: the hold is the pack's (one ledger line), its triggers' own holds are not judged
        this scan (kept as they were), and each trigger is listed with how late it is, `held` and `why` the pack's code (an
        older doctor, shipped in a pack, then warns `is held`, not ok with `next None`)."""
        code = st["held"]
        holds[pack.name] = {"code": code, **({k: paused.get(k) for k in ("by", "reason")} if paused else {})}
        for k, v in self.state["holds"].items():
            if k.startswith(f"{pack.name}|"):
                holds[k] = {x: y for x, y in v.items() if x != "since"}
        trigs, _ = pack.triggers()
        for t in trigs:
            key = f"{pack.name}|{t.id}"
            tz, known = self._known_zone(pack, t)
            if paused:                                    # paused is a stop, not a fault: skipped, never late
                self._paused_skip(pack, t, now, paused)
            else:
                self._held_late(key, t, tz, known, code, now)
            st["triggers"][t.id] = {"last": self.state["results"].get(key),
                                    **({"pending": self.state["pending"][key]} if key in self.state["pending"] else {}),
                                    **self._lateness(key, t, tz, known, now, code), "held": code,
                                    **self._expect(pack, t, key, now, code)}

    def _expect(self, pack: declared.Pack, t: declared.Trigger | None, key: str, now: datetime, held: str | None,
                missing: list | None = None) -> dict:
        """status.json's last_done, expect_within and overdue for one trigger, and its runner_expect_within notice: overdue when now - the latest of state.json `done_at` (its last done), `seen` (when this
        runner first saw it) and the latest `resumed` paused.json keeps for it or its pack (_resumed_at) is above
        expect_within; told once (the trigger's notify words, else the pack's settles) until
        a done clears it (finish). Not judged (overdue None, nothing told): no expect_within, a trigger paused by a person
        (runner_paused) or a pack whose old scheduler prompts run it (runner_stale_scheduler_tasks: this runner does not
        see its runs); for those `seen` moves to now and, at the first scan that judges them again (the resume), to
        that scan, so the time they were held is not counted and the window starts again at the resume (a paused.json
        that stops reading, runner_paused_unreadable, is a resume too: the pause was deliberate). Held otherwise
        (runner_task_requires: a connection was cleared) it is judged and told. A run of it going that started after it
        was already overdue (the catch-up after the runner was down, started this scan) is waited for: not judged until it
        ends; one going since before (it hangs) is judged, the notice says since when."""
        done = self.state["done_at"].get(key)
        out = {"last_done": done, "expect_within": t.expect_within if t is not None else None, "overdue": None}
        if t is None or t.expect_within is None:
            return out
        self.judged.add(key)                              # declares expect_within this scan (_forget: the others)
        if held in ("runner_paused", "runner_stale_scheduler_tasks"):
            self.state["seen"][key] = iso(now)
            self.state["unjudged"][key] = iso(now)
            return out
        if self.state["unjudged"].pop(key, None):       # resumed: its window starts again now
            self.state["seen"][key] = iso(now)
        seen = self.state["seen"].setdefault(key, iso(now))
        since = max([parse(x) for x in (done, seen) if x] + self._resumed_at(pack.name, t.id))
        run = self.running.get(key)
        if run is not None and run.started >= since + timedelta(seconds=t.expect_within):
            return out                                    # its catch-up is going (started after it was due,
                                                          # this scan's too): judged once it ends
        out["overdue"] = (now - since).total_seconds() > t.expect_within
        if out["overdue"]:
            last = self.state["results"].get(key) or {}
            self._overdue(pack, t, now, f"{t.id} of {pack.name} has not been done for more than "
                      f"{span(t.expect_within)} (host.json expect_within {t.expect_within} seconds): "
                      + (f"last done {done}" if done else f"not done since this runner first saw it at {seen}")
                      + (f"; it is held: {held}" + (f" (connections not set: {', '.join(missing)})" if missing else "")
                         if held else "")
                      + (f"; a run of it is going since {iso(run.started)} (planned {run.planned})" if run else "")
                      + (f"; its last run (planned {last.get('planned')}) {last.get('result')}"
                         + (f" ({last['code']})" if last.get("code") else "") if last else "; no run of it yet")
                      + ". Told once; told again when it is done (runner.py status, ledger.jsonl).")
        return out

    def _overdue(self, pack: declared.Pack, t: declared.Trigger, now: datetime, text: str) -> None:
        """The runner_expect_within notice: sent one word at a time (its notify words, else the pack's
        settles), state.json `told` keeping a retry record per word (retry_note: first, last, tries, ok) and `ok` / `at`
        (whether, and when first, any word got it). A word not sent is tried again alone at the next scans with watch's
        backoff (retry_due, a scan for a tick) and given up RETRY_GIVE_UP after its first try (a `told` ledger line with
        `gave_up`); a word that got it is never told again. A done clears it (finish); "recovered" is told then only when
        some word got it."""
        k = f"{pack.name}|runner_expect_within|{t.id}"
        recs = dict((self.state["told"].get(k) or {}).get("words") or {})
        for word in dict.fromkeys(t.notify or pack.settles):
            rec = recs.get(word)
            if retry_give_up(rec, now):
                self.ledger({"pack": pack.name, "trigger": t.id, "result": "told", "code": "runner_expect_within",
                             "word": word, "ok": False, "gave_up": True, "tries": rec.get("tries"),
                             "first": rec.get("first")})
            if not retry_due(rec, now, SCAN):
                continue
            sent = self.tell(pack.skill, pack.data, [word], "agent-flow runner: runner_expect_within", text)
            recs[word] = retry_note(rec, now, sent)
            self.ledger({"pack": pack.name, "trigger": t.id, "result": "told", "code": "runner_expect_within",
                         "word": word, "ok": sent["ok"], "detail": sent["detail"], "tries": recs[word]["tries"]})
        got = sorted(r["last"] for r in recs.values() if r.get("ok"))   # sent at its last try
        self.state["told"][k] = {"words": recs, "ok": bool(got), "at": got[0] if got else None}
        self.save()

    def _forget(self, packs: list[declared.Pack]) -> None:
        """a trigger of a pack this scan took that no longer declares expect_within (its task removed, or just
        its expect_within) has its 1a keys cleared (state.json `seen`, `unjudged`, the told runner_expect_within record):
        declared again later, it is judged from the scan that sees it again, and told again when overdue. `done_at`
        stays (status.json's last_done; the window is the latest of it and `seen`, so an old one never counts alone). A
        pack this scan did not take is _forget_gone's."""
        for pack in packs:
            mine = f"{pack.name}|"
            for k in [k for k in self.state["seen"] if k.startswith(mine) and k not in self.judged]:
                del self.state["seen"][k]
            for k in [k for k in self.state["unjudged"] if k.startswith(mine) and k not in self.judged]:
                del self.state["unjudged"][k]
            told = f"{pack.name}|runner_expect_within|"
            for k in [k for k in self.state["told"] if k.startswith(told) and mine + k[len(told):] not in self.judged]:
                del self.state["told"][k]

    def _forget_gone(self, run_here: set[str]) -> None:
        """a pack no longer run by this runner (gone from components.json, a host.json no longer
        agent-flow.host/1, or an engine older than 0.5.0) has its 1a keys cleared too, as a trigger that stops declaring
        expect_within (_forget): installed again later, it is judged from the scan that sees it again (not overdue at
        once) and told again once overdue. Kept when components.json cannot be read, and for a pack whose host.json
        cannot be read for now (declared.packs warns `<pack>: host.json cannot be read`)."""
        if any(w.startswith(f"{self.w.components}: cannot be read") for w in self.warnings):
            return
        keep = run_here | {w.split(": host.json cannot be read", 1)[0] for w in self.warnings
                           if ": host.json cannot be read (" in w}
        for part in ("seen", "unjudged", "told"):
            for k in [k for k in self.state[part] if k.split("|", 1)[0] not in keep
                      and (part != "told" or k.split("|")[1:2] == ["runner_expect_within"])]:
                del self.state[part][k]

    def _resumed_at(self, pack: str, trigger: str) -> list[datetime]:
        """The latest resume of a trigger's own pause or its pack's that paused.json still keeps (`resumed`, or an `earlier`
        pause's end); [] when none (a pause paused and resumed while no scan saw it, the
        runner down or between two scans, still restarts the expect_within window at its resume)."""
        ends = [b for _, b, _ in windows(self.pause_doc, pack, trigger) if b is not None]
        return [max(ends)] if ends else []

    def _paused_skip(self, pack: declared.Pack, t: declared.Trigger, now: datetime, entry: dict) -> None:
        """A paused trigger (its own pause or its pack's): time paused is a deliberate
        stop, not a fault. Each planned time that passes is judged by when it was planned, not by when a
        scan saw it: one planned while paused (from the pause's `at`) is skipped, one `skipped_paused` ledger line per scan
        that passed any (count, first, planned, who), never `missed`; one planned before the pause started that no scan
        saw (the runner was not running) is missed as such a gap always is, never run now (it is paused). state.json `last`
        moves on past both, as a first seen trigger's does. A planned time held back before the pause (pending, deferred
        or busy) is skipped with them, so no notice names the run it waited behind. How late it already was (state.json
        `late`) is kept as it was: the skipped times are not counted, a resume goes on from there. Nothing
        of it is caught up on resume: the next planned time runs as usual."""
        key = f"{pack.name}|{t.id}"
        held = self._drop_held(key)
        skipped = [parse(held)] if held is not None else []
        missed = []
        last = self.state["last"].get(key)
        tz, known = self._known_zone(pack, t)
        if last is None or not known:                     # nothing to step from (first seen, a zone not known): from now
            self.state["last"][key] = iso(now)
        else:
            x = parse(last)
            wins = windows(self.pause_doc, pack.name, t.id)
            try:
                while len(skipped) + len(missed) < 100000:
                    n = cron.next_run(t.cron, x, tz)
                    if n > now:
                        break
                    (skipped if paused_by(wins, n) else missed).append(n)
                    x = n
            except Exception:                             # a cron line that cannot be stepped: from now, never raised
                x = now
            self.state["last"][key] = iso(x)
        if missed:                                        # before the pause: a runner gap (or the hold it had then)
            self.ledger({"pack": pack.name, "trigger": t.id, "result": judge.MISSED, "count": len(missed),
                         "first": iso(missed[0]), "planned": iso(missed[-1]), "catchup": t.catchup})
            was = (self.state["late"].get(key) or {}).get("why")
            other = next((h["code"] for h in (self.state["holds"].get(pack.name), self.state["holds"].get(key))
                          if h and h.get("code") != "runner_paused"), None)
            self._late(key, missed[0], was if was and other else "runner_gap")
        if skipped:
            self.ledger({"pack": pack.name, "trigger": t.id, "result": judge.SKIPPED_PAUSED, "code": "runner_paused",
                         "count": len(skipped), "first": iso(skipped[0]), "planned": iso(skipped[-1]),
                         "by": entry.get("by")})

    def _drop_held(self, key: str) -> str | None:
        """The planned time held back (pending, deferred or busy) dropped as skipped by a pause, and returned. How late it
        was is frozen, never cleared: the start held back and skipped is not counted as missed."""
        self.state["behind"].pop(key, None)
        held = self.state["pending"].pop(key, None)
        if held is not None and key in self.state["late"]:
            cur = self.state["late"][key]
            cur["skipped"] = sorted(set(cur.get("skipped") or ()) | {held})[-EARLIER_MAX:]
            cur.pop("counted", None)                      # counted again from due_since, without it
        return held

    def _known_zone(self, pack: declared.Pack, t: declared.Trigger):
        """(tzinfo, True) as plan() would use it, read only (no verb called, nothing told); (None, False) when not known: a
        zone verb with no cached answer, a bad name. tzinfo None with True is the host's zone."""
        from zoneinfo import ZoneInfo
        if t.tz is None:
            return None, True
        name = t.tz if isinstance(t.tz, str) else (self.state["tz"].get(f"{pack.name}|{t.tz['verb']}") or {}).get("tz")
        try:
            return (ZoneInfo(name), True) if name else (None, False)
        except (ValueError, KeyError, OSError):
            return None, False

    def _late(self, key: str, planned: datetime | str, why: str) -> None:
        """A planned time of `key` not started (on time): the streak's oldest planned time is kept, the reason is the latest."""
        p = planned if isinstance(planned, str) else iso(planned)
        cur = self.state["late"].get(key) or {}
        self.state["late"][key] = {**cur, "since": min(cur.get("since") or p, p), **_reason(cur, why)}

    def _held_late(self, key: str, t: declared.Trigger, tz, known: bool, code: str, now: datetime) -> None:
        """A held trigger: its first planned time after the last one handled, once due, starts (or joins) its streak."""
        last = self.state["last"].get(key)
        if last is not None and known:
            try:
                first = cron.next_run(t.cron, parse(last), tz)
            except Exception:                             # recording never stops a scan: no streak start then
                first = None
            if first is not None and first <= now:
                self._late(key, first, code)
                return
        if key in self.state["late"]:
            self.state["late"][key].update(_reason(self.state["late"][key], code))

    def _lateness(self, key: str, t: declared.Trigger | None, tz, known: bool, now: datetime, held: str | None) -> dict:
        """The status.json fields of how late `key` is (module docstring). Never raises: a cron line that cannot be
        stepped leaves missed_in_row and interval_minutes None (recording never stops a scan)."""
        try:
            return self._lateness_of(key, t, tz, known, now, held)
        except Exception:
            return self._lateness_of(key, None, None, False, now, held)

    def _lateness_of(self, key: str, t: declared.Trigger | None, tz, known: bool, now: datetime, held: str | None) -> dict:
        late = self.state["late"].get(key) or {}
        since = late.get("since")
        out = {"last_started": self.state["started"].get(key), "due_since": since, "late_minutes": 0, "missed_in_row": 0,
               "interval_minutes": None, "why": held or (late.get("why") if since else None),
               "reasons": (late.get("reasons") or ([late["why"]] if late.get("why") else [])) if since else []}
        if not since:
            return out
        s = parse(since)
        out["late_minutes"] = max(0, int((now - s).total_seconds() // 60))
        if t is None or not known:
            out["missed_in_row"] = None
            return out
        nxt = cron.next_run(t.cron, s, tz)
        out["interval_minutes"] = int((nxt - s).total_seconds() // 60)
        pack, _, tid = key.partition("|")                 # a time planned while paused, or held back and skipped by a
        wins, gone = windows(self.pause_doc, pack, tid), set(late.get("skipped") or ())   # pause: not counted
        c = late.get("counted") or {}                     # the streak's planned times up to now, counted once
        schedule = f"{t.cron}|{tz or ''}"                 # kept for one schedule: a changed cron or zone counts again
        if (c.get("from") == since and c.get("schedule") == schedule and isinstance(c.get("n"), int) and c.get("upto")
                and parse(c["upto"]) <= now):
            latest, n = parse(c["upto"]), c["n"]          # From the last one counted, not from due_since
        else:
            latest, n = s, 1
        last = latest                                     # the latest counted (not paused) planned time
        steps = 0
        while steps < 100000:
            x = cron.next_run(t.cron, latest, tz)
            if x > now:
                break
            latest, steps = x, steps + 1
            if not paused_by(wins, x) and iso(x) not in gone:
                last, n = x, n + 1
        late["counted"] = {"from": since, "upto": iso(latest), "n": n, "schedule": schedule}
        latest = last
        run = self.running.get(key)
        may = iso(latest) in (self.state["pending"].get(key), run.planned if run else None) or (
            held not in (None, "runner_paused") and (t.catchup == "latest" or (now - latest).total_seconds() <= ON_TIME))
        out["missed_in_row"] = n - (1 if may else 0)
        return out

    def _holds(self, holds: dict[str, dict], now: datetime) -> None:
        """`held` ledger lines for the holds that started, ended or changed since the last scan (never one per scan)."""
        old = self.state["holds"]
        new = {}
        for k, v in old.items():
            if (holds.get(k) or {}).get("code") != v.get("code"):
                pack, _, trig = k.partition("|")
                self.ledger({"pack": pack, **({"trigger": trig} if trig else {}), "result": judge.HELD, "hold": "end",
                             "code": v.get("code"), "since": v.get("since")})
        for k, v in holds.items():
            if (old.get(k) or {}).get("code") == v["code"]:
                new[k] = old[k]
                continue
            pack, _, trig = k.partition("|")
            self.ledger({"pack": pack, **({"trigger": trig} if trig else {}), "result": judge.HELD, "hold": "start", **v})
            new[k] = {**v, "since": iso(now)}
        self.state["holds"] = new

    def _holder(self, lock: Path) -> dict:
        """Who holds a trigger's lock that this runner did not take: its pid file (alive: the pid still the process it
        names) and the processes that have the lock file open (a leaked descriptor shows here, not in the pid file)."""
        doc = locks.read_pid(lock)
        pf = None
        if isinstance(doc, dict) and doc.get("pid"):
            try:
                alive = bool(doc.get("start")) and locks.proc_start(int(doc["pid"])) == doc.get("start")
            except (TypeError, ValueError):               # a pid file not written by this runner: said, never raised
                alive = False
            pf = {"pid": doc["pid"], "planned": doc.get("planned"), "alive": alive}
        return {"pid_file": pf, "processes": locks.holders(lock)}

    def plan(self, pack: declared.Pack, t: declared.Trigger, now: datetime) -> dict:
        key = f"{pack.name}|{t.id}"
        entry = (self.paused.get(pack.name) or {}).get(t.id)
        if entry is not None:                             # a person paused this trigger alone: held as requires is
            self._paused_skip(pack, t, now, entry)
            self.once(pack, "runner_paused", self._paused_text(pack.name, t.id, entry), tag=f"{t.id}|{_digest(entry)}")
            return {"held": "runner_paused", "paused": entry}
        if t.requires:
            have = self.connections(pack.data)
            missing = [e for e in t.requires if not have.get(e)]
            if missing:
                self._held_late(key, t, *self._known_zone(pack, t), "runner_task_requires", now)
                return {"held": "runner_task_requires", "missing": missing}
        tz, why = self.zone(pack, t, now)
        if why:
            self._held_late(key, t, *self._known_zone(pack, t), why, now)
            return {"held": why}
        last = self.state["last"].get(key)
        if last is None:                                  # first seen: nothing before now is run
            self.state["last"][key] = iso(now)
            return {"next": iso(cron.next_run(t.cron, now, tz))}
        due, x = [], parse(last)
        while len(due) < 100000:
            n = cron.next_run(t.cron, x, tz)
            if n > now:
                break
            due.append(n)
            x = n
        wins = windows(self.pause_doc, pack.name, t.id)   # a pause resumed since the last scan, or while the runner was
        skip = [n for n in due if paused_by(wins, n)]     # down: what was planned while paused is skipped, never run or
        if skip:                                          # missed; the rest as always
            due = [n for n in due if not paused_by(wins, n)]
            self.state["last"][key] = iso(max(skip + due))
        queued = self.state["pending"].get(key)           # a start queued before a pause that began
        since = [by for a, _, by in wins if queued is not None and parse(queued) <= a <= now]   # at or after it
        # counts as paused in [at, resumed), as paused_by judges it. A pause is over
        gone = [parse(self._drop_held(key))] if since else []   # now with no scan between that saw it, is skipped too
        if gone or skip:
            self.ledger({"pack": pack.name, "trigger": t.id, "result": judge.SKIPPED_PAUSED, "code": "runner_paused",
                         "count": len(gone + skip), "first": iso((gone + skip)[0]), "planned": iso((gone + skip)[-1]),
                         "by": paused_by(wins, skip[-1]) if skip else since[-1]})
        if not due:
            held = self.state["pending"].pop(key, None)   # held back or busy: tried again until its next planned time
            self.state["behind"].pop(key, None)
            if held is not None:
                self.launch(pack, t, parse(held), tz)
            self.save()
            return {"next": iso(cron.next_run(t.cron, now, tz))}
        latest, missed = due[-1], due[:-1]
        held = self.state["pending"].pop(key, None)       # a newer planned time came: the older one is missed, not run
        behind = self.state["behind"].pop(key, None)
        if held is not None:
            missed.insert(0, parse(held))
            if t.process is not None:                     # a flow's planned start lost is told, as a failure is (once);
                self.failed(key, pack.name, t.id, str(pack.skill), str(pack.data), list(t.notify or pack.settles),
                            judge.MISSED, None, f"{t.id} planned at {held} could not start before its next planned time: "
                            + (f"{behind} of the same pack was still running (one run of a pack at a time; a run that "
                               "hangs is ended by its timeout_minutes, or by the runner's task_timeout_minutes when it "
                               "names none)" if behind else
                               "the pack's flow.db lock was held by something else each time it was tried (flow_run_busy: "
                               "the agent's own answer or settle, say)") + "; the ledger's deferred / busy lines say more")
                                                          # a task's (catchup latest) is not: its next time does the same
                                                          # work, the ledger keeps the line
        self.state["last"][key] = iso(max([latest] + skip))
        run = (now - latest).total_seconds() <= ON_TIME
        if not run and t.catchup == "latest":
            run = now - latest <= cron.next_run(t.cron, latest, tz) - latest
        if not run:
            missed.append(latest)
        if missed:
            self.ledger({"pack": pack.name, "trigger": t.id, "result": judge.MISSED, "count": len(missed),
                         "first": iso(missed[0]), "planned": iso(missed[-1]), "catchup": t.catchup})
            was = (self.state["late"].get(key) or {}).get("why")
            ended = pack.name in self.state["holds"] or key in self.state["holds"]   # a hold that ends now: its code
            unseen = len(due) > 1 or not run              # planned times that passed while no scan saw them
            self._late(key, missed[0], was if was and (ended or not unseen) else "runner_gap")
        self.save()                                       # the planned time is handled before it starts: never twice
        if run:
            self.launch(pack, t, latest, tz)
        return {"next": iso(cron.next_run(t.cron, now, tz))}

    # ---- zones

    def zone(self, pack: declared.Pack, t: declared.Trigger, now: datetime):
        """(tzinfo, None) or (None, held code). A name is used as it is; a verb's answer is cached (tz_cache_minutes),
        a failed call retried no sooner than tz_retry_minutes, a cached zone used up to tz_stale_max_minutes old."""
        from zoneinfo import ZoneInfo
        if t.tz is None:
            return None, None
        if isinstance(t.tz, str):
            try:
                return ZoneInfo(t.tz), None
            except (ValueError, KeyError, OSError):
                return None, "runner_tz_bad"
        verb = t.tz["verb"]
        ck = f"{pack.name}|{verb}"
        c = dict(self.state["tz"].get(ck) or {})
        nxt = c.get("next")
        if nxt and now >= parse(nxt["from"]):
            c["tz"] = nxt["tz"]
            c.pop("next")
        fresh = c.get("tz") and c.get("at") and now - parse(c["at"]) < timedelta(minutes=self.cfg["tz_cache_minutes"])
        may = not c.get("tried") or now - parse(c["tried"]) >= timedelta(minutes=self.cfg["tz_retry_minutes"])
        if not fresh and (may or not c.get("failed")):
            got, why = self.ask_zone(pack, verb)
            c["tried"] = iso(now)
            if got is None:
                c["failed"] = why
            else:
                c.pop("failed", None)
                c["at"] = iso(now)
                if not c.get("tz"):
                    c["tz"] = got
                elif got != c["tz"] and (c.get("next") or {}).get("tz") != got:
                    old = ZoneInfo(c["tz"])
                    midnight = datetime.combine(now.astimezone(old).date() + timedelta(days=1), datetime.min.time(),
                                                tzinfo=old)
                    c["next"] = {"tz": got, "from": iso(midnight)}
                    self.once(pack, "runner_tz_changed", f"{verb} now gives the zone {got} (was {c['tz']}): this runner "
                              f"uses it from {iso(midnight)}, the old zone's next midnight, so no day is run twice or "
                              "missed.", tag=f"{verb}:{got}")
                self.clear(pack, "runner_tz_stale")
                self.clear(pack, "runner_tz_unavailable")
        self.state["tz"][ck] = c
        if c.get("tz") and c.get("at") and now - parse(c["at"]) <= timedelta(minutes=self.cfg["tz_stale_max_minutes"]):
            if c.get("failed"):
                self.once(pack, "runner_tz_stale", f"`{verb} --json` failed ({c['failed']}): this runner keeps using the "
                          f"zone {c['tz']} it read at {c['at']}.", tag=verb)
            return ZoneInfo(c["tz"]), None
        self.once(pack, "runner_tz_unavailable", f"`{verb} --json` failed ({c.get('failed')}) and no zone it gave is "
                  "recent enough: the triggers that use it wait until it answers.", tag=verb)
        return None, "runner_tz_unavailable"

    def ask_zone(self, pack: declared.Pack, verb: str) -> tuple[str | None, str | None]:
        from zoneinfo import ZoneInfo
        if not pack.bin:
            return None, "host.json names no cli.bin"
        try:
            p = call([str(self.w.home / "bin" / pack.bin), verb, "--json"], {"AGENT_FLOW_RUNNER": "1"}, capture_output=True,
                     text=True, cwd=str(pack.skill), stdin=subprocess.DEVNULL, timeout=CALL_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, f"{type(e).__name__}"
        obj = judge.last_object(p.stdout)
        tz = obj.get("tz") if obj else None
        if not isinstance(tz, str):
            return None, "no JSON object with a tz on stdout"
        try:
            ZoneInfo(tz)
        except (ValueError, KeyError, OSError):
            return None, f"{tz!r} is not an IANA zone"
        return tz, None

    # ---- runs

    def lock(self, pack: str, trigger: str) -> Path:
        return self.w.data / "locks" / f"{_safe(pack)}.{_safe(trigger)}.lock"

    def launch(self, pack: declared.Pack, t: declared.Trigger, planned: datetime, tz) -> None:
        key = f"{pack.name}|{t.id}"
        base = {"pack": pack.name, "trigger": t.id, "planned": iso(planned)}
        if key in self.running:
            mine = self.running[key]
            self.ledger({**base, "result": judge.SKIPPED_RUNNING,
                         "holder": {"pid": mine.pid, "planned": mine.planned, "by": "this runner"}})
            self._late(key, planned, judge.SKIPPED_RUNNING)
            return
        ahead = next((r for r in self.running.values() if r.pack == pack.name), None)
        if ahead is not None:                             # one run of a pack at a time: its flow.db lock never waits
            self.state["pending"][key] = iso(planned)
            self.state["behind"][key] = ahead.trigger
            self.ledger({**base, "result": judge.DEFERRED, "behind": ahead.trigger})
            self._late(key, planned, judge.DEFERRED)
            self.save()
            return
        argv = [str(self.w.home / "bin" / str(pack.bin)), *t.argv]
        if t.process is not None:
            local = planned.astimezone(tz) if tz is not None else planned.astimezone()
            argv += ["--day", local.date().isoformat(), "--json"]
        lock = self.lock(pack.name, t.id)
        out, err = (self.w.data / "running" / f"{lock.stem}.{x}" for x in ("out", "err"))
        env = child_env({"AGENT_FLOW_RUNNER": "1", "AGENT_FLOW_TRIGGER": t.id, "AGENT_FLOW_PLANNED_AT": iso(planned)})
        words = list(t.notify or pack.settles)
        fo = os.fdopen(os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb")
        fe = os.fdopen(os.open(err, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb")
        try:
            p = locks.launch(argv, lock, self.cfg["lock_mode"], int(self.cfg["flock_conflict_exit"]), cwd=str(pack.skill),
                             stdin=subprocess.DEVNULL, stdout=fo, stderr=fe, env=env)
        except OSError as e:
            self.ledger({**base, "result": judge.CRASHED, "detail": f"{type(e).__name__}: {e}"[-300:]})
            self._late(key, planned, judge.CRASHED)
            self.failed(key, pack.name, t.id, str(pack.skill), str(pack.data), words, judge.CRASHED, None,
                        f"it could not be started: {type(e).__name__}")
            return
        finally:
            fo.close()
            fe.close()
        if p is None:
            self.ledger({**base, "result": judge.SKIPPED_RUNNING, "holder": self._holder(lock)})
            self._late(key, planned, judge.SKIPPED_RUNNING)
            return
        now = self.clock()
        self.state["started"][key] = iso(now)
        deadline = now + timedelta(seconds=(t.timeout_minutes or task_timeout(self.cfg)) * MINUTE)
        r = Run(key=key, pack=pack.name, trigger=t.id, planned=iso(planned), started=now, deadline=deadline, pid=p.pid,
                start=locks.proc_start(p.pid), lock=lock, out=out, err=err, skill=str(pack.skill), data=str(pack.data),
                words=words, popen=p)
        locks.write_pid(lock, {"pid": r.pid, "start": r.start, "started": iso(now), "planned": r.planned,
                               "deadline": iso(deadline) if deadline else None, "pack": r.pack, "trigger": r.trigger,
                               "skill": r.skill, "data": r.data, "words": words})
        self.running[key] = r
        self.ledger({**base, "result": "started", "pid": r.pid})

    def poll(self) -> None:
        now = self.clock()
        for key, r in list(self.running.items()):
            self._poll_run(key, r, now)

    def _poll_run(self, key: str, r: Run, now: datetime) -> None:
        try:
            if r.popen is not None:
                rc = r.popen.poll()
                ended = rc is not None
            else:
                rc, ended = None, r.pid == 0 or locks.proc_start(r.pid) != r.start  # pid 0: adopted after exit
            if ended:
                self.finish(r, rc)
            elif r.deadline is not None and now >= r.deadline and r.term_at is None:
                self._kill(r, signal.SIGTERM)
                r.term_at = now
            elif r.term_at is not None and not r.killed and \
                    now >= r.term_at + timedelta(seconds=_config_number(self.cfg, "kill_grace_seconds")):
                self._kill(r, signal.SIGKILL)
                r.killed = True
        except Exception as e:
            self._record_poll_error(r, e)
        else:
            self.poll_errors.pop(key, None)

    def _record_poll_error(self, r: Run, exc: Exception) -> None:
        kind = type(exc).__name__
        message = None
        with suppress(Exception):
            message = f"{kind}: {exc}"
        signature = message[:500] if message is not None else kind
        if isinstance(exc, OSError) and exc.errno is not None:
            with suppress(Exception):
                signature = f"{kind}: [Errno {exc.errno}] {exc.strerror}"
        error = kind
        if message is not None:
            with suppress(Exception):  # if redaction fails, keep only the exception type
                error = judge.redact(message, self.connections(r.data))[:500]
        r.last_poll_error = error
        previous = self.poll_errors.get(r.key)
        if previous is not None and previous[0] == signature:
            return
        self.poll_errors[r.key] = signature, error
        # Each sink is best-effort so a reporting failure cannot skip the next run.
        with suppress(Exception):
            line = "\\n".join(error.splitlines())
            print(f"agent-flow runner: {r.key}: poll raised {line}", file=sys.stderr)
        with suppress(Exception):
            self.ledger({"pack": r.pack, "trigger": r.trigger, "planned": r.planned,
                         "result": "poll_error", "error": error})
        with suppress(Exception):
            self.tell(r.skill, r.data, r.words, f"agent-flow runner: {r.trigger} of {r.pack} poll_error", error)

    def _kill(self, r: Run, sig: int) -> None:
        if r.start is not None and locks.proc_start(r.pid) != r.start:
            return                                        # not the process it was: never kill a reused pid
        try:
            os.killpg(r.pid, sig)
        except ProcessLookupError:
            pass

    def finish(self, r: Run, rc: int | None) -> None:
        if not r.recorded:
            vals = self.connections(r.data)
            out, err = judge.redact(judge.tail(r.out), vals), judge.redact(judge.tail(r.err), vals)
            code = None
            if r.term_at is not None:
                res = judge.TIMEOUT
            elif r.popen is None:                             # adopted, or ended while no runner watched: judged by its
                res, code = judge.result(out)                 # stdout as any run (the contract), no JSON
                if res == judge.CRASHED:                      # object on it: orphan_ended (its exit status is not known)
                    res, code = judge.ORPHAN_ENDED, None
            elif self.cfg["lock_mode"] == locks.FLOCK_CLI and rc == int(self.cfg["flock_conflict_exit"]) and not out.strip():
                res = judge.SKIPPED_RUNNING
            else:
                res, code = judge.result(out)
            now = self.clock()
            if r.kept is None:
                folder = self.w.data / "tails" / now.date().isoformat()
                folder.mkdir(mode=0o700, exist_ok=True)
                kept = folder / f"{r.lock.stem}.{now.strftime('%H%M%S')}.json"
                _private(kept, {"pack": r.pack, "trigger": r.trigger, "planned": r.planned, "stdout": out, "stderr": err})
                r.kept = kept
            record = {"pack": r.pack, "trigger": r.trigger, "planned": r.planned, "result": res, "code": code, "rc": rc,
                      "tails": str(r.kept.relative_to(self.w.data)),
                      **({"holder": self._holder(r.lock)} if res == judge.SKIPPED_RUNNING else {})}
            if res in (judge.BUSY, judge.SKIPPED_RUNNING):    # nothing ran: still late from its planned time
                self._late(r.key, r.planned, res)
            else:                                             # it ran: the streak ends
                self.state["late"].pop(r.key, None)
            self.state["results"][r.key] = {"result": res, "code": code, "at": iso(now), "planned": r.planned}
            if res == judge.BUSY:                             # nothing ran: the same planned time again at the next scan
                self.state["pending"][r.key] = r.planned
                self.state["behind"].pop(r.key, None)
            if res in judge.FAILED:
                last = "\n".join((out.strip() or err.strip()).splitlines()[-20:])
                self.failed(r.key, r.pack, r.trigger, r.skill, r.data, r.words, res, code, last)
            elif res == judge.DONE:
                self.state["done_at"][r.key] = iso(now)
                failing = self.state["failing"].pop(r.key, None)
                overdue = self.state["told"].pop(f"{r.pack}|runner_expect_within|{r.trigger}", None)   # cleared
                overdue = overdue if overdue and overdue.get("ok") else None   # never sent: nobody to tell
                if failing or overdue:                        # one recovered notice for either, or both
                    self.tell(r.skill, r.data, r.words, f"agent-flow runner: {r.trigger} of {r.pack} recovered",
                              f"{r.trigger} ran again at {r.planned} and was done."
                              + (f" It had not been done within its expect_within (told {overdue.get('at')}); it is again."
                                 if overdue else ""))
            self.save()
            self.ledger(record)
            r.recorded = True
        for f in (r.out, r.err, locks.pid_file(r.lock)):
            f.unlink(missing_ok=True)
        self.running.pop(r.key, None)

    def failed(self, key, pack, trigger, skill, data, words, res, code, text) -> None:
        """Told on the first failure in a row only."""
        if key in self.state["failing"]:
            return
        self.state["failing"][key] = iso(self.clock())
        self.tell(skill, data, words, f"agent-flow runner: {trigger} of {pack} {res}" + (f" ({code})" if code else ""),
                  text)
        self.save()

    def adopt(self) -> None:
        """At start: a run a previous runner left is watched again (its timeout still kills it), or, ended while no
        runner watched, judged by its stdout as any run (finish: done records done_at; no JSON object on it, or a pid
        file that names no pack, trigger and planned time: orphan_ended); a lock held by a process its pid file does not name is told once."""
        for pidf in sorted((self.w.data / "locks").glob("*.pid")):
            lock = pidf.with_suffix(".lock")
            doc = locks.read_pid(lock) or {}
            key = f"{doc.get('pack')}|{doc.get('trigger')}"
            if not locks.busy(lock) and all(isinstance(doc.get(k), str) for k in ("pack", "trigger", "planned")):
                self.running[key] = Run(key=key, pack=doc["pack"], trigger=doc["trigger"], planned=doc["planned"],
                                started=self.clock(), deadline=None, pid=0, start=None, lock=lock,
                                out=self.w.data / "running" / f"{lock.stem}.out",
                                err=self.w.data / "running" / f"{lock.stem}.err", skill=str(doc.get("skill") or "."),
                                data=str(doc.get("data") or "."), words=list(doc.get("words") or []))
                self._poll_run(key, self.running[key], self.clock())
                continue                                  # judged by its stdout, as one adopted
            if not locks.busy(lock):
                self.ledger({"pack": doc.get("pack"), "trigger": doc.get("trigger"), "planned": doc.get("planned"),
                             "result": judge.ORPHAN_ENDED})
                self.state["results"][key] = {"result": judge.ORPHAN_ENDED, "code": None, "at": iso(self.clock()),
                                              "planned": doc.get("planned")}
                self.state["late"].pop(key, None)
                for x in ("out", "err"):
                    (self.w.data / "running" / f"{lock.stem}.{x}").unlink(missing_ok=True)
                pidf.unlink(missing_ok=True)
                continue
            if doc.get("pid") and doc.get("start") and locks.proc_start(int(doc["pid"])) == doc["start"]:
                self.running[key] = Run(key=key, pack=doc["pack"], trigger=doc["trigger"], planned=doc["planned"],
                                        started=parse(doc["started"]),
                                        deadline=parse(doc["deadline"]) if doc.get("deadline") else
                                        parse(doc["started"]) + timedelta(seconds=task_timeout(self.cfg) * MINUTE),
                                        pid=int(doc["pid"]), start=doc["start"], lock=lock,
                                        out=self.w.data / "running" / f"{lock.stem}.out",
                                        err=self.w.data / "running" / f"{lock.stem}.err", skill=doc["skill"],
                                        data=doc["data"], words=list(doc.get("words") or []))
                self.ledger({"pack": doc["pack"], "trigger": doc["trigger"], "planned": doc["planned"], "result": "adopted",
                             "pid": doc["pid"]})
            else:
                k = f"{doc.get('pack')}|runner_lock_unknown|{doc.get('trigger')}"
                if k not in self.state["told"]:
                    sent = self.tell(doc.get("skill") or ".", doc.get("data") or ".", doc.get("words") or [],
                                     "agent-flow runner: runner_lock_unknown",
                                     f"{doc.get('trigger')} is locked by a process that is not the run this runner "
                                     f"started (pid {doc.get('pid')}): it is not started again until the lock is free.")
                    self.state["told"][k] = {"at": iso(self.clock()), "ok": sent["ok"]}
        self.save()

    def hold(self) -> int | None:
        """runner.lock, one runner per host: `serve` and `once` alike (`once` beside the service would
        run a planned time twice). The held fd (kept open while this process runs), or None when another holds it."""
        import fcntl
        fd = os.open(self.w.data / "runner.lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            return None
        return fd

    def serve(self, stop: Callable[[], bool] = lambda: False) -> int:
        """The pm2 service: one per host (runner.lock), scan every SCAN seconds, poll every POLL."""
        if self.hold() is None:
            print(json.dumps({"ok": False, "code": "runner_already_running", "error": "another runner holds runner.lock"}))
            return 1
        done = []
        signal.signal(signal.SIGTERM, lambda *_: done.append(1))
        self.adopt()
        nxt = 0.0
        while not done and not stop():
            if time.monotonic() >= nxt:
                nxt = time.monotonic() + SCAN
                try:
                    self.scan()
                except Exception as e:                    # never the whole host's schedule for one scan's fault
                    self.warnings = [f"the scan raised {type(e).__name__}: {e}"[:500]]
                    self.status()
            had_poll_error = bool(self.poll_errors or self.poll_failure)
            try:
                self.poll()
            except Exception as e:
                error = f"{type(e).__name__}: {e}"[:500]
                if self.poll_failure != error:
                    self.poll_failure = error
                    with suppress(OSError):
                        self.ledger({"result": "poll_raised", "error": error})
                    with suppress(OSError):
                        print(f"agent-flow runner: poll raised {error}", file=sys.stderr)
            else:
                self.poll_failure = None
            if had_poll_error or self.poll_errors or self.poll_failure:
                with suppress(OSError):
                    self.status()
            time.sleep(POLL)
        self.status()                                     # children keep their locks; the next runner adopts them
        return 0


# ---- the watch: another process that tells when this runner has stopped

WATCH = "watch.json"
WATCH_TASK = f"{NAME}.watch"                     # the zylos scheduler script task that runs `runner.py watch`
WATCH_CRON = "*/5 * * * *"
WATCH_COMMAND = f'python3 "$ZYLOS_DIR/.claude/skills/{NAME}/runner.py" watch'
WATCH_PROMPT = (f"{NAME} watch could not tell the packs' recipients that the agent-flow runner stopped (or that it runs "
                "again): its output above says which pack and why. Check the runner (pm2 status zylos-agent-flow; "
                f"python3 ~/zylos/.claude/skills/{NAME}/runner.py status) and tell the owner, since the pack's own "
                "recipients may not know.")


def _stale_minutes(cfg: dict) -> float:
    return _config_number(cfg, "watch_stale_minutes")


# ---- a notice tried again: one record per recipient word, tried again with a backoff, then given up

RETRY_FIRST = 3                 # tries at each run (a watch run, a scan) before the gap grows
RETRY_CAP = 3600                # seconds at most between two tries
RETRY_GIVE_UP = 86400           # seconds after the first try: given up, the record says so


def retry_due(rec: dict | None, now: datetime, tick: float) -> bool:
    """Whether a word's notice is tried now: never tried; or not sent, not given up, and either among its first RETRY_FIRST
    tries (each run, `tick` seconds apart) or its gap since the last try is past: tick * 2, * 4, ... up to RETRY_CAP (a
    run a little early, half a tick, counts as on time)."""
    if rec is None:
        return True
    if rec.get("ok") or rec.get("gave_up"):
        return False
    n = int(rec.get("tries") or 0)
    if n < RETRY_FIRST:
        return True
    gap = min(tick * 2 ** (n - RETRY_FIRST + 1), RETRY_CAP)
    return (now - parse(rec["last"])).total_seconds() >= gap - tick / 2


def retry_give_up(rec: dict | None, now: datetime) -> bool:
    """A record not sent RETRY_GIVE_UP after its first try is given up (`gave_up`: when): True the once it happens."""
    if rec is None or rec.get("ok") or rec.get("gave_up"):
        return False
    if (now - parse(rec["first"])).total_seconds() < RETRY_GIVE_UP:
        return False
    rec["gave_up"] = iso(now)
    return True


def retry_note(rec: dict | None, now: datetime, sent: dict) -> dict:
    """A record after one try: {first, last, tries, ok, detail}."""
    rec = dict(rec or {"first": iso(now), "tries": 0})
    rec.update(last=iso(now), tries=int(rec.get("tries") or 0) + 1, ok=bool(sent["ok"]), detail=sent["detail"])
    return rec


def _paused_now(entries: dict) -> str:
    return "all of it" if WHOLE in entries else ", ".join(sorted(entries))


WATCH_TICK = 300                # seconds between two runs of WATCH_TASK (WATCH_CRON)


def watch(where: Where, now: datetime | None = None) -> tuple[int, dict]:
    """One look at the runner from outside it (`runner.py watch`, run every 5 minutes by the scheduler task WATCH_TASK):
    status.json's `scanned` (the last scan that ended well) older than config.json's watch_stale_minutes (WATCH_STALE), or
    none at all, is down. One episode at a time, in watch.json (0600) `episode`:

      down       from the first run that finds it down: each settles word of each pack the runner takes (engine 0.5.0 or
                 newer; not one a person paused as a whole, a pause still on: it runs nothing anyway) is told `runner_down` once, through its pack's own `host.py tell`, one word per call, so one
                 word that cannot be reached (not mapped, say) never makes another one told again. A word not sent is
                 tried again at the next runs with a backoff (retry_due: each run for the first 3 tries, then 10, 20, 40
                 minutes ... at most an hour apart) and given up 24 hours after its first try (`gave_up`). It ends at the
                 first run that finds the runner fresh again: nothing more of it is tried.
      recovered  then: each word that got `runner_down` is told `runner_recovered` once, how long it was down (what is
                 paused stays paused, the planned times inside a pause are skipped: never promised a catch-up), tried
                 again the same way; it ends once every such word got it or was given up, or when the runner is down again (a
                 new down episode, its own since).

    An ended episode is kept as `last` ({down, recovered}: who got what). Never scans, starts or writes anything of the
    runner's own. (1, doc) when a notice was tried in this run and could not be sent (the scheduler then wakes the agent
    with WATCH_PROMPT), or components.json cannot be read (nobody can be told); else (0, doc)."""
    now = now or datetime.now(timezone.utc)
    where.data.mkdir(mode=0o700, parents=True, exist_ok=True)
    stale = _stale_minutes(_config(where))
    try:                                                  # the last scan that ended well, not the heartbeat: serve's
        hb = parse(str(json.loads((where.data / "status.json").read_text(encoding="utf-8"))["scanned"]))   # except
    except (OSError, ValueError, KeyError, TypeError):    # path writes a fresh heartbeat while every scan raises.
        hb = None                                         # No scan time (including a missing field) means down
    path = where.data / WATCH
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        state = state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        state = {}
    ep = state.get("episode") if isinstance(state.get("episode"), dict) else None
    packs, warn = declared.packs(where.components, skip=NAME)
    taken = {p.name: p for p in packs if p.taken}
    held = active(read_paused(where.data / PAUSED)[0])   # pauses still on (unreadable: none, as the runner reads it)
    down = hb is None or (now - hb).total_seconds() > stale * 60
    failed: list[str] = []
    if not taken and warn and not packs:
        failed.append(str(where.components))              # components.json cannot be read: nobody can be told
    told: list[str] = []
    gave_up: list[str] = []

    def close(e: dict) -> None:
        last = dict(state.get("last") or {})
        last[e["kind"]] = e
        if e["kind"] == "down":
            last.pop("recovered", None)
        state["last"] = last
        state.pop("episode", None)

    def send(e: dict, words: dict[str, list[str]], about: str, body) -> None:
        for name in sorted(words):
            for word in words[name]:
                recs = e["words"].setdefault(name, {})
                rec = recs.get(word)
                if retry_give_up(rec, now):
                    gave_up.append(f"{name}:{word}")
                if not retry_due(rec, now, WATCH_TICK):
                    continue
                p = taken[name]
                recs[word] = retry_note(rec, now, tell(where, p.skill, p.data, [word], about, body(name)))
                (told if recs[word]["ok"] else failed).append(f"{name}:{word}")

    if down:
        if ep is not None and ep.get("kind") != "down":   # down again while recovered was still told: a new episode
            close(ep)
            ep = None
        if ep is None:
            ep = state["episode"] = {"kind": "down", "since": iso(hb) if hb else None, "at": iso(now), "words": {}}
        last = f"its last scan that ended well was at {ep['since']}" if ep.get("since") else "no scan of it has ended well"
        send(ep, {n: list(p.settles) for n, p in taken.items() if WHOLE not in (held.get(n) or {})},   # a pack paused whole
             "agent-flow runner: runner_down",                                        # runs nothing
             lambda name: f"The agent-flow runner on this host is not running: {last} (more than {span(stale * 60)} "
                          f"ago), so nothing of {name} runs on time (its scheduled starts and tasks). Told once; told "
                          f"again when it runs again. Check it: pm2 status zylos-{NAME}; python3 "
                          f"~/zylos/.claude/skills/{NAME}/runner.py status.")
        what = "down"
    elif ep is not None:
        if ep.get("kind") == "down":                      # fresh again: the down episode ends here, nothing more of it
            close(ep)
            got = {n: sorted(w for w, r in ws.items() if r.get("ok")) for n, ws in ep["words"].items()}
            ep = state["episode"] = {"kind": "recovered", "scanned": iso(hb), "down_since": ep.get("since"),
                                     "down_at": ep.get("at"), "at": iso(now), "to": {n: w for n, w in got.items() if w},
                                     "words": {}}
        since = parse(ep["down_since"] or ep["down_at"])
        gone = span(max(0, (parse(ep["scanned"]) - since).total_seconds()) // 60 * 60)
        send(ep, {n: w for n, w in ep["to"].items() if n in taken}, "agent-flow runner: runner_recovered",
             lambda name: f"The agent-flow runner on this host runs again (scanned {ep['scanned']}): it was down for "
                          f"about {gone} (last scan that ended well before it stopped: {ep['down_since'] or 'none'}). "
                          "Planned times that passed meanwhile are caught up as after any gap: the latest per catchup, "
                          "the ones before it missed (ledger.jsonl). Paused ones stay paused"
                          + (f" (of {name} now: {_paused_now(held.get(name) or {})})" if held.get(name) else "")
                          + ": planned times inside a pause are skipped, not caught up.")
        if all((ep["words"].get(n) or {}).get(w, {}).get("ok") or (ep["words"].get(n) or {}).get(w, {}).get("gave_up")
               for n, ws in ep["to"].items() if n in taken for w in ws):
            close(ep)
        what = "recovered"
    else:
        what = "up"
    _private(path, state)
    eps = [state.get("episode") or {}, *((state.get("last") or {}).values())]
    return (1 if failed else 0), {"ok": not failed, "verb": "watch", "state": what, "scanned": iso(hb) if hb else None,
                                  "stale_minutes": stale, "told": told, "failed": failed, "gave_up": gave_up,
                                  "detail": {f"{n}:{w}": r for e in eps for n, ws in (e.get("words") or {}).items()
                                             for w, r in ws.items() if f"{n}:{w}" in failed},
                                  **({"warnings": warn} if warn else {})}


def watch_task(where: Where, verb: str) -> tuple[int, dict]:
    """`watch --register` (the component's post-install and post-upgrade hooks) / `--unregister` (pre-uninstall): the
    zylos scheduler's script task WATCH_TASK, every 5 minutes, running WATCH_COMMAND, reconciled by its name through the
    scheduler's own cli.js (`list --json`, `add`, `update`, `remove`, each with --json): one task of that name, brought up
    to date when its command or cron differ, resumed when paused, duplicates removed; unregister removes every task of that name and nothing
    else. Its name is no pack's `<install_name>.` prefix, so it never holds a pack (runner_stale_scheduler_tasks)."""
    def sched(*args: str) -> tuple[bool, str]:
        try:
            p = call([*where.scheduler, *args], capture_output=True, text=True, timeout=CALL_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as e:
            return False, f"{type(e).__name__}: {e}"[-300:]
        return p.returncode == 0, (p.stdout if p.returncode == 0 else (p.stderr or p.stdout)).strip()

    ok, out = sched("list", "--json")
    try:
        tasks = json.loads(out) if ok else None
    except ValueError:
        tasks = None
    if not isinstance(tasks, list):
        return 1, {"ok": False, "verb": f"watch --{verb}", "code": "runner_watch_task_failed",
                   "error": f"the scheduler's list --json failed: {out[-300:]}"}
    mine = [t for t in tasks if isinstance(t, dict) and t.get("name") == WATCH_TASK]
    keep = mine[:1] if verb == "register" else []
    done, errors = [], []
    for t in mine[len(keep):]:
        ok, out = sched("remove", str(t.get("id")), "--json")
        (done if ok else errors).append(f"remove {t.get('id')}" + ("" if ok else f": {out[-200:]}"))
    if verb == "register":
        want = ["--cron", WATCH_CRON, "--command", WATCH_COMMAND]
        if not keep:
            ok, out = sched("add", WATCH_PROMPT, "--name", WATCH_TASK, *want, "--json")
            (done if ok else errors).append("add" + ("" if ok else f": {out[-200:]}"))
        else:
            if keep[0].get("command") != WATCH_COMMAND or keep[0].get("cron_expression") != WATCH_CRON:
                ok, out = sched("update", str(keep[0].get("id")), *want, "--prompt", WATCH_PROMPT, "--json")
                (done if ok else errors).append(f"update {keep[0].get('id')}" + ("" if ok else f": {out[-200:]}"))
            if keep[0].get("status") == "paused":         # a paused watch tells nobody
                ok, out = sched("resume", str(keep[0].get("id")), "--json")
                (done if ok else errors).append(f"resume {keep[0].get('id')}" + ("" if ok else f": {out[-200:]}"))
    doc = {"ok": not errors, "verb": f"watch --{verb}", "task": WATCH_TASK, "changed": bool(done), "done": done}
    if errors:
        doc.update(code="runner_watch_task_failed", error="; ".join(errors))
    return (1 if errors else 0), doc


def _at(line: str) -> str:
    try:
        return str(json.loads(line).get("at") or "")
    except ValueError:
        return ""


def _write_lines(path: Path, lines: list[str]) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("".join(x + "\n" for x in lines))
    os.replace(tmp, path)
