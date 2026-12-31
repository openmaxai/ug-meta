"""What ads spent and brought, as Meta's insights tell it. Only reads. Amounts are whole minor units of the account's currency.

`window` is what a result is counted by, in Meta's words for it: by default a sale within a day of the click."""

import json
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .graph import MetaError, OutOfTime, Unknown

WHOLE = {"CLP", "COP", "CRC", "HUF", "ISK", "IDR", "JPY", "KRW", "PYG", "TWD", "VND"}       # Meta counts these in whole units
# The names Meta gives one event, the first that is there wins.
EVENTS = {
    "purchase": ("purchase", "omni_purchase", "offsite_conversion.fb_pixel_purchase", "onsite_web_purchase", "onsite_web_app_purchase",
                 "onsite_conversion.purchase", "app_custom_event.fb_mobile_purchase"),
    "cart": ("add_to_cart", "omni_add_to_cart", "offsite_conversion.fb_pixel_add_to_cart", "onsite_web_add_to_cart",
             "onsite_web_app_add_to_cart", "app_custom_event.fb_mobile_add_to_cart"),
    "checkout": ("initiate_checkout", "omni_initiated_checkout", "offsite_conversion.fb_pixel_initiate_checkout",
                 "onsite_web_initiate_checkout", "app_custom_event.fb_mobile_initiated_checkout"),
    # "lead" is every lead, on Facebook and off it; the others are parts of it, so they are never added up.
    "lead": ("lead", "onsite_conversion.lead_grouped", "leadgen_grouped", "offsite_conversion.fb_pixel_lead"),
    "view3s": ("video_view",),
    "landing": ("landing_page_view", "omni_landing_page_view"),
}
CLICK = "1d_click"
BROUGHT = ("spend", "cart", "checkout", "orders", "sales", "leads")
FIELDS = ("ad_id,ad_name,adset_id,adset_name,campaign_id,spend,impressions,clicks,inline_link_clicks,actions,action_values,"
          "video_play_actions,video_p100_watched_actions,account_currency")
# Meta lists an archived ad only when asked for by name of its state, and a deleted one nowhere.
LISTED = ("ACTIVE", "PAUSED", "ADSET_PAUSED", "CAMPAIGN_PAUSED", "ARCHIVED", "PENDING_REVIEW", "DISAPPROVED", "PREAPPROVED", "PENDING_BILLING_INFO",
          "IN_PROCESS", "WITH_ISSUES")

SETTLED = 1             # days a sale may come after the click
HOUR = "hourly_stats_aggregated_by_advertiser_time_zone"
SWITCHED = {"update_campaign_run_status": "campaign", "update_ad_set_run_status": "ad_set", "update_ad_run_status": "ad"}


def minor(amount, currency):
    """An amount as Meta gives it ("1200.50") in the currency's smallest unit."""
    try:
        d = Decimal(str(amount).replace(",", "").strip())
        if not d.is_finite() or d < 0:
            raise InvalidOperation
    except InvalidOperation:
        raise Unknown(f"Meta 给的金额读不懂（{amount!r}），下一轮再读") from None
    return int((d * (1 if currency in WHOLE else 100)).to_integral_value(ROUND_HALF_UP))


def events(actions, window=CLICK):
    """{event: the one value that counts} of an `actions` or `action_values` list. Video views are not counted by a window."""
    got = {a.get("action_type"): a for a in actions or []}
    return {e: _number(next(got[n] for n in names if n in got).get("value" if e == "view3s" else window)) for e, names in EVENTS.items() if any(n in got for n in names)}


def _number(v):
    """A count or a value as Meta gives it; nothing is 0."""
    try:
        if (d := Decimal(str(v or 0))).is_finite():
            return d
    except InvalidOperation:
        pass
    raise Unknown(f"Meta 给的成绩读不懂（{v!r}），下一轮再读")


def _rows(meta, path, since, until, window, **params):
    return meta.all(path + "/insights", time_range={"since": since.isoformat(), "until": until.isoformat()},
                    action_attribution_windows=[window], **params)


