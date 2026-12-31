"""Can the purchases Meta counts be believed (flow 3, R47)? Once a morning: the purchase event's quality, the web events the pixel got on
the last days, and what each campaign spent and counted; the core judges (meta_judge_tracking). While it says broken, the round stops no
ad for its results and the morning check moves no country's money; the console asks the client to look. Nothing is written to Meta."""

from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from ug_meta_api import insights, listing
from ug_meta_api.graph import MetaError

from . import week

KEPT, READ, HELD = 14, 42, 2                        # days of readings kept; days of each campaign given; days a verdict holds
FIELDS = "web{event_name,event_match_quality,event_coverage,dedupe_key_feedback,value_diagnostics}"


def read(r):
    """`r`: a Round, of which only the reading is used. Keeps the verdict in the state, at most once a day."""
    t, today = r.state.setdefault("tracking", {"quality": {}}), r.day.isoformat()
    if t.get("day") == today:
        return
    last, args = (r.day - timedelta(days=1)).isoformat(), {"asOfDate": today, "days": []}
    got, pixel_id = None, r.s.get("pixel_id") or _used(r)
    try:
        got = _quality(r.meta.get("dataset_quality", dataset_id=pixel_id, fields=FIELDS)) if pixel_id else None
        t["quality"] = {d: q for d, q in {**t["quality"], **({last: got} if got else {})}.items() if d >= (r.day - timedelta(days=KEPT)).isoformat()}
    except MetaError:                               # a token that may not read it: not read, never good
        pass
    judged = bool(got)                              # yesterday's quality was read; older readings alone never make it trusted
    if t["quality"]:
        args["quality"] = [{"date": d, **q} for d, q in sorted(t["quality"].items())]
    if pixel := pixel_id and _pixel(r, pixel_id):
        args["pixelDays"] = [{"date": d, "events": n} for d, n in sorted(pixel.items())]
    unread = []                                     # a campaign Meta would not give is missing, not zero: it gives no day
    for whose in [rec["id"] for rec in r.state["campaigns"].values()] if r.s["started"] else [r.meta.account]:          # before the start: the client's own ads, the account as one
        try:
            got = insights.by_day(r.meta, whose, r.day - timedelta(days=READ), r.day - timedelta(days=1), r.cur)
        except MetaError:
            unread.append(whose)
            continue
        for d, x in got.items():
            args["days"].append({"date": d, "campaignId": whose, "spend": week.cash(x["spend"], r.cur), "checkouts": x["checkout"], "purchases": x["orders"]})
    v, held = week.core("meta_judge_tracking", args), broken(r.state, r.day)
    reasons = [x["code"] for x in v["reasons"]]
    state = "doubtful" if v["state"] == "trusted" and (unread or not judged) else v["state"]     # evidence not read (R47)
    if held and state == "doubtful":           # not read well enough to say it mended: the broken verdict holds its days
        t.update(day=today, latest=reasons, unread=unread)
    else:
        t.update(day=today, state=state, reasons=reasons, latest=reasons, unread=unread, **({"since": today} if state == "broken" else {}))


def broken(state, day):
    """Does a broken verdict of the last HELD days hold? Only a trusted one, or its days running out, ends it."""
    t = state.get("tracking") or {}
    return t.get("state") == "broken" and (day - date.fromisoformat(t.get("since", t["day"]))).days < HELD


def _used(r):
    """The pixel most of the account's running ad sets count by, for a client who has not named one yet. None: none does, or Meta would not say."""
    try:
        rows = listing.ad_sets(r.meta, fields="id,status,promoted_object")
    except MetaError:
        return None
    seen = Counter(p for x in rows if x.get("status") == "ACTIVE" and (p := (x.get("promoted_object") or {}).get("pixel_id")))
    return min(seen, key=lambda p: (-seen[p], p)) if seen else None


def _number(v):
    """A number, or an object with one ({"composite_score": …}, {"percentage": …}); None when there is none."""
    if isinstance(v, dict):
        v = next((x for k, x in v.items() if k in ("composite_score", "percentage")), None)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _quality(got):
    """The purchase event's reading as the core takes it; a measure Meta did not give is left out, and no purchase event is no reading."""
    e = next((e for e in got.get("web") or [] if str(e.get("event_name", "")).lower() == "purchase"), None)
    if e is None:
        return None
    keys = e.get("dedupe_key_feedback")
    dedupe = [n for k in (keys if isinstance(keys, list) else [keys] if keys else []) for n in ([_number(k)] if not isinstance(k, dict) else [_number(x) for x in k.values()]) if n is not None]
    out = {"matchQuality": _number(e.get("event_match_quality")), "coverage": _number(e.get("event_coverage")), "dedupe": max(dedupe) if dedupe else None,
           "valueIssues": len(e["value_diagnostics"]) if isinstance(e.get("value_diagnostics"), list) else None}
    return {k: v for k, v in out.items() if v is not None}


def _pixel(r, pixel_id):
    """{day of the account: web events the pixel got} for the last few days; None when Meta would not say."""
    zone, since = ZoneInfo(r.s["zone"]), datetime.combine(r.day - timedelta(days=4), datetime.min.time())
    start, end = since.replace(tzinfo=zone), datetime.combine(r.day, datetime.min.time()).replace(tzinfo=zone)
    try:
        rows = r.meta.all(f"{pixel_id}/stats", aggregation="event", start_time=int(start.timestamp()), end_time=int(end.timestamp()))
    except MetaError:
        return None
    out = {(start.date() + timedelta(days=i)).isoformat(): 0 for i in range((end - start).days)}
    for b in rows:
        d = datetime.strptime(b["start_time"], "%Y-%m-%dT%H:%M:%S%z").astimezone(zone).date().isoformat()
        if d in out:
            out[d] += sum(int(x.get("count") or 0) for x in b.get("data") or [])
    return out if rows else None
