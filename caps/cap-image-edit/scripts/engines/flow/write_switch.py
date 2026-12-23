"""The write switch of a host's routines, declared in the data folder (agent-flow/engine#2, split list B1).

A write switch that lives only in a scheduled task's own environment is dropped by every reinstall that registers the
tasks again, and the routine silently goes read-only. The data folder survives a reinstall, so a person declares the switch
there, once, for the routines that write:

    <data folder>/.write_switch.json   {"switch": 1, "path": <realpath of the folder>, "host": <host name>,
                                        "routines": [...], "route": <a route>, "armed_at", "armed_by", "reason",
                                        "limited_until": "YYYY-MM-DD" (optional)}

  * The pack declares its routines and routes (`Switch(folder, routines, routes, default_route)`): which routines write and
    by which transports is the pack's, not the engine's. The pack's arm verb writes the file through its human gate on the
    host's own run; disarm removes it and needs no gate (anyone may lower).
  * A routine adopts it at its start (`adopt`): when the process environment does not set the switch, an armed routine of
    this folder on this host, run by the host adapter, turns writes on for that one process (and the route, when unset).
    A value set by hand wins either way, so an explicit off stays off. The kill switch, the STOP file, the allowlist, the
    approvals and the site marker (site.py) are untouched: they answer first or after, as before.
  * It is per host, not per copy: a copy of the folder at another path, or the same path on another host, carries the file
    but its recorded path or host differs, so it is inert there; a run that is not the host adapter's never adopts it.
  * `limited_until` (the old `create_only_until`, still read): until that day the pack's writer lets through only the writes
    the pack's own rule allows (`limited()` gives the day; which writes is the pack's); on that day the window ends by
    itself and the switch is off (`decide` says `window_over`), never full writes.

The engine reads no environment and sets none (tools/flow_admission.py): the pack passes what its environment holds
(`env_writes`, `env_route`, `runtime`) and applies what `adopt` returns. Reads and dry runs never consult the switch. The
route is a transport, not the switch: reading it turns no write on.

    Switch(folder, routines, routes, default_route)
      .read() -> ("none" | "ok" | "bad", the declaration or None)
      .status(runtime) -> {state, routines, route, limited_until, window, armed_by, armed_at, reason, path, host}
      .limited(runtime) -> the day an open window ends, else None
      .decide(routine, env_writes, runtime) -> {routine, on, by: env|armed|off, state}
      .route(env_route, runtime) -> (route, by: env|armed|default)
      .adopt(routine, env_writes, env_route, runtime) -> (decide's answer, {"writes": "1", "route": R} to set, or {})
      .arm(routines, route, by, reason, limited_until=None) -> the declaration written
      .disarm() -> False when there was none

`state`: `none` (nothing declared), `armed` (valid for this folder and host, run by the host adapter), `not_runtime` (valid
here but this run is not the adapter's), `moved` (another folder path), `other_host` (another host name), `bad` (unreadable:
nothing is adopted); `decide` adds `env` and `routine_not_armed` and `window_over`.

Test: tests/test_flow_write_safety.py.
"""

from __future__ import annotations

import dataclasses
import json
import os
import platform
import re
from datetime import date
from pathlib import Path

from kit import atomic, dates

from . import site
from .steplog import NAME

FILE = ".write_switch.json"
VERSION = 1
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
OLD_UNTIL = "create_only_until"


def host() -> str:
    """The kernel's host name, as `socket.gethostname` gives it, without a network module."""
    return platform.node()


def _words(words: object, what: str) -> tuple[str, ...]:
    out = tuple(words) if isinstance(words, (list, tuple)) else ()
    if not out or any(not isinstance(w, str) or not NAME.match(w) for w in out) or len(set(out)) != len(out):
        raise ValueError(f"{what} is the pack's list of lower-case words, at least one, none twice: {words!r}")
    return out