def _brought(row, currency, window):
    """What a row spent, and what that brought: the steps before an order, the orders, and what was sold."""
    acts = events(row.get("actions"), window)
    return {"spend": minor(row.get("spend") or 0, currency), "cart": int(acts.get("cart", 0)), "checkout": int(acts.get("checkout", 0)),
            "orders": int(acts.get("purchase", 0)), "sales": minor(events(row.get("action_values"), window).get("purchase", 0), currency),
            "leads": int(acts.get("lead", 0))}


def ads(meta, campaigns, since, until, window=CLICK, *, frequency=False):
    """One row per ad and day of these campaigns; an ad with no row spent nothing. None is every ad of the account, which is many rows: a
    caller that has no campaign yet passes an empty list, never None.
    With `frequency`, a row also has "frequency" (times a person saw the ad that day, a Decimal or None; days cannot be added up) and
    "link_clicks" (0 when Meta gives none; "clicks" then falls back to clicks of every kind)."""
    def count(v):
        return None if v in (None, "") else int(_number(v))

    def views(actions):
        n = events(actions).get("view3s")
        return None if n is None else int(n)

    out = []
    if campaigns is None:
        only = {"field": "ad.effective_status", "operator": "IN", "value": list(LISTED)}
    else:
        only = {"field": "campaign.id", "operator": "IN", "value": sorted(campaigns)}
    for r in _rows(meta, meta.account, since, until, window, level="ad", time_increment=1, fields=FIELDS + (",frequency" if frequency else ""),
                   filtering=[only]) if campaigns is None or campaigns else []:
        cur = r["account_currency"]
        out.append({"ad": str(r["ad_id"]), "ad_name": r.get("ad_name") or "", "set": str(r["adset_id"]), "set_name": r.get("adset_name") or "",
                    "campaign": str(r["campaign_id"]), "day": r["date_start"], "currency": cur,
                    "impressions": count(r.get("impressions")), "clicks": count(r.get("inline_link_clicks") or r.get("clicks")),
                    "plays": views(r.get("video_play_actions")), "plays_3s": views(r.get("actions")),
                    "plays_complete": views(r.get("video_p100_watched_actions")), **_brought(r, cur, window)})
        if frequency:
            seen = r.get("frequency")
            out[-1].update(frequency=None if seen in (None, "") else _number(seen), link_clicks=count(r.get("inline_link_clicks")) or 0)
    return out


def ad_weeks(meta, campaigns, since, until, window=CLICK):
    """{ad: [{"start", "impressions", "link_clicks", "frequency"}]} of these campaigns, week by week from `since`, the oldest first. A person
    who saw an ad on two days counts once in a week's frequency, so it cannot be had from the rows of days. A week cut short by `until` is
    left out, and so is a week Meta gives no frequency for. `window` is there as in the other reads; these numbers do not depend on it."""
    out = {}
    for r in _rows(meta, meta.account, since, until, window, level="ad", time_increment=7, limit=500, fields="ad_id,impressions,inline_link_clicks,frequency",
                   filtering=[{"field": "campaign.id", "operator": "IN", "value": sorted(campaigns)}]) if campaigns else []:
        start = date.fromisoformat(r["date_start"])
        if start + timedelta(days=6) <= until and r.get("frequency") not in (None, ""):
            out.setdefault(str(r["ad_id"]), []).append({"start": r["date_start"], "impressions": int(_number(r.get("impressions") or 0)),
                                                        "link_clicks": int(_number(r.get("inline_link_clicks") or 0)), "frequency": _number(r["frequency"])})
    return {ad: sorted(weeks, key=lambda x: x["start"]) for ad, weeks in out.items()}


