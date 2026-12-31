"""What was changed in an ad account and by which account, from Meta's activity log. Only reads."""

import json
from datetime import datetime, timedelta, timezone

from .graph import Unknown

FIELDS = "event_time,event_type,actor_id,object_id,extra_data"
MADE = {"create_campaign_group": "campaign", "create_ad_set": "adset", "create_ad": "ad"}
SWITCHED = {"update_campaign_run_status": "campaign", "update_ad_set_run_status": "adset", "update_ad_run_status": "ad"}
AMOUNTS = {"update_campaign_budget": ("campaign", "daily_budget"), "update_ad_set_budget": ("adset", "daily_budget"),
           "update_campaign_group_spend_cap": ("campaign", "cap")}
EDITED = {"update_ad_creative": "ad", "edit_and_update_ad_creative": "ad", "update_ad_targets_spec": "ad", "update_ad_set_target_spec": "adset"}
WISHED = "update_ad_run_status_to_be_set_after_review"          # what somebody wants the ad to be once Meta has looked at it
REFUSED = "ad_review_declined"
# The states an object comes to rest in; every other one ("Pending Process", "Pending Review") is on the way to one of these.
RESTS = {"Active": "on", "Inactive": "off", "Deleted": "deleted", "Archived": "deleted", "Disapproved": "rejected"}
META = "0"                      # the actor Meta writes for itself
NO_CAP = 10 ** 14               # Meta writes "no limit" as an amount nobody has


def changes(meta, start, end):
    """[{"at", "by", "kind", "id", "what"}] of the campaigns, ad sets and ads from `start` to `end` (datetimes with a zone), the oldest first.
    `kind`: "campaign", "adset" or "ad". `what`: "made", "on", "off", "deleted", "rejected", "edited" (what an ad shows, or whom it is shown
    to), "daily_budget" or "cap", these two with "from" and "to" in the currency's smallest unit, None for none. `by` is the number of the
    account that did it, "" for Meta itself: compare it with `meta.get("me", fields="id")`. `at` carries the offset Meta wrote.

    A new budget or a review makes Meta write a row of states in between; only where an object came to rest somewhere else is told, once, and
    when Meta ends a switch or a review an account began, it is told of that account; what Meta switches of itself is told of nobody. A budget for a whole life, names, bids and the
    account's own spending limit are not told."""
    first, last = (t.astimezone(timezone.utc).date() for t in (start, end))
    rows = meta.all(meta.account + "/activities", since=(first - timedelta(days=1)).isoformat(), until=(last + timedelta(days=2)).isoformat(),
                    limit=500, fields=FIELDS)
    # Meta gives the newest first, within one second too: turned round, a sort by the time keeps that order.
    rows = sorted(reversed(rows), key=lambda r: _moment(r["event_time"]))
    rest = {str(r["object_id"]): "off" for r in rows if r.get("event_type") in MADE}          # a new thing starts off
    asked, out = {}, []
    for r in rows:
        kind, thing, by = r.get("event_type"), str(r.get("object_id")), str(r.get("actor_id") or "")
        by, extra = "" if by == META else by, _extra(r)
        one = {"at": r["event_time"], "by": by, "id": thing}
        if kind in MADE:
            out.append({**one, "kind": MADE[kind], "what": "made"})
        elif kind in EDITED:
            out.append({**one, "kind": EDITED[kind], "what": "edited"})
        elif kind in AMOUNTS:
            level, what = AMOUNTS[kind]
            if what == "cap" or _daily(extra):
                was, now = _amount(extra.get("old_value"), "old_value"), _amount(extra.get("new_value"), "new_value")
                if was != now:
                    out.append({**one, "kind": level, "what": what, "from": was, "to": now})
        elif kind == WISHED:
            asked[thing] = by or asked.get(thing, "")
        elif kind in SWITCHED or kind == REFUSED:
            asked[thing] = by or asked.get(thing, "")
            had = RESTS.get(extra.get("old_value")) or rest.get(thing)
            new = "rejected" if kind == REFUSED else RESTS.get(extra.get("new_value"))
            rest[thing] = new or had
            if new and new != had:
                out.append({**one, "by": "" if new == "rejected" else asked[thing], "kind": SWITCHED.get(kind, "ad"), "what": new})
            if new:
                del asked[thing]          # it came to rest: what is switched next is somebody else's doing, or Meta's own
    return [x for x in out if start <= _moment(x["at"]) <= end]


def _moment(at):
    return datetime.strptime(at, "%Y-%m-%dT%H:%M:%S%z")


def _extra(row):
    try:
        got = json.loads(row.get("extra_data") or "{}")
    except ValueError:
        got = {}
    return got if isinstance(got, dict) else {}


def _daily(extra):
    """Is the new budget one by the day ("Per day")? Words nobody knows are taken for that: a change left out is worse than one told wrongly."""
    now = extra.get("new_value")
    return not isinstance(now, dict) or "lifetime" not in str(now.get("additional_value")).lower()


def _amount(v, key):
    v = v.get(key) if isinstance(v, dict) else v
    if v in (None, ""):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise Unknown(f"Meta 的改动记录里金额读不懂（{v!r}），下一轮再读") from None
    return n if 0 < n < NO_CAP else None
