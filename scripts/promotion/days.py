"""The money of a sale's days (flow 17 B2 and B4). Meta gives it out: on top of the ordinary daily budget it gets, laid down ahead, so much more for
each day, and it takes that away again by itself. Every morning the core forecasts what the days left will bring, and what stands is changed only then."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from adrun import Refusal, ads, gate, money, week
from adrun.words import theirs, tr
from ug_meta_api import insights, schedule
from ug_meta_api.graph import MetaError

from . import book, lacking, note, on, over, span, usable

MORNING, NEAR = 8, 0.1          # from this hour yesterday's orders are in; a difference smaller than this share of the day is left alone


def usual(rec, d, now):
    """The ordinary amount of day `d`: this week's plan has it, a later day is taken as today."""
    return rec.get("days", {}).get(d) if d != now and rec.get("days", {}).get(d) else rec.get("usual") or rec.get("days", {}).get(now) or 0


def arrange(r, cc):
    """Only on the sale's own run: what the days left get, and what of it is laid down at Meta. A client on `suggest` gets the steps instead, looked at in every round, so that they go once it is done."""
    ok, hand = r.gate.own(), r.gate.level == gate.SUGGEST
    if not (r.pacing and ok or hand):
        return
    now, c = r.day.isoformat(), r.live[cc]["campaign"]
    for sale in [x for x in r.s.get("sales", []) if x["country"] == cc and x["id"] in r.state["sales"]]:
        b, (start, _stop) = book(r.state, sale), span(r.s, sale)
        if over(sale, r.day):
            if hand:
                _undo(r, cc, sale, b)
                continue
            with ok:
                for d in list(b["laid"]):
                    _lift(r, c["id"], b, d)
            continue
        if r.here < start - timedelta(days=1) or c["status"] != ads.ACTIVE or cc in r.s["stopped"]:
            continue
        if new := b["plan"] != sale["days"]:        # the client's first word, or another one
            b.update(plan=dict(sale["days"]), used=False, judged="", amounts={**{d: n for d, n in b["amounts"].items() if d < now}, **{d: n for d, n in sale["days"].items() if d >= now}},
                     laid={d: x for d, x in b["laid"].items() if not x.get("theirs")})
            r.store.save()
        if r.pacing and on(sale, r.day) and sale["start"] < now and b["judged"] != now and (new or r.here.hour >= MORNING):
            forecast(r, cc, sale, b)
        if hand:
            _steps(r, cc, sale, b)
        elif b["way"] != "daily":
            with ok:
                _lay(r, cc, sale, b)


# --- the forecast ---
def seen_share(state, cc, day):
    """How much of a day's orders is there the next morning, by this country's own last weeks; near 1 while little is known."""
    p = state["pace"].get(cc) or {}
    pairs = [(n, p["steps"][d][-1]) for d, n in (p.get("early") or {}).items() if d in (p.get("steps") or {}) and d <= (day - timedelta(days=4)).isoformat()]
    return round(min(max((sum(a for a, _b in pairs) + 10) / (sum(b for _a, b in pairs) + 10), 0.1), 1), 3)


def aim(sale, cur):
    """The client's target as the core takes it."""
    t = sale.get("target") or {}
    return {"targetRoas": float(t["roas"])} if t.get("roas") else {"targetCostPerPurchase": week.cash(t["cost"], cur)} if t.get("cost") else {}


def forecast(r, cc, sale, b):
    rec, now, total = r.state["campaigns"][cc], r.day.isoformat(), sum(sale["days"].values())

    def cash(n):
        return week.cash(n, r.cur)
    rows = insights.by_day(r.meta, r.live[cc]["campaign"]["id"], date.fromisoformat(sale["start"]), r.day - timedelta(days=1), r.cur)
    hopes, none = sale.get("expect") or {}, {"spend": 0, "orders": 0, "sales": 0}
    try:
        got = week.core("meta_plan_sale_days", {
            "asOfDate": now, "total": cash(total), "delivering": usable(r, cc, sale, True), "lastDaySeenShare": seen_share(r.state, cc, r.day), **aim(sale, r.cur),
            "plan": [{"date": d, "amount": cash(n), "ordinaryAmount": cash(usual(rec, d, now)), **({"expectedPurchases": hopes[d][0], "expectedValue": cash(hopes[d][1])} if d in hopes else {})} for d, n in sorted(sale["days"].items())],
            "finishedDays": [{"date": d, "spend": cash(x["spend"]), "purchases": x["orders"], "purchaseValue": cash(x["sales"])} for d in sorted(sale["days"]) if d < now for x in [rows.get(d) or none]],
            "standing": [{"date": d, "amount": cash(n)} for d, n in sorted(b["amounts"].items()) if d >= now and d in sale["days"]]})
    except Refusal as e:
        return r.bad(cc, "promo", tr("{cc}：大促后面几天的钱这次没有算出来，先照排好的花，下一次再算：{x}", cc=cc, x=e.text))
    if r.here.hour >= MORNING:
        b["judged"] = now
    new, had = {x["date"]: money.minor(x["amount"]["amount"], r.cur) for x in got["days"]}, {d: n for d, n in b["amounts"].items() if d >= now}
    b["amounts"].update(new)
    b["used"], b["why"] = got["state"] == "used_up", got["state"]
    if got["changed"] and new != had:
        b["changes"] += 1
        r.did(cc, tr("大促「{name}」后面几天的钱重新排了：一共 {money} 改成 {money2}", name=sale['name'], money=money.shown(sum(had.values()), r.cur), money2=money.shown(sum(new.values()), r.cur)))
    _say(r, cc, sale, b, got, sum(had.values()), sum(new.values()))
    r.store.save()


