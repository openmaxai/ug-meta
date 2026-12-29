"""A person's answer to a step that waits for one, and the ledger of who was told it waits.

A step that only a person can finish (a userTask, or any task whose step answers WAITING until someone has spoken) keeps its
token and holds a `step` wait in the wait table (runner.py). A run stopped for a person holds a `settle` wait. Both are
*asks*: something a person must say before the run moves. This module gives the host what it needs to tell that person and
to bring the answer back, without the runner changing:

  code     each open ask has a short code, the same for as long as the wait is open (a hash of the run, the node and when
           the wait opened): the host puts it in the notice, the person's reply carries it back, `answer` takes it.
  answer   a person's answer to a `step` ask: who, when, a JSON object of data. Kept append-only in flow.db
           (`flow_answers`, a human table like the event log), bound to the wait it answers (its `since`), so an answer
           to an earlier pass of a loop is never read for a later one. A `settle` ask is answered by `settle`
           (settle_cli.py), which this refuses with its own code.
  asked    the Step a pack registers on such a task: WAITING until the open wait has an answer, then DONE with the
           answer's data (or what the pack's `shape(call, answer)` makes of it). With `check(ask, data)` the Step is a
           `Checked`: the host passes its check to `answer` (`check_of`), so an answer it says no to is refused before it
           is recorded and the ask stays open under the same code (facts.asked is one: an incomplete or ill-typed answer).
  worked   the Step a pack registers on a task the agent does itself, no person confirming it:
           its wait is an ask of kind `work`. Which steps are work is decided where the pack registers its steps, never
           when a result is handed in. `submit` records the agent's result for a `work` ask (who: `agent`, no person's
           reply looked for) and refuses any other (flow_submit_needs_person); `answer` refuses a `work` ask
           (flow_answer_is_work), so neither door opens the other's steps. A `work` ask is listed like any other (the
           agent reads in `asks` which step is its to do) and by default nobody is told of it: `due` leaves it out.
           Asked with `work=True`, `due` lists it for whom `route` names, once per wait like any
           notice: the host tells the agent what it has to do, and it still hands the result in only with `submit`.
  approval a card a person approves before a write (approvals.py, Terraform's saved plan): `asked(..., plan=...)`
           freezes the pack's plan as the ask's snapshot with its digest before the card is first told, and marks it
           approved with the answer that comes when the pack's `approves` says so (declined when not); the ask (and its notice) carries `snapshot`, `digest`, `expires`,
           `labels` and, sent again, `why`; the card's body is the host layer's, from the snapshot. `answer` refuses one
           past `expires` (flow_approval_expired) and the code of a superseded one (flow_answer_superseded). An approval
           asked again on a write step (approved_by) is an `answer` ask there, its wait of kind `approval`,
           with the card's name, lane and documentation: the card's lane is told and answers it.
  notices  per ask and recipient, whether the host told them (`flow_notices`): `due` lists the notices still to give
           (never given, or given and failed), `told` marks one sent, failed, or handed: given to another thread to
           deliver (a multi-session host where that thread owns the address), `why` saying which and how it took it.
           A handed notice is not given again (handing it on every verb would reach the person twice), and nothing here
           knows whether that thread delivered it: `handed` lists them, while their ask is listed, for the host to show
           (confirming delivery from the host's message log). A notice is given once per wait.
  failed   a run that failed on a write it had sent (the platform refused it, or a read back said it did not land as
           sent) asks nothing, yet a person must know: the write may have half happened and nothing will retry it. `failed` lists such runs in the shape of an ask (kind `failed`, `since` the run's
           failure, `detail` its code), for `due` and `told` to give once each, like any notice. A person's own
           `settle ... failed` is not one: they know.
  paused   a write a gate holds (a breaker open, the write switch off, a hold, ...) only pauses: the run waits, nothing is
           sent, and it goes on by itself once the gates let it through. The runner keeps a `paused` wait at the step from
           when the pause began. `paused` lists them in the shape of an ask (kind `paused`, `since`
           the pause's start, `detail` the gate's code and text), for `due` and `told` to give once per pause; nothing to
           answer (`answer` does not know its code). Let through, or the run ended, it is no longer listed. A wait of a
           kind this engine does not open (a newer engine's, on a flow.db it may read: store.py's `min_reader`) is
           listed the same way, `detail` `flow_wait_unknown: ...`: the runner holds its task as it holds a pause, sends
           nothing and moves nothing there, until the newer engine is back.
  model    the names, lanes and documentation of the pack's tasks (`texts`): BPMN's own `laneSet` and `documentation`,
           which the runner reads past; the host uses a task's lane to choose whom to tell and its name and
           documentation as the words of the notice.

Who is told for which lane, how, and in which words is the host's (the recipient words of its manifest); this module names
no channel and sends nothing.

    code(run, node, since) -> str
    texts(pack_root) -> {task id: {process, name, lane, doc}}
    open_asks(runner, text=None) -> [ask]            ask: {code, flow, obj, day, step, kind (answer|work|settle), since,
                                                           until, name, lane, doc}; a settle ask with detail (the run's
                                                           code: why)
    failed(path, text=None) -> [ask]                 kind failed, with detail (the run's code); a run failed on a sent write
    paused(path, text=None) -> [ask]                 kind paused, with detail (the gate's code: its text); a write a gate holds,
                                                     or a task held at a newer engine's wait (flow_wait_unknown)
    answer(path, asks, code, by, data, now, check=None) -> {code, flow, obj, day, step, by, at, data}
    submit(path, asks, code, data, now) -> {code, flow, obj, day, step, by (agent), at, data}
    answered(path, run, step) -> {by, data, at, code} | None
    asked(path, shape=None, plan=None, fingerprint=None, expires_minutes=None, resend_limit=None, labels=None,
          approves=None, check=None, answer=None)
                                                    -> runner.Step; with `check` an asks.Checked, with `plan` a
                                                    runner.Approval (approvals.py), with both an asks.CheckedApproval
    check_of(runner, ask) -> check | None            the check of the Step registered on the ask's task (or of the card a
                                                    write is approved_by, for the card asked again there), if it has one
    answer_of(runner, ask) -> shape | None           the answer's shape declared there (`asked(answer=...)`, facts.asked)
    bare_of(runner, ask) -> check | None              its check with no value of the answer in the reasons
    asking_of(runner, ask) -> shape | None           what it asks now: the Step's `asking()` (facts.asked: the keys with
                                                    no record), else answer_of
    choice(key, options, reason=None, reason_max=None) -> shape   a single-choice answer's shape
    text(title=None, least=None, most=None) -> shape          a line of text, a question of `form`
    one_of(options, title=None) -> shape                     one pick of the options, a question of `form`
    some_of(options, least=None, most=None, title=None) -> shape   a list of picks of the options, a question of `form`
    form(questions, required=()) -> shape                    an answer of several questions ({key: shape}); ValueError
                                                             when `required` names a key it does not ask
    worked(path, shape=None) -> Worked (a runner.Step)
    due(path, asks, route, work=False) -> [notice]  notice: {code, flow, obj, day, step, kind, since, to, name, lane, doc,
                                                              detail}; `work` asks only with work=True
    told(path, notice, now, failed=None, handed=None) -> None
    handed(path, asks) -> [{code, flow, obj, day, step, kind, to, at, why}]   handed to another thread, not known delivered

Refusals of `answer`: flow_answer_unknown (no open ask has the code), flow_answer_settle (the ask is a stop: settle it),
flow_answer_is_work (the ask is the agent's own work: submit it), flow_answer_bad (who or data not given as they must be),
flow_answer_refused (the pack's `check` said no, its reason as param), flow_approval_expired (an approval's `expires` has
passed), flow_answer_superseded (the code of an approval asked again since). Refusals of `submit`: flow_answer_unknown,
flow_answer_bad (data not an object), flow_submit_needs_person (the ask is a person's to answer or settle).
Test: tests/test_flow_asks.py.
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
from datetime import datetime
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from kit.db import transaction

from . import store
from .executor import Outcome, RunKey
from .refusal import Refused
from . import approvals
from .runner import PAUSED, UNKNOWN_WAIT, WAIT_KINDS, Answer, Approval, Call, Runner, Step

BPMN = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
KINDS = {"step": "answer", "settle": "settle", "approval": "answer"}   # the wait table's kinds a person ends, and how
                                                  # (approval: one asked again on a write, approvals.py)
FAILED = "failed"                                 # the kind of a run failed on a sent write: told, nothing to answer
WORK = "work"                                     # the kind of a step the agent does itself: submitted, nobody told
AGENT = "agent"                                   # who handed in a `work` ask's result
SETTLED = "flow_step_settled_failed"              # a person's own settle failed: they know, nobody is told
CODE_LEN = 6


def code(run: RunKey, node: str, since: str) -> str:
    """The ask's short code: lower-case base32 of a hash of the run, the node and when its wait opened."""
    return approvals.code(run, node, since)


