"""The engine's checks for a pack's doctor (agent-flow/engine#2, split list v2 note 483510 row C8, the engine's part).

Where writes may go out from is the engine's (site.py, write_switch.py), so whether that holds here is its check too. The
pack prints the findings in its own doctor, or, in a doctor written as `check(ctx)` functions with ctx.ok / info / warn /
fail (the shape of kit.doctor, which kit 0.180.0 removed; agent-flow/engine#96), adapts them with `kit_check`:

    findings(folder, switch=None, *, runtime=False, env_writes=None, env_route=None, must_write=()) -> [finding]
    kit_check(findings_fn, render) -> a check(ctx), as kit.doctor ran one (a legacy adapter, kept for the packs that use it)

A finding is {check, level, code, params, text}: `level` one of ok, info, warn, fail, `code` a stable `flow_doctor_*`
word, `text` the engine's English. The engine registers no message codes in the kit (refusal.py): the
pack's `render(finding)` returns its own coded message for the code (a `kit.messages.Msg`), or (Msg, next steps) when it
has a command to name; a render that returns anything else is the pack's bug (TypeError). Reads only.

  write_site     the data folder's marker (site.state): match ok (flow_doctor_site_match); none info
                 (flow_doctor_site_none: the first write declares it); moved warn (flow_doctor_site_moved: a copy or a
                 moved folder writes nothing); unreadable warn (flow_doctor_site_bad).
  write_switch   with the pack's `switch` (write_switch.Switch), what the folder declares for this host (status):
                 none, armed, not_runtime info; moved, other_host or bad warn (flow_doctor_switch_inert: declared, does not
                 hold); an open limited window info (flow_doctor_switch_limited), one that is over warn
                 (flow_doctor_switch_window_over); the routines of `must_write` (the ones the pack needs writing now, e.g.
                 while its owner's automation is on) that cannot write warn (flow_doctor_switch_routines_off).
  write_route    the route a write takes in this run and where it comes from (env, armed, default), info.

`runtime`, `env_writes` and `env_route` are what the pack's environment holds (the engine reads none: tools/flow_admission.py).

Test: tests/test_flow_doctor.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable

from engines.flow import site
from engines.flow import write_switch as ws
from kit.messages import Msg

Finding = dict
LEVELS = ("ok", "info", "warn", "fail")


def _f(check: str, level: str, code: str, text: str, **params: Any) -> Finding:
    return {"check": check, "level": level, "code": code, "params": params, "text": text}


def _site(folder: str | Path) -> Finding:
    st, here, was = site.state(folder)
    if st == "match":
        return _f("write_site", "ok", "flow_doctor_site_match",
                  f"writes go out only from this data folder ({here}), the one this installation declared", path=here)
    if st == "none":
        return _f("write_site", "info", "flow_doctor_site_none",
                  f"no data folder is declared yet: the first write declares {here}", path=here)
    if st == "moved":
        return _f("write_site", "warn", "flow_doctor_site_moved",
                  f"this data folder ({here}) is not the one this installation declared ({was}): nothing can be written "
                  f"from here until a person claims it", path=here, declared=was)
    return _f("write_site", "warn", "flow_doctor_site_bad",
              f"the data folder's marker ({site.marker_file(folder)}) cannot be read: nothing can be written from {here}",
              path=here, file=str(site.marker_file(folder)))


def _switch(sw: ws.Switch, runtime: bool, env_writes: str | None, env_route: str | None,
            must_write: Iterable[str]) -> list[Finding]:
    st = sw.status(runtime)
    routines = ", ".join(st["routines"]) or "-"
    out: list[Finding] = []
    if st["state"] == "none":
        out.append(_f("write_switch", "info", "flow_doctor_switch_none",
                      "no routine write switch is declared in this data folder: routines write only when the switch is "
                      "set for the command"))
    elif st["state"] == "armed":
        out.append(_f("write_switch", "info", "flow_doctor_switch_armed",
                      f"writes are on for the routines {routines} from this data folder (route {st['route']}), armed by "
                      f"{st['armed_by']} at {st['armed_at']}", routines=routines, route=st["route"],
                      by=st["armed_by"], at=st["armed_at"]))
    elif st["state"] == "not_runtime":
        out.append(_f("write_switch", "info", "flow_doctor_switch_not_runtime",
                      f"the routines {routines} are armed in this data folder, but this run is not the host adapter's, "
                      f"so it does not use them", routines=routines))
    else:
        out.append(_f("write_switch", "warn", "flow_doctor_switch_inert",
                      f"a write switch is declared here but does not hold ({st['state']}: it names {st['path'] or '-'} on "
                      f"{st['host'] or '-'}): the routines do not write until a person arms it again",
                      state=st["state"], path=st["path"] or "-", host=st["host"] or "-"))
    if st["state"] in ("armed", "not_runtime") and st["window"] == "open":
        out.append(_f("write_switch", "info", "flow_doctor_switch_limited",
                      f"limited until {st['limited_until']}: only the writes the pack's rule allows go out",
                      until=st["limited_until"]))
    elif st["state"] in ("armed", "not_runtime") and st["window"] == "over":
        out.append(_f("write_switch", "warn", "flow_doctor_switch_window_over",
                      f"the limited window ended on {st['limited_until']}: the switch is off, never full writes",
                      until=st["limited_until"]))
    off = [r for r in must_write if not sw.decide(r, env_writes, runtime)["on"]]
    if off:
        out.append(_f("write_switch", "warn", "flow_doctor_switch_routines_off",
                      f"the routines {', '.join(off)} must write now but cannot (the switch is {st['state']})",
                      routines=", ".join(off), state=st["state"]))
    route, source = sw.route(env_route, runtime)
    out.append(_f("write_route", "info", "flow_doctor_write_route",
                  f"a write takes the {route} route in this run (from {source})", route=route, source=source))
    return out


def findings(folder: str | Path, switch: ws.Switch | None = None, *, runtime: bool = False,
             env_writes: str | None = None, env_route: str | None = None,
             must_write: Iterable[str] = ()) -> list[Finding]:
    out = [_site(folder)]
    if switch is not None:
        out += _switch(switch, runtime, env_writes, env_route, tuple(must_write))
    return out


def kit_check(findings_fn: Callable[[], list[Finding]], render: Callable[[Finding], Any]) -> Callable[[Any], None]:
    def check(ctx: Any) -> None:
        for f in findings_fn():
            got = render(f)
            m, nxt = got if isinstance(got, tuple) else (got, [])
            if not isinstance(m, Msg):
                raise TypeError(f"render gave {m!r} for {f['code']}: a coded message (kit.messages.Msg) is needed")
            getattr(ctx, f["level"])(f["check"], m, list(nxt))
    return check