def lead_days(meta, since, until, currency, window=CLICK):
    """One row per ad and day of the account with what it spent and its leads, whoever made the ad: the rows exports.results gives of a file.
    A file's numbers are counted by each ad set's own attribution setting, these by `window`."""
    return [{"day": r["date_start"], "until": r["date_start"], "campaign_id": str(r["campaign_id"]), "adset_id": str(r.get("adset_id") or ""),
             "ad_id": str(r["ad_id"]), "ad_name": r.get("ad_name") or "", "spend": minor(r.get("spend") or 0, currency), "currency": currency,
             "leads": int(events(r.get("actions"), window).get("lead", 0))}
            for r in _rows(meta, meta.account, since, until, window, level="ad", time_increment=1, limit=500,
                           fields="ad_id,ad_name,adset_id,campaign_id,spend,actions",
                           filtering=[{"field": "ad.effective_status", "operator": "IN", "value": list(LISTED)}])]


def spent(meta, campaign, since, until, currency, window=CLICK):
    """What the campaign spent in all. Asked of the campaign itself: the list by ad leaves out ads that were deleted or archived."""
    rows = _rows(meta, campaign, since, until, window, fields="spend")
    if len(rows) > 1:
        raise Unknown("Meta 给的累计花费不止一行，下一轮再读")
    return minor(rows[0].get("spend") or 0, currency) if rows else 0


def spent_before(meta, campaign, born, day, currency, window=CLICK):
    """What the campaign, made on `born`, spent up to the last day of the month before `day`'s. Meta answers for 36 months back."""
    end = day.replace(day=1) - timedelta(days=1)
    return 0 if born > end else spent(meta, campaign, max(born, end - timedelta(days=36 * 30)), end, currency, window)


def totals(meta, campaign, since, until, currency, window=CLICK):
    """What the campaign spent and brought in these days, asked of the campaign itself as in `spent`."""
    rows = _rows(meta, campaign, since, until, window, fields="spend,actions,action_values")
    if len(rows) > 1:
        raise Unknown("Meta 给的累计成绩不止一行，下一轮再读")
    return _brought(rows[0] if rows else {}, currency, window)


def by_day(meta, campaign, since, until, currency, window=CLICK):
    """{day: what the campaign spent and brought}, asked of the campaign itself as in `spent`. A day that is not there spent nothing."""
    out = {}
    for r in _rows(meta, campaign, since, until, window, time_increment=1, fields="spend,actions,action_values"):
        if r["date_start"] in out:
            raise Unknown("Meta 给同一天的花费不止一行，下一轮再读")
        out[r["date_start"]] = _brought(r, currency, window)
    return out


def by_hour(meta, campaign, since, until, currency, window=CLICK, *, steps=False):
    """{day: {hour 0-23: what the campaign spent in it}}, days and hours in the ad account's time zone. An hour that is not there spent
    nothing. Meta keeps hours for 13 months. An hour is the spend, an int; with `steps` it is a dict {spend, clicks, views, cart, checkout,
    orders}: the way from a link click over the landing page to an order. Results are counted by `window`, and the last day may still gain some."""
    out = {}
    fields = "spend,inline_link_clicks,actions" if steps else "spend"
    for r in _rows(meta, campaign, since, until, window, time_increment=1, breakdowns=HOUR, fields=fields):
        hour = str(r.get(HOUR) or "")[:3]          # "17:00:00 - 17:59:59"
        if not (hour[:2].isdigit() and hour[2:] == ":" and int(hour[:2]) < 24):
            raise Unknown(f"Meta 给的小时读不懂（{r.get(HOUR)!r}），下一轮再读")
        hours = out.setdefault(r["date_start"], {})
        if int(hour[:2]) in hours:
            raise Unknown("Meta 给同一个小时的花费不止一行，下一轮再读")
        spend = minor(r.get("spend") or 0, currency)
        if steps:
            acts = events(r.get("actions"), window)
            spend = {"spend": spend, "clicks": int(_number(r.get("inline_link_clicks"))), "views": int(acts.get("landing", 0)),
                     "cart": int(acts.get("cart", 0)), "checkout": int(acts.get("checkout", 0)), "orders": int(acts.get("purchase", 0))}
        hours[int(hour[:2])] = spend
    return out