def texts(pack_root: str | Path) -> dict[str, dict]:
    """Per task id of the pack's processes: its process, name, lane (the lane whose flowNodeRef names it; None outside
    any lane) and documentation (its text, stripped; None when it has none). Read from the standard elements only."""
    out: dict[str, dict] = {}
    folder = Path(pack_root) / "processes"
    for f in sorted(folder.glob("*.bpmn")) if folder.is_dir() else ():
        for proc in ET.parse(f).getroot().iter(f"{BPMN}process"):
            lane_of = {}
            for lane in proc.iter(f"{BPMN}lane"):
                for ref in lane.findall(f"{BPMN}flowNodeRef"):
                    lane_of[(ref.text or "").strip()] = lane.get("name") or lane.get("id")
            for el in proc:
                if el.get("id") is None or el.tag.endswith(("laneSet", "sequenceFlow")):
                    continue
                doc = el.find(f"{BPMN}documentation")
                words = (doc.text or "").strip() if doc is not None else ""
                out[el.get("id")] = {"process": proc.get("id"), "name": el.get("name") or el.get("id"),
                                     "lane": lane_of.get(el.get("id")), "doc": words or None}
    return out


class Worked(Step):
    """The Step of a task the agent does itself (`worked`): its wait is an ask of kind `work`."""


