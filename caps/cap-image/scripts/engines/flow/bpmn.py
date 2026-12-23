"""A pack's BPMN 2.0 processes as the executor runs them (agent-flow/engine#2): flow nodes, sequence flows, conditions.

A pack's `processes/*.bpmn` are BPMN 2.0 files (namespace http://www.omg.org/spec/BPMN/20100524/MODEL, formal-11-01-03). This
reads each `<process>` into a graph the runner moves tokens on (BPMN 13: execution semantics), and nothing else:

  start       one none start event (no event definition) per process: a run starts there (13.4.2). A start event with
              exactly one definition saying how the process is started (a timer with only a `timeCycle`, a
              `conditionalEventDefinition` or a `messageEventDefinition`: the pack's annotation) is read as a none start event,
              its definition never looked at, and a note "start event definition ignored: <kind>" goes to `notes`: the
              executor never starts a run by an event, who calls `advance` is the pack's and the host's (engine#81)
  activities  task (abstract: completes on activation, 13.3.3), serviceTask, userTask, manualTask, businessRuleTask: each
              runs what the pack's runner registered for its id; callActivity with a `calledElement` (another process
              of the pack, run as a run of its own by the runner; 10.3.5)
  waits       intermediateCatchEvent with one timerEventDefinition (`timeDuration`, feel.duration; or `timeDate`,
              feel.moment: a date and time with its zone) or one
              conditionalEventDefinition (`condition`, feel.condition)
  boundary    boundaryEvent with one timerEventDefinition (`timeDuration` or `timeDate`), attached to a task (`attachedToRef`) and
              interrupting (`cancelActivity` true, the default; 13.5.3): no incoming flow, at least one outgoing flow.
              The runner starts its timer when the task waits for a person and takes the token out of the task by the
              boundary's flows when it is due first. Non-interrupting boundaries and other definitions are refused
  gateways    exclusiveGateway, parallelGateway, inclusiveGateway (13.4.4), with `default` on exclusive and inclusive ones
  flows       sequenceFlow with an optional FEEL `conditionExpression`; an activity's conditioned outgoing flows and its
              `default` (13.2.1); a parallel gateway's outgoing flows carry no condition; an exclusive gateway with more than
              one outgoing flow has a condition on each but its `default` (else refused: document order would choose
              silently); an exclusive gateway with one outgoing flow (a merge) and an inclusive gateway's unconditioned flows
              (always taken) need none
  end         none end event (no event definition)

Extension elements and attributes (any namespace that is not BPMN's, e.g. `ug:`) are never read: they are annotations, so a
process behaves the same with all of them removed (agent-flow/engine#7). An activity's ioSpecification is a declaration in
0.1.0 (plan chapter 11 A12.9): checked for structure (`io_findings`: each dataInput, dataOutput, inputSet and outputSet has
an id used once, every dataInputRefs / dataOutputRefs names one of its own, at most one inputSet and one outputSet) and
never executed; data flows by the run's data and the pack's params, and data associations stay refused. Documentation, lanes,
data objects, text annotations, groups and diagram interchange are read past: they describe, they do not move a token.

Everything else that would move a token (sub-processes, other boundary events, message, signal, error, timer or
other end event definitions, start event definitions but the three above and more than one on a start event,
event-based gateways, data associations, loops and multi-instance, ...) is refused when the pack is loaded
(`flow_model_refused`), naming the element and the reason, as is a condition in a language other than FEEL or FEEL the
executor does not read. Elements are added one by one when a pack needs them (#7 "Not in scope").

    load(folder) -> {process id: Process}; Refused flow_model_refused with every finding
    Process.digest                       sha256 of the nodes and flows as they move a token (a run is pinned to it)

Test: tests/test_flow_runner.py.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from . import feel
from .refusal import Refused

NS = "http://www.omg.org/spec/BPMN/20100524/MODEL"
FEEL_LANGS = feel.FEEL_LANGS
TASKS = frozenset({"task", "serviceTask", "userTask", "manualTask", "businessRuleTask"})
GATEWAYS = frozenset({"exclusiveGateway", "parallelGateway", "inclusiveGateway"})
NODES = TASKS | GATEWAYS | {"startEvent", "endEvent", "intermediateCatchEvent", "boundaryEvent", "callActivity"}
READ_PAST = frozenset({"documentation", "extensionElements", "laneSet", "ioSpecification", "dataObject",
                       "dataObjectReference", "dataStoreReference", "property", "textAnnotation", "association", "group",
                       "category", "auditing", "monitoring", "resourceRole", "performer", "humanPerformer", "potentialOwner",
                       "incoming", "outgoing"})
ACTIVITY_PARTS = frozenset({"documentation", "extensionElements", "ioSpecification", "property", "incoming", "outgoing",
                            "resourceRole", "performer", "humanPerformer", "potentialOwner", "rendering"})


@dataclasses.dataclass(frozen=True)
class Flow:
    id: str
    source: str
    target: str
    condition: feel.Condition | None


@dataclasses.dataclass(frozen=True)
class Node:
    id: str
    kind: str                         # the BPMN element's local name
    name: str
    default: str | None = None        # a gateway's or an activity's default flow
    timer: feel.Duration | None = None
    when: feel.Condition | None = None
    attached: str | None = None       # a boundary event's task (attachedToRef)
    at: feel.Moment | None = None     # a timer's timeDate
    called: str | None = None         # a call activity's calledElement

    @property
    def timed(self) -> bool:
        return self.timer is not None or self.at is not None


@dataclasses.dataclass(frozen=True)
class Process:
    id: str
    name: str
    executable: bool
    file: str
    nodes: dict[str, Node]            # in document order
    flows: dict[str, Flow]            # in document order
    start: str
    incoming: dict[str, tuple[str, ...]]
    outgoing: dict[str, tuple[str, ...]]
    digest: str = ""                  # sha256 of what moves a token (`digest()`): a run is pinned to it
    boundaries: dict[str, tuple[str, ...]] = dataclasses.field(default_factory=dict)   # task id -> its boundary events
    tasks: frozenset = frozenset()    # an unread model's task ids (no nodes then): a step may be registered for one ahead
    calls: frozenset = frozenset()    # an unread model's callActivity ids: a step registered on one is refused (engine#86)

    def reaches(self, flow: str, target: str, block: str) -> bool:
        """Whether a token on `flow` can still get to flow `target` without passing through node `block` (13.4.4 inclusive
        join: an incoming flow stays awaited while some token upstream can still arrive on it)."""
        seen, todo = set(), [flow]
        while todo:
            f = todo.pop()
            if f == target:
                return True
            if f in seen:
                continue
            seen.add(f)
            node = self.flows[f].target
            if node != block:
                todo.extend(self.outgoing.get(node, ()))
        return False


def digest(pid: str, nodes: dict[str, Node], flows: dict[str, Flow]) -> str:
    """The process's identity as the runner moves tokens on it: every node (id, kind, default, timer, condition) and every
    flow (id, source, target, condition), in document order (it decides an exclusive gateway's first true flow). Names,
    documentation, extensions and diagram interchange are not in it: changing them changes no run."""
    doc = {"process": pid,
           "nodes": [[n.id, n.kind, n.default, n.timer.text if n.timer else None, n.when.text if n.when else None]
                     + ([n.attached] if n.attached else []) + (["at", n.at.text] if n.at else [])
                     + (["call", n.called] if n.called else []) for n in nodes.values()],
           "flows": [[f.id, f.source, f.target, f.condition.text if f.condition else None] for f in flows.values()]}
    return hashlib.sha256(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def _local(tag: str) -> tuple[str, str]:
    return (tag[1:].split("}", 1)[0], tag.split("}", 1)[1]) if tag.startswith("{") else ("", tag)


def _named(el: ET.Element) -> str:
    tag = _local(el.tag)[1]
    return f"{tag} {el.get('id')}" if el.get("id") else tag


def _defs(el: ET.Element) -> list[ET.Element]:
    return [c for c in el if _local(c.tag)[0] == NS and _local(c.tag)[1].endswith("EventDefinition")]


START_IGNORED = ("timerEventDefinition", "conditionalEventDefinition", "messageEventDefinition")


def _start_ignored(d: ET.Element) -> bool:
    """A start event's one definition that only says how the process is started (engine#81): a timer with only a
    timeCycle, a condition or a message. What it holds is never read."""
    kind = _local(d.tag)[1]
    if kind == "timerEventDefinition":
        return [_local(c.tag)[1] for c in d if _local(c.tag)[0] == NS
                and _local(c.tag)[1] not in ("documentation", "extensionElements")] == ["timeCycle"]
    return kind in START_IGNORED


def _lang(el: ET.Element, default: str) -> str:
    return el.get("language") if el.get("language") is not None else default


def _condition(el: ET.Element, lang: str, where: str, findings: list[str]) -> feel.Condition | None:
    try:
        return feel.read("condition", el.text or "", _lang(el, lang))
    except feel.Unsupported as e:
        findings.append(f"{where}: {e}")
        return None


def _timer(d: ET.Element, lang: str, here: str, findings: list[str]) -> dict | None:
    """{"timer": Duration} or {"at": Moment} for a Node, or None with a finding."""
    parts = {_local(c.tag)[1]: c for c in d if _local(c.tag)[0] == NS}
    if len(parts) != 1 or set(parts) - {"timeDuration", "timeDate"}:
        findings.append(f"{here}: a timer the executor reads has one timeDuration or one timeDate (not timeCycle)")
        return None
    [(kind, el)] = parts.items()
    try:
        if kind == "timeDuration":
            return {"timer": feel.read("duration", el.text or "", _lang(el, lang))}
        return {"at": feel.read("moment", el.text or "", _lang(el, lang))}
    except feel.Unsupported as e:
        findings.append(f"{here}: {e}")
        return None


IO_PARTS = {"dataInput": "dataInputRefs", "dataOutput": "dataOutputRefs"}


def io_findings(el: ET.Element, here: str) -> list[str]:
    """What is wrong with an activity's ioSpecification as a declaration (A12.9); [] when it has none or it is sound."""
    out: list[str] = []
    for io in [c for c in el if _local(c.tag) == (NS, "ioSpecification")]:
        name = f"{here}: ioSpecification {io.get('id') or ''}".rstrip()
        parts = [c for c in io if _local(c.tag)[0] == NS]
        ids: dict[str, str] = {}
        for c in parts:
            tag = _local(c.tag)[1]
            if tag not in ("dataInput", "dataOutput", "inputSet", "outputSet"):
                continue
            cid = c.get("id")
            if not cid:
                out.append(f"{name}: a {tag} without an id")
            elif cid in ids:
                out.append(f"{name}: the id {cid} is used twice")
            else:
                ids[cid] = tag
        for tag in ("inputSet", "outputSet"):
            if sum(1 for c in parts if _local(c.tag)[1] == tag) > 1:
                out.append(f"{name}: more than one {tag} (0.1.0 reads one)")
        for c in parts:
            for kind, ref in IO_PARTS.items():
                for r in c.findall(f"{{{NS}}}{ref}"):
                    target = (r.text or "").strip()
                    if ids.get(target) != kind:
                        out.append(f"{name}: {ref} {target or '(empty)'} names no {kind} of it")
    return out


def _node(el: ET.Element, kind: str, lang: str, where: str, findings: list[str], notes: list[str]) -> Node | None:
    nid = el.get("id")
    name = el.get("name") or ""
    here = f"{where}: {_named(el)}"
    std = [c for c in el if _local(c.tag)[0] == NS]
    if kind in TASKS or kind == "callActivity":
        extra = [c for c in std if _local(c.tag)[1] not in ACTIVITY_PARTS]
        for c in extra:
            findings.append(f"{here}: <{_local(c.tag)[1]}> is not read by the executor (it would change how the step runs)")
        if el.get("isForCompensation") == "true":
            findings.append(f"{here}: compensation is not read by the executor")
        findings.extend(io_findings(el, here))
        if kind == "callActivity":
            if not el.get("calledElement"):
                findings.append(f"{here}: a call activity without a calledElement")
                return None
            return Node(nid, kind, name, default=el.get("default"), called=el.get("calledElement"))
        return Node(nid, kind, name, default=el.get("default"))
    defs = _defs(el)
    if kind == "startEvent" and len(defs) == 1 and _start_ignored(defs[0]):
        notes.append(f"{here}: start event definition ignored: {_local(defs[0].tag)[1]}")
        return Node(nid, kind, name)
    if kind == "startEvent" and len(defs) > 1:
        findings.append(f"{here}: a startEvent with {len(defs)} event definitions is not read by the executor (a none "
                        "start event, or one timer with only a timeCycle, condition or message, read as none)")
        return Node(nid, kind, name)
    if kind in ("startEvent", "endEvent"):
        if defs:
            only = ("none events only" if kind == "endEvent" else
                    "a none start event, or one timer with only a timeCycle, condition or message, read as none")
            findings.append(f"{here}: <{_local(defs[0].tag)[1]}> on a {kind} is not read by the executor ({only})")
        return Node(nid, kind, name)
    if kind in GATEWAYS:
        return Node(nid, kind, name, default=el.get("default"))
    if kind == "boundaryEvent":
        if el.get("cancelActivity") == "false":
            findings.append(f"{here}: a non-interrupting boundary event is not read by the executor (cancelActivity=false)")
            return None
        if len(defs) != 1 or _local(defs[0].tag)[1] != "timerEventDefinition":
            findings.append(f"{here}: a boundary event the executor reads has exactly one timerEventDefinition")
            return None
        timer = _timer(defs[0], lang, here, findings)
        return Node(nid, kind, name, attached=el.get("attachedToRef"), **timer) if timer is not None else None
    # intermediateCatchEvent: exactly one timer (duration) or conditional definition
    if len(defs) != 1:
        findings.append(f"{here}: a wait needs exactly one event definition (has {len(defs)})")
        return None
    d, dk = defs[0], _local(defs[0].tag)[1]
    if dk == "timerEventDefinition":
        timer = _timer(d, lang, here, findings)
        return Node(nid, kind, name, **timer) if timer is not None else None
    if dk == "conditionalEventDefinition":
        cond = d.find(f"{{{NS}}}condition")
        if cond is None:
            findings.append(f"{here}: a conditional wait without its condition")
            return None
        c = _condition(cond, lang, here, findings)
        return Node(nid, kind, name, when=c) if c is not None else None
    findings.append(f"{here}: <{dk}> is not a wait the executor reads (timer or conditional)")
    return None


def _process(el: ET.Element, lang: str, file: str, findings: list[str], notes: list[str]) -> Process | None:
    pid = el.get("id") or ""
    where = f"{file}: process {pid}"
    bad = len(findings)
    nodes: dict[str, Node] = {}
    raw_flows: list[ET.Element] = []
    for child in el:
        ns, tag = _local(child.tag)
        if ns != NS or tag in READ_PAST:
            continue
        if tag == "sequenceFlow":
            raw_flows.append(child)
            continue
        if tag not in NODES:
            findings.append(f"{where}: {_named(child)}: <{tag}> is not read by the executor yet")
            continue
        if not child.get("id"):
            findings.append(f"{where}: a <{tag}> without an id")
            continue
        if child.get("id") in nodes:
            findings.append(f"{where}: {_named(child)}: the id is used twice")
            continue
        n = _node(child, tag, lang, where, findings, notes)
        if n is not None:
            nodes[n.id] = n
    flows: dict[str, Flow] = {}
    inc: dict[str, list[str]] = {}
    out: dict[str, list[str]] = {}
    for f in raw_flows:
        fid, src, tgt = f.get("id") or "", f.get("sourceRef"), f.get("targetRef")
        if not fid or fid in flows or fid in nodes:
            findings.append(f"{where}: a sequenceFlow without an id of its own ({fid!r})")
            continue
        if src not in nodes or tgt not in nodes:
            findings.append(f"{where}: sequenceFlow {fid}: {src if src not in nodes else tgt} is no flow node the executor read")
            continue
        ce = f.find(f"{{{NS}}}conditionExpression")
        cond = _condition(ce, lang, f"{where}: sequenceFlow {fid}", findings) if ce is not None else None
        flows[fid] = Flow(fid, src, tgt, cond)
        out.setdefault(src, []).append(fid)
        inc.setdefault(tgt, []).append(fid)
    for nid, n in nodes.items():
        here = f"{where}: {n.kind} {nid}"
        if n.kind == "startEvent" and inc.get(nid):
            findings.append(f"{here}: a start event with an incoming sequence flow")
        if n.kind == "endEvent" and out.get(nid):
            findings.append(f"{here}: an end event with an outgoing sequence flow")
        if n.kind != "endEvent" and not out.get(nid):
            findings.append(f"{here}: no outgoing sequence flow")
        if n.kind == "boundaryEvent":
            if inc.get(nid):
                findings.append(f"{here}: a boundary event has no incoming sequence flow (13.5.3)")
            if n.attached not in nodes or nodes[n.attached].kind not in TASKS:
                findings.append(f"{here}: attached to {n.attached}, which is not a task the executor runs")
        elif n.kind not in ("startEvent",) and not inc.get(nid):
            findings.append(f"{here}: no incoming sequence flow: nothing reaches it")
        if n.default is not None:
            if n.kind not in ("exclusiveGateway", "inclusiveGateway", "callActivity") and n.kind not in TASKS:
                findings.append(f"{here}: default on a {n.kind}")
            elif n.default not in out.get(nid, []):
                findings.append(f"{here}: default {n.default!r} is not one of its outgoing flows")
            elif flows[n.default].condition is not None:
                findings.append(f"{here}: the default flow {n.default} has a condition (BPMN: a default flow has none)")
        if n.kind == "exclusiveGateway" and len(out.get(nid, [])) > 1:
            for fid in out[nid]:
                if fid != n.default and flows[fid].condition is None:
                    findings.append(f"{here}: sequenceFlow {fid} has no condition and is not the gateway's default: an "
                                    "exclusive gateway chooses one flow by its condition (13.4.2); give it a condition or "
                                    "mark it the default")
        if n.kind == "parallelGateway":
            for fid in out.get(nid, []):
                if flows[fid].condition is not None:
                    findings.append(f"{here}: sequenceFlow {fid} out of a parallel gateway has a condition")
        if n.kind in ("startEvent", "endEvent", "intermediateCatchEvent", "boundaryEvent"):
            for fid in out.get(nid, []):
                if flows[fid].condition is not None:
                    findings.append(f"{here}: sequenceFlow {fid} out of an event has a condition")
    starts = [n for n in nodes.values() if n.kind == "startEvent"]
    if len(starts) != 1:
        findings.append(f"{where}: {len(starts)} start events; the executor starts a run at exactly one start event")
    if len(findings) > bad:
        return None
    bounds: dict[str, list[str]] = {}
    for n in nodes.values():
        if n.kind == "boundaryEvent":
            bounds.setdefault(n.attached, []).append(n.id)
    return Process(pid, el.get("name") or "", el.get("isExecutable") == "true", file, nodes, flows, starts[0].id,
                   {k: tuple(v) for k, v in inc.items()}, {k: tuple(v) for k, v in out.items()}, digest(pid, nodes, flows),
                   {k: tuple(v) for k, v in bounds.items()})


def load(folder: str | Path, notes: list[str] | None = None) -> dict[str, Process]:
    """Every process under `folder` (`*.bpmn`), by id; {} when there is no folder.

    Only a process marked `isExecutable="true"` is held to what the executor reads (BPMN 8.3.11: one not so marked is a
    model, not one to run; agent-flow/engine#17). One not so marked is still read, and what the executor could not run
    in it goes to `notes` (when given) instead of refusing the folder; when it cannot be read it stays in the result as
    an empty process, so starting it is refused as not executable rather than unknown. A start event definition read as
    none (engine#81) is a note in any process."""
    folder = Path(folder)
    findings: list[str] = []
    out: dict[str, Process] = {}
    for path in sorted(folder.glob("*.bpmn")) if folder.is_dir() else []:
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as e:
            findings.append(f"{path.name}: not XML ({e})")
            continue
        if root.tag != f"{{{NS}}}definitions":
            findings.append(f"{path.name}: not a BPMN 2.0 file ({root.tag})")
            continue
        lang = root.get("expressionLanguage") or ""
        for el in root:
            ns, tag = _local(el.tag)
            if ns != NS or tag != "process":
                continue
            ignored: list[str] = []
            if el.get("isExecutable") == "true":
                p = _process(el, lang, path.name, findings, ignored)
                if notes is not None:
                    notes += ignored
            else:
                mine: list[str] = []
                p = _process(el, lang, path.name, mine, ignored)
                if notes is not None:
                    notes += ignored + mine
                if p is None:
                    p = Process(el.get("id") or "", el.get("name") or "", False, path.name, {}, {}, "", {}, {},
                                tasks=frozenset(c.get("id") for c in el if _local(c.tag) in ((NS, t) for t in TASKS)
                                                and c.get("id")),
                                calls=frozenset(c.get("id") for c in el if _local(c.tag) == (NS, "callActivity")
                                                and c.get("id")))
            if p is None:
                continue
            if p.id in out:
                findings.append(f"{path.name}: process {p.id} is defined twice")
                continue
            out[p.id] = p
    if findings:
        raise Refused("flow_model_refused", f"{len(findings)} finding(s) in the processes: {'; '.join(findings[:8])}",
                      {"problems": findings})
    return out