def by_ad(meta, since, until, currency, window=CLICK):
    """What each ad of the account brought in each country over these days together, whoever made it; an ad that spent nothing is left out.
    Ask for a month or so at a time: a year in one question is more than Meta answers."""
    got = []
    for r in _rows(meta, meta.account, since, until, window, level="ad", breakdowns="country", limit=500,
                   fields="ad_id,ad_name,adset_id,adset_name,campaign_id,campaign_name,spend,actions,action_values",
                   filtering=[{"field": "ad.effective_status", "operator": "IN", "value": list(LISTED)}]):
        if (brought := _brought(r, currency, window))["spend"]:
            got.append({"ad": str(r["ad_id"]), "country": r.get("country") or "?", "ad_name": r.get("ad_name") or "", "set_name": r.get("adset_name") or "",
                        "adset": str(r.get("adset_id") or ""), "campaign": str(r["campaign_id"]), "campaign_name": r.get("campaign_name") or "",
                        **brought})
    return got


def by_text(meta, kind, since, until, currency, window=CLICK):
    """What each body or title (`kind`: "body" or "title") of each ad of the account brought over these days together, whoever made the ad; one
    that spent nothing is left out. How an ad's money is shared out over its texts is Meta's doing: a reading, not a fair test."""
    got = []
    for r in _rows(meta, meta.account, since, until, window, level="ad", breakdowns=kind + "_asset", limit=200,
                   fields="ad_id,campaign_id,spend,actions,action_values", filtering=[{"field": "ad.effective_status", "operator": "IN", "value": list(LISTED)}]):
        if (brought := _brought(r, currency, window))["spend"] and (text := (r.get(kind + "_asset") or {}).get("text")):
            got.append({"ad": str(r["ad_id"]), "campaign": str(r["campaign_id"]), "text": text, **brought})
    return got


def texts(meta, kind, since, until, currency, alone, whole, window=CLICK):
    """by_text, and the ads Meta does not tell apart because they carry one text only: `alone` {ad: that text}, `whole` the rows by ad
    (by_ad) of the same days."""
    got = by_text(meta, kind, since, until, currency, window)
    told = {r["ad"] for r in got}
    return got + [{"text": alone[r["ad"]], **{k: r[k] for k in ("ad", "campaign", *BROUGHT)}} for r in whole if r["ad"] in alone and r["ad"] not in told]


def history(meta, since, until, currency, window=CLICK):
    """{country: {day: what the whole account spent and brought there}}, whoever made the ads. Only days with spend."""
    out = {}
    for r in _rows(meta, meta.account, since, until, window, level="account", breakdowns="country", time_increment=1, limit=500,
                   fields="spend,actions,action_values"):
        days = out.setdefault(r["country"], {})
        if r["date_start"] in days:
            raise Unknown("Meta 给同一天的花费不止一行，下一轮再读")
        if (brought := _brought(r, currency, window))["spend"]:
            days[r["date_start"]] = brought
    return out


# One event under the names of one family: a set of reads takes all its steps from one, so that no step counts what another leaves out
# (Meta's `omni_add_to_cart` also counts carts inside its own apps, `add_to_cart` does not). The first a purchase is told in wins.
STEPS = ("cart", "checkout", "orders")
FAMILIES = (("add_to_cart", "initiate_checkout", "purchase"), ("omni_add_to_cart", "omni_initiated_checkout", "omni_purchase"),
            ("offsite_conversion.fb_pixel_add_to_cart", "offsite_conversion.fb_pixel_initiate_checkout", "offsite_conversion.fb_pixel_purchase"))
SPLIT = {"account": {}, "country": {"breakdowns": "country"}, "segment": {"breakdowns": "user_segment_key"}}


def _told(rows):
    """The names of every event these rows report."""
    return {a.get("action_type") for r in rows for a in r.get("actions") or ()}


def _family(told):
    return next((f for f in FAMILIES if f[-1] in told), next((f for f in FAMILIES if told & set(f)), FAMILIES[0]))