@dataclasses.dataclass(frozen=True)
class Checked(Step):
    """The Step of a task a person answers whose answer is checked before it is recorded: `check(ask, data)` gives why
    the answer is not taken, or None. The host passes it to `answer` (`check_of`). `answer` is the shape of the answer's
    data the pack declared (a JSON Schema, `asked(answer=...)`, facts.asked's keys and shapes), or None: the host makes
    a card of it when it can (`answer_of`). `asking()` is the shape of what is still asked now,
    which may be less than `answer` (facts.asked: the keys with no record yet); None on a Step that does not give one,
    whose card asks `answer` (`asking_of`). `bare(ask, data)` is `check` with no value of the answer in
    its reasons (its shape's reasons; the pack's check's as the pack wrote them), shown on the card sent again
    (`bare_of`)."""
    check: Callable[[Mapping, Mapping], str | None] | None = None
    answer: Mapping | None = None
    asking: Callable[[], Mapping] | None = None  # pragma: no mutate: asked cards without asking use answer_of.
    bare: Callable[[Mapping, Mapping], str | None] | None = None  # pragma: no mutate: Engine builders pass bare.


@dataclasses.dataclass(frozen=True)
class CheckedApproval(Approval):
    """An approval card (`asked(..., plan=..., check=...)`) whose answer is checked as a `Checked`'s is, on the card and
    on the card asked again at the write it approves (`check_of`), before `approves` judges it."""
    check: Callable[[Mapping, Mapping], str | None] | None = None
    answer: Mapping | None = None
    bare: Callable[[Mapping, Mapping], str | None] | None = None  # pragma: no mutate: Engine builders pass bare.


def _registered(runner: Runner, ask: Mapping | None) -> Step | None:
    """The Step registered on the ask's task; for a write that is approved_by a card (the card asked again there), the
    card's."""
    step = runner.steps.get(ask["step"]) if ask is not None else None
    if step is not None and not isinstance(step, (Checked, CheckedApproval)) and getattr(step, "approved_by", None):
        step = runner.steps.get(step.approved_by)
    return step


def check_of(runner: Runner, ask: Mapping | None) -> Callable[[Mapping, Mapping], str | None] | None:
    """The check of the Step registered on the ask's task (a `Checked` or `CheckedApproval`); for a write that is
    approved_by a card (the card asked again there), the card's. None when there is none or there is no ask."""
    step = _registered(runner, ask)
    return step.check if isinstance(step, (Checked, CheckedApproval)) else None


def answer_of(runner: Runner, ask: Mapping | None) -> Mapping | None:
    """The answer's shape the pack declared on the ask's task (as check_of finds the Step), or None."""
    step = _registered(runner, ask)
    return step.answer if isinstance(step, (Checked, CheckedApproval)) else None


def bare_of(runner: Runner, ask: Mapping | None) -> Callable[[Mapping, Mapping], str | None] | None:
    """The check of the ask's Step whose reasons hold no value of the answer (`Checked.bare`), else its check
    (check_of), else None."""
    return getattr(_registered(runner, ask), "bare", None) or check_of(runner, ask)


def asking_of(runner: Runner, ask: Mapping | None) -> Mapping | None:
    """The shape of what the ask asks now: the registered Step's `asking()` when it has
    one (facts.asked: its keys with no record), else `answer_of`."""
    now = getattr(_registered(runner, ask), "asking", None)
    return now() if now is not None else answer_of(runner, ask)


def choice(key: str, options: Iterable[str], reason: str | None = None, reason_max: int | None = None) -> dict:
    """The shape of a single-choice answer: {key: one of `options`}, and, with `reason`, an
    optional line of text under that key (at most `reason_max` characters). A JSON Schema of protocol 12.2's keywords,
    for `asked(answer=...)`; the host layer sends it as a card with those options."""
    props: dict = {key: {"enum": list(options)}}
    if reason is not None:
        props[reason] = {"type": "string", **({"maxLength": reason_max} if reason_max is not None else {})}
    return {"type": "object", "properties": props, "required": [key], "additionalProperties": False}


