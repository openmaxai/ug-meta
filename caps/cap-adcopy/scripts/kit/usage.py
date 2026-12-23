"""What the host's pack ran into, as counts: refusals by code, and how often each guard was reached (#306).

The pack standard is checked where the code is (CI). This is the other half: on the host where the pack runs, how often a refusal is met
and whether a guard is reached at all, in numbers a desk can read from the record, with no one asking the host's agent to describe them.

**Counts only.** A record is a few words and a number: a message code, a guard's name, a day, and the verb's own words when the process
was told them (`<P>_USAGE_VERB`). No argument, no path, no value, no client's name or figure ever enters it. So there is nothing to
redact and nothing to leak: the file is mode 0600 all the same.

**Names follow OpenTelemetry's GenAI semantic conventions** (the tool-call span), so a collector can be added later with no renaming, and
none is added now (client hosts, privacy): `gen_ai.operation.name`, `gen_ai.tool.name` = the verb's words, `gen_ai.agent.name` = the
pack's cli, `error.type` = the message code of a refusal. What the conventions do not have is kept under `skill_pack.`:
`skill_pack.event` (`refusal`, `guard`), `skill_pack.result`, `skill_pack.guard.name`.

What is counted, per UTC day:

  refusal    a verb answered with a coded refusal: `error.type` is its code (kit.contract.fail counts it)
  guard      a guard was reached (`pass`) or refused (`refuse`): `guard(name, refused)`; the kit's own are the write switches and the
             allowlist (kit.write_guard) and the single-instance lock; a pack's own call it the same way, or wrap the guard in `counted`

State: `<state>/<cli>/usage/<key>/usage.json`, `{"version": 1, "days": {DAY: [{attrs..., "count": n}]}}`, written whole and atomically under
a lock, the last 40 days kept. `<state>` is `<P>_USAGE_DIR`, else `$XDG_STATE_HOME`, else `~/.local/state`; `<key>` is the first 16 hex digits of
the sha256 of the data folder's resolved path, so two clients of one host have two records and no path is written down. **Nothing is ever
written in the data folder** (#387): a read-only copy of a client's data must not change by being used. Counting needs a data folder that
is declared (`<P>_DATA_DIR`, absolute) and exists; it never makes one.

**A test counts nothing unless it asks** (#387): a process marked `KIT_TEST_RUN=1` (what kit.testing.check sets) counts only when
`<P>_USAGE` is `1`, `on`, `yes` or `true`, so a pack's tests leave no file in the developer's own state folder; a test of the counts sets
`<P>_USAGE=1` and `<P>_USAGE_DIR` to a folder of its own.

**It never fails the caller**: no data dir, an unreadable file, a full disk, `<P>_USAGE=0` all mean nothing is counted,
silently. A file that cannot be read is moved aside (`usage.json.bad`) and the count starts again.

Test: kit/tests/test_usage.py, kit/tests/test_usage_read.py.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from kit import atomic, dates
from kit.config import TEST_RUN_ENV, config

VERSION = 1
KEEP_DAYS = 40
FOLDER = "usage"
FILE = "usage.json"
OP = "gen_ai.operation.name"
TOOL = "gen_ai.tool.name"
AGENT = "gen_ai.agent.name"
ERROR = "error.type"
EVENT = "skill_pack.event"
RESULT = "skill_pack.result"
GUARD = "skill_pack.guard.name"
UNKNOWN = "(unknown)"
EVENTS = ("refusal", "guard")


def verb_env() -> str:
    """The variable a caller names the verb to its script in."""
    return config().env("USAGE_VERB")


def enabled() -> bool:
    """On by default; off with `<P>_USAGE=0` (also off, no, false). A test process (`KIT_TEST_RUN=1`) counts only when `<P>_USAGE` turns it on."""
    value = os.environ.get(config().env("USAGE"), "").strip().lower()
    if value in ("0", "off", "no", "false"):
        return False
    return value in ("1", "on", "yes", "true") if os.environ.get(TEST_RUN_ENV) == "1" else True


def tool() -> str | None:
    """The verb this process runs, as `<P>_USAGE_VERB` names it, or None."""
    return os.environ.get(verb_env()) or None


def _path() -> Path | None:
    """`<state>/<cli>/usage/<key>/usage.json`, or None when nothing may be counted: no declared data dir, one that does not exist (this never
    makes it), or one inside the checkout. The data dir is only named here, never written to (#387)."""
    try:
        from kit import paths
        d = paths.data_dir()
        if not d.is_dir() or paths.inside_repo(d):
            return None
        key = hashlib.sha256(str(d.resolve()).encode("utf-8")).hexdigest()[:16]
        return _state() / config().cli / FOLDER / key / FILE
    except Exception:
        return None


def _state() -> Path:
    """Where this host keeps the counts: `<P>_USAGE_DIR`, else `$XDG_STATE_HOME`, else `~/.local/state` (an absolute path, else the next)."""
    for value in (os.environ.get(config().env("USAGE_DIR"), ""), os.environ.get("XDG_STATE_HOME", "")):
        if value.strip() and Path(value).expanduser().is_absolute():
            return Path(value).expanduser()
    return Path.home() / ".local" / "state"


def _day() -> str:
    return dates.now().strftime("%Y-%m-%d")


def _load(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text("utf-8"))
        if doc["version"] != VERSION or not isinstance(doc["days"], dict):
            raise ValueError("another version or shape")
        return doc
    except FileNotFoundError:
        return {"version": VERSION, "days": {}}
    except (OSError, ValueError, KeyError, TypeError):
        with contextlib.suppress(OSError):
            os.replace(path, path.with_name(FILE + ".bad"))
        return {"version": VERSION, "days": {}}


def _same(row: dict, attrs: dict) -> bool:
    return len(row) == len(attrs) + 1 and all(row.get(k) == v for k, v in attrs.items())


def add(attrs: dict[str, Any], n: int = 1) -> None:
    """Count `n` more of the series `attrs`, today. Never raises."""
    try:
        if not enabled():
            return
        path = _path()
        if path is None:
            return
        attrs = {k: v for k, v in attrs.items() if v not in (None, "")}
        path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(path.parent, 0o700)
        with open(path.parent / ".lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            doc = _load(path)
            day = doc["days"].setdefault(_day(), [])
            for row in day:
                if _same(row, attrs):
                    row["count"] = int(row["count"]) + n
                    break
            else:
                day.append({**attrs, "count": n})
            for old in sorted(doc["days"])[:-KEEP_DAYS]:
                del doc["days"][old]
            atomic.write_json_atomic(path, doc, indent=1)
            os.chmod(path, 0o600)
    except Exception:
        return


def _safe(fn):
    """A counter never raises, even when the kit is not bound to a skill pack (single_instance runs without one)."""
    import functools

    @functools.wraps(fn)
    def inner(*a, **k):
        try:
            return fn(*a, **k)
        except Exception:
            return None
    return inner


def _base(event: str, name: str | None) -> dict[str, Any]:
    return {OP: "execute_tool", AGENT: config().cli, TOOL: name or UNKNOWN, EVENT: event}




@_safe
def refusal(code: str, name: str | None = None) -> None:
    """A verb answered with the coded refusal `code` (`name`, else this process's verb)."""
    add({**_base("refusal", name or tool()), ERROR: code})


@_safe
def guard(name: str, refused: bool = False, code: str | None = None) -> None:
    """The guard `name` was reached, and let it pass or refused (`code`: the refusal's message code, when it has one)."""
    add({OP: "skill_pack.guard", AGENT: config().cli, GUARD: name, EVENT: "guard", RESULT: "refuse" if refused else "pass", ERROR: code})



# ---- reading -------------------------------------------------------------------------------------------------------------------------------

def read() -> dict:
    """The whole record ({} when none)."""
    path = _path()
    if path is None or not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text("utf-8"))
        return doc if isinstance(doc, dict) and isinstance(doc.get("days"), dict) else {}
    except (OSError, ValueError):
        return {}


def counted(name: str):
    """Decorator for a guard that returns when it lets the step pass and raises a SkillPackError when it refuses: the call is counted under `name`
    (reached, and refused with the error's code). The decorated function is otherwise unchanged."""
    import functools

    def wrap(fn):
        @functools.wraps(fn)
        def inner(*a, **k):
            try:
                out = fn(*a, **k)
            except Exception as e:
                from kit.contract import SkillPackError
                if isinstance(e, SkillPackError):
                    from kit.messages import failure
                    guard(name, True, failure(e).get("code"))
                raise
            guard(name)
            return out
        return inner
    return wrap