def spans(meta, asks, currency, window=CLICK, *, may_fail=()):
    """{name: [row]} of `asks`, {name: (split, since, until)}: each span asked for as one, so `reach` counts a person once in it. `split` is
    "account", "country", "segment" (how well people know the brand, in Meta's words) or "ad" (every ad, the archived and deleted too).

    A row is {"key", "spend", "impressions", "reach", "clicks", "cart", "checkout", "orders", "sales"}: `key` is the country, the segment or
    the ad's number, "" for the account; `clicks` are those on the link. All reads of one call take their events from one family of names. An
    event that no row of the call has is None everywhere: not reported, which is not 0. `sales` is None too where orders came without a value.
    The answer of a name in `may_fail` is None when Meta will not split it so (error 100)."""
    got = {}
    for name, (split, since, until) in asks.items():
        how = SPLIT[split] if split != "ad" else {"filtering": [{"field": "ad.effective_status", "operator": "IN", "value": [*LISTED, "DELETED"]}]}
        try:
            got[name] = _rows(meta, meta.account, since, until, window, level="ad" if split == "ad" else "account", limit=500, **how,
                              fields=("ad_id," if split == "ad" else "") + "spend,impressions,reach,inline_link_clicks,actions,action_values")
        except MetaError as e:
            if name not in may_fail or e.fatal or e.throttled or e.code != 100:
                raise
            got[name] = None
        key = {"ad": "ad_id", "account": "", **{k: v["breakdowns"] for k, v in SPLIT.items() if v}}[split]
        if len({str(r.get(key)) for r in got[name] or ()}) != len(got[name] or ()):
            raise Unknown("Meta 给同一段时间的成绩不止一行，下一轮再读")
        got[name] = got[name] and [(str(r.get(key) or ""), r) for r in got[name]]
    told = _told(r for rows in got.values() for _, r in rows or ())
    names = _family(told)

    def row(key, r):
        acts, values = ({a.get("action_type"): a.get(window) for a in r.get(k) or ()} for k in ("actions", "action_values"))
        n = {step: int(_number(acts.get(name))) if name in told else None for step, name in zip(STEPS, names)}
        sales = None if n["orders"] is None or (n["orders"] and values.get(names[-1]) is None) else minor(values.get(names[-1]) or 0, currency)
        return {"key": key, "spend": minor(r.get("spend") or 0, currency), "impressions": int(_number(r.get("impressions"))),
                "reach": None if r.get("reach") in (None, "") else int(_number(r["reach"])), "clicks": int(_number(r.get("inline_link_clicks"))), **n, "sales": sales}
    return {name: rows if rows is None else [row(*x) for x in rows] for name, rows in got.items()}


OWN = "own"             # the window each ad set is set to in Meta: what Ads Manager shows
LEVEL = {"account": (), "campaign": ("campaign",), "set": ("campaign", "adset"), "ad": ("campaign", "adset", "ad")}
EVERY = {"campaign": ["ACTIVE", "PAUSED", "ARCHIVED", "DELETED", "IN_PROCESS", "WITH_ISSUES"],
         "adset": ["ACTIVE", "PAUSED", "CAMPAIGN_PAUSED", "ARCHIVED", "DELETED", "IN_PROCESS", "WITH_ISSUES"], "ad": [*LISTED, "DELETED"]}
CUT = {"country": ("country",), "segment": ("user_segment_key",), "age": ("age",), "place": ("publisher_platform", "platform_position")}
EACH = {"day": 1, "week": 7, "month": "monthly"}