def text(title: str | None = None, least: int | None = None, most: int | None = None) -> dict:
    """The shape of a line of text: at least `least`, at most `most` characters; `title` is
    its label on a form card. A question of `form`."""
    return {"type": "string", **({"minLength": least} if least is not None else {}),
            **({"maxLength": most} if most is not None else {}), **({"title": title} if title is not None else {})}


def one_of(options: Iterable[str], title: str | None = None) -> dict:
    """The shape of one pick of `options` (a single choice on a form card). A question of `form`."""
    return {"enum": list(options), **({"title": title} if title is not None else {})}


def some_of(options: Iterable[str], least: int | None = None, most: int | None = None, title: str | None = None) -> dict:
    """The shape of a list of picks of `options`, at least `least`, at most `most` of them (a multiple choice on a form
    card). A question of `form`."""
    return {"type": "array", "items": {"enum": list(options)}, **({"minItems": least} if least is not None else {}),
            **({"maxItems": most} if most is not None else {}), **({"title": title} if title is not None else {})}


def form(questions: Mapping[str, Mapping], required: Iterable[str] = ()) -> dict:
    """The shape of an answer of several questions: {key: its shape}, the keys `required`
    must be given, no other key. A JSON Schema of protocol 12.2's keywords, for `asked(answer=...)`; the host layer
    sends it as a form card when each question is one it takes (`text`, `one_of`, `some_of`). ValueError when a key
    `required` is not one of `questions`."""
    required = list(required)
    if any(k not in questions for k in required):
        raise ValueError(f"form: required names a key it does not ask: {[k for k in required if k not in questions]}")
    return {"type": "object", "properties": {k: dict(v) for k, v in questions.items()}, "required": required,
            "additionalProperties": False}


def _shaped(answer: Mapping, check: Callable[[Mapping, Mapping], str | None] | None,
            bare: bool = False) -> Callable[[Mapping, Mapping], str | None]:
    """The check of an answer with a declared shape: what does not fit the shape (facts.problems; `bare`: without the
    values), then the pack's."""
    from . import facts                                   # facts imports asks the same way: either loads alone
    facts.check_shape(answer)

    def both(ask: Mapping, data: Mapping) -> str | None:
        bad = facts.problems(answer, data, bare=bare)
        if bad:
            return "; ".join(bad)
        return check(ask, data) if check is not None else None
    return both


def open_asks(runner: Runner, text: Mapping[str, dict] | None = None) -> list[dict]:
    """Every open wait a person or the agent ends, oldest first, with its code and (from `texts`) the task's name, lane,
    doc; a stop (`settle`) also with `detail`, the run's code and the stop's detail: why it stopped (a write that
    cannot tell, a model changed under the run, ...). A waiting step whose registered Step is `worked` is kind `work`;
    any other waiting step is `answer`."""
    out = []
    why = {s["run"]: s["code"] + (f": {s['why']}" if s.get("why") else "") for s in runner.stopped()}
    for w in runner.waits():
        if w.kind not in KINDS:
            continue
        t = (text or {}).get(w.step, {})
        if w.kind == "approval":                          # the card asked again at a write is the card: its lane is told
            t = (text or {}).get(getattr(runner.steps.get(w.step), "approved_by", None) or "", t)
        kind = WORK if w.kind == "step" and isinstance(runner.steps.get(w.step), Worked) else KINDS[w.kind]
        bound = _bound(runner.path, w) if w.kind in ("step", "approval") else None   # what is asked, as frozen (approvals)
        out.append({"code": code(w.run, w.step, w.since), "flow": w.run.flow, "obj": w.run.obj, "day": w.run.day,
                    "step": w.step, "kind": kind, "since": w.since, "until": w.until,
                    "name": t.get("name", w.step), "lane": t.get("lane"), "doc": t.get("doc"),
                    **({"detail": why.get(w.run)} if w.kind == "settle" else {}),
                    **({"snapshot": bound["snapshot"], "digest": bound["digest"], "expires": bound["expires"],
                        "why": bound["why"], "labels": _labels(runner, w.step)} if bound else {})})
    return out


def _labels(runner: Runner, step: str) -> dict:
    """The card's display names for its snapshot's keys: the card's own, or the card a write is approved_by."""
    s = runner.steps.get(step)
    card = s if isinstance(s, Approval) else runner.steps.get(getattr(s, "approved_by", None) or "")
    return dict(getattr(card, "labels", None) or {})


def _bound(path: str | Path, w) -> dict | None:
    """The open approval frozen for this `step` wait (approvals.py), or None."""
    if not Path(path).is_file():
        return None
    con = store.connect(path, read_only=True)
    try:
        return approvals.for_wait(con, w.run, w.step, w.since)
    finally:
        con.close()


