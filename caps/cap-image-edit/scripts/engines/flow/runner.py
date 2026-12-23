"""The executor skeleton: a pack's BPMN process moved by standard token flow, one run per flow + object + day (agent-flow/engine#2).

The split list (note 480857, C7) leaves the old daily runner in the old pack and has engines/flow rewrite it by plan 5.3:
one run per flow + object + day, one runner at a time, the write-safety gates before a write, the step log. `Runner` is that
skeleton, the 0.1.0 implementation of `executor.Executor`:

  model      `load(pack_root)` reads `processes/*.bpmn` (bpmn.py) and `decisions/*.dmn` (dmn.py) and checks that every typed
             task has a step registered for its id, and that every registered id is a task. Only the standards are read:
             extension elements and attributes (`ug:` and any other) are never looked at, so the run is the same with all of
             them removed (agent-flow/engine#7). A process runs only when it says `isExecutable="true"` (BPMN 8.3.11),
             and only such a process (with what it calls) is held to these checks: one not so marked is a model, so what
             the executor could not run in it goes to `Runner.notes` and never refuses the pack, and a step may be
             registered for its tasks ahead of time (agent-flow/engine#17: a pack moves onto the engine one process at a
             time).
  steps      the pack's runner registers, per task id, what runs there:
               Step(run, writes=False, read_back=None, approved_by=None)
               Approval(run, plan=, fingerprint=None, expires_minutes=None)   a card step whose content is frozen (asks.asked(plan=))
                                                        its own callable: Call -> Answer
               Decision(name)                           a DMN decision table of the pack, evaluated over the run's data
             An abstract `task` with nothing registered completes on activation (BPMN 13.3.3).
  tokens     a run starts with a token on each outgoing flow of the process's none start event. A task, a wait or a
             gateway fires when a token is on one of its incoming flows (a parallel gateway: on every one; an inclusive
             join: on one, and no token upstream can still reach an empty one, 13.4.4); it takes the token(s) and puts new
             ones on its outgoing flows: an activity on each unconditioned flow and each conditioned one that is true, else
             its default (13.2.1); an exclusive gateway on the first true one in document order, else its default (bpmn.py
             refuses an exclusive choice with an unconditioned flow that is not the default); an inclusive gateway on every
             true one, else its default; a parallel gateway on all. A gateway or an activity with no flow to take fails the
             run (`flow_no_path`). An end event takes the token. The run is done when no token is left. Conditions are FEEL
             over the run's data (feel.py).
  data       one JSON object per run: what the pack passes to `advance(..., data=)` (merged by top-level key) and what each
             step answers (`Answer.data`, {field path: value}). Data associations are not executed (bpmn.py refuses them).
  call       a call activity (bpmn.py) runs the called process as a run of its own: key (called process, `<obj>/<flow>/
             <node>/<round>`, the caller's day), its row names the caller and keeps what it was given (`parent`, flow.db
             11). The caller waits at the node (a `call` wait); the called run starts with a copy of the caller's data.
             Done: what it changed comes back, by top-level key, as a delta against what it was given (added, changed,
             removed); a key it left keeps the caller's value now (a parallel branch may have written it during the
             call); a key both changed takes the called run's value and the event log says so (`call_overwrote`, with
             the keys). Then the caller's token goes on. Failed or cancelled: the caller fails
             (`flow_call_failed`). Waiting or stopped: the caller keeps waiting. A called run that ends however it is
             moved (wake, its own advance, a settle) moves its caller in the same call. Load refuses a calledElement
             that is no process of the pack, not executable, or closes a cycle of calls, and a step registered on a
             call's id: a call activity runs no step (engine#86), its preparation is a task before it.
  boundary   an interrupting timer boundary event on a task (bpmn.py): when the task's step first answers WAITING, each of
             its boundary timers opens a `timer` wait at the boundary (due at that time + its duration, on expiry
             `interrupt`). The task done first closes them; a timer due first cuts the task off before its step is called
             again (its waits closed, no mark) and the token leaves by the boundary's flows. A boundary on a step that
             writes is refused at load: a write that may be out is never cut off (plan 5.3).
  waits      a timer wait is due at arrival + its duration (`timeDuration`) or at its date (`timeDate`, with its zone; one
             already gone is due at once), a conditional wait when its condition is true
             over the run's data; a step that answers WAITING (a person has not answered) keeps its token. Each open wait is a
             row of the wait table (`flow_waits`): since, until (the timer's due time; none when the model gives no
             deadline), on expiry (a timer: `continue`, the standard's), who is told (none: the model says nothing). `wake`
             moves every waiting run again, and a run a killed runner left `running` (only one runner holds the lock, so
             such a row is no one's); `waits` lists the table.
  runaway    one advance stops the run (`flow_run_runaway`, its `why` says which) when it is going nowhere (#89): a node
             that moves on its own (a gateway, an end event, a conditional or timer wait, an abstract task, a Decision)
             fired again with the same tokens on the same flows, the same nodes waiting, the same data (sha256 of the data
             as saved, hashed only when needed) and, for a timer wait, the same own wait row (engine!180 R1 P1: a timer
             loop woken after its wait is due reopens it and waits), with no pack step or call activity fired in between
             ("no progress: <node> ..."); or past `max_moves` firings (None: MAX_MOVES,
             10000, read when the Runner is made), naming the three nodes fired most. A loop through a pack's step meets
             only the ceiling: its step may move on what the data does not hold.
  writes     a step registered with `writes=True` passes the pack's gates first (each `gate(call)` answers a refusal or
             None: site.refusal, the write switch, upgrade_hold, hold, ...); a refusal holds the step: its token stays, the
             run waits, nothing is sent. The hold is a pause (agent-flow/engine#36): a `paused` wait at the step from when
             it began, opened once with a `write_paused` row of the event log (the gate's code and text), closed with a
             `write_resumed` row when the gates let the write through; nothing to answer, the host tells those that
             settle once per pause (asks.paused). A check a pack makes before a write (a limit on an amount, a quota, an
             approval) is one of these gates: the engine holds no business rule of its own (0.5.0 removed v0.4.0's money
             gate, agent-flow/engine#36; docs/integration-guide.md section 8). Then, in one transaction, the step is
             recorded as sent (`steplog.ran` rc None, the run's `sent`), and only then is the step called (plan 5.3:
             recorded before the platform is called). Its answer is recorded with the mark (rc 0 / 1). A run found with a step still out (the process died in between) is never
             sent again: the step's `read_back(call)` judges it, answering an Outcome or an Answer: DONE merges the Answer's
             data as the write's own answer would have (e.g. the id of what it made), FAILED fails the run with its code
             (`flow_read_back_failed` by default); with no read back, or UNKNOWN or WAITING, the run stops for a person
             (`flow_step_unknown`, or the Answer's code). A write's own answer is recorded in the same transaction as the
             step's mark, so a run that died between the call and that commit is the read back's to judge.
  outcomes   DONE: the step is marked done, its data merged, its tokens move. FAILED: marked failed with its code; the run
             fails. WAITING: the token stays (for a writing step it is UNKNOWN: it was sent). WAITING with `retry_at` (a read
             that cannot get an answer now, a limit or a timeout of the platform; agent-flow/engine#19): the step asks to be
             called again at that time: a `retry` wait at the step until then (on expiry `continue`), the step not called
             before it, then called again in the same round. Each ask is counted per run, step and round
             (flow_retries, a table of its own: no column is added to an older table, so an older engine moving the run
             after a rollback leaves nothing out of step); the limit and the code past it are the pack's, in the same Answer: `retry_limit` (read
             from its params) and `code`. The ask past the limit fails the run with that code. No engine default: a
             retry_at without a whole-number retry_limit and a code stops the run for a person
             (flow_retry_limit_missing). retry_at with another outcome, or not an ISO time with its offset, is the pack's
             bug (raises, nothing went out); a write's retry_at is not honoured (it was sent: UNKNOWN as any write's
             WAITING). UNKNOWN: the run stops for a person;
             the engine never retries it. A step or a read back that raises is UNKNOWN too: the run stops at the step
             (`flow_step_raised`, the exception's type and text; a write that raised once sent: `flow_step_unknown`), so it
             never escapes the runner nor leaves the run `running` (agent-flow/engine#18). An answer that is not an
             Answer is the pack's bug: a read's raises from `advance` (nothing went out), a write's stops the run at once
             (`flow_step_unknown`: it was sent); `wake` keeps each run apart: a run whose move raises is stopped as a whole
             (`flow_run_raised`) and the other runs still move. A sent write whose own answer cannot say whether it landed
             (it raised, answered no Answer, UNKNOWN or WAITING) is read back at once, as after a crash (#31): DONE goes
             on with the read back's data; FAILED (it did not land) stops for a person, `flow_step_not_written`; no read
             back, or one that cannot tell or raises, stops as before, the read back's word in the detail.
  approval   (approvals.py, Terraform's saved plan) a card registered `asks.asked(..., plan=...)` (an `Approval`) freezes
             the pack's plan as its ask's snapshot (the RFC 8785 subset) with a digest; while it waits, a plan rendered
             differently supersedes the ask and sends it again with a new code, up to the pack's `resend_limit`
             (flow_approval_resend_exhausted; none given: flow_approval_resend_limit_missing before any card); a card an
             older engine opened is frozen and sent again (not counted); not answered by its expiry, the run stops
             (flow_approval_expired). A write registered `approved_by=<the card's task id>`, before its gates: no valid
             approval (approved, this round, the newest answer at its task, to its wait), expired, the plan's digest
             changed, the fingerprint changed (flow_approval_missing / _expired / _changed / _stale): nothing is sent and
             an approval is asked again on the write itself (an `approval` wait, a new snapshot and code, the same
             resend_limit; the card's lane, name and words: it is the card); answered, the card's `approves` judges the
             answer as on the card (zylos0t R1 P1-1): no, nothing is sent and the run stops at the write
             (flow_approval_declined); yes, the write goes on. Let through, the write is called with the approved snapshot
             (`Call.approved`). A hook that raises stops the run (flow_step_raised). Load refuses a binding to a task that
             is no Approval or whose Approval names no `approves`, from a step that does not write, or to a task of another process; with `bind_approvals` (the
             host sets it for a pack whose engine is 0.5.0 or newer) also a write a card's flow reaches (into called
             processes too) that names neither `approved_by` nor `unbound="<reason>"`, or whose card does not dominate it
             (a path from the start goes round the card).
  settle     a step stopped UNKNOWN waits for a person: `stopped()` lists it, the wait table holds a `settle` row at the step.
             A step's states: pending (a token before it), waiting (a `step` wait: a person has not answered), sent (a
             write is out: the run's `sent`), unknown (a `settle` wait: the run stopped), done / failed (its mark). A person
             moves unknown on with `settle`: done (with the data it brought) -> its token goes on; failed -> the run fails;
             retry -> back to pending, run again; a write that was sent is retried only when its read back, asked at the
             settle, says it did not land (else flow_settle_retry_unconfirmed, nothing changes; #31), so a retry never
             sends a write twice. Only a person the pack's `authorized(by)` hook accepts, only the stop that
             was shown (`seen`), once, each one a `step_settled` row of the event log. A stop of the run as a whole (a
             loop, the model changed) is only ended (failed).
  newer wait a wait at a node of a kind this engine does not open (WAIT_KINDS: a newer engine's, on a flow.db whose
             `min_reader` lets this engine in, store.py) holds the node before its handler (`_fire`; a task: before its
             boundary timers and gates): the step is not called, nothing is sent, moved, closed or written, the run waits; asks.paused lists it
             (`flow_wait_unknown`), so those that settle are told once. On a write step that is the point (daniel's v0.5.0
             design review R3, N1: the newer engine's approval wait means not approved yet, and passing it would send a
             write no person approved); on any other step too, since this engine cannot tell what the newer wait guards
             further on, and a held step that does not write loses nothing the newer engine cannot pick up.
  pinned     a run is pinned to the process model it started under (`model`, bpmn.Process.digest) and its row to the
             engine's row format (`format`, FORMAT; MIGRATIONS bring an older row up, a newer one stops
             `flow_run_format_new`). Found under another model (the pack was upgraded while it waited), it moves on only
             when every position it holds is still there (a token's flow, a write out on a task, each open wait at a node of
             its kind) and nothing it may write from there is new or different (#34: compared with the run's `shape`, what
             the model was as far as writes go when it was pinned: a write step on its path added, gone or changed, a step
             that now writes, a called process that now writes, a gateway, decision or condition before a write changed;
             a row with no shape stops when any write is ahead; a v0.4.0 row's `costs` field of a node entry (#36, removed
             in 0.5.0) is read and ignored, never a change: docs/versioning.md), pinned to the new model with a
             `model_repinned` row
             (both digests, both pack versions); else it stops for a person (`flow_model_changed`), never a crash or a wait
             that never ends; so does a waiting run whose process is gone from the pack or no longer executable (`wake`).
             A flow or node kept under the same id is taken as the same one.
  cancel     a person cancels a run that waits or is stopped (`cancel`): it ends `cancelled` (code `flow_run_cancelled`),
             its waits are deleted, nothing moves it again; one `run_cancelled` row of the event log. Only a person the
             pack's `authorized(by)` hook accepts, only the state that was shown (`seen`: the run's `at`), and never with a
             write out (a person settles that first: it may have reached the platform).
  once       a run that is done, failed, stopped or cancelled is never moved again (`advance` answers []); one runner at a time per
             flow.db (`kit.single_instance.hold` on `<flow.db>.lock` beside it): a second start while one runs is refused
             `flow_run_busy` with nothing done (the agent-flow runner tries the planned time again; a person's answer is
             kept and moved by the next wake: zylos0t R1 P1-2).

Each step's state, its tokens, its data and its mark are written in one transaction, so a run read back is always a position
some step left it in. Not in this skeleton (agent-flow/engine#2, plan chapter 11 A12): non-interrupting and other
boundary events, event-based waits, data associations of a call activity. A pack's command for settle is
`settle_cli.py`.
A per-key circuit breaker for writes is `breaker.py`: one of the gates here plus a wrapper around the pack's step, no change
to this module.

    Runner(path, steps, gates=(), keep_days=steplog.KEEP_DAYS, authorized=None, pack_version=None, max_moves=None)
    .load(pack_root)
    .advance(run, now, data=None) -> [StepResult]
    .wake(now) -> [StepResult]
    .waits() -> [Wait]
    .state(run) -> {state, tokens, data, sent, at, code, model, format} or None
    .stopped() -> [{run, step, code, seen, sent, why}]         the runs stopped for a person
    .settle(run, step, verdict, by, seen, now, data=None, why="") -> StepResult    a person's word: done / failed / retry
    .cancel(run, by, seen, now, why="") -> StepResult                 a person ends a waiting or stopped run

Refusals: flow_model_refused, flow_unknown_process, flow_process_not_executable, flow_run_busy; settle: flow_settle_bad,
flow_settle_not_authorized, flow_settle_not_stopped, flow_settle_wrong_step, flow_settle_changed,
flow_settle_retry_unconfirmed; cancel:
flow_cancel_not_authorized, flow_cancel_not_open, flow_cancel_changed, flow_cancel_write_out. Test: tests/test_flow_runner.py.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import re
import sqlite3
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from kit.db import transaction
from kit.single_instance import hold

from . import approvals, bpmn, dmn, feel, steplog, store
from .executor import Executor, Outcome, RunKey, StepResult, Wait
from .refusal import Refused

FORMAT = 1                        # the shape of a run's row (tokens, data, sent) this engine writes: flow_runs.format
MIGRATIONS: dict[int, Callable[[dict], None]] = {}   # format n -> n + 1, applied in turn to an older row before it moves
STATES = ("running", "waiting", "done", "failed", "stopped", "cancelled")
SETTLED = ("done", "failed", "stopped", "cancelled")
VERDICTS = ("done", "failed", "retry")   # a person's word on a stopped step (settle)
SETTLE = "settle"                 # the wait table's kind for a step stopped for a person
PAUSED = "paused"                 # the wait table's kind for a write a gate holds: told, nothing to answer (#36)
RETRY = "retry"                   # the wait table's kind for a step that asked to be called again at a time (#19)
APPROVAL = "approval"             # the wait table's kind for a write whose approval is asked again on it (approvals.py)
CODE = re.compile(r"^[a-z][a-z0-9_]*$")   # a code a pack gives the engine to record past a retry limit
WAIT_KINDS = frozenset({"step", SETTLE, PAUSED, "timer", "condition", "call", RETRY, APPROVAL})    # every kind this engine opens; any
                                  # other is a newer engine's (flow.db read compat): its task is held, like a pause
UNKNOWN_WAIT = "flow_wait_unknown"
LOCK = ".lock"                    # the lock file is flow.db's name + this, beside it
MAX_MOVES = 10000                 # node firings in one advance by default (`Runner(max_moves=)`); more stops the run (#89)


RUN_STATES = ("running", "waiting", "stopped", "done", "failed", "cancelled")   # a flow_runs row's state


@dataclasses.dataclass(frozen=True)
class Call:
    """What a step is called with: the run, the task's id, kind and name, a copy of the run's data, the time."""

    run: RunKey
    step: str
    kind: str
    name: str
    data: dict
    now: str
    round: int = 1                # which pass of a loop this is of the step (1 the first; store.py version 10)
    approved: Any = None          # a write bound to an approval: the snapshot as the person approved it (approvals.py)


@dataclasses.dataclass(frozen=True)
class Answer:
    """How a step ended: its outcome, the data it gives the run ({field path: value}), a code and detail. `echo` is read
    by nothing since v0.5.0 (it was a Capability's params echo; the Capability step and seam.py are gone): kept so an
    Answer that still sets it builds."""

    outcome: Outcome
    data: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    code: str | None = None
    detail: str = ""
    echo: Mapping[str, Any] | None = None
    retry_at: str | None = None   # with WAITING: call the step again at this time (ISO with offset); counted (#19)
    retry_limit: int | None = None   # with retry_at: asks per round, the pack's (its params); past it FAILED with `code`


ReadBack = Callable[[Call], "Outcome | Answer"]


@dataclasses.dataclass(frozen=True)
class Step:
    run: Callable[[Call], Answer]
    writes: bool = False
    read_back: ReadBack | None = None
    approved_by: str | None = None   # a write: the card step's task id whose approved snapshot it writes (approvals.py)
    unbound: str | None = None       # a write after a card that writes nothing a person approved: the pack's reason


@dataclasses.dataclass(frozen=True)
class Approval(Step):
    """The Step of a card a person approves before a write (`asks.asked(..., plan=...)`, approvals.py): `plan(call)` renders
    the content asked about (frozen as the ask's snapshot), `fingerprint(call)` the outside state it is approved against
    (checked again before the write), `expires_minutes` how long an approval holds from when it was frozen,
    `resend_limit` how many times it may be asked again when the content or outside state changed. All the pack's."""

    plan: Callable[[Call], Any] | None = None
    fingerprint: Callable[[Call], Any] | None = None
    expires_minutes: int | None = None
    resend_limit: int | None = None
    shape: Callable[[Call, dict], Answer] | None = None   # what the pack makes of an answer (asks.asked's shape)
    approves: Callable[[Call, dict], bool] | None = None  # whether an answer approves: on the card and asked again alike
    labels: Mapping[str, str] = dataclasses.field(default_factory=dict)   # the card's names for snapshot keys (display)

    def __post_init__(self) -> None:
        if not callable(self.plan):
            raise TypeError("an approval's plan is the pack's hook: (Call) -> the content as JSON")
        if self.fingerprint is not None and not callable(self.fingerprint):
            raise TypeError("an approval's fingerprint is the pack's hook: (Call) -> the outside state as JSON")
        if self.approves is not None and not callable(self.approves):
            raise TypeError("an approval's approves is the pack's hook: (Call, answer) -> True when the answer approves")
        for name in ("expires_minutes", "resend_limit"):
            v = getattr(self, name)
            if v is not None and (not isinstance(v, int) or isinstance(v, bool)):
                raise TypeError(f"an approval's {name} is a whole number, not {type(v).__name__}")
        if self.expires_minutes is not None and self.expires_minutes <= 0:
            raise ValueError(f"an approval's expires_minutes is more than 0, not {self.expires_minutes}")
        if self.resend_limit is not None and self.resend_limit < 0:
            raise ValueError(f"an approval's resend_limit is 0 or more, not {self.resend_limit}")

    def expires(self, frozen: datetime) -> str | None:
        return _iso(frozen + timedelta(minutes=self.expires_minutes)) if self.expires_minutes else None


@dataclasses.dataclass(frozen=True)
class Decision:
    name: str
    writes: bool = dataclasses.field(default=False, init=False)
    read_back: None = dataclasses.field(default=None, init=False)


Gate = Callable[[Call], "BaseException | None"]


class _Progress:
    """The no-progress record of one advance (#89): each key a node that moves on its own fired at (node, tokens, waits,
    its timer wait), with the data's sha256 (`_json`, as saved) beside it. The same key with the same data again is a
    loop that never ends (`repeated`). The hash is taken lazily (engine!180 R1 P3: hashing 1-5 MB of data at every
    gateway made a run 25-37% slower): a key first seen is kept pending, without a hash, and needs one only when it
    comes again or before a node that may change the data fires (`before_change`: a Decision, which `_done` merges into
    the data). A
    key still pending when it comes again saw no data change in between, so it repeats without hashing; one with
    hashes compares the data's hash now. So a loop through a pack's step (which clears the record) and no Decision
    hashes nothing (one with a Decision hashes once a round, before it), and what stops is exactly what hashing every
    key would stop."""

    def __init__(self) -> None:
        self.hashes: dict[tuple, set[bytes]] = {}         # key -> the data's hashes it fired with
        self.pending: set[tuple] = set()                  # keys fired with the data as it is now, not hashed yet
        self.now: bytes | None = None                     # the data's hash now, once taken (until it may change)

    def _hash(self, data: Mapping[str, Any]) -> bytes:
        if self.now is None:
            self.now = hashlib.sha256(_json(data).encode("utf-8")).digest()
        return self.now

    def repeated(self, key: tuple, data: Mapping[str, Any]) -> bool:
        """Record `key` fired with `data`; True when it fired with the same data before."""
        if key in self.pending:
            return True
        had = self.hashes.get(key)
        if had is None:
            self.hashes[key] = set()
            self.pending.add(key)
            return False
        h = self._hash(data)
        if h in had:
            return True
        had.add(h)
        return False

    def before_change(self, data: Mapping[str, Any]) -> None:
        """The data may change next: the pending keys keep its hash as it is now."""
        if self.pending:
            h = self._hash(data)
            for key in self.pending:
                self.hashes[key].add(h)
            self.pending.clear()
        self.now = None

    def clear(self) -> None:
        self.hashes.clear()
        self.pending.clear()
        self.now = None


class _CodeExhausted(Exception):
    """No new code for an approval's wait within CODE_TRIES seconds (approvals.fresh_since)."""


Registered = Step | Decision


def _time(now: object) -> datetime:
    try:
        t = datetime.fromisoformat(now) if isinstance(now, str) else None
    except ValueError:
        t = None
    if t is None or t.utcoffset() is None:
        raise ValueError(f"now is an ISO 8601 time with its UTC offset, not {now!r}")
    return t


def _check_run(run: object) -> None:
    """A run's key is checked before anything is read: a RunKey of non-empty flow and object and an ISO day."""
    if not isinstance(run, RunKey):
        raise TypeError(f"a run is an executor.RunKey, not {type(run).__name__}")
    for what in ("flow", "obj", "day"):
        v = getattr(run, what)
        if not isinstance(v, str) or not v.strip():
            raise ValueError(f"the run's {what} must be a non-empty string, not {v!r}")
    try:
        date.fromisoformat(run.day)
    except ValueError:
        raise ValueError(f"the run's day must be an ISO date (YYYY-MM-DD), not {run.day!r}") from None


def _decision_marks(folder: Path) -> dict[str, str]:
    """Per decision name and id: the sha256 of the DMN file it is in (a changed table changes its mark; #34)."""
    out: dict[str, str] = {}
    for path in sorted(folder.glob("*.dmn")) if folder.is_dir() else []:
        raw = path.read_bytes()
        mark = hashlib.sha256(raw).hexdigest()
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            continue
        for dec in root.iter():
            if dec.tag.endswith("}decision") or dec.tag == "decision":
                for k in (dec.get("name"), dec.get("id")):
                    if k:
                        out[k] = mark
    return out


ROUTING = ("exclusiveGateway", "inclusiveGateway", "parallelGateway", "eventBasedGateway", "businessRuleTask",
           "callActivity")


def _reach(shape: dict, flows: set[str], nodes: set[str]) -> tuple[set[str], set[str]]:
    """The nodes and flows of `shape` a token can still get to from these flows and nodes (boundary events go with
    their task)."""
    out: dict[str, list[str]] = {}
    for fid, (src, _tgt, _c) in shape["flows"].items():
        out.setdefault(src, []).append(fid)
    attached: dict[str, list[str]] = {}
    for nid, entry in shape["nodes"].items():
        if entry[6]:
            attached.setdefault(entry[6], []).append(nid)
    seen_n: set[str] = set()
    seen_f = {f for f in flows if f in shape["flows"]}
    todo = list(nodes) + [shape["flows"][f][1] for f in seen_f]
    while todo:
        n = todo.pop()
        if n in seen_n or n not in shape["nodes"]:
            continue
        seen_n.add(n)
        todo.extend(attached.get(n, ()))
        for f in out.get(n, ()):
            seen_f.add(f)
            todo.append(shape["flows"][f][1])
    return seen_n, seen_f


FIELDS = 7                        # a shape's node entry: its fields. A v0.4.0 row's entry has an eighth, `costs` (the money
                                  # gate, agent-flow/engine#36, removed in 0.5.0): read and ignored, never a change


def _legacy(shape: dict) -> dict:
    """A recorded shape as this engine writes it: each node entry's first FIELDS fields (a v0.4.0 row's `costs` dropped)."""
    return {"nodes": {k: list(v[:FIELDS]) for k, v in shape["nodes"].items()}, "flows": shape["flows"]}


def _same(a: list | None, b: list | None) -> bool:
    """Two node entries are the same on the fields this engine writes; a v0.4.0 row's `costs` is not compared
    (docs/versioning.md)."""
    if a is None or b is None:
        return a is b
    return list(a[:FIELDS]) == list(b[:FIELDS])


def _write_changes(old: dict | None, new: dict, where: dict[str, set]) -> list[str]:
    """What changed, between the shape a run was pinned under and the new one, in what it may write from where it is
    (agent-flow/engine#34): a write step it may reach that is new, gone from its path, or different; a routing element (a
    gateway, a decision, a call, a conditional flow) it may reach, changed, from which a write is reachable. With no old
    shape (a row from before flow.db 13), any write it may reach under the new model counts: nobody can say it was there."""
    n_new, f_new = _reach(new, where["flows"], where["nodes"])
    if old is None:
        return [f"write {n} (no record of the model it was approved under)" for n in sorted(n_new)
                if new["nodes"][n][3]]
    n_old, f_old = _reach(old, where["flows"], where["nodes"])
    out = []
    for n in sorted(n_old | n_new):
        a = old["nodes"].get(n) if n in n_old else None
        b = new["nodes"].get(n) if n in n_new else None
        if _same(a, b):
            continue
        if (a and a[3]) or (b and b[3]):
            how = 'new on its path' if a is None else 'off its path' if b is None else 'changed'
            out.append(f"write {n} ({how})")
            continue
        routing = [e for e in (a, b) if e and (e[0] in ROUTING or e[2] is not None)]
        if routing and (_writes_from(old, n) or _writes_from(new, n)):
            out.append(f"{n} ({(b or a)[0]}, changed, a write is after it)")
    for f in sorted(f_old | f_new):
        a = old["flows"].get(f) if f in f_old else None
        b = new["flows"].get(f) if f in f_new else None
        if a == b or not any(e and e[2] is not None for e in (a, b)):
            continue
        if (a and _writes_from(old, a[1])) or (b and _writes_from(new, b[1])):
            out.append(f"flow {f} (its condition changed, a write is after it)")
    return out


def _writes_from(shape: dict, node: str) -> bool:
    """Whether a write step is reachable from `node` (itself included) in `shape`."""
    reached, _ = _reach(shape, set(), {node})
    return any(shape["nodes"][n][3] for n in reached)


def _given(answer: Answer, step: str) -> None:
    """An answer's data is {field path: JSON value}."""
    if not isinstance(answer.data, Mapping):
        raise TypeError(f"step {step} answered data that is not an object")
    bad = [k for k in answer.data if not isinstance(k, str) or not feel.PATH.match(k)
           or any(p in feel.WORDS for p in k.split("."))]
    if bad:
        raise ValueError(f"step {step} answered data under names that are not field paths: {bad!r}")
    _json(dict(answer.data))


def _retry_at(answer: Answer, sid: str) -> tuple[datetime | None, str | None]:
    """When a read asked to be called again (`Answer.retry_at`, agent-flow/engine#19): (that time, None); (None, None) when
    it did not ask; (None, why) when it asked without the limit and code that are the pack's (no engine default: the run
    stops for a person, flow_retry_limit_missing). The pack's bugs raise: retry_at with an outcome other than WAITING, or
    not an ISO time with its offset."""
    at = answer.retry_at
    if at is None:
        return None, None
    if answer.outcome is not Outcome.WAITING:
        raise ValueError(f"step {sid} answered retry_at with {answer.outcome.value}: only WAITING asks to be called again")
    try:
        when = _time(at)
    except ValueError:
        raise ValueError(f"step {sid} answered retry_at {at!r}: an ISO 8601 time with its UTC offset") from None
    limit = answer.retry_limit
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
        return None, (f"step {sid} answered retry_at without a retry_limit (a whole number >= 0 from the pack's params, "
                      f"not {limit!r}): the engine has no default")
    if not isinstance(answer.code, str) or not CODE.match(answer.code):
        return None, (f"step {sid} answered retry_at without the code the run fails with past its retry_limit "
                      f"(lower-case letters, digits, _; not {answer.code!r}): the engine has no default")
    return when, None


def _due(node: bpmn.Node, data: Mapping[str, Any], t: datetime) -> datetime:
    """When a timer reached at `t` is due: `t` + its duration, or its date in `t`'s offset (ValueError when the data has
    neither)."""
    return t + node.timer.value(data) if node.timer is not None else node.at.value(data).astimezone(t.tzinfo)


_GONE = object()


def _merge_back(caller: dict, given: Mapping[str, Any], called: Mapping[str, Any]) -> list[str]:
    """A called run's data into its caller's, by top-level key, as a delta against what it was given (`given`, the
    caller's data when the call started): a key the called run added, changed or removed is taken; a key it left keeps
    the caller's value now (a parallel branch may have written it meanwhile). Returns the keys the caller had also
    changed since the call started, whose value the called run's replaced (sorted)."""
    over = []
    for k in sorted(set(given) | set(called)):
        mine, was = called.get(k, _GONE), given.get(k, _GONE)
        if mine == was:
            continue                                      # the called run left it: the caller's value stands
        if caller.get(k, _GONE) != was:
            over.append(k)
        if mine is _GONE:
            caller.pop(k, None)
        else:
            caller[k] = copy.deepcopy(mine)
    return over


def _dominators(proc: bpmn.Process) -> dict[str, set[str]]:
    """Per node of the process, the nodes every path from its start to it passes (itself included): the standard
    iterative data-flow computation, a boundary event coming from its task."""
    preds: dict[str, set[str]] = {n: set() for n in proc.nodes}
    for f in proc.flows.values():
        if f.target in preds and f.source in proc.nodes:
            preds[f.target].add(f.source)
    for task, bs in proc.boundaries.items():
        for b in bs:
            if b in preds:
                preds[b].add(task)
    nodes = set(proc.nodes)
    dom = {n: set(nodes) for n in nodes}
    dom[proc.start] = {proc.start}
    changed = True
    while changed:
        changed = False
        for n in nodes - {proc.start}:
            got = set.intersection(*(dom[p] for p in preds[n])) if preds[n] else set()
            got = got | {n}
            if got != dom[n]:
                dom[n], changed = got, True
    return dom


def _after(proc: bpmn.Process, start: str, procs: Mapping[str, bpmn.Process]) -> set[tuple[str, str]]:
    """(process id, node id) of every node a token can reach from `start` (itself left out unless a loop comes back to it),
    by sequence flows and boundary events, and every node of a process a call activity on the way calls (any depth)."""
    out: set[tuple[str, str]] = set()
    todo = [proc.flows[f].target for f in proc.outgoing.get(start, ())]
    seen: set[str] = set()
    while todo:
        n = todo.pop()
        if n in seen or n not in proc.nodes:
            continue
        seen.add(n)
        out.add((proc.id, n))
        todo.extend(proc.boundaries.get(n, ()))
        todo.extend(proc.flows[f].target for f in proc.outgoing.get(n, ()))
        calls = [proc.nodes[n].called] if proc.nodes[n].kind == "callActivity" else []
        done: set[str] = set()
        while calls:                                      # a called process, and what it calls in turn
            q = calls.pop()
            if q in done or q not in procs:
                continue
            done.add(q)
            out |= {(q, m) for m in procs[q].nodes}
            calls += [x.called for x in procs[q].nodes.values() if x.kind == "callActivity"]
    return out


def _call_cycles(procs: Mapping[str, bpmn.Process]) -> list[list[str]]:
    """Each cycle of the processes' call graph once, as the path that closes it (p -> q -> p)."""
    calls = {pid: sorted({n.called for n in p.nodes.values() if n.kind == "callActivity" and n.called in procs})
             for pid, p in procs.items()}
    found: list[list[str]] = []
    seen: set[frozenset] = set()

    def walk(path: list[str]) -> None:
        for nxt in calls.get(path[-1], ()):
            if nxt in path:
                cyc = path[path.index(nxt):] + [nxt]
                key = frozenset(cyc)
                if key not in seen:
                    seen.add(key)
                    found.append(cyc)
            else:
                walk(path + [nxt])
    for pid in sorted(calls):
        walk([pid])
    return found


def _round(st: dict, step: str | None) -> int:
    """The pass of a loop `step` is on (1 when the run has no count for it: a row from before store.py version 10)."""
    return (st.get("rounds") or {}).get(step or "", 0) or 1


_ROW = ("state", "tokens", "data", "sent", "at", "code", "model", "format", "rounds", "parent", "shape", "pack", "why")


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _json(v: object) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False, allow_nan=False)


class Runner(Executor):
    """The executor over one flow.db (`path`) and the steps the pack's runner registered (by task id)."""

    def __init__(self, path: str | Path, steps: Mapping[str, Registered | Callable[[Call], Answer]],
                 gates: Sequence[Gate] = (), keep_days: int = steplog.KEEP_DAYS,
                 authorized: Callable[[str], bool] | None = None, pack_version: str | None = None,
                 bind_approvals: bool = False, max_moves: int | None = None):
        self.path = Path(path)
        if max_moves is None:                             # read here, not at def: a pack that set MAX_MOVES keeps it
            max_moves = MAX_MOVES
        if isinstance(max_moves, bool) or not isinstance(max_moves, int):
            raise TypeError(f"max_moves is a whole number of moves, not {type(max_moves).__name__}")
        if max_moves <= 0:
            raise ValueError(f"max_moves is more than 0, not {max_moves}")
        self.max_moves = max_moves                        # node firings in one advance before the run stops (#89)
        self.bind_approvals = bind_approvals              # every write after a card names approved_by or unbound (approvals.py)
        self.pack_version = pack_version                  # recorded on each run it pins (flow_runs.pack, #34)
        if authorized is not None and not callable(authorized):
            raise TypeError("authorized is the pack's hook: (by) -> bool")
        self.authorized = authorized
        self.steps: dict[str, Registered] = {}
        for sid, s in dict(steps).items():
            if isinstance(s, (Step, Decision)):
                self.steps[sid] = s
            elif callable(s):
                self.steps[sid] = Step(s)
            else:
                raise TypeError(f"step {sid!r}: a Step, Decision or callable, not {type(s).__name__}")
        self.gates = tuple(gates)
        if not all(callable(g) for g in self.gates):
            raise TypeError("a gate is callable: (Call) -> a refusal or None")
        self.keep_days = keep_days
        self.processes: dict[str, bpmn.Process] | None = None
        self.notes: list[str] = []                        # what a model not marked to run could not run (engine#17), start
                                                          # event definitions read as none (engine#81): reported
        self.decisions: dict[str, dmn.Table] = {}
        self.decision_marks: dict[str, str] = {}          # decision name / id -> sha256 of its DMN file (#34)
        self._shapes: dict[str, dict] = {}

    # ---- the model ---------------------------------------------------------------------------------------------------------

    def load(self, pack_root: str | Path) -> None:
        root = Path(pack_root)
        findings: list[str] = []
        procs: dict[str, bpmn.Process] = {}
        notes: list[str] = []
        try:
            procs = bpmn.load(root / "processes", notes)
        except Refused as e:
            findings += e.params["problems"]
        try:
            self.decisions = dmn.load(root / "decisions")
        except Refused as e:
            findings += e.params["problems"]
        self.decision_marks = _decision_marks(root / "decisions")
        self._shapes = {}
        if not procs and not findings:
            findings.append(f"no process under {root / 'processes'}")
        tasks: dict[str, tuple[str, str]] = {}
        ahead: set[str] = set()                           # tasks of models not marked to run: a step may wait for them
        calls: dict[str, str] = {}                        # callActivity id -> its process: a step there never runs (#86)
        for p in procs.values():
            for cid in p.calls | {n.id for n in p.nodes.values() if n.kind == "callActivity"}:
                calls.setdefault(cid, p.id)
            if not p.executable:                          # only what runs is held to the step checks (engine#17)
                ahead |= set(p.tasks) | {n.id for n in p.nodes.values() if n.kind in bpmn.TASKS}
                continue
            for n in p.nodes.values():
                if n.kind not in bpmn.TASKS:
                    continue
                if n.id in tasks:
                    findings.append(f"task {n.id} is in process {tasks[n.id][0]} and {p.id}: a step is registered by "
                                    "task id, so a task id is used once in a pack")
                tasks[n.id] = (p.id, n.kind)
                if n.kind != "task" and n.id not in self.steps:
                    findings.append(f"process {p.id}: {n.kind} {n.id} has no step registered")
            for n in p.nodes.values():
                st = self.steps.get(n.attached) if n.kind == "boundaryEvent" else None
                if st is not None and not isinstance(st, Decision) and st.writes:
                    findings.append(f"process {p.id}: boundary event {n.id} interrupts {n.attached}, a step that writes: "
                                    "a write is never cut off once it may be out (plan 5.3)")
        runs = {pid: p for pid, p in procs.items() if p.executable}
        for p in runs.values():                           # call activities: a process of the pack, executable, no cycle
            for n in p.nodes.values():
                if n.kind != "callActivity":
                    continue
                if n.called not in procs:
                    findings.append(f"process {p.id}: callActivity {n.id} calls {n.called}, which is no process of the pack")
                elif not procs[n.called].executable:
                    findings.append(f"process {p.id}: callActivity {n.id} calls {n.called}, which is not executable")
        for cycle in _call_cycles(runs):                  # what runs calls only what runs, so its cycles are all here
            findings.append(f"process {cycle[0]} calls itself ({' -> '.join(cycle)}): a call graph has no cycle")
        if self.bind_approvals and not _call_cycles(runs):
            findings += self._unbound_writes(runs, procs)
        for sid, s in self.steps.items():               # a write bound to an approval (approvals.py)
            bound = getattr(s, "approved_by", None)
            if bound is None:
                continue
            if isinstance(s, Decision) or not s.writes:
                findings.append(f"step {sid} is approved_by {bound!r} but does not write: only a write is")
            if not isinstance(self.steps.get(bound), Approval):
                findings.append(f"step {sid} is approved_by {bound!r}, which is no approval card (register "
                                "asks.asked(..., plan=...) there)")
            elif self.steps[bound].approves is None:      # one rule for yes, on the card and asked again (approvals.py)
                findings.append(f"step {sid} is approved_by {bound!r}, whose card names no approves (asks.asked(..., "
                                "approves=...): which answer approves, the card's and the one asked again at the write)")
            elif sid in tasks and (bound not in tasks or tasks[bound][0] != tasks[sid][0]):
                findings.append(f"step {sid} is approved_by {bound!r}, which is not a task of its process "
                                f"{tasks[sid][0]}")
        for sid, s in self.steps.items():
            if sid in calls and sid not in tasks and sid not in ahead:   # _call_activity never looks at steps
                findings.append(f"process {calls[sid]}: step {sid} is registered on callActivity {sid}: steps on a "
                                "callActivity are not run; put the preparation in a task before it")
            elif sid not in tasks and sid not in ahead:
                findings.append(f"a step is registered for {sid!r}, which is no task of the pack's processes")
            if isinstance(s, Decision) and s.name not in self.decisions:
                findings.append(f"step {sid}: decision {s.name!r} is not in the pack's decisions")
        if findings:
            raise Refused("flow_model_refused", f"{len(findings)} finding(s) in the pack's model: {'; '.join(findings[:8])}",
                          {"problems": findings})
        self.processes = procs
        self.notes = notes

    def _unbound_writes(self, runs: Mapping[str, bpmn.Process], procs: Mapping[str, bpmn.Process]) -> list[str]:
        """Every write a card's flow reaches (in its process, or in a process a call activity on the way calls) names
        `approved_by` a card that dominates it (every path from its process's start to it passes the card: no branch
        goes round), or `unbound="<reason>"` (final design 5; approvals.py). Dominators are computed once per load."""
        out = []
        doms = {pid: _dominators(q) for pid, q in procs.items()}
        for p in runs.values():
            for card in [n for n in p.nodes if isinstance(self.steps.get(n), Approval)]:
                for pid, nid in sorted(_after(p, card, procs)):
                    s = self.steps.get(nid)
                    if s is None or isinstance(s, Decision) or not s.writes or getattr(s, "unbound", None):
                        continue
                    bound = getattr(s, "approved_by", None)
                    if bound is None:
                        where = f" (process {p.id}, through a call)" if pid != p.id else ""
                        out.append(f"process {pid}: step {nid} writes after ask {card}{where} and names no approved_by")
                    elif bound not in doms[pid].get(nid, set()):
                        out.append(f"process {pid}: step {nid} approved_by {bound} does not dominate it")
        return sorted(set(out))

    def _process(self, run: RunKey) -> bpmn.Process:
        if self.processes is None:
            raise RuntimeError("load the pack's model first (Runner.load)")
        p = self.processes.get(run.flow)
        if p is None:
            raise Refused("flow_unknown_process", f"{run.flow} is no process of the pack", {"flow": run.flow})
        if not p.executable:
            raise Refused("flow_process_not_executable",
                          f"process {p.id} is not marked isExecutable=\"true\": it is a model, not one to run",
                          {"flow": p.id, "file": p.file})
        return p

    # ---- the verbs ---------------------------------------------------------------------------------------------------------

    def _locked(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        lock = self.path.with_name(self.path.name + LOCK)
        with hold(lock) as got:
            if not got:
                raise Refused("flow_run_busy", f"another runner holds {lock}; nothing was moved now", {"lock": str(lock)})
            con = store.connect(self.path)
            try:
                return fn(con)
            finally:
                con.close()

    def advance(self, run: RunKey, now: str, data: Mapping[str, Any] | None = None) -> list[StepResult]:
        proc, t = self._process(run), _time(now)
        if data is not None and not isinstance(data, Mapping):
            raise TypeError(f"data is a JSON object, not {type(data).__name__}")
        _check_run(run)
        return self._locked(lambda con: self._advance(con, proc, run, t, data))

    def wake(self, now: str) -> list[StepResult]:
        t = _time(now)
        if self.processes is None:
            raise RuntimeError("load the pack's model first (Runner.load)")

        def go(con: sqlite3.Connection) -> list[StepResult]:
            out: list[StepResult] = []
            # a `running` row under this lock is one a killed runner left mid-move: it is picked up like a waiting one
            for flow, obj, day in con.execute("SELECT flow, obj, day FROM flow_runs WHERE state IN ('waiting', 'running') "
                                              "ORDER BY at, flow, obj, day").fetchall():
                run = RunKey(flow, obj, day)
                try:
                    proc = self._process(run)
                except Refused as e:                      # the pack's model no longer runs this flow: a person decides
                    st = self._row(con, run)
                    why = "is no longer in the pack" if e.code == "flow_unknown_process" else "is not marked " \
                          'isExecutable="true" any more'
                    out.append(self._stop(con, run, st, t, flow, "flow_model_changed", f"process {flow} {why}"))
                    continue
                try:
                    out += self._advance(con, proc, run, t, None)
                except Exception as e:                    # one run's trouble keeps no other still (engine#18)
                    st = self._row(con, run)              # as last committed: a transaction that raised rolled back
                    out.append(self._stop(con, run, st, t, run.flow, "flow_run_raised",
                                          f"moving it raised {type(e).__name__}: {e}"))
            return out
        return self._locked(go)

    def waits(self) -> list[Wait]:
        if not self.path.is_file():
            return []
        con = store.connect(self.path, read_only=True)
        try:
            if not store.has_table(con, "flow_waits"):
                return []
            return [Wait(RunKey(f, o, d), node, until, on_expire, notify, kind, since)
                    for f, o, d, node, kind, since, until, on_expire, notify in con.execute(
                        "SELECT flow, obj, day, node, kind, since, until, on_expire, notify FROM flow_waits "
                        "ORDER BY since, flow, obj, day, node")]
        finally:
            con.close()

    def runs(self, state: str | None = None, flow: str | None = None) -> list[dict]:
        """Every run, oldest first (agent-flow/engine#20; read only): {run, state, code, at, sent, parent, at_steps (the
        nodes of its open waits, then the step a write is out on)}; of one `state` (RUN_STATES) and one `flow` when given."""
        if state is not None and state not in RUN_STATES:
            raise ValueError(f"a run's state is one of {', '.join(RUN_STATES)}, not {state!r}")
        if not self.path.is_file():
            return []
        con = store.connect(self.path, read_only=True)
        try:
            if not store.has_table(con, "flow_runs"):
                return []
            sql, args = "SELECT flow, obj, day FROM flow_runs WHERE 1=1", []
            if state is not None:
                sql, args = sql + " AND state=?", [*args, state]
            if flow is not None:
                sql, args = sql + " AND flow=?", [*args, flow]
            waits: dict[tuple, list[str]] = {}
            if store.has_table(con, "flow_waits"):
                for f, o, d, node in con.execute("SELECT flow, obj, day, node FROM flow_waits ORDER BY since, node"):
                    waits.setdefault((f, o, d), []).append(node)
            out = []
            for f, o, d in con.execute(sql + " ORDER BY at, flow, obj, day", args).fetchall():
                run = RunKey(f, o, d)
                st = self._row(con, run)
                at_steps = list(waits.get((f, o, d), []))
                if st["sent"] and st["sent"] not in at_steps:
                    at_steps.append(st["sent"])
                out.append({"run": run, "state": st["state"], "code": st["code"], "at": st["at"], "sent": st["sent"],
                            "parent": st["parent"], "at_steps": at_steps})
            return out
        finally:
            con.close()

    def state(self, run: RunKey) -> dict | None:
        if not self.path.is_file():
            return None
        con = store.connect(self.path, read_only=True)
        try:
            return self._row(con, run)
        finally:
            con.close()

    def stopped(self) -> list[dict]:
        """The runs stopped for a person, oldest first: {run, step (None: the run as a whole), code, seen (which stop it
        is, `<its time>#<settles before it>`, what `settle` is answered with), sent (a write was out on the step), why (the
        stop's detail, flow.db 14; None on a stop written before)}. The
        step is the `settle` wait's; a run stopped by an engine before those rows were written names its write out."""
        if not self.path.is_file():
            return []
        con = store.connect(self.path, read_only=True)
        try:
            if not store.has_table(con, "flow_runs"):
                return []
            out = []
            why = "why" if "why" in {r[1] for r in con.execute("PRAGMA table_info(flow_runs)")} else "NULL"
            for f, o, d, code, at, sent, text in con.execute(f"SELECT flow, obj, day, code, at, sent, {why} FROM flow_runs "
                                                             "WHERE state='stopped' ORDER BY at, flow, obj, day").fetchall():
                run = RunKey(f, o, d)
                w = con.execute("SELECT node FROM flow_waits WHERE flow=? AND obj=? AND day=? AND kind=?",
                                (f, o, d, SETTLE)).fetchone()
                out.append({"run": run, "step": w[0] if w else sent, "code": code, "seen": self._seen(con, run, at),
                            "sent": sent is not None, "why": text})
            return out
        finally:
            con.close()

    @staticmethod
    def _seen(con: sqlite3.Connection, run: RunKey, at: str) -> str:
        """Which stop a person was shown: its time and how many settles the run had before it (`<at>#<n>`), so a stop
        that comes again at the same time after a settle (retry, then unknown again) is another stop."""
        n = 0
        if store.has_table(con, "flow_events"):
            n = con.execute("SELECT COUNT(*) FROM flow_events WHERE flow=? AND obj=? AND event='step_settled' AND "
                            "json_extract(detail, '$.day')=?", (run.flow, run.obj, run.day)).fetchone()[0]
        return f"{at}#{n}"

    def settle(self, run: RunKey, step: str | None, verdict: str, by: str, seen: str, now: str,
               data: Mapping[str, Any] | None = None, why: str = "") -> StepResult:
        """A person's word on a run stopped for one (plan 5.3: 「无法判断 → 停下由人定」). `step` is the step `stopped()`
        names (None for a stop of the run as a whole), `seen` the stop it showed: the stop was not settled or stopped
        again since. Verdicts:

          done    the step did what it should: marked done (a write's run rc 0), `data` ({field path: value}, what its
                  answer would have brought) merged, its token goes on as the step's own DONE would; the run waits for the
                  next advance or wake.
          failed  marked failed (a write's run rc 1), the run fails (`flow_step_settled_failed`). The only verdict for a
                  stop with no step.
          retry   the step did not happen: the write's run is closed rc 1 (`flow_step_settled_retry`), its token goes back
                  before the step and the next advance runs it again (a write is sent again: the person said it never went).

        Only a person the pack's `authorized(by)` hook accepts (no hook: nobody). Everything in one transaction with an
        event-log row `step_settled` (by, and detail {day, step, verdict, code, seen, now, data, why, sent}).
        Refusals: flow_settle_bad, flow_settle_not_authorized, flow_settle_not_stopped, flow_settle_wrong_step,
        flow_settle_changed, flow_settle_retry_unconfirmed (retry of a write that was sent, whose read back does not say
        it did not land: no read back, it cannot tell, it raises, or it says the write landed; agent-flow/engine#31)."""
        _check_run(run)
        t = _time(now)
        if verdict not in VERDICTS:
            raise Refused("flow_settle_bad", f"a verdict is one of {', '.join(VERDICTS)}, not {verdict!r}",
                          {"verdict": verdict})
        if data is not None:
            if verdict != "done":
                raise Refused("flow_settle_bad", f"data comes only with done, not with {verdict}", {"verdict": verdict})
            try:
                if not isinstance(data, Mapping):
                    raise TypeError(f"data is an object of field paths, not {type(data).__name__}")
                _given(Answer(Outcome.DONE, dict(data)), step or "-")
            except (TypeError, ValueError) as e:
                raise Refused("flow_settle_bad", str(e), {"verdict": verdict}) from None
        if not isinstance(why, str):
            raise TypeError("why is text")
        if self.authorized is None or not isinstance(by, str) or not by.strip() or not self.authorized(by):
            raise Refused("flow_settle_not_authorized", f"{by!r} may not settle a run (the pack's hook said no, or it gave "
                                                        "none); nothing was changed", {"by": by})
        return self._locked(lambda con: self._settle(con, run, step, verdict, by, seen, t, dict(data or {}), why))

    def _settle(self, con: sqlite3.Connection, run: RunKey, step: str | None, verdict: str, by: str, seen: str,
                t: datetime, data: dict, why: str) -> StepResult:
        st = self._row(con, run)
        if st is None or st["state"] != "stopped":
            raise Refused("flow_settle_not_stopped", f"{run.flow} on {run.obj} for {run.day} is not stopped for a person "
                                                     f"({st['state'] if st else 'no such run'})",
                          {"flow": run.flow, "obj": run.obj, "day": run.day, "state": st["state"] if st else None})
        w = con.execute("SELECT node FROM flow_waits WHERE flow=? AND obj=? AND day=? AND kind=?",
                        (run.flow, run.obj, run.day, SETTLE)).fetchone()
        pending = w[0] if w else st["sent"]           # a run stopped before settle rows were written: its write out
        if step != pending:
            raise Refused("flow_settle_wrong_step", f"the run is stopped on {pending or 'the run as a whole'}, not "
                                                    f"{step or 'the run as a whole'}", {"step": step, "stopped_on": pending})
        now_seen = self._seen(con, run, st["at"])
        if seen != now_seen:
            raise Refused("flow_settle_changed", f"the run's stop is {now_seen}, not {seen!r} that was shown: look again",
                          {"seen": seen, "now": now_seen})
        if pending is None and verdict != "failed":
            raise Refused("flow_settle_bad", f"a stop of the run as a whole ({st['code']}) is only ended: failed",
                          {"verdict": verdict, "code": st["code"]})
        node = None
        proc = None
        if verdict != "failed":
            proc = self._process(run)
            node = proc.nodes.get(pending)
            if node is None or node.kind not in bpmn.TASKS:
                raise Refused("flow_settle_wrong_step", f"{pending} is no task of process {proc.id} now: only failed ends "
                                                        "this run", {"step": pending, "stopped_on": pending})
        sent, code = st["sent"] is not None, st["code"]
        back = None
        if verdict == "retry" and sent:                   # a retry sends the write again: only when it surely did not land
            back = self._retry_confirmed(run, node, st, t, pending)
        if verdict == "done":
            for path, value in data.items():
                feel.put(st["data"], path, copy.deepcopy(value))
            _json(st["data"])
            taken = self._out(proc, node, st["data"])
            if not taken:
                verdict_code: str | None = "flow_no_path"
            else:
                verdict_code = None
                self._take(st, taken, 1)
        with transaction(con):
            if verdict == "done" and verdict_code is None:
                outcome, detail = Outcome.DONE, "settled done -> " + ", ".join(taken)
                st["state"], st["code"] = "waiting", None
                steplog.record(con, run, pending, "done", None, self.keep_days, round=_round(st, pending))
                if sent:
                    steplog.ran(con, run, pending, 0, None, self.keep_days, round=_round(st, pending))
            elif verdict == "retry":
                outcome, detail = Outcome.WAITING, "settled retry: it runs again"
                st["state"], st["code"] = "waiting", None
                self._take(st, [proc.incoming[pending][0]], 1)
                if sent:
                    steplog.ran(con, run, pending, 1, "flow_step_settled_retry", self.keep_days, round=_round(st, pending))
            else:
                failed = "flow_step_settled_failed" if verdict == "failed" else "flow_no_path"
                outcome, detail = Outcome.FAILED, f"settled {verdict}: {failed}"
                st["state"], st["code"] = "failed", failed
                if pending is not None:
                    steplog.record(con, run, pending, "failed", failed, self.keep_days, round=_round(st, pending))
                    if sent:
                        steplog.ran(con, run, pending, 1, failed, self.keep_days, round=_round(st, pending))
            st["sent"] = None
            if pending is not None:
                self._close_wait(con, run, pending)
            self._save(con, run, st, t)
            steplog.write(con, steplog.ENGINE_EVENTS, run.flow, run.obj, "step_settled",
                          {"day": run.day, "step": pending, "verdict": verdict, "code": code, "seen": seen, "now": _iso(t),
                           "data": data, "why": why, "sent": sent, **({"read_back": back} if back else {})}, by)
        return StepResult(run, pending or "", outcome, detail)

    def _retry_confirmed(self, run: RunKey, node: bpmn.Node, st: dict, t: datetime, pending: str) -> str:
        """A retry of a write that was sent (agent-flow/engine#31): its read back must say it did not land (FAILED), else
        flow_settle_retry_unconfirmed and nothing changes. What the read back said, for the event row."""
        step = self.steps.get(pending)
        if step is None or not getattr(step, "writes", False) or step.read_back is None:
            said, why = None, "nothing reads it back"
        else:
            said, why = self._read_back(run, node, st, t, step)
        if said is not None and said.outcome is Outcome.FAILED:
            return "not written" + (f" ({said.code})" if said.code else "")
        if said is not None and said.outcome is Outcome.DONE:
            why = "the read back says it landed: settle done"
        raise Refused("flow_settle_retry_unconfirmed", f"{pending}'s write was sent and may have reached the platform; a retry "
                      f"would send it again, and its read back does not say it did not land ({why}): settle done or "
                      "failed", {"step": pending, "read_back": said.outcome.value if said is not None else None})

    def cancel(self, run: RunKey, by: str, seen: str, now: str, why: str = "") -> StepResult:
        """A person ends a run that waits or is stopped: `cancelled`, its waits deleted, an event-log row `run_cancelled`
        (by, detail {day, was, code, seen, now, why, tokens}), all in one transaction. `seen` is the run's `at` as it was
        shown. A called run cancelled moves its caller on in the same call: the caller fails with
        flow_call_failed. Refusals: flow_cancel_not_authorized, flow_cancel_not_open (no run, or done, failed, cancelled),
        flow_cancel_changed, flow_cancel_write_out (a write is out: settle it first)."""
        _check_run(run)
        t = _time(now)
        if not isinstance(why, str):
            raise TypeError("why is text")
        if self.authorized is None or not isinstance(by, str) or not by.strip() or not self.authorized(by):
            raise Refused("flow_cancel_not_authorized", f"{by!r} may not cancel a run (the pack's hook said no, or it gave "
                                                        "none); nothing was changed", {"by": by})
        return self._locked(lambda con: self._cancel(con, run, by, seen, t, why))

    def _cancel(self, con: sqlite3.Connection, run: RunKey, by: str, seen: str, t: datetime, why: str) -> StepResult:
        st = self._row(con, run)
        if st is None or st["state"] not in ("waiting", "stopped"):
            raise Refused("flow_cancel_not_open", f"{run.flow} on {run.obj} for {run.day} neither waits nor is stopped "
                                                  f"({st['state'] if st else 'no such run'}): nothing to cancel",
                          {"flow": run.flow, "obj": run.obj, "day": run.day, "state": st["state"] if st else None})
        if seen != st["at"]:
            raise Refused("flow_cancel_changed", f"the run changed at {st['at']}, after {seen!r} that was shown: look again",
                          {"seen": seen, "now": st["at"]})
        if st["sent"]:
            raise Refused("flow_cancel_write_out", f"a write is out on {st['sent']}: it may have reached the platform, "
                                                   "so a person settles it first", {"step": st["sent"]})
        was, code = st["state"], st["code"]
        tokens = {f: n for f, n in st["tokens"].items() if n > 0}
        st["state"], st["code"] = "cancelled", "flow_run_cancelled"
        with transaction(con):
            con.execute("DELETE FROM flow_waits WHERE flow=? AND obj=? AND day=?", (run.flow, run.obj, run.day))
            self._save(con, run, st, t)
            steplog.write(con, steplog.ENGINE_EVENTS, run.flow, run.obj, "run_cancelled",
                          {"day": run.day, "was": was, "code": code, "seen": seen, "now": _iso(t), "why": why,
                           "tokens": tokens}, by)
        self._wake_caller(con, st, t)                     # a called run cancelled fails its caller (flow_call_failed)
        return StepResult(run, "", Outcome.FAILED, f"flow_run_cancelled: by {by}" + (f": {why}" if why else ""))

    # ---- the run's row -----------------------------------------------------------------------------------------------------

    @staticmethod
    def _row(con: sqlite3.Connection, run: RunKey) -> dict | None:
        if not store.has_table(con, "flow_runs"):
            return None
        have = set(store._columns(con, "flow_runs"))      # by name, only this engine's columns: a file older than version 7
        cols = [c for c in _ROW if c in have]             # has no model, format; a newer engine's columns are not read
        sel = ", ".join('"' + c + '"' for c in cols)
        r = con.execute(f"SELECT {sel} FROM flow_runs WHERE flow=? AND obj=? AND day=?", (run.flow, run.obj, run.day)).fetchone()
        if r is None:
            return None
        row = dict(zip(cols, r))
        return {"state": row["state"], "tokens": json.loads(row["tokens"]), "data": json.loads(row["data"]),
                "sent": row["sent"], "at": row["at"], "code": row["code"], "model": row.get("model"),
                "format": row.get("format"), "rounds": json.loads(row["rounds"]) if row.get("rounds") else {},
                "parent": json.loads(row["parent"]) if row.get("parent") else None,
                "shape": json.loads(row["shape"]) if row.get("shape") else None, "pack": row.get("pack"),
                "why": row.get("why")}

    @staticmethod
    def _save(con: sqlite3.Connection, run: RunKey, st: dict, t: datetime) -> None:
        tokens = {f: n for f, n in sorted(st["tokens"].items()) if n > 0}
        con.execute("INSERT INTO flow_runs (flow, obj, day, state, tokens, data, sent, at, code, model, format, rounds, "
                    "parent, shape, pack, why) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT (flow, obj, day) DO UPDATE SET state=excluded.state, tokens=excluded.tokens, "
                    "data=excluded.data, sent=excluded.sent, at=excluded.at, code=excluded.code, model=excluded.model, "
                    "format=excluded.format, rounds=excluded.rounds, parent=excluded.parent, shape=excluded.shape, "
                    "pack=excluded.pack, why=excluded.why",
                    (run.flow, run.obj, run.day, st["state"], _json(tokens), _json(st["data"]), st["sent"], _iso(t),
                     st["code"], st["model"], st["format"], _json(st.get("rounds") or {}),
                     _json(st["parent"]) if st.get("parent") else None,
                     _json(st["shape"]) if st.get("shape") else None, st.get("pack"),
                     (st.get("why") or None) if st["state"] == "stopped" else None))

    @staticmethod
    def _wait(con: sqlite3.Connection, run: RunKey, node: str) -> dict | None:
        r = con.execute("SELECT kind, since, until FROM flow_waits WHERE flow=? AND obj=? AND day=? AND node=?",
                        (run.flow, run.obj, run.day, node)).fetchone()
        return None if r is None else {"kind": r[0], "since": r[1], "until": r[2]}

    @staticmethod
    def _open_wait(con: sqlite3.Connection, run: RunKey, node: str, kind: str, t: datetime, until: str | None,
                   on_expire: str | None) -> None:
        con.execute("INSERT OR IGNORE INTO flow_waits (flow, obj, day, node, kind, since, until, on_expire, notify) "
                    "VALUES (?,?,?,?,?,?,?,?,NULL)", (run.flow, run.obj, run.day, node, kind, _iso(t), until, on_expire))

    @staticmethod
    def _close_wait(con: sqlite3.Connection, run: RunKey, node: str) -> None:
        con.execute("DELETE FROM flow_waits WHERE flow=? AND obj=? AND day=? AND node=?", (run.flow, run.obj, run.day, node))

    # ---- moving a run ------------------------------------------------------------------------------------------------------

    def _advance(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, t: datetime,
                 data: Mapping[str, Any] | None) -> list[StepResult]:
        st = self._row(con, run)
        if st is not None and st["state"] in SETTLED:
            return []                                     # plan 5.3: a run executes once
        if st is None:
            st = {"state": "running", "tokens": {f: 1 for f in proc.outgoing[proc.start]}, "data": {}, "sent": None,
                  "code": None, "model": proc.digest, "format": FORMAT, "rounds": {}, "shape": self._shape(proc),
                  "pack": self.pack_version}
        if data:
            st["data"].update(copy.deepcopy(dict(data)))
        _json(st["data"])                                 # JSON or nothing
        held = self._pinned(con, proc, run, st, t)
        if held is not None:
            return [held]
        st["state"] = "running"
        with transaction(con):
            self._save(con, run, st, t)
        out: list[StepResult] = []
        if st["sent"]:
            out.append(self._resume_sent(con, proc, run, st, t))
        blocked: set[str] = set()
        moves = 0
        fired: dict[str, int] = {}                        # per node: the ceiling's stop names the three fired most
        seen = _Progress()                                # moves on its own since the last pack step or call (#89)
        while st["state"] == "running":
            found = self._enabled(proc, st, blocked)
            if found is None:
                break
            node = found[0]
            why = None
            if moves >= self.max_moves:
                top = sorted(fired.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
                why = (f"more than {self.max_moves} moves in one advance; most fired: "
                       + ", ".join(f"{n} x{c}" for n, c in top))
            elif self._moves_on_its_own(node):
                # What it does follows from the tokens, what waits, its own timer wait and the data alone (`t` is one
                # time through an advance): the same again is a loop that never ends. A pack's step may move on what the
                # data does not hold (a queue), so it clears the record.
                rest = (node.id, frozenset((f, n) for f, n in st["tokens"].items() if n > 0), frozenset(blocked),
                        self._timer_wait(con, run, node))
                if seen.repeated(rest, st["data"]):
                    why = f"no progress: {node.id} repeated with the same tokens and data"
                elif isinstance(self.steps.get(node.id), Decision):   # it writes the data: the record keeps its hash
                    seen.before_change(st["data"])
            else:
                seen.clear()
            if why is not None:
                st["state"], st["code"], st["why"] = "stopped", "flow_run_runaway", why
                with transaction(con):
                    self._save(con, run, st, t)
                out.append(StepResult(run, node.id, Outcome.UNKNOWN, f"flow_run_runaway: {why}"))
                break
            moves += 1
            fired[node.id] = fired.get(node.id, 0) + 1
            r = self._fire(con, proc, run, st, node, found[1], t, blocked)
            if r is not None:
                out.append(r)
        if st["state"] == "running":
            st["state"] = "waiting" if any(n > 0 for n in st["tokens"].values()) else "done"
            with transaction(con):
                self._save(con, run, st, t)
                if st["state"] == "done":
                    con.execute("DELETE FROM flow_waits WHERE flow=? AND obj=? AND day=?", (run.flow, run.obj, run.day))
        out += self._wake_caller(con, st, t)
        return out

    def _moves_on_its_own(self, node: bpmn.Node) -> bool:
        """Whether firing `node` depends only on the run's tokens, waits and data and the advance's time (#89): a gateway,
        an end event, a conditional or timer wait, an abstract task, a Decision. A pack's step and a call activity (its
        called run moves on its own) do not. A timer wait also reads its own wait row (closed when it passes, opened anew
        at `t` + its duration when reached again), so `_timer_wait` puts that row in the key (engine!180 R1 P1) rather
        than clearing the record as a step does: a timer loop then counts the passed wait and the fresh one as progress
        (wake after it is due: back to waiting), while a timer due at once (PT0S, a past date) looped in one advance
        repeats its key and stops at once instead of spinning to the ceiling."""
        if node.kind == "callActivity":
            return False
        return node.kind not in bpmn.TASKS or node.id not in self.steps or isinstance(self.steps[node.id], Decision)

    def _timer_wait(self, con: sqlite3.Connection, run: RunKey, node: bpmn.Node) -> tuple[str, str | None] | None:
        """A timer wait's own row (kind, until) for the no-progress key (engine!180 R1 P1); None for any other node or
        none open. Only a timed intermediate catch event reads it; a boundary timer fires from its step's task."""
        if node.kind != "intermediateCatchEvent" or not node.timed:
            return None
        w = self._wait(con, run, node.id)
        return None if w is None else (w["kind"], w["until"])

    def _wake_caller(self, con: sqlite3.Connection, st: dict, t: datetime) -> list[StepResult]:
        """A called run that ended moves its caller on (the caller waits at its call activity)."""
        if not st.get("parent") or st["state"] not in ("done", "failed", "cancelled"):
            return []
        flow, obj, day = st["parent"]["flow"], st["parent"]["obj"], st["parent"]["day"]
        caller = RunKey(flow, obj, day)
        cst = self._row(con, caller)
        if cst is None or cst["state"] != "waiting" or flow not in (self.processes or {}):
            return []
        return self._advance(con, self.processes[flow], caller, t, None)

    def _pinned(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, st: dict, t: datetime) -> StepResult | None:
        """A run moves only under a row format this engine writes and the model it is pinned to. An older row is brought
        up by MIGRATIONS; a newer one stops (`flow_run_format_new`). Under another model (or none recorded, a row from
        before flow.db 7) every position the run holds must still be in this one: a token's flow, a write out on a task,
        each open wait at a node of its kind (a wait of a kind this engine does not open, at a node the model still has,
        counts as there: `_fire` holds it, !130 R1 P3-1); then the run is pinned to this model and moves on. A position
        gone stops the run for a person (`flow_model_changed`), naming it; nothing is moved or sent."""
        found = st["format"] if st["format"] is not None else FORMAT     # a row from before version 7 has format 1's shape
        if found > FORMAT:
            return self._stop(con, run, st, t, st["sent"] or proc.start, "flow_run_format_new",
                              f"the run's row is format {found}; this engine writes up to {FORMAT}: update the engine")
        for n in range(found, FORMAT):
            MIGRATIONS[n](st)
        st["format"] = FORMAT
        shape = self._shape(proc)
        if st["model"] == proc.digest and st.get("shape") == shape:
            return None
        if st["model"] == proc.digest and st.get("shape") is None:      # a row from before flow.db 13, the same model
            st["shape"], st["pack"] = shape, st.get("pack") or self.pack_version
            return None
        if st["model"] == proc.digest and _legacy(st["shape"]) == shape:
            st["shape"] = shape                           # a v0.4.0 row with `costs` in its shape (#36): recorded without it
            return None
        gone = [f"flow {f} (a token is on it)" for f, n in sorted(st["tokens"].items()) if n > 0 and f not in proc.flows]
        at = [f for f, n in sorted(st["tokens"].items()) if n > 0 and f not in proc.flows]
        if st["sent"] and (st["sent"] not in proc.nodes or proc.nodes[st["sent"]].kind not in bpmn.TASKS):
            gone.append(f"task {st['sent']} (a write is out on it)")
            at.append(st["sent"])
        for node, kind in con.execute("SELECT node, kind FROM flow_waits WHERE flow=? AND obj=? AND day=? ORDER BY node",
                                      (run.flow, run.obj, run.day)).fetchall():
            n = proc.nodes.get(node)
            if n is not None and kind not in WAIT_KINDS:  # a newer engine's wait at a node still here: _fire holds it
                continue                                  # (!130 R1 P3-1: a rollback brings an older model with it)
            if n is None or not ((kind == "timer" and n.timed) or (kind == "condition" and n.when is not None)
                                 or (kind == "call" and n.kind == "callActivity")
                                 or (kind in ("step", PAUSED, RETRY, APPROVAL) and n.kind in bpmn.TASKS)):
                gone.append(f"{node} (a {kind} wait is open there)")
                at.append(node)
        if gone:
            return self._stop(con, run, st, t, at[0], "flow_model_changed",
                              f"process {proc.id} changed under the run and no longer has: {'; '.join(gone)}")
        where = self._positions(con, run, st)
        changed = _write_changes(st.get("shape"), shape, where)
        if changed:                                       # a write the run may reach is new or different (#34)
            first = sorted(where["nodes"])[0] if where["nodes"] else (st["sent"] or proc.start)
            return self._stop(con, run, st, t, first, "flow_model_changed",
                              f"process {proc.id} changed under the run in what it may write from here, which no person "
                              f"approved: {'; '.join(changed)}")
        before = {"from": st["model"], "to": proc.digest, "pack_from": st.get("pack"), "pack_to": self.pack_version,
                  "shape_only": st["model"] == proc.digest}
        st["model"], st["shape"], st["pack"] = proc.digest, shape, self.pack_version
        with transaction(con):
            steplog.write(con, steplog.ENGINE_EVENTS, run.flow, run.obj, "model_repinned", {"day": run.day, **before},
                          "engine")
        return None

    def _positions(self, con: sqlite3.Connection, run: RunKey, st: dict) -> dict[str, set]:
        """Where the run is: the flows its tokens are on, its open waits' nodes, the step a write is out on."""
        nodes = {node for (node,) in con.execute("SELECT node FROM flow_waits WHERE flow=? AND obj=? AND day=?",
                                                 (run.flow, run.obj, run.day))}
        if st["sent"]:
            nodes.add(st["sent"])
        return {"flows": {f for f, n in st["tokens"].items() if n > 0}, "nodes": nodes}

    def _shape(self, proc: bpmn.Process, seen: frozenset = frozenset()) -> dict:
        """What a person approves a run under, as far as writes go (agent-flow/engine#34): per node [kind, default, condition,
        writes, decision mark, called process's mark, attached to]; per flow [source, target, condition]. `writes` is
        whether the registered step writes; a call activity writes when its called process does (any depth). The called
        process's mark is the sha256 of its shape, the same as a v0.4.0 engine took it (over the shape without `costs`), so
        a row pinned under v0.4.0 still matches it."""
        if proc.id in self._shapes:
            return self._shapes[proc.id]
        nodes: dict[str, list] = {}
        for n in proc.nodes.values():
            step = self.steps.get(n.id)
            writes = bool(getattr(step, "writes", False)) and not isinstance(step, Decision)
            dec = self.decision_marks.get(step.name) if isinstance(step, Decision) else None
            called = None
            if n.called and n.called in (self.processes or {}) and n.called not in seen | {proc.id}:
                sub = self._shape(self.processes[n.called], seen | {proc.id})
                called = hashlib.sha256(_json(sub).encode("utf-8")).hexdigest()
                writes = writes or any(v[3] for v in sub["nodes"].values())
            nodes[n.id] = [n.kind, n.default, n.when.text if n.when else None, writes, dec, called, n.attached]
        flows = {f.id: [f.source, f.target, f.condition.text if f.condition else None] for f in proc.flows.values()}
        shape = {"nodes": nodes, "flows": flows}
        if not seen:
            self._shapes[proc.id] = shape
        return shape

    @staticmethod
    def _enabled(proc: bpmn.Process, st: dict, blocked: set[str]) -> tuple[bpmn.Node, list[str]] | None:
        tok = st["tokens"]
        for node in proc.nodes.values():
            if node.kind == "startEvent" or node.id in blocked:
                continue
            inc = proc.incoming.get(node.id, ())
            have = [f for f in inc if tok.get(f, 0) > 0]
            if not have:
                continue
            if node.kind == "parallelGateway" and len(have) < len(inc):
                continue
            if node.kind == "inclusiveGateway" and len(inc) > 1:
                empty = [f for f in inc if tok.get(f, 0) == 0]
                upstream = [g for g, n in tok.items() if n > 0 and g not in inc]
                if any(proc.reaches(g, f, node.id) for f in empty for g in upstream):
                    continue
            joins = node.kind in ("parallelGateway", "inclusiveGateway")
            return node, (have if joins else have[:1])
        return None

    @staticmethod
    def _take(st: dict, flows: list[str], n: int) -> None:
        for f in flows:
            st["tokens"][f] = st["tokens"].get(f, 0) + n

    @staticmethod
    def _out(proc: bpmn.Process, node: bpmn.Node, data: Mapping[str, Any]) -> list[str]:
        """The outgoing flows a token goes on when `node` completes (13.2.1, 13.4.4)."""
        flows = [proc.flows[f] for f in proc.outgoing.get(node.id, ())]
        if node.kind == "parallelGateway":
            return [f.id for f in flows]
        taken = [f.id for f in flows if f.id != node.default and (f.condition is None or f.condition.test(data) is True)]
        if node.kind == "exclusiveGateway":
            taken = taken[:1]
        if not taken and node.default is not None:
            taken = [node.default]
        return taken

    def _fail(self, con: sqlite3.Connection, run: RunKey, st: dict, t: datetime, node: bpmn.Node, code: str, detail: str,
              *, mark: bool, sent: bool = False) -> StepResult:
        st["state"], st["code"] = "failed", code
        if sent:
            st["sent"] = None
        with transaction(con):
            if mark:
                steplog.record(con, run, node.id, "failed", code, self.keep_days, round=_round(st, node.id))
            if sent:
                steplog.ran(con, run, node.id, 1, code, self.keep_days, round=_round(st, node.id))
            # a failed run never moves again: its waits go with it, as a done or cancelled run's do
            con.execute("DELETE FROM flow_waits WHERE flow=? AND obj=? AND day=?", (run.flow, run.obj, run.day))
            self._save(con, run, st, t)
        return StepResult(run, node.id, Outcome.FAILED, f"{code}: {detail}" if detail else code)

    def _stop(self, con: sqlite3.Connection, run: RunKey, st: dict, t: datetime, node: str, code: str,
              detail: str, *, step: bool = False) -> StepResult:
        """Stop the run for a person. `step`: the stop is a step whose outcome is unknown, so its wait row (kind `settle`)
        names the step a person settles; a stop of the run as a whole (a loop, the model) has none."""
        st["state"], st["code"], st["why"] = "stopped", code, detail
        with transaction(con):
            if step:
                con.execute("INSERT INTO flow_waits (flow, obj, day, node, kind, since, until, on_expire, notify) "
                            "VALUES (?,?,?,?,?,?,NULL,NULL,NULL) ON CONFLICT (flow, obj, day, node) DO UPDATE SET "
                            "kind=excluded.kind, since=excluded.since, until=NULL, on_expire=NULL, notify=NULL",
                            (run.flow, run.obj, run.day, node, SETTLE, _iso(t)))   # not REPLACE: it deletes the row
                                                          # first, clearing a column a newer engine added (!130 R1 P3-2)
            self._save(con, run, st, t)
        return StepResult(run, node, Outcome.UNKNOWN, f"{code}: {detail}" if detail else code)

    def _done(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, st: dict, t: datetime, node: bpmn.Node,
              given: Mapping[str, Any], *, mark: bool, sent: bool = False, detail: str = "",
              close: Sequence[str] = (), after: Callable[[sqlite3.Connection], None] | None = None) -> StepResult:
        for path, value in dict(given).items():
            feel.put(st["data"], path, copy.deepcopy(value))
        _json(st["data"])
        taken = self._out(proc, node, st["data"])
        if not taken:
            return self._fail(con, run, st, t, node, "flow_no_path",
                              f"no outgoing flow of {node.kind} {node.id} is true and it has no default", mark=mark, sent=sent)
        self._take(st, taken, 1)
        if sent:
            st["sent"] = None
        with transaction(con):
            if mark:
                steplog.record(con, run, node.id, "done", None, self.keep_days, round=_round(st, node.id))
            if sent:
                steplog.ran(con, run, node.id, 0, None, self.keep_days, round=_round(st, node.id))
            self._close_wait(con, run, node.id)
            for b in (*proc.boundaries.get(node.id, ()), *close):   # the task done: its boundary timers never fire;
                self._close_wait(con, run, b)                        # an interrupt: the task's own waits
            self._save(con, run, st, t)
            if after is not None:                         # what the move says beside it, in the same transaction
                after(con)
        return StepResult(run, node.id, Outcome.DONE, detail or "-> " + ", ".join(taken))

    def _fire(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, st: dict, node: bpmn.Node, have: list[str],
              t: datetime, blocked: set[str]) -> StepResult | None:
        """The node's handler, by its element kind (HANDLERS): one place says what each kind does with a token."""
        handler = HANDLERS.get(node.kind)
        if handler is None:                               # bpmn.py reads no kind without a handler (a test holds it)
            raise RuntimeError(f"no handler for a {node.kind} ({node.id})")
        w = self._wait(con, run, node.id)
        if w is not None and w["kind"] not in WAIT_KINDS:
            # A newer engine's wait on a file it shares (daniel v0.5.0 R3 N1): held before the handler, so a task's timers,
            # gates and step are never reached; nothing is called, sent, moved, closed or written. asks.paused lists it.
            blocked.add(node.id)
            return StepResult(run, node.id, Outcome.WAITING,
                              f"{UNKNOWN_WAIT}: held: a newer engine opened a {w['kind']} wait here")
        return handler(self, con, proc, run, st, node, have, t, blocked)

    def _end(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, st: dict, node: bpmn.Node, have: list[str],
             t: datetime, blocked: set[str]) -> None:
        """An end event takes the token."""
        self._take(st, have, -1)
        with transaction(con):
            self._save(con, run, st, t)
        return None

    def _gateway(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, st: dict, node: bpmn.Node,
                 have: list[str], t: datetime, blocked: set[str]) -> StepResult:
        """A gateway takes its token(s) and puts them on the flows its kind chooses (`_out`)."""
        self._take(st, have, -1)
        return self._done(con, proc, run, st, t, node, {}, mark=False)

    def _catch(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, st: dict, node: bpmn.Node, have: list[str],
               t: datetime, blocked: set[str]) -> StepResult:
        w = self._wait(con, run, node.id)
        if node.timed:
            if w is None:
                try:
                    until = _due(node, st["data"], t)
                except ValueError as e:
                    self._take(st, have, -1)
                    return self._fail(con, run, st, t, node, "flow_timer_bad", str(e), mark=False)
                with transaction(con):
                    self._open_wait(con, run, node.id, "timer", t, _iso(until), "continue")
                w = {"until": _iso(until)}
            if t >= datetime.fromisoformat(w["until"]):
                self._take(st, have, -1)
                return self._done(con, proc, run, st, t, node, {}, mark=False, detail=f"timer due {w['until']}")
            blocked.add(node.id)
            return StepResult(run, node.id, Outcome.WAITING, f"timer until {w['until']}")
        if node.when is not None and node.when.test(st["data"]) is True:
            self._take(st, have, -1)
            return self._done(con, proc, run, st, t, node, {}, mark=False, detail=f"condition true: {node.when.text}")
        if w is None:
            with transaction(con):
                self._open_wait(con, run, node.id, "condition", t, None, None)
        blocked.add(node.id)
        return StepResult(run, node.id, Outcome.WAITING, f"until {node.when.text if node.when else '?'}")

    def _boundary_due(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, node: bpmn.Node,
                      t: datetime) -> str | None:
        """The first of the task's boundary timers that is due at `t` (by due time, then document order), else None."""
        due = []
        for k, b in enumerate(proc.boundaries.get(node.id, ())):
            w = self._wait(con, run, b)
            if w is not None and w["until"] and t >= datetime.fromisoformat(w["until"]):
                due.append((datetime.fromisoformat(w["until"]), k, b))
        return min(due)[2] if due else None

    def _call_activity(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, st: dict, node: bpmn.Node,
                       have: list[str], t: datetime, blocked: set[str]) -> StepResult:
        """A call activity (A12.4): the called process runs as a run of its own, keyed by the caller's object, flow, node
        and round, on the caller's day; the caller waits at the node (a `call` wait). The called run starts with a copy of
        the caller's data; done, its data comes back into the caller's (top-level keys) and the token goes on; failed or
        cancelled, the caller fails (flow_call_failed); otherwise the caller keeps waiting."""
        if self._wait(con, run, node.id) is None:         # a fresh call: its round, its run, the caller's wait, at once
            st.setdefault("rounds", {})[node.id] = (st.get("rounds") or {}).get(node.id, 0) + 1
            child = RunKey(node.called, f"{run.obj}/{run.flow}/{node.id}/{_round(st, node.id)}", run.day)
            called = self.processes[node.called]
            cst = {"state": "running", "tokens": {f: 1 for f in called.outgoing[called.start]},
                   "data": copy.deepcopy(st["data"]), "sent": None, "code": None, "model": called.digest, "format": FORMAT,
                   "shape": self._shape(called), "pack": self.pack_version,
                   "rounds": {}, "parent": {"flow": run.flow, "obj": run.obj, "day": run.day, "node": node.id,
                                            "given": copy.deepcopy(st["data"])}}
            with transaction(con):
                self._open_wait(con, run, node.id, "call", t, None, None)
                if self._row(con, child) is None:
                    self._save(con, child, cst, t)
                self._save(con, run, st, t)
        child = RunKey(node.called, f"{run.obj}/{run.flow}/{node.id}/{_round(st, node.id)}", run.day)
        self._advance(con, self.processes[node.called], child, t, None)
        cst = self._row(con, child)
        state = cst["state"] if cst else "failed"
        if state == "done":
            self._take(st, have, -1)
            over = _merge_back(st["data"], cst["parent"].get("given") or {}, cst["data"])
            after = None
            if over:                                      # the caller changed them too: the called run's value wins, said
                def after(c: sqlite3.Connection) -> None:
                    steplog.write(c, steplog.ENGINE_EVENTS, run.flow, run.obj, "call_overwrote",
                                  {"day": run.day, "node": node.id, "called": node.called, "run": child.obj,
                                   "keys": over}, "engine")
            return self._done(con, proc, run, st, t, node, {}, mark=True, detail=f"called {node.called}: done",
                              after=after)
        if state in ("failed", "cancelled"):
            self._take(st, have, -1)
            return self._fail(con, run, st, t, node, "flow_call_failed",
                              f"called {node.called} ({child.obj}) ended {state}: {cst['code'] if cst else '-'}", mark=True)
        blocked.add(node.id)
        return StepResult(run, node.id, Outcome.WAITING, f"called {node.called} ({child.obj}) is {state}")

    def _call(self, run: RunKey, node: bpmn.Node, st: dict, t: datetime) -> Call:
        return Call(run, node.id, node.kind, node.name, copy.deepcopy(st["data"]), _iso(t), _round(st, node.id))

    def _task(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, st: dict, node: bpmn.Node, have: list[str],
              t: datetime, blocked: set[str]) -> StepResult:
        step = self.steps.get(node.id)
        due = self._boundary_due(con, proc, run, node, t)
        if due is not None:                               # an interrupting timer came first: the task is cut off (13.5.3)
            self._take(st, have, -1)                      # its waits close in the same transaction as the token moves
            return self._done(con, proc, run, st, t, proc.nodes[due], {}, mark=False,
                              detail=f"timer due: {node.id} interrupted",
                              close=(node.id, *proc.boundaries.get(node.id, ())))
        w = self._wait(con, run, node.id)
        if w is not None and w["kind"] == RETRY and t < datetime.fromisoformat(w["until"]):
            blocked.add(node.id)                          # asked to be called again later (#19): not before its time
            return StepResult(run, node.id, Outcome.WAITING, f"retry at {w['until']}")
        paused = w is not None and w["kind"] == PAUSED     # a write a gate held (#36): no round started, nobody asked
        asked = w is not None and w["kind"] == APPROVAL   # a write's approval asked again on it: its round not started
        fresh = w is None or paused or asked              # not a step still waiting for a person
        if isinstance(step, Approval) and w is not None and w["kind"] == "step":
            again = self._replan(con, run, st, node, step, w, t)     # the content changed while the card waits
            if again is not None:
                self._take(st, have, -1)
                return again

        def start() -> None:                              # the step starts: a fresh start is its next round (A12.3)
            if fresh:
                st.setdefault("rounds", {})[node.id] = (st.get("rounds") or {}).get(node.id, 0) + 1
        if step is None:                                  # an abstract task completes on activation (13.3.3)
            start()
            self._take(st, have, -1)
            return self._done(con, proc, run, st, t, node, {}, mark=True, detail="abstract task")
        if isinstance(step, Decision):
            start()
        call = self._call(run, node, st, t)
        if fresh and not isinstance(step, Decision):      # the round it starts as, once its gates let it through
            call = dataclasses.replace(call, round=(st.get("rounds") or {}).get(node.id, 0) + 1)
        if isinstance(step, Decision):
            self._take(st, have, -1)
            try:
                result = self.decisions[step.name].evaluate(st["data"])
            except dmn.DecisionError as e:
                return self._fail(con, run, st, t, node, "flow_decision_failed", str(e), mark=True)
            return self._done(con, proc, run, st, t, node, result, mark=True,
                              detail=f"{step.name}: {_json(result)}")
        if step.writes and getattr(step, "approved_by", None):   # only the content a person approved (approvals.py)
            held, approved = self._approved(con, proc, run, st, node, step, call, t, w, have, blocked)
            if held is not None:
                return held
            call = dataclasses.replace(call, approved=approved)
        if step.writes:
            held = self._held(con, run, node, call, t, blocked)
            if held is not None:
                return held
        if paused:                                        # the gates let it through: the pause is over
            self._unpause(con, run, node.id, call.round, t)
        start()
        self._take(st, have, -1)
        if step.writes:
            self._mark_sent(con, run, st, node, t)
        try:
            answer = step.run(call)
        except Refused as e:
            answer = Answer(Outcome.FAILED, code=e.code, detail=e.text)
        except Exception as e:                            # the step's own: stopped for a person, never escapes (engine#18)
            if step.writes:                               # it may have landed: read back before anyone decides (#31)
                return self._unclear(con, proc, run, st, t, node, step, "flow_step_unknown",
                                     f"the write raised {type(e).__name__} after it was sent: {e}")
            return self._stop(con, run, st, t, node.id, "flow_step_raised", f"{type(e).__name__}: {e}", step=True)
        if not isinstance(answer, Answer) or not isinstance(answer.outcome, Outcome):    # the pack's bug
            bad = f"step {node.id} answered {type(answer).__name__}, not an Answer with an Outcome"
            if step.writes:                               # it was sent: never left running with a write out
                return self._unclear(con, proc, run, st, t, node, step, "flow_step_unknown", f"the write was sent; {bad}")
            raise TypeError(bad)                          # nothing went out: it raises, so a test sees it at once
        _given(answer, node.id)
        again, missing = (None, None) if step.writes else _retry_at(answer, node.id)
        if answer.outcome is Outcome.WAITING and step.writes:      # a retry_at too: a sent write is never called again
            answer = Answer(Outcome.UNKNOWN, code="flow_step_unknown", detail="a sent write answered WAITING"
                            + (f" (retry at {answer.retry_at}: not honoured, it was sent)" if answer.retry_at else ""))
        if answer.outcome is Outcome.DONE:
            return self._done(con, proc, run, st, t, node, answer.data, mark=True, sent=step.writes,
                              detail=answer.detail)
        if answer.outcome is Outcome.FAILED:
            return self._fail(con, run, st, t, node, answer.code or "flow_step_failed", answer.detail, mark=True,
                              sent=step.writes)
        if missing is not None:                           # the limit and code are the pack's: a person decides
            return self._stop(con, run, st, t, node.id, "flow_retry_limit_missing", missing, step=True)
        if again is not None:                             # asked to be called again: counted per round, the pack's limit
            row = con.execute("SELECT n FROM flow_retries WHERE flow=? AND obj=? AND day=? AND step=? AND round=?",
                              (run.flow, run.obj, run.day, node.id, call.round)).fetchone()
            n = (row[0] if row else 0) + 1
            if n > answer.retry_limit:
                return self._fail(con, run, st, t, node, answer.code,
                                  f"asked to be called again {n} times in round {call.round}; the pack's limit is "
                                  f"{answer.retry_limit}" + (f": {answer.detail}" if answer.detail else ""), mark=True)
        if answer.outcome is Outcome.WAITING:
            self._take(st, have, 1)                       # the token stays on its flow
            blocked.add(node.id)
            timers = []
            for b in proc.boundaries.get(node.id, ()):    # each boundary's timer starts with the task's first wait
                if self._wait(con, run, b) is None:
                    try:
                        timers.append((b, _iso(_due(proc.nodes[b], st["data"], t))))
                    except ValueError as e:
                        self._take(st, have, -1)
                        return self._fail(con, run, st, t, proc.nodes[b], "flow_timer_bad", str(e), mark=False)
            with transaction(con):
                if w is not None and w["kind"] == RETRY:   # its time came: this answer's wait replaces it
                    self._close_wait(con, run, node.id)
                if again is not None:
                    self._open_wait(con, run, node.id, RETRY, t, _iso(again), "continue")
                    con.execute("INSERT INTO flow_retries (flow, obj, day, step, round, n, at) VALUES (?,?,?,?,?,?,?) "
                                "ON CONFLICT (flow, obj, day, step, round) DO UPDATE SET n=excluded.n, at=excluded.at",
                                (run.flow, run.obj, run.day, node.id, call.round, n, _iso(t)))   # the count, with its wait
                else:
                    self._open_wait(con, run, node.id, "step", t, None, None)
                for b, until in timers:
                    self._open_wait(con, run, b, "timer", t, until, "interrupt")
            if again is not None:
                return StepResult(run, node.id, Outcome.WAITING, f"retry at {_iso(again)} ({n} of {answer.retry_limit})"
                                  + (f": {answer.detail}" if answer.detail else ""))
            return StepResult(run, node.id, Outcome.WAITING, answer.detail or (answer.code or "waiting"))
        if step.writes:                                   # a sent write that cannot tell: its read back may (#31)
            return self._unclear(con, proc, run, st, t, node, step, answer.code or "flow_step_unknown", answer.detail)
        return self._stop(con, run, st, t, node.id, answer.code or "flow_step_unknown", answer.detail, step=True)

    def _unclear(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, st: dict, t: datetime, node: bpmn.Node,
                 step: "Step", code: str, detail: str) -> StepResult:
        """A write was sent and its own answer cannot say whether it landed (it raised, answered no Answer, or UNKNOWN):
        read back now, as after a crash (agent-flow/engine#31). DONE: the write's data, the run goes on; FAILED: it did not
        land, the run stops for a person (`flow_step_not_written`: settle retry sends it again, or failed); no read back,
        or one that cannot tell or raises: stopped as before (`code`), the read back's word in the detail."""
        if step.read_back is None:
            return self._stop(con, run, st, t, node.id, code, detail, step=True)
        said, why = self._read_back(run, node, st, t, step)
        if said is not None and said.outcome is Outcome.DONE:
            return self._done(con, proc, run, st, t, node, said.data, mark=True, sent=True,
                              detail=f"{detail}; read back: done" + (f": {said.detail}" if said.detail else ""))
        if said is not None and said.outcome is Outcome.FAILED:
            return self._stop(con, run, st, t, node.id, "flow_step_not_written",
                              f"{detail}; read back: not written ({said.code or '-'}" + (f": {said.detail}" if said.detail
                                                                                       else "") + ")", step=True)
        return self._stop(con, run, st, t, node.id, code, f"{detail}; read back: {why}", step=True)

    def _read_back(self, run: RunKey, node: bpmn.Node, st: dict, t: datetime, step: "Step") -> tuple[Answer | None, str]:
        """The step's read back, asked once: (its Answer, '') or (None, why it said nothing usable). An UNKNOWN answer is
        returned as it is (with why 'could not tell'); a raise or a non-answer is None, never escaping."""
        try:
            said = step.read_back(self._call(run, node, st, t))
        except Exception as e:                            # the read back's own: nothing is decided on it
            return None, f"raised {type(e).__name__}: {e}"
        if isinstance(said, Outcome):
            said = Answer(said)
        if not isinstance(said, Answer) or not isinstance(said.outcome, Outcome):
            return None, f"answered {type(said).__name__}, not an Outcome or an Answer"
        try:
            _given(said, node.id)
        except (TypeError, ValueError) as e:
            return None, f"answered data that does not read: {e}"
        if said.outcome in (Outcome.DONE, Outcome.FAILED):
            return said, ""
        return said, "could not tell" + (f" ({said.code}" + (f": {said.detail}" if said.detail else "") + ")"
                                         if said.code else (f": {said.detail}" if said.detail else ""))

    def _replan(self, con: sqlite3.Connection, run: RunKey, st: dict, node: bpmn.Node, step: Approval, w: dict,
                t: datetime) -> StepResult | None:
        """A card still waiting (approvals.py). Its plan rendered from the run's data now; a different digest supersedes
        the ask and sends it again with a new code, up to the pack's resend_limit (flow_approval_resend_exhausted). A card
        an older engine opened, with nothing frozen, is frozen now and sent again with a new code (not counted). None: go
        on as the card's step says."""
        row = approvals.for_wait(con, run, node.id, w["since"])
        if approvals.answered(con, run, node.id, w["since"]) is not None:
            return None
        call = self._call(run, node, st, t)
        if step.resend_limit is None:
            return self._stop(con, run, st, t, node.id, approvals.RESEND_LIMIT_MISSING, "the card has a plan and no "
                              "resend_limit: the engine has no default", step=True)
        try:
            plan = step.plan(call)
            bad = approvals.plan_problem(plan)
            if bad is not None:
                return self._stop(con, run, st, t, node.id, approvals.PLAN_BAD, bad, step=True)
            if row is not None and approvals.digest(plan) == row["digest"]:
                return None
            if row is not None and approvals.resent(con, run, [node.id]) >= step.resend_limit:
                return self._stop(con, run, st, t, node.id, approvals.RESEND_EXHAUSTED, f"the content changed while the "
                                  f"card waited and it was sent again {step.resend_limit} times, the pack's resend_limit",
                                  step=True)
            seen = step.fingerprint(call) if step.fingerprint is not None else None
            with transaction(con):                        # the wait opens again: a new code, the step finds it
                since = approvals.fresh_since(con, run, node.id, t)
                if since is None:
                    raise _CodeExhausted
                if row is not None:
                    approvals.supersede(con, row)
                self._close_wait(con, run, node.id)
                self._open_wait(con, run, node.id, "step", datetime.fromisoformat(since), None, None)
                approvals.issue(con, run, node.id, since, call.round, plan, seen, step.expires(t), _iso(t),
                                why=approvals.CHANGED if row is not None else None,
                                resends=approvals.resent(con, run, [node.id]) + 1 if row is not None else 0)
        except _CodeExhausted:
            return self._stop(con, run, st, t, node.id, approvals.CODE_EXHAUSTED, "no new code in "
                              f"{approvals.CODE_TRIES} seconds", step=True)
        except Exception as e:
            return self._stop(con, run, st, t, node.id, "flow_step_raised", f"the card's hook raised {type(e).__name__}: "
                              f"{e}", step=True)
        return None

    def _approved(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, st: dict, node: bpmn.Node,
                  step: Step, call: Call, t: datetime, w: dict | None, have: list[str],
                  blocked: set[str]) -> tuple[StepResult | None, Any]:
        """A write approved_by a card (approvals.py), before its gates: the approval it may write is the one asked again
        on this write (an `approval` wait here) once answered, else the card's newest; it must be valid (approved, this
        round, the newest answer at its task, to its wait: else flow_approval_missing), in time (flow_approval_expired),
        with the plan's digest now (flow_approval_changed) and the fingerprint as it read (flow_approval_stale). Any of
        these failing: nothing is sent and an approval is asked again on this write (a new snapshot, code and card, the
        card's resend_limit). (None, the approved snapshot) to write; (the step's result, None) held."""
        card = step.approved_by
        hook = self.steps[card]
        acall = self._call(run, proc.nodes[card], st, t)
        mine = approvals.latest(con, run, node.id)
        if mine is not None and (mine["round"] != call.round or mine["state"] not in (approvals.OPEN, approvals.APPROVED)):
            mine = None
        why = None
        if mine is not None and mine["state"] == approvals.OPEN:
            said = approvals.answered(con, run, node.id, mine["since"])
            if said is None:
                if not (mine["expires"] and t >= datetime.fromisoformat(mine["expires"])):
                    blocked.add(node.id)                  # asked again here, not answered yet
                    return StepResult(run, node.id, Outcome.WAITING,
                                      f"approval asked again ({mine['why']}): {mine['code']}"), None
                why = (approvals.EXPIRED, f"the approval asked again at {node.id} was not answered by {mine['expires']}")
            else:
                try:                                      # the card's own rule: a no here is a no (zylos0t R1 P1-1)
                    yes = hook.approves(acall, said) is True
                except Exception as e:
                    self._take(st, have, -1)
                    return self._stop(con, run, st, t, node.id, "flow_step_raised", f"the approval's approves raised "
                                      f"{type(e).__name__} before the write: {e}", step=True), None
                if not yes:
                    self._take(st, have, -1)
                    with transaction(con):
                        approvals.mark(con, mine, approvals.DECLINED_STATE)
                        self._close_wait(con, run, node.id)
                    return self._stop(con, run, st, t, node.id, approvals.DECLINED, f"{said['by']} did not approve the "
                                      f"approval asked again at {node.id} ({mine['code']}): nothing was written",
                                      step=True), None
                with transaction(con):
                    mine = approvals.approve(con, mine)
                if hook.shape is not None:                # what the pack makes of the answer here
                    said_ = hook.shape(acall, said)
                    if not isinstance(said_, Answer) or said_.outcome is not Outcome.DONE:
                        self._take(st, have, -1)
                        out = said_.outcome if isinstance(said_, Answer) else Outcome.UNKNOWN
                        c = (said_.code if isinstance(said_, Answer) else None) or "flow_step_unknown"
                        d = said_.detail if isinstance(said_, Answer) else "the approval's shape answered no Answer"
                        with transaction(con):
                            approvals.mark(con, mine, approvals.USED)
                            self._close_wait(con, run, node.id)
                        if out is Outcome.FAILED:
                            return self._fail(con, run, st, t, node, c, d, mark=True), None
                        return self._stop(con, run, st, t, node.id, c, d, step=True), None
        if why is None:
            row, round_ = (mine, call.round) if mine is not None else \
                (approvals.latest(con, run, card), (st.get("rounds") or {}).get(card, 0) or 1)
            if not approvals.valid(con, row, round_):    # no snapshot answered and holding: asked, never bound
                last = approvals.latest(con, run, node.id)
                why = (approvals.MISSING, f"no valid approval of {card} for this write (none frozen and answered in this "
                                          "round, or answered again since by an engine that froze nothing)"
                       if last is None or last["round"] != call.round else
                       f"the approval asked again at {node.id} ({last['code']}) is {last['state']}, and the card's "
                       "earlier approval it replaced no longer holds")
            else:
                try:
                    if row["expires"] and t >= datetime.fromisoformat(row["expires"]):
                        why = (approvals.EXPIRED, f"the approval held until {row['expires']}")
                    else:
                        plan = hook.plan(acall)
                        if approvals.plan_problem(plan) is None and approvals.digest(plan) != row["digest"]:
                            why = (approvals.CHANGED, f"the content to write ({approvals.digest(plan)[:15]}) is not the "
                                                      f"one approved ({row['digest'][:15]})")
                        elif approvals.plan_problem(plan) is not None:
                            why = (approvals.CHANGED, approvals.plan_problem(plan))
                        elif hook.fingerprint is not None and \
                                approvals.digest(hook.fingerprint(acall)) != row["fingerprint"]:
                            why = (approvals.STALE, "the outside state changed since the approval was frozen")
                except Exception as e:                    # the pack's hook: nothing is sent, a person decides
                    self._take(st, have, -1)
                    return self._stop(con, run, st, t, node.id, "flow_step_raised", f"the approval's hook raised "
                                      f"{type(e).__name__} before the write: {e}", step=True), None
                if why is None:
                    with transaction(con):
                        approvals.mark(con, row, approvals.USED)
                        if w is not None and w["kind"] == APPROVAL:
                            self._close_wait(con, run, node.id)   # the approval asked again here is answered
                    return None, row["snapshot"]
        if hook.resend_limit is None or approvals.resent(con, run, [card, node.id]) >= hook.resend_limit:
            self._take(st, have, -1)
            if hook.resend_limit is None:
                return self._stop(con, run, st, t, node.id, approvals.RESEND_LIMIT_MISSING, f"{why[1]}; the card has a "
                                  "plan and no resend_limit: the engine has no default", step=True), None
            return self._stop(con, run, st, t, node.id, approvals.RESEND_EXHAUSTED, f"{why[0]}: {why[1]}; sent again "
                              f"{hook.resend_limit} times, the pack's resend_limit", step=True), None
        try:
            plan = hook.plan(acall)
            bad = approvals.plan_problem(plan)
            if bad is not None:
                self._take(st, have, -1)
                return self._stop(con, run, st, t, node.id, approvals.PLAN_BAD, bad, step=True), None
            seen = hook.fingerprint(acall) if hook.fingerprint is not None else None
            with transaction(con):
                since = approvals.fresh_since(con, run, node.id, t)
                if since is None:
                    raise _CodeExhausted
                if mine is not None and mine["state"] == approvals.OPEN:
                    approvals.supersede(con, mine)
                prior = approvals.latest(con, run, card)  # the card's yes no longer holds once asked again here: a no,
                if prior is not None and prior["state"] == approvals.APPROVED:   # a stop, then outside state flapping
                    approvals.supersede(con, prior)       # back never writes it unasked (zylos0t R2 P2-A)
                self._close_wait(con, run, node.id)
                self._open_wait(con, run, node.id, APPROVAL, datetime.fromisoformat(since), None, None)
                again = approvals.issue(con, run, node.id, since, call.round, plan, seen, hook.expires(t), _iso(t),
                                        why=why[0], resends=approvals.resent(con, run, [card, node.id]) + 1)
        except _CodeExhausted:
            self._take(st, have, -1)
            return self._stop(con, run, st, t, node.id, approvals.CODE_EXHAUSTED, f"no new code in "
                              f"{approvals.CODE_TRIES} seconds", step=True), None
        except Exception as e:
            self._take(st, have, -1)
            return self._stop(con, run, st, t, node.id, "flow_step_raised", f"the approval's hook raised "
                              f"{type(e).__name__} before the write: {e}", step=True), None
        blocked.add(node.id)
        return StepResult(run, node.id, Outcome.WAITING, f"{why[0]}: {why[1]}; nothing was written, approval asked "
                                                         f"again: {again['code']}"), None

    def _held(self, con: sqlite3.Connection, run: RunKey, node: bpmn.Node, call: Call, t: datetime,
              blocked: set[str]) -> StepResult | None:
        """Write safety, before a write: the pack's gates in order; the first refusal holds the step (its token stays,
        nothing is sent) and pauses it: a `paused` wait at the step from when the pause began, once, with a `write_paused`
        row of the event log (the gate's code and text), for the host to tell those that settle (asks.paused; #36)."""
        for gate in self.gates:
            why = gate(call)
            if why is not None:
                blocked.add(node.id)
                code = getattr(why, "code", None) or type(why).__name__
                if self._wait(con, run, node.id) is None:
                    with transaction(con):
                        self._open_wait(con, run, node.id, PAUSED, t, None, None)
                        steplog.write(con, steplog.ENGINE_EVENTS, run.flow, run.obj, "write_paused",
                                      {"day": run.day, "step": node.id, "round": call.round, "since": _iso(t),
                                       "code": code, "text": str(why)}, "engine")
                return StepResult(run, node.id, Outcome.WAITING, f"held by a gate: {code}: {why}")
        return None

    def _unpause(self, con: sqlite3.Connection, run: RunKey, node: str, round_: int, t: datetime) -> None:
        """The gates let a paused write through: its `paused` wait is closed, with a `write_resumed` row (#36)."""
        w = self._wait(con, run, node)
        with transaction(con):
            self._close_wait(con, run, node)
            steplog.write(con, steplog.ENGINE_EVENTS, run.flow, run.obj, "write_resumed",
                          {"day": run.day, "step": node, "round": round_, "since": w["since"] if w else None,
                           "at": _iso(t)}, "engine")

    def _mark_sent(self, con: sqlite3.Connection, run: RunKey, st: dict, node: bpmn.Node, t: datetime) -> None:
        """Write safety, plan 5.3: the write is recorded as sent (the run's `sent`, the step's run rc None) before the
        platform is called, in one transaction."""
        st["sent"] = node.id
        with transaction(con):
            steplog.ran(con, run, node.id, None, None, self.keep_days, round=_round(st, node.id))
            self._save(con, run, st, t)

    def _resume_sent(self, con: sqlite3.Connection, proc: bpmn.Process, run: RunKey, st: dict, t: datetime) -> StepResult:
        """A run found with a write still out: never sent again; read back, or stop for a person (plan 5.3)."""
        node = proc.nodes.get(st["sent"])
        step = self.steps.get(st["sent"])
        if node is None or step is None or step.read_back is None:
            return self._stop(con, run, st, t, st["sent"], "flow_step_unknown",
                              "a write was sent and its outcome was not recorded; nothing reads it back", step=node is not None)
        try:
            said = step.read_back(self._call(run, node, st, t))
        except Exception as e:                            # the read back's own: the write stays out, a person decides
            return self._stop(con, run, st, t, node.id, "flow_step_raised",
                              f"the read back raised {type(e).__name__}: {e}", step=True)
        if isinstance(said, Outcome):
            said = Answer(said)
        if not isinstance(said, Answer) or not isinstance(said.outcome, Outcome):
            raise TypeError(f"step {node.id}'s read back answered {type(said).__name__}, not an Outcome or an Answer")
        _given(said, node.id)
        if said.outcome is Outcome.DONE:              # the write's data, as its own answer would have brought it
            return self._done(con, proc, run, st, t, node, said.data, mark=True, sent=True,
                              detail="read back: done" + (f": {said.detail}" if said.detail else ""))
        if said.outcome is Outcome.FAILED:
            return self._fail(con, run, st, t, node, said.code or "flow_read_back_failed", said.detail or "read back: not done",
                              mark=True, sent=True)
        if said.outcome is Outcome.UNKNOWN and said.code:
            return self._stop(con, run, st, t, node.id, said.code, said.detail or "read back could not tell", step=True)
        return self._stop(con, run, st, t, node.id, "flow_step_unknown", said.detail or "read back could not tell",
                          step=True)


# What each element kind bpmn.py reads does with a token, in one table (plan chapter 11 A12.8). A start event is where a run
# begins (no handler fires it) and a boundary event is fired from its task (`_boundary_due`); every other kind has one here.
HANDLERS: dict[str, Callable[..., "StepResult | None"]] = {
    "endEvent": Runner._end,
    **{g: Runner._gateway for g in bpmn.GATEWAYS},
    "intermediateCatchEvent": Runner._catch,
    "callActivity": Runner._call_activity,
    **{k: Runner._task for k in bpmn.TASKS},
}