def _say(r, cc, sale, b, got, had, new):
    head, now = tr("{cc} 大促「{name}」", cc=cc, name=sale['name']), r.day.isoformat()

    def m(n):
        return money.shown(n, r.cur)
    if got["state"] == "used_up":
        return note(r.state, f"{sale['id']}:used:{sum(sale['days'].values())}", r.day, tr("{head}定的钱花完了，剩下几天这个国家基本不再花钱，大促过了恢复平常。要再加，请说一个新的总数。", head=head))
    if got["state"] == "under_target" and got["changed"] and new < had:
        f, t = got.get("forecast") or {}, sale["target"]
        why = tr("每花 1 元大约带回 {roas} 元，达不到您定的 {roas2}", roas=f['roas'], roas2=t['roas']) if f.get("roas") is not None else tr("一单大约要花 {money}，超过您定的 {money2}", money=m(money.minor(f['costPerPurchase']['amount'], r.cur)), money2=m(t['cost'])) if f.get("costPerPurchase") else tr("达不到您定的目标")
        return note(r.state, f"{sale['id']}:less:{now}", r.day, tr("{head}照现在的成绩，剩下的钱照原计划花，{why}。后面几天从一共 {money} 减到 {money2}，广告不停，省下的不硬花；成绩好转会自动加回来。", head=head, why=why, money=m(had), money2=m(new)))
    if got["state"] == "over_target" and got.get("suggestedTotal") and not lacking(r.state, cc, sale):
        total, more = sum(sale["days"].values()), money.minor(got["suggestedTotal"]["amount"], r.cur)
        gone = rec_went(r, cc, sale)
        spare = [(x["country"], n) for x in r.s.get("sales", []) if x["country"] != cc and x["state"] == "set" and on(x, r.day) and (n := sum(max(a - (r.state["sales"].get(x["id"]) or {}).get("amounts", {}).get(d, a), 0) for d, a in x["days"].items() if d >= now))]
        note(r.state, f"{sale['id']}:more:{total}", r.day, tr("{head}成绩明显好过您定的目标：已经花了 {money}。要不要把总数从 {money2} 加到 {money3}？越往上加，多花的那部分回报越低。\n", head=head, money=m(gone), money2=m(total), money3=m(more))
             + "".join(tr("{land} 的大促减下来 {money}，可以先挪这一笔，不用多花。\n", land=land, money=m(n)) for land, n in spare[:1]) + tr("要加，请回一个新的总数；不回就照原来的总数花。"))


def rec_went(r, cc, sale):
    return sum(n for d, n in r.state["campaigns"][cc].get("promo", {}).items() if d in sale["days"])


# --- laid down at Meta ---
def _lift(r, camp, b, d):
    """Take a day's stretch away. Written down first, so that the next run does not take it for a person's doing."""
    x = b["laid"][d]
    if x["end"] > r.now.timestamp() and not x.get("theirs"):
        if not x["id"]:                             # the answer was lost: is it there?
            x["id"] = _find(schedule.listed(r.meta, camp), x)
        x["off"] = True
        r.store.save()
        if x["id"]:
            schedule.lift(r.meta, camp, x["id"])
    del b["laid"][d]
    r.store.save()


def _clock(r, t):
    return f"{datetime.fromtimestamp(t, ZoneInfo(r.s['zone'])):%m-%d %H:%M}"


def _undo(r, cc, sale, b):
    """On `suggest`, a sale that is over: what was laid down before and still stands is the client's to take away; the rest goes by itself."""
    left = [x for x in b["laid"].values() if x["end"] > r.now.timestamp() and not x.get("theirs")]
    there = {(t["start"], t["end"], t["add"]) for t in schedule.listed(r.meta, r.live[cc]["campaign"]["id"])} if left else set()
    if left := [x for x in left if (x["start"], x["end"], x["add"]) in there]:
        r.gate.ask("sale", cc, tr("撤掉大促「{name}」还排着的加钱", name=sale['name']), tr("大促已经结束，留着的话到点还会多花"), key=sale["id"] + ":lift", free=True,
                   how=tr("在 Ads Manager 打开广告系列「{name}」，在预算下面的定时增加预算里删掉：", name=r.live[cc]['campaign']['name']) + tr("、").join(tr("{x} 到 {x2}", x=_clock(r, x['start']), x2=_clock(r, x['end'])) for x in left))
    else:
        b["laid"] = {}