def failed(path: str | Path, text: Mapping[str, dict] | None = None) -> list[dict]:
    """Runs that failed on a write they had sent, oldest first, each in the shape of an ask: the
    step the write was on, kind `failed`, `since` the run's failure, `detail` its code. Found from the run (state failed,
    its code) and the step's run record (rc 1 with that same code: written in the transaction that failed it, so a write
    that was sent and then failed, by its own answer or by a read back). A person's `settle ... failed` is left out."""
    if not Path(path).is_file():
        return []
    con = store.connect(path, read_only=True)
    try:
        if not (store.has_table(con, "flow_runs") and store.has_table(con, "step_runs")):
            return []
        rows = con.execute("SELECT r.flow, r.obj, r.day, s.step, r.at, r.code FROM flow_runs r JOIN step_runs s ON s.flow=r.flow "
                           "AND s.obj=r.obj AND s.day=r.day WHERE r.state='failed' AND s.rc=1 AND s.code=r.code AND r.code!=? "
                           "ORDER BY r.at, r.flow, r.obj, r.day, s.step", (SETTLED,)).fetchall()
    finally:
        con.close()
    out = []
    for flow, obj, day, step, at, why in rows:
        t = (text or {}).get(step, {})
        out.append({"code": code(RunKey(flow, obj, day), step, at), "flow": flow, "obj": obj, "day": day, "step": step,
                    "kind": FAILED, "since": at, "until": None, "name": t.get("name", step), "lane": t.get("lane"),
                    "doc": t.get("doc"), "detail": why})
    return out


def paused(path: str | Path, text: Mapping[str, dict] | None = None) -> list[dict]:
    """Writes a gate holds, oldest first, each in the shape of an ask: the step, kind `paused`,
    `since` when the pause began (its wait's), `detail` the gate's code and text as the runner's `write_paused` row of
    that pause recorded them. Read-only."""
    if not Path(path).is_file():
        return []
    con = store.connect(path, read_only=True)
    try:
        if not store.has_table(con, "flow_waits"):
            return []
        known = sorted(WAIT_KINDS - {PAUSED})
        rows = con.execute(f"SELECT flow, obj, day, node, since, kind FROM flow_waits WHERE kind NOT IN "
                           f"({', '.join('?' * len(known))}) ORDER BY since, flow, obj, day, node", known).fetchall()
        out = []
        for flow, obj, day, step, since, kind in rows:
            t = (text or {}).get(step, {})
            if kind != PAUSED:                            # a newer engine's wait (flow.db read compat): the runner holds it
                out.append({"code": code(RunKey(flow, obj, day), step, since), "flow": flow, "obj": obj, "day": day,
                            "step": step, "kind": PAUSED, "since": since, "until": None, "name": t.get("name", step),
                            "lane": t.get("lane"), "doc": t.get("doc"),
                            "detail": f"{UNKNOWN_WAIT}: a newer engine opened a {kind} wait here that this engine does "
                                      "not know; nothing is sent from it until that engine is back"})
                continue
            ev = con.execute("SELECT detail FROM flow_events WHERE flow=? AND obj=? AND event='write_paused' AND "
                             "json_extract(detail, '$.day')=? AND json_extract(detail, '$.step')=? AND "
                             "json_extract(detail, '$.since')=? ORDER BY id DESC LIMIT 1",
                             (flow, obj, day, step, since)).fetchone() if store.has_table(con, "flow_events") else None
            d = json.loads(ev[0]) if ev else {}
            why = d.get("code") and (d["code"] + (f": {d['text']}" if d.get("text") and d["text"] != d["code"] else ""))
            out.append({"code": code(RunKey(flow, obj, day), step, since), "flow": flow, "obj": obj, "day": day,
                        "step": step, "kind": PAUSED, "since": since, "until": None, "name": t.get("name", step),
                        "lane": t.get("lane"), "doc": t.get("doc"), "detail": why or None})
        return out
    finally:
        con.close()


def answer(path: str | Path, asks: Iterable[Mapping], code_: str, by: str, data: Mapping[str, Any], now: str,
           check: Callable[[Mapping, Mapping], str | None] | None = None) -> dict:
    """Record a person's answer to the open `answer` ask with this code. The runner takes it at the step's next call
    (advance or wake): nothing moves here."""
    if not isinstance(by, str) or not by.strip():
        raise Refused("flow_answer_bad", "an answer names who gave it", {"field": "by"})
    ask = _find(asks, code_, data, path)
    if ask["kind"] == WORK:
        raise Refused("flow_answer_is_work", f"{ask['step']} of {ask['flow']}/{ask['obj']}/{ask['day']} is the agent's own "
                      "work, not a person's answer: submit it", {"code": ask["code"], "step": ask["step"]})
    if ask["kind"] == "answer" and ask.get("digest") and ask.get("expires") and _at(now) >= _at(ask["expires"]):
        raise Refused(approvals.EXPIRED, f"the approval asked at {ask['step']} of {ask['flow']}/{ask['obj']}/{ask['day']} "
                      f"held until {ask['expires']}", {"code": ask["code"], "step": ask["step"], "expires": ask["expires"]})
    if ask["kind"] != "answer":
        raise Refused("flow_answer_settle", f"{ask['step']} of {ask['flow']}/{ask['obj']}/{ask['day']} is a run stopped "
                      "for a person: settle it", {"code": ask["code"], "step": ask["step"]})
    if check is not None:
        why = check(ask, data)
        if why:
            raise Refused("flow_answer_refused", f"the answer to {ask['step']} is not taken: {why}",
                          {"code": ask["code"], "step": ask["step"], "why": why})
    return _keep(path, ask, by.strip(), data, now)


