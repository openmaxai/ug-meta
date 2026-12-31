"""What Meta says about one week of the account (flow 20, R57): read here, handed over as ads.week_reads/1, added up by the capability
measurement. Facts only: no rate, no judgment, no word for a reader. Nothing is written to Meta."""

import json
import re
from datetime import datetime, timedelta
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo

from adrun import Refusal, Unclear, ads, shelf
from adrun.store import put
from adrun.words import tr
from ug_meta_api import activity, insights, listing

CONTRACT, SETTLED = "ads.week_reads/1", 2          # days after which a day's clicks have brought what they bring (R4)
NAMES = {"cart": "add_to_cart", "checkout": "initiate_checkout"}
FIGURES = ("spend", "impressions", "reach", "clicks", "cart", "checkout", "orders", "sales")
STATUS = {"ACTIVE": "running", "DISAPPROVED": "rejected", "DELETED": "deleted", "ARCHIVED": "deleted"}          # any other: off
HOLDS = {**STATUS, "WITH_ISSUES": "running"}          # a campaign or an ad set: something in it has a problem, the rest goes on
BACK = 90          # days before the four weeks in which an account that spent is not new
LEARNING = {"LEARNING": "learning", "SUCCESS": "learned", "FAIL": "limited"}
SEGMENTS = {"prospecting": "new", "engaged": "engaged", "existing": "existing"}


def week(today):
    """{name: (first day, last day)} of the newest week, Monday to Sunday, whose orders are all in, and of what it is held against."""
    end = today - timedelta(days=SETTLED)
    end -= timedelta(days=(end.weekday() + 1) % 7)
    back = lambda a, b: (end - timedelta(days=a), end - timedelta(days=b))
    return {"last": back(6, 0), "prev": back(13, 7), "before": back(34, 7), "since": (end + timedelta(days=1), today - timedelta(days=1))}


def read(meta, s, state, hub, now, takeover=None):
    """The document. A Refusal, and no document, when the week was not read whole: what is missing is never made up."""
    zone, cur = ZoneInfo(s["zone"]), s["currency"]
    spans = week(now.astimezone(zone).date())
    if spans["since"][0] > spans["since"][1]:
        del spans["since"]
    days = insights.by_day(meta, meta.account, spans["before"][0] - timedelta(days=BACK), spans["last"][1], cur)
    if not any(days.get(_iso(spans["before"][0], n), {}).get("spend") for n in range(-BACK, 7)):          # it did not run that long
        del spans["before"]
    asks = {f"account {k}": ("account", *v) for k, v in spans.items()}
    asks |= {f"{split} {k}": (split, *spans[k]) for split in ("country", "segment", "ad") for k in ("last", "prev", *(["since"] if split == "ad" and "since" in spans else []))}
    got = insights.spans(meta, asks, cur, may_fail=("segment last", "segment prev"))
    if got["segment last"] is None or got["segment prev"] is None:          # one week without the other would read as 0
        got["segment last"] = got["segment prev"] = None
    rows = {name: {r["key"]: r for r in part or ()} for name, part in got.items()}
    _whole(days, spans["last"], rows["account last"].get(""), rows["ad last"])

    known = {k for part in rows.values() for r in part.values() for k in FIGURES if r[k] is not None} | set(FIGURES[:4])
    nothing = {k: 0 if k in known else None for k in FIGURES}          # an event Meta told of nowhere is not known, never 0
    of = lambda name, key: _figures(rows[name].get(key))
    sure = lambda name, key: _figures(rows[name].get(key) or nothing)
    pair = lambda split, key: {"last": sure(f"{split} last", key), "prev": of(f"{split} prev", key)}

    begin = {k: datetime.combine(spans[k][0], datetime.min.time(), zone) for k in ("last", "prev")}
    told = activity.changes(meta, begin["prev"], now)
    spent = {key for name, part in rows.items() if name.startswith("ad ") for key, r in part.items() if r["spend"]}
    named = lambda kind, *what: {x["id"] for x in told if x["kind"] == kind and (not what or x["what"] in what)}
    changed = [x for x in told if datetime.fromisoformat(x["at"]) >= begin["last"]]
    touched = {k: {x["id"] for x in changed if x["kind"] == k} for k in ("campaign", "adset", "ad")}

    seen = listing.states(meta, "ad", spent | touched["ad"] | named("ad", "made"))
    if lost := spent - set(seen):
        raise _short(tr("{n} 条花过钱的广告，Meta 没有给名字和状态", n=len(lost)))
    made = {i: datetime.fromisoformat(a["made"]).astimezone(zone).date() for i, a in seen.items()}
    show = {i: a for i, a in seen.items() if i in spent | touched["ad"] or spans["prev"][0] <= made[i] <= spans["last"][1]}
    sets = listing.states(meta, "adset", {a["adset"] for a in show.values()} | touched["adset"])
    camps = listing.states(meta, "campaign", {x["campaign"] for x in (*show.values(), *sets.values())} | touched["campaign"])
    capped = insights.cap_spent(meta, [i for i, c in camps.items() if c["cap"]], cur)
    land = {i: x["countries"][0] if len(x["countries"] or ()) == 1 else None for i, x in sets.items()}
    me, there = str(meta.get("me", fields="id")["id"]), {"campaign": camps, "adset": sets, "ad": show}
    group = _groups(state, hub, now, s["countries"])
    day = lambda span: {"from": span[0].isoformat(), "to": span[1].isoformat()}
    at = now.astimezone(zone).isoformat(timespec="seconds")
    return {
        "contract": CONTRACT, "producer": "meta", "produced_at": at, "platform": "meta", "currency": cur, "minor_unit": 0 if cur in insights.WHOLE else 2,
        "zone": s["zone"], "window": insights.CLICK, **{k: day(v) for k, v in spans.items()}, "read_at": at, "link_tags": _tags(),
        "account": {"last": sure("account last", ""), **{k: of(f"account {k}", "") for k in spans if k != "last"}}, "takeover": takeover,
        "markets": [{"market": cc, **pair("country", cc)} for cc in _spent(rows, "country") if re.fullmatch("[A-Z]{2}", cc)],          # "unknown" is no country
        "audiences": [{"segment": SEGMENTS.get(x, "unknown"), **pair("segment", x)} for x in _spent(rows, "segment")],
        "campaigns": [{"campaign_id": i, "name": c["name"], "market": _one(land.get(k) for k, x in sets.items() if x["campaign"] == i), "status": _status(c, HOLDS),
                       "daily_budget": c["daily_budget"] or sum(x["daily_budget"] or 0 for x in sets.values() if x["campaign"] == i and _status(x, HOLDS) == "running") or None,
                       "cap": c["cap"], "cap_spent": capped.get(i)} for i, c in sorted(camps.items())],
        "adsets": [{"adset_id": i, "name": x["name"], "campaign_id": x["campaign"], "status": _status(x, HOLDS), "market": land[i], "learning": LEARNING.get(x["learning"])}
                   for i, x in sorted(sets.items())],
        "ads": [{"ad_id": i, "name": a["name"], "adset_id": a["adset"], "campaign_id": a["campaign"], "market": land.get(a["adset"]), "status": _status(a),
                 "made_on": made[i].isoformat(), "picture": a["picture"], **({"group": g} if (g := group(i, a)) else {}), **pair("ad", i),
                 **({"since": of("ad since", i)} if "since" in spans else {})} for i, a in sorted(show.items())],
        # one of a thing Meta no longer knows has no name and no country to tell it by: left out
        "changes": [{"at": x["at"], "actor": "platform" if not x["by"] else "program" if x["by"] == me else "person", "object_kind": x["kind"], "object_id": x["id"],
                     "action": x["what"], **{k: x[k] for k in ("from", "to") if k in x}} for x in changed if x["id"] in there[x["kind"]]]}