def _steps(r, cc, sale, b):
    """On `suggest`: one ask with every day's stretch that is not at Meta yet."""
    c, begun = r.live[cc]["campaign"], r.here >= span(r.s, sale)[0]
    there, spends, rows, more = schedule.listed(r.meta, c["id"]), usable(r, cc, sale, begun), [], 0
    for d in sorted(d for d in b["amounts"] if d >= r.day.isoformat() and d in sale["days"]):
        a, z, whole, add = _stretch(r, cc, sale, b, d, spends)
        if add and z - a >= schedule.SHORTEST and not any(t["add"] is not None and t["end"] == z and t["start"] <= a and abs(t["add"] - add) <= NEAR * whole for t in there):
            rows.append(tr("{x} 到 {x2} 加 {money}", x=_clock(r, a), x2=_clock(r, z), money=money.shown(add, r.cur)))
            more += add
    if rows:
        r.gate.ask("sale", cc, tr("给大促「{name}」排好每天多加的预算，一共 {money}", name=sale['name'], money=money.shown(more, r.cur)), tr("这是您定的大促总数分到每天的，到点由 Meta 自己加、自己退回"), key=sale["id"] + ":days", free=True, cost=more,
                   how=tr("在 Ads Manager 打开广告系列「{name}」，在预算下面加定时增加预算（{zone} 时间）：", name=c['name'], zone=r.s['zone']) + tr("；").join(rows))


def _stretch(r, cc, sale, b, d, spends):
    """(from, to, the whole day's money, what is to be added to the ordinary budget) for one day of the sale."""
    rec, now, zone, (start, stop) = r.state["campaigns"][cc], int(r.now.timestamp()), ZoneInfo(r.s["zone"]), span(r.s, sale)
    whole = b["amounts"].get(d, 0) if d in sale["days"] else 0
    first, after = (int(datetime.combine(date.fromisoformat(d) + timedelta(days=i), time(), zone).timestamp()) for i in (0, 1))
    a, z = schedule.quarter(max(first, int(start.timestamp()), now + 60)), min(after, int(stop.timestamp())) // schedule.QUARTER * schedule.QUARTER
    add = max(whole - usual(rec, d, r.day.isoformat()), 0) if spends else 0
    return a, z, whole, add if add >= NEAR * whole else 0


def _find(there, x):
    return next((t["id"] for t in there if (t["start"], t["end"], t["add"]) == (x["start"], x["end"], x["add"])), None)


def _lay(r, cc, sale, b):
    """Bring what is laid down at Meta to what the days are to get. One a person took away stays away until the client says something new."""
    camp, rec, now, today = r.live[cc]["campaign"]["id"], r.state["campaigns"][cc], int(r.now.timestamp()), r.day.isoformat()
    there = schedule.listed(r.meta, camp)
    for d, x in list(b["laid"].items()):
        if x["end"] <= now:
            continue
        x["id"] = x["id"] or _find(there, x)
        if not x["id"]:
            del b["laid"][d]
        elif x.get("off"):
            _lift(r, camp, b, d)
        elif x["id"] not in {t["id"] for t in there}:
            x["theirs"] = True
    spends = usable(r, cc, sale, r.here >= span(r.s, sale)[0])
    for d in sorted({*b["laid"], *(d for d in b["amounts"] if d >= today and d in sale["days"])}):
        x = b["laid"].get(d)
        if x and (x["end"] <= now or x.get("theirs")) or d == today and rec.get("hand"):
            continue
        a, z, whole, add = _stretch(r, cc, sale, b, d, spends)
        if x and add and x["end"] == z and (x["start"] == a or x["start"] <= now) and abs(x["add"] - add) <= NEAR * whole:
            continue
        if x and add and z - a < schedule.SHORTEST:
            continue                                # too late in the day for another one
        if x:
            _lift(r, camp, b, d)
        if add and z - a >= schedule.SHORTEST and not _put(r, cc, sale, b, d, {"id": None, "start": a, "end": z, "add": add}):
            return


def _put(r, cc, sale, b, d, x):
    camp = r.live[cc]["campaign"]["id"]
    b["laid"][d] = x                                # written down first: if the answer is lost, the next run finds it by its times and its amount
    r.store.save()
    try:
        x["id"] = schedule.lay(r.meta, camp, x["start"], x["end"], x["add"])
    except MetaError as e:
        del b["laid"][d]
        r.store.save()
        if e.fatal or e.throttled:
            raise
        b["way"] = "daily"                          # this account cannot: the round writes the day's amount
        for other in list(b["laid"]):
            _lift(r, camp, b, other)
        said = tr("Meta 不收大促「{name}」{d} 的定时加预算（{x}），整个大促改成每天写一次当天的预算，总数不变", name=sale['name'], d=d[5:], x=theirs(e.text))
        r.did(cc, said)
        r.bad(cc, "promo", tr("{cc}：{said}", cc=cc, said=said))
        return False
    r.store.save()
    r.did(cc, tr("大促「{name}」{d} 排好了：比平常多 {money}，到点由 Meta 自己加、自己退回", name=sale['name'], d=d[5:], money=money.shown(x['add'], r.cur)))
    return True