def _until(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and DAY.match(value):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    raise ValueError(f"limited_until is a day (YYYY-MM-DD), not {value!r}")


def _env_set(value: str | None) -> bool:
    return value is not None and value.strip() != ""


@dataclasses.dataclass(frozen=True)
class Switch:
    """The write switch of one data folder, under the pack's routines and routes."""

    folder: Path
    routines: tuple[str, ...]
    routes: tuple[str, ...]
    default_route: str

    def __post_init__(self):
        object.__setattr__(self, "folder", site._folder(self.folder))
        object.__setattr__(self, "routines", _words(self.routines, "routines"))
        object.__setattr__(self, "routes", _words(self.routes, "routes"))
        if self.default_route not in self.routes:
            raise ValueError(f"default_route must be one of the routes ({', '.join(self.routes)}), "
                             f"not {self.default_route!r}")

    def file(self) -> Path:
        return self.folder / FILE

    def read(self) -> tuple[str, dict | None]:
        """("none", None) with no file; ("ok", the declaration) for a version-1 object whose routines and route are the
        pack's, with a well-formed window; else ("bad", None). An old `create_only_until` reads as `limited_until`."""
        f = self.file()
        if not os.path.lexists(f):
            return "none", None
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "bad", None
        if not isinstance(d, dict):
            return "bad", None
        d = dict(d)
        if "limited_until" not in d and OLD_UNTIL in d:
            d["limited_until"] = d.pop(OLD_UNTIL)
        try:
            until = _until(d.get("limited_until"))
        except ValueError:
            return "bad", None
        if (d.get("switch") != VERSION or not isinstance(d.get("path"), str) or not isinstance(d.get("host"), str)
                or not isinstance(d.get("routines"), list) or not d["routines"]
                or not all(isinstance(r, str) for r in d["routines"]) or not set(d["routines"]) <= set(self.routines)
                or d.get("route") not in self.routes):
            return "bad", None
        d["limited_until"] = until
        return "ok", d

    def status(self, runtime: bool) -> dict:
        """What the folder declares and whether it holds here (see the module's `state`)."""
        kind, d = self.read()
        out = {"state": kind, "routines": [], "route": None, "limited_until": None, "window": "none", "armed_by": None,
               "armed_at": None, "reason": None, "path": None, "host": None}
        if kind != "ok":
            return out
        out.update(routines=list(d["routines"]), route=d["route"], limited_until=d["limited_until"],
                   window=window(d["limited_until"]), armed_by=d.get("armed_by"), armed_at=d.get("armed_at"),
                   reason=d.get("reason"), path=d["path"], host=d["host"])
        out["state"] = ("moved" if d["path"] != site.here(self.folder) else "other_host" if d["host"] != host()
                        else "armed" if runtime is True else "not_runtime")
        return out

    def limited(self, runtime: bool) -> str | None:
        """The day an open window ends for this folder and host (the declaration holds here: `armed` or `not_runtime`),
        else None. The pack's writer reads it for every call that is not a read, whatever set the switch."""
        st = self.status(runtime)
        return st["limited_until"] if st["state"] in ("armed", "not_runtime") and st["window"] == "open" else None

    def decide(self, routine: str, env_writes: str | None, runtime: bool) -> dict:
        """What `routine` would write under: {routine, on, by, state}. `env_writes` is the process environment's switch
        (None when unset); a value set by hand decides, `0` included."""
        if _env_set(env_writes):
            return {"routine": routine, "on": env_writes == "1", "by": "env", "state": "env"}
        st = self.status(runtime)
        if st["state"] in ("armed", "not_runtime") and st["window"] == "over":
            return {"routine": routine, "on": False, "by": "off", "state": "window_over"}
        if st["state"] != "armed":
            return {"routine": routine, "on": False, "by": "off", "state": st["state"]}
        if routine not in st["routines"]:
            return {"routine": routine, "on": False, "by": "off", "state": "routine_not_armed"}
        return {"routine": routine, "on": True, "by": "armed", "state": "armed"}

    def route(self, env_route: str | None, runtime: bool) -> tuple[str, str]:
        """(the route in effect, where it comes from): the environment's when set, else the declared one when it holds for
        this folder and host (`armed` or `not_runtime`), else the pack's default."""
        cur = (env_route or "").strip().lower()
        if cur:
            return cur, "env"
        st = self.status(runtime)
        if st["state"] in ("armed", "not_runtime"):
            return st["route"], "armed"
        return self.default_route, "default"

    def adopt(self, routine: str, env_writes: str | None, env_route: str | None, runtime: bool) -> tuple[dict, dict]:
        """At a routine's start: (decide's answer, what the pack puts in this one process's environment). The second is
        {} unless the switch comes from the declaration: then {"writes": "1"}, plus {"route": R} when the route is unset."""
        d = self.decide(routine, env_writes, runtime)
        if d["by"] != "armed":
            return d, {}
        out = {"writes": "1"}
        if not _env_set(env_route):
            out["route"] = self.status(runtime)["route"]
        return d, out

    def arm(self, routines: list[str], route: str, by: str, reason: str, limited_until: str | None = None) -> dict:
        """Write the declaration for this folder and host (the pack's gate has passed); the declaration written."""
        chosen = _words(list(dict.fromkeys(routines)) if isinstance(routines, (list, tuple)) else routines, "routines")
        if not set(chosen) <= set(self.routines):
            raise ValueError(f"routines must be among the pack's ({', '.join(self.routines)}), not {list(chosen)!r}")
        if route not in self.routes:
            raise ValueError(f"route must be one of {', '.join(self.routes)}, not {route!r}")
        for v, what in ((by, "by"), (reason, "reason")):
            if not isinstance(v, str) or not v.strip():
                raise ValueError(f"{what} must be a non-empty string, not {v!r}")
        until = _until(limited_until)
        doc = {"switch": VERSION, "path": site.here(self.folder), "host": host(),
               "routines": sorted(chosen, key=self.routines.index), "route": route,
               "armed_at": dates.now().isoformat(timespec="seconds"), "armed_by": by, "reason": reason,
               **({"limited_until": until} if until else {})}
        f = self.file()
        if os.path.islink(f):
            f.unlink()
        atomic.write_json_atomic(f, doc, indent=1)
        return doc

    def disarm(self) -> bool:
        """Remove the declaration; False when there was none."""
        f = self.file()
        if not os.path.lexists(f):
            return False
        f.unlink()
        return True


def window(until: str | None, today: str | None = None) -> str:
    """`none` (no window declared), `open` (today is before `until`) or `over` (the day came: the window ended by itself)."""
    if until is None:
        return "none"
    return "open" if (today or dates.today().isoformat()) < until else "over"
