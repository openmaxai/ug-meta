"""Now, and the days and instants every reading is cut by. `SHOPIFY_NOW` pins the clock (tests and replays)."""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .errors import Refusal


def now() -> datetime:
    pinned = os.environ.get("SHOPIFY_NOW")
    return instant(pinned) if pinned else datetime.now(timezone.utc)


def instant(text: str) -> datetime:
    """An ISO instant; one that names no offset is UTC."""
    t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def utc(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(str(name or ""))
    except (ZoneInfoNotFoundError, ValueError):
        raise Refusal("shop_timezone_unreadable", f"The shop states no time zone this can read ({name!r}): its days cannot be cut") from None


def today(z: ZoneInfo) -> date:
    return now().astimezone(z).date()


def midnight(d: date, z: ZoneInfo) -> datetime:
    return datetime.combine(d, datetime.min.time(), z)


def day_of(text: str | None, z: ZoneInfo) -> str | None:
    """The shop's calendar day of an ISO instant, None for none."""
    return instant(text).astimezone(z).date().isoformat() if text else None


def parse_day(text: str, flag: str) -> date:
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        raise Refusal("day_invalid", f"{flag} {text!r} is not a day YYYY-MM-DD") from None


def days_of(first: date, last: date) -> list[str]:
    return [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]


def spans(days: list[str]) -> str:
    """Days as ranges, for a message: `2026-03-01..2026-03-03, 2026-03-05`."""
    out: list[list[date]] = []
    for d in sorted(date.fromisoformat(x) for x in days):
        if out and d - out[-1][1] == timedelta(days=1):
            out[-1][1] = d
        else:
            out.append([d, d])
    return ", ".join(a.isoformat() if a == b else f"{a.isoformat()}..{b.isoformat()}" for a, b in out)
