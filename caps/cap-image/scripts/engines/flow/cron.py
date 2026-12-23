"""The next run of a cron line (agent-flow/engine#2, split list A1): when a flow is woken on time.

The five fields of a cron line (minute, hour, day of month, month, day of week) as the host's scheduler reads them: a number,
`*`, a list `a,b`, a range `a-b`, a step `*/n` or `a-b/n`; the day of week is 0 to 7 (0 and 7 are Sunday); when both the day of
month and the day of week are restricted a day matches either (POSIX crontab / Vixie cron). No clock here: the instant and the
zone come in. Where the lines are kept (a pack's task list) is the pack's.

    parse(line) -> (the five sets of allowed values, [day of month restricted, day of week restricted])
    next_run(line, after, tz=None) -> the first instant after `after` the line fires

Taken whole from the old pack's cron reader (note 480857 A1); only this docstring changed. Test: tests/test_flow_cron.py.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta, tzinfo

RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def _field(text: str, lo: int, hi: int) -> set[int]:
    out: set[int] = set()
    for part in text.split(","):
        body, _, step = part.partition("/")
        n = int(step) if step else 1
        if n < 1:
            raise ValueError(f"a step of {step} in {text!r}")
        if body == "*":
            a, b = lo, hi
        elif "-" in body:
            x, y = body.split("-")
            a, b = int(x), int(y)
        else:
            a = int(body)
            b = hi if step else a
        if not lo <= a <= b <= hi:
            raise ValueError(f"{part!r} is outside {lo} to {hi}")
        out |= set(range(a, b + 1, n))
    return out


def parse(line: str) -> tuple[list[set[int]], list[bool]]:
    """(the five sets of allowed values, whether the day-of-month and the day-of-week fields are restricted); ValueError for a line that is not five fields."""
    parts = line.split()
    if len(parts) != 5:
        raise ValueError(f"a cron line is five fields, not {len(parts)}: {line!r}")
    sets = [_field(p, lo, hi) for p, (lo, hi) in zip(parts, RANGES)]
    sets[4] = {d % 7 for d in sets[4]}
    return sets, [parts[2] != "*", parts[4] != "*"]


def next_run(line: str, after: datetime, tz: tzinfo | None = None) -> datetime:
    """The first instant after `after` (an aware time) the line fires, as a time in `tz` (None: the host's zone). Looks at most 4 years ahead; ValueError when the line never fires (Feb 31)."""
    sets, (dom_r, dow_r) = parse(line)
    start = after.astimezone(tz) if tz else after.astimezone()
    day = start.date()
    for _ in range(366 * 4):
        dow = (day.weekday() + 1) % 7                   # Python's Monday is 0; cron's Sunday is 0
        by_dom, by_dow = day.day in sets[2], dow in sets[4]
        ok = (by_dom or by_dow) if dom_r and dow_r else by_dom and by_dow
        if ok and day.month in sets[3]:
            for h in sorted(sets[1]):
                for m in sorted(sets[0]):
                    cand = datetime.combine(day, time(h, m), tzinfo=start.tzinfo) if tz else datetime.combine(day, time(h, m)).astimezone()
                    if cand > start:
                        return cand
        day += timedelta(days=1)
    raise ValueError(f"{line!r} never fires")
