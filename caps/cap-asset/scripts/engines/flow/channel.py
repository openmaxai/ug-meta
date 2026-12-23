"""The channel interface (agent-flow/engine#2, plan 5.2): what a channel pack's adapter gives the engine, the same shape for
every channel.

The engine never talks to a platform. A channel pack registers an adapter (a subclass of `Channel`); the engine reads and
writes through it, one operation at a time. The interface is built on two channels whose semantics differ the most: one reads
its platform directly, writes one object at a time with an idempotency key on some creates and stamps its own operation id
on every recorded change; the other asks someone else to read for it and waits for the answer, re-books data by the day of
the event, has shared objects outside the object tree and records changes with no operation id and no actor. Five aspects:

  pull       `Declaration.pull`: `direct` returns `Pulled` at once; `relayed` returns `Requested` (a ticket, a deadline,
             what happens at the deadline and who is told), and `collect()` returns `Pulled` once the answer is back.
  objects    `Declaration.levels` names the object tree top to bottom (a child's parent is on the level just above);
             `Declaration.shared` names objects outside it that several objects use (they have no parent).
  maturity   `Declaration.mature_days`: a day's rows may still change until that many days after it (`mature()`).
             Reading a window again is always allowed and never writes anything.
  writes     one `WriteOp` per call, each with its own result (`Sent` or `Refused`) and its own read back (`ReadBack`).
             `Declaration.writes` says which kinds the channel takes (`update`, `create`); a create is found again by its
             idempotency key when `create_key` is true, else by the short tag in its name (plan 5.3).
  changes    `Change` carries the operation id when `change_ids` is true; `classify()` sorts a change into our own line,
             the old line, a person or unknown, and `verdict()` lets a person and unknown win (plan 5.2: "人工和未知优先").

The names a channel gives its levels, fields and values are the pack's, and so is what a value means: the engine only checks
the shape and compares values with `==` (`same_value()`). A value that is more than a number or a string (a quantity with
its unit, say) is the pack's own type: a frozen dataclass compares by all its fields, so two values of different units are
never equal. Whether the
adapter keeps to all this is `channel_contract.check()`, run by the pack's own tests on the pack's synthetic world.
"""

from __future__ import annotations

import abc
import dataclasses
import re
from datetime import date, datetime, timedelta
from typing import Mapping

PULL_DIRECT, PULL_RELAYED = "direct", "relayed"
PULLS = (PULL_DIRECT, PULL_RELAYED)

UPDATE, CREATE = "update", "create"
WRITE_KINDS = (UPDATE, CREATE)

EXPIRE_STOP, EXPIRE_SKIP = "stop", "skip"
ON_EXPIRE = (EXPIRE_STOP, EXPIRE_SKIP)
"""At a relayed read's deadline: `stop` stops the run for a person to decide; `skip` ends the step as not done, and the flow
goes on by its own rules. Either way the `notify` target is told."""

ACTOR_PERSON, ACTOR_TOOL, ACTOR_UNKNOWN = "person", "tool", ""
ACTORS = (ACTOR_PERSON, ACTOR_TOOL, ACTOR_UNKNOWN)

OWN, OLD_LINE, HUMAN, UNKNOWN = "own", "old_line", "human", "unknown"
PRECEDENCE = (HUMAN, UNKNOWN, OLD_LINE, OWN)
"""Where a change came from, strongest first: on one object a person's change or an unknown one outweighs our own."""

MATCH_SLACK = timedelta(hours=1)
"""Without operation ids, a recorded change is matched to a write by object, field and value within this much time
(the platform's clock against ours)."""

NAME = re.compile(r"^[a-z][a-z0-9_]*$")

Value = object
"""A field's value: a number, a string, None, or a value type of the pack's own that compares by `==`."""


@dataclasses.dataclass(frozen=True)
class Obj:
    """An object on the platform: its level (one of the channel's declared names), its id there, its parent (None at the
    top level and for a shared object). A create names the new object with an empty id until the platform gives one."""

    level: str
    id: str
    parent: "Obj | None" = None

    def key(self) -> tuple[str, str]:
        return (self.level, self.id)


@dataclasses.dataclass(frozen=True)
class Declaration:
    """What an adapter says about its channel; the engine reads it before anything else."""

    levels: tuple[str, ...]
    pull: str
    mature_days: int
    writes: tuple[str, ...]
    create_key: bool = False
    change_ids: bool = False
    shared: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class Window:
    """Days `since` to `until`, both included (ISO dates, the channel's report day)."""

    since: str
    until: str


@dataclasses.dataclass(frozen=True)
class Row:
    """One object's values on one day. Field names and value types are the pack's."""

    obj: Obj
    day: str
    values: Mapping[str, Value]


@dataclasses.dataclass(frozen=True)
class Pulled:
    rows: tuple[Row, ...]


@dataclasses.dataclass(frozen=True)
class Requested:
    """A relayed read is on its way: `collect(ticket)` until `deadline` (ISO time with zone); then `on_expire`, and
    `notify` is told."""

    ticket: str
    deadline: str
    on_expire: str
    notify: str