def submit(path: str | Path, asks: Iterable[Mapping], code_: str, data: Mapping[str, Any], now: str) -> dict:
    """Record the agent's result for the open `work` ask with this code: who is `agent`, and no
    person's reply is looked for. Any other ask is a person's to answer or settle: refused. Nothing moves here."""
    ask = _find(asks, code_, data, path)
    if ask["kind"] != WORK:
        raise Refused("flow_submit_needs_person", f"{ask['step']} of {ask['flow']}/{ask['obj']}/{ask['day']} waits for a "
                      f"person ({ask['kind']}): the agent does not hand it in", {"code": ask["code"], "step": ask["step"],
                                                                                "kind": ask["kind"]})
    return _keep(path, ask, AGENT, data, now)


def _find(asks: Iterable[Mapping], code_: str, data: object, path: str | Path | None = None) -> Mapping:
    """The open ask with this code, the data first checked to be a JSON object."""
    if not isinstance(data, Mapping) or isinstance(data, (str, bytes)):
        raise Refused("flow_answer_bad", "an answer's data is a JSON object", {"field": "data"})
    ask = next((a for a in asks if a["code"] == (code_ or "").strip().lower()), None)
    if ask is None and path is not None and Path(path).is_file():
        con = store.connect(path, read_only=True)
        try:
            gone = approvals.superseded(con, (code_ or "").strip().lower())
        finally:
            con.close()
        if gone:
            raise Refused(approvals.SUPERSEDED, f"the approval {code_!r} was asked again since: answer the new card",
                          {"code": code_})
    if ask is None:
        raise Refused("flow_answer_unknown", f"no open ask has the code {code_!r}: it was answered, or never was",
                      {"code": code_})
    return ask


def _keep(path: str | Path, ask: Mapping, by: str, data: Mapping[str, Any], now: str) -> dict:
    """The answer row (append-only), bound to the wait it answers; refused when the wait moved since the list was read."""
    con = store.connect(path)
    try:
        with transaction(con):
            open_ = con.execute("SELECT since FROM flow_waits WHERE flow=? AND obj=? AND day=? AND node=? AND kind IN "
                                "('step', 'approval')",
                                (ask["flow"], ask["obj"], ask["day"], ask["step"])).fetchone()
            if open_ is None or open_[0] != ask["since"]:      # moved since the list was read
                raise Refused("flow_answer_unknown", f"the ask {ask['code']} is no longer open", {"code": ask["code"]})
            con.execute("INSERT INTO flow_answers (flow, obj, day, node, since, code, \"by\", data, at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (ask["flow"], ask["obj"], ask["day"], ask["step"], ask["since"], ask["code"], by,
                         json.dumps(dict(data), ensure_ascii=False, sort_keys=True), now))
    finally:
        con.close()
    return {"code": ask["code"], "flow": ask["flow"], "obj": ask["obj"], "day": ask["day"], "step": ask["step"],
            "by": by, "at": now, "data": dict(data)}


def answered(path: str | Path, run: RunKey, step: str) -> dict | None:
    """The newest answer to the step's open `step` wait, or None (no wait open, or not answered yet)."""
    if not Path(path).is_file():
        return None
    con = store.connect(path, read_only=True)
    try:
        if not store.has_table(con, "flow_answers"):
            return None
        r = con.execute("SELECT a.\"by\", a.data, a.at, a.code FROM flow_answers a JOIN flow_waits w ON w.flow=a.flow AND "
                        "w.obj=a.obj AND w.day=a.day AND w.node=a.node AND w.since=a.since AND w.kind='step' "
                        "WHERE a.flow=? AND a.obj=? AND a.day=? AND a.node=? ORDER BY a.id DESC LIMIT 1",
                        (run.flow, run.obj, run.day, step)).fetchone()
    finally:
        con.close()
    return None if r is None else {"by": r[0], "data": json.loads(r[1]), "at": r[2], "code": r[3]}


