"""`settle`: a person's word on a run the executor stopped for one (agent-flow/engine#2; plan 5.3 「无法判断 → 停下由人定」).

The verb is the pack's (its CLI, its words): this module gives it the engine's part, as chain_cli and triggers_cli do. The pack
builds its `runner.Runner` (its steps, its gates, its `authorized(by)` hook), loads its model, and passes the parsed
arguments and the time. Nothing here reads a clock, a credential or a pack's words.

    arguments(parser) adds FLOW OBJ DAY VERDICT, --step, --by, --seen, --data JSON, --why to the pack's parser
    settle(runner, args, now) -> the document (Runner.settle; refusals are runner's flow_settle_*)
    stopped_doc(runner) -> {stopped [{flow, obj, day, step, code, seen, sent}], warnings, warning_codes, engine}
    render(doc) -> the one line the verb prints without --json

    {flow, obj, day, step, verdict, outcome, detail, state, code, at, warnings, warning_codes, engine}

Test: tests/test_flow_runner.py (SettleTests).
"""

from __future__ import annotations

import argparse
import json

from kit.messages import coded

from .chain_cli import ENGINE
from .executor import RunKey
from .refusal import Refused
from .runner import VERDICTS, Runner


def arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument("flow", help="the run's flow (the process id)")
    parser.add_argument("obj", help="the run's object, as the pack keys it")
    parser.add_argument("day", help="the run's day (YYYY-MM-DD)")
    parser.add_argument("verdict", choices=VERDICTS, help="done, failed or retry")
    parser.add_argument("--step", default=None, help="the step the run is stopped on (none: a stop of the run as a whole)")
    parser.add_argument("--by", required=True, help="who settles it (the pack's hook decides who may)")
    parser.add_argument("--seen", required=True, help="the stop's time as the list of stopped runs showed it")
    parser.add_argument("--data", metavar="JSON", default=None,
                        help="with done: what the step would have brought, {field path: value}")
    parser.add_argument("--why", default="", help="the person's reason, kept in the event log")
    return parser


def settle(runner: Runner, args: argparse.Namespace, now: str) -> dict:
    data = None
    if args.data is not None:
        try:
            data = json.loads(args.data)
        except ValueError as e:
            raise Refused("flow_settle_bad", f"--data is not JSON: {e}", {"verdict": args.verdict}) from None
    run = RunKey(args.flow, args.obj, args.day)
    res = runner.settle(run, args.step, args.verdict, args.by, args.seen, now, data=data, why=args.why)
    st = runner.state(run) or {}
    doc = {"flow": run.flow, "obj": run.obj, "day": run.day, "step": args.step, "verdict": args.verdict,
           "outcome": res.outcome.value, "detail": res.detail, "state": st.get("state"), "code": st.get("code"),
           "at": st.get("at")}
    doc.update(coded("warnings", []))
    doc["engine"] = ENGINE
    return doc


def stopped_doc(runner: Runner) -> dict:
    rows = [{"flow": s["run"].flow, "obj": s["run"].obj, "day": s["run"].day, "step": s["step"], "code": s["code"],
             "seen": s["seen"], "sent": s["sent"]} for s in runner.stopped()]
    doc = {"stopped": rows}
    doc.update(coded("warnings", []))
    doc["engine"] = ENGINE
    return doc


def render(doc: dict) -> str:
    step = f" {doc['step']}" if doc.get("step") else ""
    return f"settle {doc['flow']} {doc['obj']} {doc['day']}{step}: settled {doc['verdict']}, the run is {doc['state']}"