@dataclasses.dataclass(frozen=True)
class WriteOp:
    """One write. `op_id` is the engine's, unique per operation; the engine records it as sent before the adapter sends.

    update: `obj` is the object, `field` the one field, `value` its new value.
    create: `obj` is Obj(level, "", parent), `value` a mapping of the new object's fields, `field` empty; `key` is the
            idempotency key when the channel takes one, else `tag` is the short tag the new object's name carries.
    """

    op_id: str
    kind: str
    obj: Obj
    field: str = ""
    value: object = None
    key: str = ""
    tag: str = ""


@dataclasses.dataclass(frozen=True)
class Sent:
    """The platform took the write. `obj_id` is the object written (a create's new id)."""

    op_id: str
    obj_id: str


@dataclasses.dataclass(frozen=True)
class Refused:
    """The write did not leave, or the platform turned it down: `code` says why, in the pack's words."""

    op_id: str
    code: str
    detail: str = ""


@dataclasses.dataclass(frozen=True)
class ReadBack:
    """What the platform shows now for a write: `found` false when the object or the field is not there."""

    op_id: str
    found: bool
    value: object = None


@dataclasses.dataclass(frozen=True)
class Change:
    """A change the platform recorded: on which object and field, when (ISO time with zone), the value after it; the
    operation id when the channel records one; who made it when the channel says (`person`, `tool`, or "" not known)."""

    obj: Obj
    field: str
    at: str
    after: object
    op_id: str = ""
    actor: str = ACTOR_UNKNOWN


@dataclasses.dataclass(frozen=True)
class Written:
    """A write the engine knows was sent, by our line or by the old one: what `classify()` matches changes against."""

    op_id: str
    obj: Obj
    field: str
    value: object
    at: str


class Channel(abc.ABC):
    """A channel pack's adapter. Every method reads or writes one thing; none retries a write on its own."""

    @abc.abstractmethod
    def declare(self) -> Declaration:
        """The channel's levels, pull mode, maturity, write kinds and change ids."""

    @abc.abstractmethod
    def pull(self, window: Window, now: str) -> "Pulled | Requested":
        """Read `window`: `Pulled` (direct) or `Requested` (relayed). Never writes; reading again is always allowed."""

    def collect(self, ticket: str, now: str) -> "Pulled | None":
        """A relayed read's answer: `Pulled` once it is back, None while it is not. A direct channel never gets here."""
        raise NotImplementedError("a direct channel has nothing to collect")

    @abc.abstractmethod
    def write(self, op: WriteOp) -> "Sent | Refused":
        """Send exactly this one operation; a kind the channel does not take is `Refused`, never sent."""

    @abc.abstractmethod
    def read_back(self, op: WriteOp, sent: Sent) -> ReadBack:
        """Read the written field (update) or the new object (create) back from the platform."""

    @abc.abstractmethod
    def find(self, level: str, parent: "Obj | None", mark: str) -> list[Obj]:
        """The objects on `level` under `parent` whose idempotency key (create_key) or name tag is `mark`."""

    @abc.abstractmethod
    def changes(self, since: str, now: str) -> list[Change]:
        """The changes the platform recorded from `since` to `now`, ours included, oldest first."""


def when(ts: str) -> datetime:
    """An ISO time that carries its zone; a naive time is refused, never guessed."""
    t = datetime.fromisoformat(ts)
    if t.tzinfo is None:
        raise ValueError(f"{ts!r} has no time zone")
    return t


def mature(day: str, today: str, mature_days: int) -> bool:
    """True when `day`'s rows can no longer change: `mature_days` whole days have passed since it."""
    return date.fromisoformat(day) + timedelta(days=mature_days) <= date.fromisoformat(today)


def same_value(a: object, b: object) -> bool:
    """Equal values by `==`, except that a bool only equals the same bool (True is not 1). A pack's own value type decides
    its own equality: a frozen dataclass is equal only to one of the same class with every field equal."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    return a == b


def _matches(change: Change, w: Written, slack: timedelta) -> bool:
    return (change.obj.key() == w.obj.key() and change.field == w.field and same_value(change.after, w.value)
            and abs(when(change.at) - when(w.at)) <= slack)


def classify(change: Change, own: list[Written], old: list[Written], slack: timedelta = MATCH_SLACK) -> str:
    """Where one recorded change came from: OWN (our line), OLD_LINE (the pack this one replaces), HUMAN or UNKNOWN.

    With an operation id the id decides: ours, the old line's, else a person when the channel says so, else unknown.
    Without one, a person stays a person; otherwise the change is matched to the writes by object, field and value within
    `slack`, and is OWN or OLD_LINE only when exactly one of the two lines explains it. Anything else is UNKNOWN.
    """
    if change.op_id:
        if any(w.op_id == change.op_id for w in own):
            return OWN
        if any(w.op_id == change.op_id for w in old):
            return OLD_LINE
        return HUMAN if change.actor == ACTOR_PERSON else UNKNOWN
    if change.actor == ACTOR_PERSON:
        return HUMAN
    ours = any(_matches(change, w, slack) for w in own)
    theirs = any(_matches(change, w, slack) for w in old)
    if ours and not theirs:
        return OWN
    if theirs and not ours:
        return OLD_LINE
    return UNKNOWN


def verdict(sources: list[str]) -> "str | None":
    """One object's changes, one answer: a person or unknown wins over either line; None when there was no change."""
    for s in PRECEDENCE:
        if s in sources:
            return s
    return None