def asked(path: str | Path, shape: Callable[[Call, dict], Answer] | None = None, plan: Callable[[Call], Any] | None = None,
          fingerprint: Callable[[Call], Any] | None = None, expires_minutes: int | None = None,
          resend_limit: int | None = None, labels: Mapping[str, str] | None = None,
          approves: Callable[[Call, dict], bool] | None = None,
          check: Callable[[Mapping, Mapping], str | None] | None = None, answer: Mapping | None = None) -> Step:
    """The step of a task a person finishes: WAITING until its open wait is answered, then DONE with the answer's data
    ({field path: value}, as given), or `shape(call, answer)`. With `check`, a `Checked`: `answer` refuses what it says
    no to (the host passes it, `check_of`), so nothing it refuses is recorded or reaches `shape` or `approves`. With `plan` it is an
    approval card (approvals.py), a runner.Approval (a `CheckedApproval` when `check` is given too): before its card is
    first told, the pack's plan(call) (a JSON object in the RFC 8785 subset, else
    flow_approval_plan_bad) is frozen as the ask's snapshot with its digest, and fingerprint(call)'s digest (the outside
    state); expires_minutes how long it holds, resend_limit how often it is sent again (required: no default,
    flow_approval_resend_limit_missing), labels the names the card shows for the snapshot's keys (not in the digest),
    approves(call, answer) whether an answer approves (required of a card a write is approved_by: the same rule judges
    the card asked again at the write). Answered, the approval is marked approved with that answer, or declined when
    `approves` says no (the step still answers as `shape` makes it: the pack's gateway routes the no). Not answered by its
    expiry: UNKNOWN flow_approval_expired. With `answer` (a JSON Schema of protocol 12.2's keywords, `choice` makes the
    single-choice one, `form` one of several questions; ValueError here when it is not one) the step is a `Checked` (or
    `CheckedApproval`) that refuses
    data outside that shape before `check`, and the host layer sends a shape it can make a card of as a card."""
    def run(call: Call) -> Answer:
        a = answered(path, call.run, call.step)
        if a is not None:
            if plan is not None:                          # the frozen approval is approved by this answer
                con = store.connect(path)
                try:
                    with transaction(con):
                        row = approvals.for_wait(con, call.run, call.step, _open_since(path, call.run, call.step) or "")
                        if row is not None and row["state"] == approvals.OPEN:
                            if approves is None or approves(call, a) is True:
                                approvals.approve(con, row)
                            else:                         # a no is no approval: a write bound to it asks again
                                approvals.mark(con, row, approvals.DECLINED_STATE)
                finally:
                    con.close()
            return shape(call, a) if shape is not None else Answer(Outcome.DONE, data=a["data"])
        if plan is None:
            return Answer(Outcome.WAITING)
        if resend_limit is None:                          # the pack's number, no default: stopped before any card is told
            return Answer(Outcome.UNKNOWN, code=approvals.RESEND_LIMIT_MISSING,
                          detail="the card has a plan and no resend_limit (from the pack's params): the engine has no default")
        since = _open_since(path, call.run, call.step)
        con = store.connect(path)
        try:
            row = approvals.for_wait(con, call.run, call.step, since) if since else None
            if row is None:
                content = plan(call)
                bad = approvals.plan_problem(content)
                if bad is not None:
                    return Answer(Outcome.UNKNOWN, code=approvals.PLAN_BAD, detail=bad)
                seen = fingerprint(call) if fingerprint is not None else None
                with transaction(con):
                    if since is None:                     # the runner opens the wait at `now`; another second (and the
                        since = approvals.fresh_since(con, call.run, call.step, _at(call.now))   # wait opened here)
                        if since is None:                 # when that code was used in this run before
                            return Answer(Outcome.UNKNOWN, code=approvals.CODE_EXHAUSTED,
                                          detail=f"no new code in {approvals.CODE_TRIES} seconds")
                        if since != call.now:
                            con.execute("INSERT OR IGNORE INTO flow_waits (flow, obj, day, node, kind, since, until, "
                                        "on_expire, notify) VALUES (?,?,?,?,'step',?,NULL,NULL,NULL)",
                                        (call.run.flow, call.run.obj, call.run.day, call.step, since))
                    row = approvals.issue(con, call.run, call.step, since, call.round, content, seen,
                                          card.expires(_at(since)), call.now)
            if row["expires"] and _at(call.now) >= _at(row["expires"]):
                with transaction(con):
                    approvals.mark(con, row, approvals.EXPIRED_STATE)
                return Answer(Outcome.UNKNOWN, code=approvals.EXPIRED, detail=f"not answered by {row['expires']}")
        finally:
            con.close()
        return Answer(Outcome.WAITING, detail=f"approval asked: {row['digest'][:15]}")
    bare = None
    if answer is not None:
        answer = json.loads(json.dumps(answer))           # the pack's, kept as it was given
        check, bare = _shaped(answer, check), _shaped(answer, check, bare=True)
    if plan is None:
        return Checked(run, check=check, answer=answer, bare=bare) if check is not None else Step(run)
    hooks = dict(plan=plan, fingerprint=fingerprint, expires_minutes=expires_minutes, resend_limit=resend_limit,
                 shape=shape, labels=dict(labels or {}), approves=approves)
    card = (CheckedApproval(run, check=check, answer=answer, bare=bare, **hooks) if check is not None
            else Approval(run, **hooks))
    return card                                           # run reads `card` (its expiry) when the card is first told


