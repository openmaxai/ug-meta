"""`runs`: a read-only view of the executor's runs (agent-flow/engine#20): which runs there are, where each stands, and one
run's whole story (its data, waits, step marks and the event log).

The verb is the pack's (its CLI, its words): this module gives it the engine's part, as settle_cli does. The pack builds its
`runner.Runner` (no step is called here: an empty step table does) and passes the parsed arguments. Nothing here writes,
reads a clock, a credential or a pack's words; a refusal is a stable code the pack renders.

    list_arguments(parser) adds --state, --flow;  list_doc(runner, state=None, flow=None)
        -> {runs [{flow, obj, day, state, code, at, sent, parent, at_steps}], warnings, warning_codes, engine}
    show_arguments(parser) adds FLOW OBJ DAY;  run_of(args) -> RunKey;  show_doc(runner, run)
        -> {flow, obj, day, state, code, at, sent, parent, tokens, rounds, data, model, format,
            waits [{node, kind, since, until, on_expire}], marks {step: {state, at, code[, round]}},
            step_runs {step: {rc, at, code[, round]}}, events [the flow's event log rows on the object],
            approvals [{node, since, code, round, digest, fingerprint, frozen, expires, state, why, resends, answer_id,
            card_sha256}: never the snapshot, final design 5], warnings, ..., engine}
    render_list(doc), render_show(doc) -> the lines the verb prints without --json

Refusal: flow_runs_unknown (no such run).

Test: tests/test_flow_runs_cli.py.
"""

from __future__ import annotations

import argparse

from kit.messages import coded

from . import approvals, steplog, store
from .chain_cli import ENGINE
from .executor import RunKey
from .refusal import Refused
from .runner import RUN_STATES, Runner


def list_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument("--state", choices=RUN_STATES, default=None, help="only runs in this state")
    parser.add_argument("--flow", default=None, help="only runs of this flow (the process id)")
    return parser


def show_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument("flow", help="the run's flow (the process id)")
    parser.add_argument("obj", help="the run's object, as the pack keys it")
    parser.add_argument("day", help="the run's day (YYYY-MM-DD)")
    return parser


def run_of(args: argparse.Namespace) -> RunKey:
    return RunKey(args.flow, args.obj, args.day)


def _stamp(doc: dict) -> dict:
    doc.update(coded("warnings", []))
    doc["engine"] = ENGINE
    return doc


def list_doc(runner: Runner, state: str | None = None, flow: str | None = None) -> dict:
    rows = [{"flow": x["run"].flow, "obj": x["run"].obj, "day": x["run"].day, "state": x["state"], "code": x["code"],
             "at": x["at"], "sent": x["sent"], "parent": x["parent"], "at_steps": x["at_steps"]}
            for x in runner.runs(state=state, flow=flow)]
    return _stamp({"runs": rows})


def show_doc(runner: Runner, run: RunKey) -> dict:
    st = runner.state(run)
    if st is None:
        raise Refused("flow_runs_unknown", f"there is no run {run.flow} {run.obj} {run.day}",
                      {"flow": run.flow, "obj": run.obj, "day": run.day})
    waits = [{"node": w.step, "kind": w.kind, "since": w.since, "until": w.until, "on_expire": w.on_expire}
             for w in runner.waits() if w.run == run]
    con = store.connect(runner.path, read_only=True)
    try:
        marks, step_runs = steplog.read(con, run), steplog.runs(con, run)
        events = steplog.rows(con, run.flow, run.obj)
        bound = approvals.shown(con, run)
    finally:
        con.close()
    doc = {"flow": run.flow, "obj": run.obj, "day": run.day, "state": st["state"], "code": st["code"], "at": st["at"],
           "sent": st["sent"], "parent": st["parent"], "tokens": st["tokens"], "rounds": st["rounds"], "data": st["data"],
           "model": st["model"], "format": st["format"], "waits": waits, "marks": marks, "step_runs": step_runs,
           "events": events, "approvals": bound}
    return _stamp(doc)


def render_list(doc: dict) -> str:
    if not doc["runs"]:
        return "no runs"
    lines = []
    for x in doc["runs"]:
        code = f" {x['code']}" if x.get("code") else ""
        where = f" at {', '.join(x['at_steps'])}" if x.get("at_steps") else ""
        lines.append(f"{x['flow']} {x['obj']} {x['day']} {x['state']}{code}{where} (since {x['at']})")
    return "\n".join(lines)


def render_show(doc: dict) -> str:
    code = f" {doc['code']}" if doc.get("code") else ""
    lines = [f"{doc['flow']} {doc['obj']} {doc['day']}: {doc['state']}{code} (since {doc['at']})"]
    for w in doc["waits"]:
        lines.append(f"  waits at {w['node']} ({w['kind']}" + (f", until {w['until']}" if w.get("until") else "") + ")")
    for step, m in doc["marks"].items():
        rnd = f" round {m['round']}" if m.get("round") else ""
        lines.append(f"  {step}: {m['state']}{rnd}" + (f" {m['code']}" if m.get("code") else "") + f" at {m['at']}")
    for a in doc.get("approvals", []):
        card = f", card {a['card_sha256'][:8]}" if a.get("card_sha256") else ""
        lines.append(f"  approval at {a['node']} #{a['code']}: {a['state']} round {a['round']}, digest "
                     f"{a['digest'].split(':')[-1][:8]}{card}" + (f", until {a['expires']}" if a.get("expires") else ""))
    for e in doc["events"]:
        lines.append(f"  event {e['event']} at {e['at']} by {e['by']}")
    return "\n".join(lines)
