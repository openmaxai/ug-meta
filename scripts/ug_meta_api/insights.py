"""What ads spent and brought, as Meta's insights tell it. Only reads. Amounts are whole minor units of the account's currency.

`window` is what a result is counted by, in Meta's words for it: by default a sale within a day of the click."""

from datetime import date, timedelta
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
}
CLICK = "1d_click"
BROUGHT = ("spend", "cart", "checkout", "orders", "sales", "leads")
FIELDS = ("ad_id,ad_name,adset_id,adset_name,campaign_id,spend,impressions,clicks,inline_link_clicks,actions,action_values,"
          "video_play_actions,video_p100_watched_actions,account_currency")
# Meta lists an archived ad only when asked for by name of its state, and a deleted one nowhere.
LISTED = ("ACTIVE", "PAUSED", "ADSET_PAUSED", "CAMPAIGN_PAUSED", "ARCHIVED", "PENDING_REVIEW", "DISAPPROVED", "PREAPPROVED", "PENDING_BILLING_INFO",
          "IN_PROCESS", "WITH_ISSUES")

SETTLED = 1             # days a sale may come after the click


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


def ads(meta, campaigns, since, until, window=CLICK):
    """One row per ad and day of these campaigns. An ad with no row spent nothing."""
    def count(v):
        return None if v in (None, "") else int(_number(v))

    def views(actions):
        n = events(actions).get("view3s")
        return None if n is None else int(n)

    out = []
    for r in _rows(meta, meta.account, since, until, window, level="ad", time_increment=1, fields=FIELDS,
                   filtering=[{"field": "campaign.id", "operator": "IN", "value": sorted(campaigns)}]) if campaigns else []:
        cur = r["account_currency"]
        out.append({"ad": str(r["ad_id"]), "ad_name": r.get("ad_name") or "", "set": str(r["adset_id"]), "set_name": r.get("adset_name") or "",
                    "campaign": str(r["campaign_id"]), "day": r["date_start"], "currency": cur,
                    "impressions": count(r.get("impressions")), "clicks": count(r.get("inline_link_clicks") or r.get("clicks")),
                    "plays": views(r.get("video_play_actions")), "plays_3s": views(r.get("actions")),
                    "plays_complete": views(r.get("video_p100_watched_actions")), **_brought(r, cur, window)})
    return out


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
