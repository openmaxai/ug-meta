"""The money of a sale's days (flow 17 B2 and B4). Meta gives it out: on top of the ordinary daily budget it gets, laid down ahead, so much more for
each day, and it takes that away again by itself. Every morning the core forecasts what the days left will bring, and what stands is changed only then."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from adrun import Refusal, ads, money, week
from ug_meta_api import insights, schedule
from ug_meta_api.graph import MetaError

from . import book, lacking, note, on, over, span, usable

MORNING, NEAR = 8, 0.1          # from this hour yesterday's orders are in; a difference smaller than this share of the day is left alone


def usual(rec, d, now):
    """The ordinary amount of day `d`: this week's plan has it, a later day is taken as today."""
    return rec.get("days", {}).get(d) if d != now and rec.get("days", {}).get(d) else rec.get("usual") or rec.get("days", {}).get(now) or 0


def arrange(r, cc):
    """Only on the sale's own run: what the days left get, and what of it is laid down at Meta."""
    if not r.pacing:
        return
    now, c = r.day.isoformat(), r.live[cc]["campaign"]
    for sale in [x for x in r.s.get("sales", []) if x["country"] == cc and x["id"] in r.state["sales"]]:
        b, (start, _stop) = book(r.state, sale), span(r.s, sale)
        if over(sale, r.day):
            for d in list(b["laid"]):
                _lift(r, c["id"], b, d)
            continue
        if r.here < start - timedelta(days=1) or c["status"] != ads.ACTIVE or cc in r.s["stopped"]:
            continue
        if new := b["plan"] != sale["days"]:        # the client's first word, or another one
            b.update(plan=dict(sale["days"]), used=False, judged="", amounts={**{d: n for d, n in b["amounts"].items() if d < now}, **{d: n for d, n in sale["days"].items() if d >= now}},
                     laid={d: x for d, x in b["laid"].items() if not x.get("theirs")})
            r.store.save()
        if on(sale, r.day) and sale["start"] < now and b["judged"] != now and (new or r.here.hour >= MORNING):
            forecast(r, cc, sale, b)
        if b["way"] != "daily":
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
        return r.bad(cc, "promo", f"{cc}：大促后面几天的钱这次没有算出来，先照排好的花，下一次再算：{e.text}")
    if r.here.hour >= MORNING:
        b["judged"] = now
    new, had = {x["date"]: money.minor(x["amount"]["amount"], r.cur) for x in got["days"]}, {d: n for d, n in b["amounts"].items() if d >= now}
    b["amounts"].update(new)
    b["used"], b["why"] = got["state"] == "used_up", got["state"]
    if got["changed"] and new != had:
        b["changes"] += 1
        r.did(cc, f"大促「{sale['name']}」后面几天的钱重新排了：一共 {money.shown(sum(had.values()), r.cur)} 改成 {money.shown(sum(new.values()), r.cur)}")
    _say(r, cc, sale, b, got, sum(had.values()), sum(new.values()))
    r.store.save()


def _say(r, cc, sale, b, got, had, new):
    head, now = f"{cc} 大促「{sale['name']}」", r.day.isoformat()

    def m(n):
        return money.shown(n, r.cur)
    if got["state"] == "used_up":
        return note(r.state, f"{sale['id']}:used:{sum(sale['days'].values())}", r.day, f"{head}定的钱花完了，剩下几天这个国家基本不再花钱，大促过了恢复平常。要再加，请说一个新的总数。")
    if got["state"] == "under_target" and got["changed"] and new < had:
        f, t = got.get("forecast") or {}, sale["target"]
        why = f"每花 1 元大约带回 {f['roas']} 元，达不到您定的 {t['roas']}" if f.get("roas") is not None else f"一单大约要花 {m(money.minor(f['costPerPurchase']['amount'], r.cur))}，超过您定的 {m(t['cost'])}" if f.get("costPerPurchase") else "达不到您定的目标"
        return note(r.state, f"{sale['id']}:less:{now}", r.day, f"{head}照现在的成绩，剩下的钱照原计划花，{why}。后面几天从一共 {m(had)} 减到 {m(new)}，广告不停，省下的不硬花；成绩好转会自动加回来。")
    if got["state"] == "over_target" and got.get("suggestedTotal") and not lacking(r.state, cc, sale):
        total, more = sum(sale["days"].values()), money.minor(got["suggestedTotal"]["amount"], r.cur)
        gone = rec_went(r, cc, sale)
        spare = [(x["country"], n) for x in r.s.get("sales", []) if x["country"] != cc and x["state"] == "set" and on(x, r.day) and (n := sum(max(a - (r.state["sales"].get(x["id"]) or {}).get("amounts", {}).get(d, a), 0) for d, a in x["days"].items() if d >= now))]
        note(r.state, f"{sale['id']}:more:{total}", r.day, f"{head}成绩明显好过您定的目标：已经花了 {m(gone)}。要不要把总数从 {m(total)} 加到 {m(more)}？越往上加，多花的那部分回报越低。\n"
             + "".join(f"{land} 的大促减下来 {m(n)}，可以先挪这一笔，不用多花。\n" for land, n in spare[:1]) + "要加，请回一个新的总数；不回就照原来的总数花。")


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


def _find(there, x):
    return next((t["id"] for t in there if (t["start"], t["end"], t["add"]) == (x["start"], x["end"], x["add"])), None)


def _lay(r, cc, sale, b):
    """Bring what is laid down at Meta to what the days are to get. One a person took away stays away until the client says something new."""
    camp, rec, now, today = r.live[cc]["campaign"]["id"], r.state["campaigns"][cc], int(r.now.timestamp()), r.day.isoformat()
    there, (start, stop) = schedule.listed(r.meta, camp), span(r.s, sale)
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
    spends, zone = usable(r, cc, sale, r.here >= start), ZoneInfo(r.s["zone"])
    for d in sorted({*b["laid"], *(d for d in b["amounts"] if d >= today and d in sale["days"])}):
        x, whole = b["laid"].get(d), b["amounts"].get(d, 0) if d in sale["days"] else 0
        if x and (x["end"] <= now or x.get("theirs")) or d == today and rec.get("hand"):
            continue
        first, after = (int(datetime.combine(date.fromisoformat(d) + timedelta(days=i), time(), zone).timestamp()) for i in (0, 1))
        a, z = schedule.quarter(max(first, int(start.timestamp()), now + 60)), min(after, int(stop.timestamp())) // schedule.QUARTER * schedule.QUARTER
        add = max(whole - usual(rec, d, today), 0) if spends else 0
        add = add if add >= NEAR * whole else 0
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
        said = f"Meta 不收大促「{sale['name']}」{d[5:]} 的定时加预算（{e.text}），整个大促改成每天写一次当天的预算，总数不变"
        r.did(cc, said)
        r.bad(cc, "promo", f"{cc}：{said}")
        return False
    r.store.save()
    r.did(cc, f"大促「{sale['name']}」{d[5:]} 排好了：比平常多 {money.shown(x['add'], r.cur)}，到点由 Meta 自己加、自己退回")
    return True