def counted(meta, level, since, until, currency, windows, *, each=None, cut=None, family=None):
    """What the account's things did in these days, with the results counted by several windows side by side: one row per thing of `level`
    ("account", "campaign", "set" or "ad", the archived and deleted too), per `each` ("day", "week" from `since`, "month", or None for the
    days together) and per `cut` ("country", "segment", "age", "place", or None). What spent and showed nothing has no row.

    A row is {"start", "until", "campaign", "set", "ad" (as far as `level` goes, each with its "_name"), "cut", "spend", "impressions", "reach",
    "clicks", "family", "by": {window: {"landing", "cart", "checkout", "orders", "sales"}}}. `clicks` are those on the link. `reach` counts a
    person once in the row, so rows cannot be added up; a week or month cut short by `since` or `until` is there, and its days tell.
    `windows` are Meta's words ("7d_click", "1d_click") or OWN, the window each ad set is set to: change that setting and the months
    before and after cannot be compared.
    The events before an order take their names from one family, as in `spans`: the one this read has, or `family`, which a caller that sets
    several reads side by side takes from the first of them. An event no row has under its name is None in all of them: not reported, which is
    not 0. `sales` is None too where orders came without a value. Ask for a month or so of ads or ad sets at a time: more rows than that Meta
    refuses (100/1487534). With a `cut`, Meta gives no reach for days more than 13 months back: None."""
    if not windows or level not in LEVEL or each not in (None, *EACH) or cut not in (None, *CUT) or family not in (None, *(f[-1] for f in FAMILIES)):
        raise ValueError(f"level={level!r} each={each!r} cut={cut!r} windows={windows!r} family={family!r}")
    things, more = LEVEL[level], {}
    if things:
        more["filtering"] = [{"field": things[-1] + ".effective_status", "operator": "IN", "value": EVERY[things[-1]]}]
    if each:
        more["time_increment"] = EACH[each]
    if cut:
        more["breakdowns"] = ",".join(CUT[cut])
    if told := [w for w in windows if w != OWN]:
        more["action_attribution_windows"] = told
    rows = meta.all(meta.account + "/insights", time_range={"since": since.isoformat(), "until": until.isoformat()}, limit=500,
                    level="adset" if level == "set" else level, **more,
                    fields=",".join([*(f"{t}_{x}" for t in things for x in ("id", "name")),
                                     "spend,impressions,reach,inline_link_clicks,actions,action_values"]))
    told = _told(rows)
    names = next((f for f in FAMILIES if f[-1] == family), None) or _family(told)
    names_of = {**{e: (n,) for e, n in zip(STEPS, names)}, "landing": EVENTS["landing"]}        # a page view goes by either name, and rows of one read may differ
    out, seen = [], set()
    for r in rows:
        acts, values = ({a.get("action_type"): a for a in r.get(k) or ()} for k in ("actions", "action_values"))
        steps, by = {e: next((n for n in ns if n in acts), None) for e, ns in names_of.items()}, {}
        for w in windows:
            key = "value" if w == OWN else w
            n = {e: int(_number(acts.get(steps[e], {}).get(key))) if told & set(names_of[e]) else None for e in ("landing", *STEPS)}
            sold = values.get(names[-1], {}).get(key)
            by[w] = {**n, "sales": None if n["orders"] is None or (n["orders"] and sold is None) else minor(sold or 0, currency)}
        row = {"start": r["date_start"], "until": r["date_stop"]}
        for t in things:
            name = "set" if t == "adset" else t
            row[name], row[name + "_name"] = str(r[t + "_id"]), r.get(t + "_name") or ""
        if cut:
            row["cut"] = " ".join(str(r.get(k) or "?") for k in CUT[cut])
        if (one := (row["start"], row.get(level), row.get("cut"))) in seen:
            raise Unknown("Meta 给同一段时间的成绩不止一行，下一轮再读")
        seen.add(one)
        out.append({**row, "spend": minor(r.get("spend") or 0, currency), "impressions": int(_number(r.get("impressions"))),
                    "reach": None if r.get("reach") in (None, "") else int(_number(r["reach"])),
                    "clicks": int(_number(r.get("inline_link_clicks"))), "family": names[-1], "by": by})
    return out


def cap_spent(meta, campaigns, currency, window=CLICK):
    """{campaign: what it spent since it began}, to hold against its spending cap; one that never spent is 0. Meta answers for 37 months back."""
    rows = meta.all(meta.account + "/insights", level="campaign", date_preset="maximum", fields="campaign_id,spend", action_attribution_windows=[window],
                    filtering=[{"field": "campaign.id", "operator": "IN", "value": sorted(campaigns)}]) if campaigns else []
    return {**dict.fromkeys(campaigns, 0), **{str(r["campaign_id"]): minor(r.get("spend") or 0, currency) for r in rows}}


def month_start(last, back=0):
    """The first day of the month `back` months before that of `last`."""
    years, month = divmod(last.year * 12 + last.month - 1 - back, 12)
    return date(years, month + 1, 1)


