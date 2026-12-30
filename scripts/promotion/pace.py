"""Is a country spending as it usually does at this hour (flow 5 E2, flow 17 B1)? The core judges; what is strange is told to the client once a
day, and nothing is stopped for it."""

from datetime import timedelta

from adrun import Refusal, ads, money, week
from adrun.words import tr
from ug_meta_api import insights

from . import funnel, note, today

PAST, GAP, MORNING = 28, 170, 8             # days of hours the core is given; minutes to the reading before, as the rule was tried on past days; when yesterday's orders are first counted
DRY = 3                         # orders' worth of money without one order


def look(r, cc):
    c, state, now = r.live[cc]["campaign"], r.state, r.here
    p, day = state["pace"].get(cc) or {}, r.day.isoformat()
    if c["status"] != ads.ACTIVE or not (r.make or r.pacing):
        return
    steps = insights.by_hour(r.meta, c["id"], r.day - timedelta(days=2 if p.get("day") == day and "steps" in p else PAST), r.day, r.cur, steps=True)
    hours, yesterday = {d: {i: x["spend"] for i, x in h.items()} for d, h in steps.items()}, (r.day - timedelta(days=1)).isoformat()
    if p.get("day") != day or "steps" not in p:
        p = {"day": day, "past": {d: [h.get(i, 0) for i in range(24)] for d, h in sorted(hours.items()) if d < day}, "seen": [],
             "steps": {d: funnel.counts(h.values()) for d, h in sorted(steps.items()) if d < day}, "early": {d: n for d, n in p.get("early", {}).items() if d >= (r.day - timedelta(days=PAST)).isoformat()}}
    if now.hour >= MORNING:                         # how many of a day's orders are there the next morning
        p["early"].setdefault(yesterday, funnel.counts(steps.get(yesterday, {}).values())[-1])
    spent, at = sum(hours.get(day, {}).values()), now.hour * 60 + now.minute
    before = next((x for x in reversed(p["seen"]) if at - x[0] >= GAP), None)
    p["seen"], state["pace"][cc] = [*p["seen"], [at, spent]], p
    p["state"] = None
    funnel.look(r, cc, steps, p["steps"])
    have = int(c.get("daily_budget") or 0) + sum(x["add"] for x in r.state["sales"].get((today(r.s, cc, r.day) or {}).get("id"), {}).get("laid", {}).values() if x["start"] <= r.now.timestamp() < x["end"])

    def cash(n):
        return week.cash(n, r.cur)

    def m(n):
        return money.shown(n, r.cur)
    whole = sum((x.get("daily") or [0])[-1] for k, x in state["campaigns"].items() if k in r.s["countries"] and k not in r.s["stopped"])
    try:
        got = week.core("meta_check_spend_pace", {
            "asOfDate": day, "minutesIntoDay": at, "amountToday": cash(have), "spentToday": cash(spent), "delivering": True, "accountAmountToday": cash(max(whole, have)),
            "days": [{"date": d, "spend": cash(sum(h)), "hourWeights": h} for d, h in p["past"].items()], **({"earlier": {"minutesIntoDay": before[0], "spentToday": cash(before[1])}} if before else {})})
    except Refusal as e:                            # a hint only: the caps and the stops go on
        return r.bad(cc, "pace", tr("{cc}：花得快慢这次没有判：{x}", cc=cc, x=e.text))
    p["state"] = got["state"]
    then = tr("一天里的快慢由 Meta 自己调，大促的总数不变。") if today(r.s, cc, r.day) else tr("没有自动停，也没有改预算。")
    if got["state"] == "fast":
        usual = tr("，平常这时候大约 {money}", money=m(money.minor(got['expectedByNow']['amount'], r.cur))) if got.get("expectedByNow") else ""
        note(state, f"{cc}:fast:{day}", r.day, tr("{cc} 今天花得突然很快：到 {now:%H:%M} 花了 {money}{usual}，今天的预算 {money2}。{then}\n要停，请说「停 {cc}」；不回就照常跑。", cc=cc, now=now, money=m(spent), usual=usual, money2=m(have), then=then))
    if got["state"] == "stalled" and before:
        note(state, f"{cc}:stalled:{day}", r.day, tr("{cc} 今天突然花不出去：{x:02d}:{x2:02d} 到 {now:%H:%M} 只花了 {money}，今天一共 {money2}，预算 {money3}。没有加钱。\n先请看一眼付款方式和广告有没有被拒；要细查，请让 Agent 查。", cc=cc, x=before[0] // 60, x2=before[0] % 60, now=now, money=m(max(spent - before[1], 0)), money2=m(spent), money3=m(have)))
    _dry(r, cc, c, spent + sum(p["past"].get(yesterday, [])), m)


def _dry(r, cc, c, spent, m):
    """Yesterday and today: money enough for several orders, and not one came."""
    one, since = r.most(cc)[1], r.day - timedelta(days=1)
    if not one or spent < DRY * one or any(k.startswith(f"{cc}:dry:") and n["day"] >= since.isoformat() for k, n in r.state["notes"].items()):
        return
    if not insights.totals(r.meta, c["id"], since, r.day, r.cur)["orders"]:
        note(r.state, f"{cc}:dry:{r.day}", r.day, tr("{cc} 从昨天到现在花了 {money}，一单都没有；平常这些钱该有 {x} 单左右。没有自动停。\n先请看一眼店里能不能正常下单；要停，请说「停 {cc}」。", cc=cc, money=m(spent), x=spent // one))
