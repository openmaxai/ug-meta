"""Autonomy: what proof a write into someone else's system carries, and who a
signed row speaks for.

There is one way a batch of writes is approved (达太 12-08, protocol 12.14,
agent-flow/engine#36): the agent puts the changes it will make on one card, a
person approves the card once, and every write on it is made and read back;
a card nobody approved by its day is not done. That card is a person's step
in the process (a userTask the engine waits on, engines/flow and
engines/host), not a level here. So the kit keeps only the two levels below
it and the readers every level needs:

    L0  hand-carried         the skill pack writes nothing; a person does it
    L1  per-change consent   tty | relay: a person's yes to one change

The scoped approval (L2), the owner's switch (L3), the rule switch (L4), their
tier registry, caps from the archive, code-free undo and the digest were
removed in kit 0.176.0 (agent-flow/engine#36); a pack that used them keeps its
own vendored copy of an older kit until it moves onto the card.

Every function here is pure over data the skill pack passes in; nothing here
reads a database, a file or the time of day.

  * when(): an ISO 8601 time, UTC when it names no zone.
  * signed(): whether a history row was signed by a person (`<user>@tty|relay`,
    the `changed_by` shape the removed kit.human wrote; kit 0.180.0 keeps the
    readers, the pack or the engine writes the rows).
  * declarer() / declare_why(): who a signed row speaks for (`<channel>:<sender
    id>` off the relay audit, `tty:<OS user>`) against the owner registry the
    pack passes (data, never a channel name here); declare_why() refuses a
    colleague's confirm (declare_not_owner) or a relay with no quoted words
    (declare_no_quote). The pack's decision records and receipts read them.

Test: kit/tests/test_autonomy.py.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Iterable

LEVELS = (("L0", "hand-carried"), ("L1", "per-change consent"))
BUILT = ("L0", "L1")
PROOFS = {"tty": "L1", "relay": "L1"}
HUMAN = ("tty", "relay")                    # the channels a person signs with
RELAY_USER = re.compile(r" \[relay user=([^\s\[\]]+) at=")   # the relay audit's suffix on a reason
RELAY_QUOTE = re.compile(r' \[quote=("(?:[^"\\]|\\.)*")\]')   # the quoted words, a JSON string


def when(ts: str | None) -> datetime | None:
    """An ISO 8601 time, UTC when it names no zone; None when unreadable."""
    try:
        t = datetime.fromisoformat(str(ts))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def signed(by: str | None) -> bool:
    """True when a history row was signed by a person: `<user>@tty|relay`
    (the `changed_by` shape); a client:<name> row, an empty user, a second
    `@`, `@cli` and any other channel are no one's."""
    by = str(by or "")
    user, at, channel = by.partition("@")
    return bool(user) and not user.startswith("client:") and at == "@" and channel in HUMAN


def declarer(by: str | None, reason: str | None) -> str | None:
    """Who a signed row speaks for, as the identity the owner registry lists:
    `<channel>:<sender id>` for a relay (the `--relay-user` kept in the
    reason's ` [relay user=… at=…]`), `tty:<OS user>` at a terminal; None
    when `by` is no person's (signed()) or a relay names no sender."""
    if not signed(by):
        return None
    user, _, channel = str(by).partition("@")
    if channel == "tty":
        return f"tty:{user}"
    m = RELAY_USER.search(reason or "")
    return m.group(1) if m else None


def declare_why(by: str | None, reason: str | None, owners: Iterable[str]) -> str | None:
    """None when a declaration was made by the owner's own channel, else why
    not: declare_not_owner (a person signed it, but not through a channel in
    `owners`: a colleague's agreement or chat message never counts, and
    neither does a row no person signed) or declare_no_quote (a relay with
    no quoted words of the owner: the record must show what was said).
    `owners` is the pack's own registry of the owner's identities (`tty:<OS
    user>`, `<channel>:<sender id>`), data the pack passes: no channel name
    is known here, and an empty registry refuses every declaration."""
    who = declarer(by, reason)
    if who is None or who not in set(owners):
        return "declare_not_owner"
    if not who.startswith("tty:") and not _said(reason):
        return "declare_no_quote"
    return None


def _said(reason: str | None) -> str:
    """The words a relay quoted (the reason's ` [quote="…"]`), "" when none."""
    m = RELAY_QUOTE.search(reason or "")
    try:
        return str(json.loads(m.group(1))).strip() if m else ""
    except ValueError:
        return ""
