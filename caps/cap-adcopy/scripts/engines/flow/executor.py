"""The flow executor's interface (agent-flow/engine#2): what a pack's runner calls; `runner.Runner` implements it.

A pack hands the engine its standard files (BPMN processes, DMN decision tables, the statechart registry). The executor
reads them, decides which step of which run is due, and records what happened in `flow.db`, the engine's own SQLite file
(kept apart from the pack's database, its tables only ever gain columns, plan 5.1). Rules this interface fixes (plan 5.3):

  * one run is fixed by flow + object + day (`RunKey`) and executes once; a second start of the same run is skipped;
  * a step that writes is recorded as sent before the write leaves, and is never sent again on resume: its outcome is
    judged by reading back (`Outcome`);
  * a wait that crosses days goes into the wait table, with a deadline, what happens at the deadline and who is told.

0.1.0's implementation is `runner.Runner` (BPMN 2.0 token flow over the pack's processes, DMN 1.4 decision tables, the step
log, the wait table and the write-safety gates).
"""

from __future__ import annotations

import abc
import dataclasses
import enum


@dataclasses.dataclass(frozen=True)
class RunKey:
    """One run: which flow, on which object (the pack's own key for it), on which day (ISO date, the pack's clock)."""

    flow: str
    obj: str
    day: str


class Outcome(enum.Enum):
    """How a step ended. UNKNOWN stops the run for a person to decide; it is never retried by the engine."""

    DONE = "done"
    FAILED = "failed"
    WAITING = "waiting"
    UNKNOWN = "unknown"


@dataclasses.dataclass(frozen=True)
class StepResult:
    run: RunKey
    step: str
    outcome: Outcome
    detail: str = ""


@dataclasses.dataclass(frozen=True)
class Wait:
    """A wait that crosses days: what it waits for, until when, what happens then, who is told. `until` None: the model gives
    no deadline (the host's heartbeat backs it); `on_expire` / `notify` None: nothing is said in the model."""

    run: RunKey
    step: str
    until: str | None
    on_expire: str | None
    notify: str | None
    kind: str = ""
    since: str = ""


class Executor(abc.ABC):
    """The executor a pack's runner drives. Implementations live in this package only; packs never subclass it."""

    @abc.abstractmethod
    def load(self, pack_root: str) -> None:
        """Read the pack's standard files under `pack_root` and refuse the ones that do not check."""

    @abc.abstractmethod
    def advance(self, run: RunKey, now: str, data: dict | None = None) -> list[StepResult]:
        """Take every step of `run` that is due at `now` (ISO time with zone), once each, and say how each ended. `data` is
        what the pack read for the run (merged into the run's data before it moves)."""

    @abc.abstractmethod
    def wake(self, now: str) -> list[StepResult]:
        """Scan the wait table at `now`: resume what is ready, apply the expiry action to what has run out."""

    @abc.abstractmethod
    def waits(self) -> list[Wait]:
        """The open waits, oldest first."""