def _iso(first, n):
    return (first + timedelta(days=n)).isoformat()


def _short(why):
    return Refusal("week_not_whole", tr("上一周的数没有读全：{why}。这次不出周报，明天早上再读", why=why), "openmax-meta doctor --live")


def _whole(days, span, account, each):
    """Was the week read whole: its days, and its ads, each add up to the account's, give or take the rounding of one unit each. Without a row
    of the account nothing can be held against it: a week that spent nothing and one Meta did not give look the same."""
    if account is None:
        raise _short(tr("Meta 没有给这一周全账户的数，分不清是没花钱还是没读到"))
    total, week_ = account["spend"], [_iso(span[0], n) for n in range(7)]
    if abs(total - sum(days.get(d, {}).get("spend", 0) for d in week_)) > len(week_):
        lost = [d[5:] for d in week_ if d not in days]
        raise _short(tr("缺 {days}", days=tr("、").join(lost)) if lost else tr("一天天加起来和整周的花费对不上"))
    if abs(total - sum(r["spend"] for r in each.values())) > len(each):
        raise _short(tr("各条广告加起来和全账户的花费对不上"))


def _figures(r):
    return r and {NAMES.get(k, k): r[k] for k in FIGURES}


def _spent(rows, split):
    return sorted({k for part in ("last", "prev") for k, r in rows[f"{split} {part}"].items() if r["spend"]})


def _status(x, words=STATUS):
    return words.get(x["status"], "off")


def _one(lands):
    """The one country of all of them; None for several, or when one is not known."""
    lands = set(lands)
    return lands.pop() if len(lands) == 1 else None


def _tags():
    """How our ads mark their links: the parts that are the same on every one."""
    return [{"tag": k, "values": [v]} for k, v in parse_qsl(ads.URL_TAGS) if "{{" not in v]


def _groups(state, hub, now, countries):
    """A function (ad number, ad) -> the listing it lands on, None when nobody can tell: only our own ads say which product they are for."""
    try:
        products = shelf.catalog(hub, now)
    except Unclear:
        return lambda i, a: None
    lands = {ads.code(cc, pid): p for pid, p in products.items() for cc in countries}
    ours = {v["id"]: k.split()[0] for k, v in state["made"].items()}          # an ad set taken over keeps its name: only its number says whose
    return lambda i, a: (lands.get(ours.get(i) or ours.get(a["adset"]) or (ads.key(a["name"]) or "").split(" ")[0]) or {}).get("handle")


def hand_over(doc, to):
    """Write the document as its contract is written."""
    put(to, f"# {CONTRACT}\n" + json.dumps(doc, ensure_ascii=False) + "\n")
    return {"path": str(to), "from": doc["last"]["from"], "to": doc["last"]["to"], "ads": len(doc["ads"]), "changes": len(doc["changes"])}