def months(meta, kept, last, today, currency, longest, save):
    """({"YYYY-MM": {"read", "ads" as by_ad, "days" as history}} of the months right before that of `last`, without a gap, newest first; why it
    stopped short). Each month is asked of Meta once; `kept` is what `save` was given the last time, and what was read stays, whatever fails
    later. A day adds at most three, the nearest first: ranges of up to 3 months on the first, then 6, 9 and so on to `longest`, however often
    it is run that day."""
    try:
        got = {k: v for k, v in kept.items() if {"read", "ads", "days"} <= set(v) and all("cart" in r for r in v["ads"])}          # a month kept before carts were is read again
    except (TypeError, AttributeError):
        got = {}
    wanted = [month_start(last, n) for n in range(1, longest)]
    got = {f"{d:%Y-%m}": got[f"{d:%Y-%m}"] for d in wanted if f"{d:%Y-%m}" in got}
    before = {k for k, v in got.items() if v["read"] < today.isoformat()}           # how far the days before this one got
    have = next((i for i, d in enumerate(wanted) if f"{d:%Y-%m}" not in before), len(wanted))
    why = ""
    for i, first in enumerate(wanted[:min(len(wanted), (have + 1) // 3 * 3 + 2)]):
        key, end = f"{first:%Y-%m}", month_start(last, i) - timedelta(days=1)
        if key in got and got[key]["read"] > (end + timedelta(days=SETTLED)).isoformat():          # else read before its last sales were in
            continue
        try:
            got[key] = {"read": today.isoformat(), "ads": by_ad(meta, first, end, currency), "days": history(meta, first, end, currency)}
        except (MetaError, Unknown, OutOfTime) as e:
            why = getattr(e, "text", None) or str(e)
            break
        save(got)
    run = {}
    for d in wanted:
        if (key := f"{d:%Y-%m}") not in got:
            break
        run[key] = got[key]
    return run, why


def happened(meta, day, event, window=CLICK):
    """Was `event` (a name of EVENTS) counted anywhere in the account from 7 days before `day` to `day`?"""
    return any(events(r.get("actions"), window).get(event) for r in _rows(meta, meta.account, day - timedelta(days=7), day, window, fields="actions"))


def _moment(at):
    return datetime.strptime(at, "%Y-%m-%dT%H:%M:%S%z")


def switches(meta, since, until):
    """{number of a campaign, ad set or ad: {"at", "by", "kind", "name", "extra"}}: the last time it was switched in these days, from the
    account's activity log. `kind` is "campaign", "ad_set" or "ad"; `by` is the name the log gives; `extra` is Meta's extra_data as a dict,
    {} when it is none; `at` carries the offset Meta wrote, which need not be the account's. One that is not there was not switched in these days. Meta does not say how `until` counts, so one day more is
    asked for, and a switch just after `until` may be in."""
    got = {}
    for r in meta.all(meta.account + "/activities", since=since.isoformat(), until=(until + timedelta(days=1)).isoformat(), limit=500,
                      fields="event_time,actor_name,event_type,object_id,object_name,extra_data"):
        kind, thing = SWITCHED.get(r.get("event_type")), str(r.get("object_id"))
        if not kind or (thing in got and _moment(got[thing]["at"]) >= _moment(r["event_time"])):
            continue
        try:
            extra = json.loads(r.get("extra_data") or "{}")
        except ValueError:
            extra = {}
        got[thing] = {"at": r["event_time"], "by": r.get("actor_name") or "", "kind": kind, "name": r.get("object_name") or "",
                      "extra": extra if isinstance(extra, dict) else {}}
    return got


def together(*reads, sums):
    """Rows of spans that do not overlap (as `by_ad` gives them), added up for each ad and country in the keys of `sums`. The first read
    given, the newest, says what things are called."""
    got = {}
    for rows in reads:
        for r in rows:
            if had := got.get((r["ad"], r["country"])):
                for k in sums:
                    had[k] += r[k]
            else:
                got[r["ad"], r["country"]] = dict(r)
    return list(got.values())