def worked(path: str | Path, shape: Callable[[Call, dict], Answer] | None = None) -> Worked:
    """The step of a task the agent does itself: as `asked`, but its wait is a `work` ask, which
    only `submit` hands in (who: `agent`) and `due` lists only with `work=True`."""
    return Worked(asked(path, shape).run)


def _open_since(path: str | Path, run: RunKey, step: str) -> str | None:
    """When the step's open `step` wait opened, or None."""
    if not Path(path).is_file():
        return None
    con = store.connect(path, read_only=True)
    try:
        if not store.has_table(con, "flow_waits"):
            return None
        r = con.execute("SELECT since FROM flow_waits WHERE flow=? AND obj=? AND day=? AND node=? AND kind='step'",
                        (run.flow, run.obj, run.day, step)).fetchone()
        return r[0] if r else None
    finally:
        con.close()


def _at(text: str) -> datetime:
    t = datetime.fromisoformat(text)
    if t.utcoffset() is None:
        raise ValueError(f"a time is ISO 8601 with its UTC offset, not {text!r}")
    return t


def due(path: str | Path, asks: Iterable[Mapping], route: Callable[[Mapping], Iterable[str]],
        work: bool = False) -> list[dict]:
    """The notices still to give: per open ask and each recipient `route(ask)` names, unless already told (sent or
    handed). A `work` ask is the agent's to do: left out, unless `work` (the host tells the agent
    of it, `route` naming whom; the result still comes back only by `submit`)."""
    sent: set[tuple] = set()
    if Path(path).is_file():
        con = store.connect(path, read_only=True)
        try:
            if store.has_table(con, "flow_notices"):
                sent = {tuple(r) for r in con.execute("SELECT flow, obj, day, node, since, recipient FROM flow_notices "
                                                      "WHERE state IN ('sent', 'handed')")}
        finally:
            con.close()
    out = []
    for a in asks:
        if a["kind"] == WORK and not work:
            continue
        for to in dict.fromkeys(route(a)):
            if (a["flow"], a["obj"], a["day"], a["step"], a["since"], to) not in sent:
                out.append({**{k: a[k] for k in ("code", "flow", "obj", "day", "step", "kind", "since", "name", "lane",
                                                  "doc")}, "detail": a.get("detail"), "to": to,
                            **{k: a[k] for k in ("snapshot", "digest", "expires", "why", "labels") if a.get("digest")}})
    return out


def told(path: str | Path, notice: Mapping, now: str, failed: str | None = None, handed: str | None = None) -> None:
    """Mark a notice given (or, with `failed`, the reason it was not: it stays due; or, with `handed`, given to another
    thread to deliver, `handed` saying which and how it took it: not due again, listed by `handed`). Tries are counted."""
    state, why = ("failed", failed) if failed else ("handed", handed) if handed else ("sent", None)
    con = store.connect(path)
    try:
        with transaction(con):
            con.execute("INSERT INTO flow_notices (flow, obj, day, node, since, recipient, state, at, why, tries) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1) ON CONFLICT (flow, obj, day, node, since, recipient) DO "
                        "UPDATE SET state=excluded.state, at=excluded.at, why=excluded.why, tries=tries+1",
                        (notice["flow"], notice["obj"], notice["day"], notice["step"], notice["since"], notice["to"],
                         state, now, why))
    finally:
        con.close()


def handed(path: str | Path, asks: Iterable[Mapping]) -> list[dict]:
    """The notices handed to another thread to deliver, of the asks still listed (`asks`), oldest ask first: code, the
    run, step, kind, recipient (`to`), when (`at`) and `why` (which thread, how it took it). Whether that thread
    delivered is not known here."""
    if not Path(path).is_file():
        return []
    con = store.connect(path, read_only=True)
    try:
        if not store.has_table(con, "flow_notices"):
            return []
        rows = {}
        for r in con.execute("SELECT flow, obj, day, node, since, recipient, at, why FROM flow_notices "
                             "WHERE state='handed' ORDER BY at, recipient"):
            rows.setdefault(tuple(r[:5]), []).append(r)
    finally:
        con.close()
    out = []
    for a in asks:
        for r in rows.get((a["flow"], a["obj"], a["day"], a["step"], a["since"]), []):
            out.append({"code": a["code"], "flow": a["flow"], "obj": a["obj"], "day": a["day"], "step": a["step"],
                        "kind": a["kind"], "to": r[5], "at": r[6], "why": r[7]})
    return out
