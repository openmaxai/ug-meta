"""Money and times laid down ahead, which Meta then keeps by itself: more daily budget for a stretch of time on a campaign, and the hours
an ad runs. A stretch is over when it is over: the daily budget is what it was, with no write.

Meta takes a stretch only on a campaign with a daily budget of its own, of three hours or more, from a quarter of an hour on, not in the past
and not over another one. One that is there cannot be edited: take it away and lay a new one. Times are whole seconds since 1970. What we
were asked wrongly is a ValueError and is not sent; a time of Meta's that cannot be read is Unknown."""

from datetime import datetime

from .graph import MetaError, Unknown

QUARTER, SHORTEST = 900, 3 * 3600
FIELDS = "id,time_start,time_end,budget_value,budget_value_type"


def quarter(at):
    """The first moment from `at` on that a stretch may start or end at."""
    return -(-int(at) // QUARTER) * QUARTER


def listed(meta, campaign):
    """[{id, start, end, add}], the first to start first: `add` is what a day gets on top. A stretch by a share of the budget has add None."""
    rows = meta.all(f"{campaign}/budget_schedules", fields=FIELDS)
    got = []
    for r in rows:
        start, end = _seconds(r.get("time_start")), _seconds(r.get("time_end"))
        if start is None or end is None:
            raise Unknown("Meta 给的时间段缺起止时间，下一轮再读")
        got.append({"id": str(r["id"]), "start": start, "end": end,
                    "add": int(r["budget_value"]) if r.get("budget_value_type") == "ABSOLUTE" else None})
    return sorted(got, key=lambda r: r["start"])


def lay(meta, campaign, start, end, add):
    """`add` whole minor units more a day from `start` to `end`. Its id. No clock is read here: that `start` is not past is the caller's to see."""
    if type(start) is not int or type(end) is not int or start % QUARTER or end % QUARTER or end - start < SHORTEST:
        raise ValueError("a stretch runs from one quarter of an hour to another, three hours or more")
    if type(add) is not int or add <= 0:
        raise ValueError(f"add is whole minor units above zero, not {add!r}")
    got = meta.post(f"{campaign}/budget_schedules", {"time_start": start, "time_end": end, "budget_value": add, "budget_value_type": "ABSOLUTE"})
    return str(got["id"])


def lift(meta, campaign, stretch):
    """Take one stretch of `campaign` away, running or to come. One the campaign does not list is gone already: nothing is deleted."""
    if str(stretch) not in {r["id"] for r in listed(meta, campaign)}:
        return
    try:
        meta.call("DELETE", str(stretch))
    except MetaError as e:
        if not e.gone:
            raise


def ad_hours(meta, ad, start, end):
    """Let an ad run from `start` to `end` only. True when Meta says the same back; False when it took the write and kept something else.
    The write is done once it is sent: neither False nor an error from the reading back takes it back."""
    if type(start) is not int or type(end) is not int or start >= end:
        raise ValueError(f"an ad runs from one whole second since 1970 to a later one, not from {start!r} to {end!r}")
    meta.post(str(ad), {"ad_schedule_start_time": start, "ad_schedule_end_time": end})
    got = meta.get(str(ad), fields="ad_schedule_start_time,ad_schedule_end_time")
    return [_seconds(got.get(k)) for k in ("ad_schedule_start_time", "ad_schedule_end_time")] == [start, end]


def _seconds(at):
    """A moment as Meta gives it, a number or "2026-12-04T09:00:00+0800"; None for none. Without its offset it is no moment."""
    if not at:
        return None
    if str(at).isdigit():
        return int(at)
    try:
        moment = datetime.fromisoformat(str(at))
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise Unknown(f"Meta 给的时间读不懂（{at!r}），下一轮再读")
    return int(moment.timestamp())
