"""The one clock and the small date helpers every skill pack layer shares.

`now()` is the one stdlib calendar read in the kit (kit/tests/
test_clock.py holds that rule on every kit module); `today()` is its UTC
day, `host_today()` its day on this host, `market_day(tz)` its day in a
market's own time zone. Patching `kit.dates.now` (a test, a golden run)
pins every read, the write-side stamps included. Call them through the
module (`dates.now()`): a `from kit.dates import now` binding keeps the
unpatched one. A confirm code's time slots (the human gate) count on
time.time(), not the calendar, so no patch here moves them.

Tests never read the real clock (ug/hq#272, the 1st of December 2026): a
test run with `[guards.test_clock] mode = "fail"` in skill-pack.toml gives
every test file a log (`KIT_TEST_CLOCK_LOG`, inherited by the verbs it
runs) and an unpatched `now()` writes its caller there, so the runner
fails a file that read the wall clock (kit/testing/clockreads.py). Without
the variable, `now()` is the plain read.

Stdlib-only, no config: pullers import it.

Test: kit/tests/test_dates.py.
"""

from __future__ import annotations

import datetime
import os
import sys
from zoneinfo import ZoneInfo

CLOCK_LOG_ENV = "KIT_TEST_CLOCK_LOG"      # a test run's file for the real reads of the wall clock (kit/testing/clockreads.py)


def _note(log: str) -> None:
    """Append the first caller outside this module (`path:line<TAB>function`) to the run's clock log; never fails the read."""
    try:
        f = sys._getframe(1)
        while f is not None and f.f_code.co_filename == __file__:
            f = f.f_back
        where = f"{f.f_code.co_filename}:{f.f_lineno}\t{f.f_code.co_name}" if f else "?"
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(f"{where}\n")
    except Exception:
        pass


def now() -> datetime.datetime:
    """This instant, aware UTC: the clock every other read goes through."""
    if log := os.environ.get(CLOCK_LOG_ENV):
        _note(log)
    return datetime.datetime.now(datetime.timezone.utc)


def today() -> datetime.date:
    """Today's UTC date: now()'s day."""
    return now().date()


def host_today() -> datetime.date:
    """Today on this host: now()'s day in the local time zone (TZ, else the
    system's)."""
    return now().astimezone().date()


def market_day(tz: str) -> datetime.date:
    """Today in a market's own time zone (an IANA name, e.g.
    "America/Toronto"): a market's "yesterday" is not the host's or UTC's
    when they sit hours apart."""
    return now().astimezone(ZoneInfo(tz)).date()


def _day(d: datetime.date | str) -> datetime.date:
    return d if isinstance(d, datetime.date) else datetime.date.fromisoformat(d)


def ranges(days) -> str:
    """[Sep1..Sep5, Sep9] -> '2026-09-01..2026-09-05, 2026-09-09'. Days may
    be dates or ISO strings, in any order; duplicates count once."""
    out: list[list[datetime.date]] = []
    for d in sorted({_day(x) for x in days}):
        if out and (d - out[-1][1]).days == 1:
            out[-1][1] = d
        else:
            out.append([d, d])
    return ", ".join(a.isoformat() if a == b else f"{a}..{b}" for a, b in out)


def week_monday(week: str) -> datetime.date:
    """The Monday of an ISO-week key `2026-W36`."""
    y, w = week.split("-W")
    return datetime.date.fromisocalendar(int(y), int(w), 1)


def month_add(month: str, n: int) -> str:
    """The calendar month `2026-09` shifted by n months."""
    i = int(month[:4]) * 12 + int(month[5:7]) - 1 + n
    return f"{i // 12:04d}-{i % 12 + 1:02d}"
