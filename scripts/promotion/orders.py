"""`openmax-meta promo`: what the client says of a sale (flow 16), the run every three hours (flow 17), and the lines in the morning message."""

import json
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from adrun import Refusal, ads, gate, money, orders, shelf, week
from adrun.words import tr
from ug_meta_api import insights

from . import book, extra, kept, lacking, last, on, over, past, plain, sales, span

ASK, HISTORY, HOURS, LONGEST, SOON, MOST = "openmax-meta promo", 400, 90, 31, 21, 5          # days of the past read, and by the hour; days of a sale; days ahead the client is asked; questions a morning
STAGE = {"none": "还没有广告", "refused": "没过 Meta 审核", "review": "在等 Meta 审核", "ready": "好了，开始那天自动打开", "running": "在跑"}


def run(app, a):
    word, rest = (a.rest or [""])[0], a.rest[1:]
    do = {"status": status, "plan": plan, "set": agree, "add": add, "no": end, "end": end, "past": was, "fixed": fixed, "check": check}.get(word)
    if not do:
        raise Refusal("bad_order", tr("写 status、plan、set、add、no、end、past、fixed 或 check"), f"{ASK} status")
    return do(app, a, rest)


# --- reading what was typed ---
def _day(app, s):
    return app.now.astimezone(ZoneInfo(s["zone"])).date()


def _moment(s, typed, end):
    """(the day in the ad account's time, the moment when one was typed). A sale that ends at midnight has the day before as its last."""
    if len(typed) == 10:
        return date.fromisoformat(typed), None
    at = datetime.fromisoformat(typed)
    if at.tzinfo is None:
        raise ValueError("no offset")
    return (at - timedelta(seconds=1 if end else 0)).astimezone(ZoneInfo(s["zone"])).date(), at.isoformat()


def _span(s, rest, again, moments=None):
    """(country, first day, last day) as typed; the moments go into `moments`."""
    try:
        cc, (a, start), (b, stop) = rest[0].upper(), _moment(s, rest[1], False), _moment(s, rest[2], True)
    except (IndexError, ValueError):
        raise Refusal("bad_order", tr("写国家、第一天和最后一天，日期像 2026-05-01；当地几点开始、几点结束要写时差，像 2026-05-01T00:00+10:00"), again) from None
    if cc not in s["countries"]:
        raise Refusal("no_country", tr("没有这个国家：{cc}。在投的有 {list}", cc=cc, list=' '.join(s['countries'])), again)
    if b < a or (b - a).days >= LONGEST or start and stop and datetime.fromisoformat(stop) <= datetime.fromisoformat(start):
        raise Refusal("bad_days", tr("最后一天不能早于第一天，一次大促最多 {LONGEST} 天", LONGEST=LONGEST), again)
    if moments is not None:
        moments.update({k: v for k, v in (("from", start), ("to", stop)) if v})
    return cc, a, b


def _wishes(s, said, old):
    """{target, stop}: the client's target for the sale and whether a broken funnel may pause the country. What is not said again stays; nothing said is no."""
    out, again = {"target": old.get("target"), "stop": old.get("stop", False)}, f"{ASK} set CC START END TOTAL within|extra --set roas=3 --set stop=no"
    for x in said or []:
        key, _, value = x.partition("=")
        try:
            if key == "stop" and value in ("yes", "no"):
                out["stop"] = value == "yes"
            elif key == "target" and value == "none":
                out["target"] = None
            elif key == "roas" and 0 < (n := Decimal(value)) <= 100:
                out["target"] = {"roas": str(n)}
            elif key == "cost" and (n := money.amount(value, s["currency"])) > 0:
                out["target"] = {"cost": n}
            else:
                raise ValueError(x)
        except (ValueError, ArithmeticError):
            raise Refusal("bad_order", tr("看不懂 {x}：写 roas=每花 1 元至少带回几元，或 cost=一单最多花多少，或 target=none；stop=yes 或 no", x=x), again) from None
    return out


def _find(s, rest):
    if hit := next((x for x in s.get("sales", []) if rest and x["id"] == rest[0]), None):
        return hit
    raise Refusal("no_sale", tr("没有这个大促：{list}", list=' '.join(rest[:1])), f"{ASK} status")


def _estimate(app, s, state, cc, a, b, total=None):
    """The core's plan for these days, from what the account spent and sold in this country in the last year."""
    day = _day(app, s)
    first = day - timedelta(days=HISTORY)
    rows = insights.history(app.meta(s["account"]), first, day - timedelta(days=1), s["currency"]).get(cc, {})

    def cash(n):
        return week.cash(n, s["currency"])
    return week.core("meta_plan_sale_budget", {
        "days": [{"date": d, "spend": cash(x["spend"]), "purchaseValue": cash(x["sales"]), "purchases": x["orders"]} for d, x in sorted(rows.items())],
        "pastSales": [{"startDate": x, "endDate": y} for x, y in past(state, s, cc, day) if x >= first.isoformat() and (y < a.isoformat() or x > b.isoformat())], "startDate": a.isoformat(), "endDate": b.isoformat(), "asOfDate": day.isoformat(),
        **({"targetRoas": float(money.target(s, cc))} if s.get("target_roas") or s["countries"].get(cc, {}).get("target_roas") else {}), **({"agreedTotal": cash(total)} if total else {})})


def _shown(s, got):
    """The core's plan in words the agent can pass on."""
    def m(x):
        return money.shown(money.minor(x["amount"], s["currency"]), s["currency"])
    return {"basis": {"from_history": tr("按以前几次大促估的"), "one_past_sale": tr("只有一次大促可以参考，只是个大概"), "no_history": tr("没有以前的大促可以参考，估不出来，请客户定一个数")}[got["state"]],
            "past_sales": [{"days": [x["startDate"], x["endDate"]], "daily_spend": m(x["dailySpend"]), "times_ordinary": x["timesOrdinary"], "return": x["roas"], "orders": x["purchases"]} for x in got["references"]],
            **({"ordinary_daily_spend": m(got["ordinaryDailySpend"])} if got.get("ordinaryDailySpend") else {}), **({"suggested_total": m(got["suggestedTotal"])} if got.get("suggestedTotal") else {}),
            **({"suggested_target": {"roas": x["roas"], "or_cost_per_order": m(x["costPerPurchase"]), "from": tr("以前的大促") if got.get("expectedFrom") == "past_sales" else tr("平常的日子，大促不一定一样")}} if (x := got.get("suggestedTarget")) else {}),
            **({"expected_orders": [got["expectedPurchases"]["low"], got["expectedPurchases"]["high"]]} if got.get("expectedPurchases") else {}), "days": {x["date"]: m(x["amount"]) for x in got["days"]}}


# --- the client's word ---
def plan(app, a, rest):
    """What a sale of these days may cost. Nothing is written down."""
    s = app.store.settings()
    cc, first, end_ = _span(s, rest, f"{ASK} plan CC START END [TOTAL]")
    state = app.store.peek()
    return {"country": cc, **_shown(s, _estimate(app, s, state, cc, first, end_, _money(s, rest[3]) if rest[3:] else None)),
            "best_hours": kept(_hours, app, s, (state["campaigns"].get(cc) or {}).get("id"), _day(app, s) - timedelta(days=HOURS), _day(app, s) - timedelta(days=1)) or tr("这次没有读到"),
            "then": tr("问客户四件事：目标、每个国家最多花多少、到点自动投和停、从点击到购买断了要不要自动停；定了再跑 {ASK} set", ASK=ASK)}


def _hours(app, s, camp, first, end_):
    """When of the day orders came more easily, in words; a hint for the client, no money is moved by it."""
    if not camp:
        return tr("还没有投过，看不出")
    by = {}
    for day in insights.by_hour(app.meta(s["account"]), camp, first, end_, s["currency"], steps=True).values():
        for h, x in day.items():
            by.setdefault(h, Counter()).update(spend=x["spend"], orders=x["orders"])
    if not by:
        return tr("还没有投过，看不出")
    got = week.core("meta_summarize_selling_hours", {"hours": [{"hour": h, "spendWeight": x["spend"], "purchases": x["orders"]} for h, x in sorted(by.items())]})
    return {"no_clear_hours": tr("看不出哪个时段明显更好卖"), "too_few": tr("单子太少，看不出哪个时段更好卖")}.get(got["state"]) or \
        tr("{fromHour:02d}:00 到 {toHour:02d}:00（{zone} 时间）更容易成交，同样的钱单数是全天平均的 {timesAverage} 倍；只当参考", fromHour=got['fromHour'], toHour=got['toHour'], zone=s['zone'], timesAverage=got['timesAverage'])


def _money(s, text):
    if (n := money.amount(text, s["currency"])) <= 0:
        raise Refusal("bad_amount", tr("总数要大于 0"), f"{ASK} plan CC START END")
    return n


def agree(app, a, rest):
    """The days, the total and where it comes from, as the client said. A sale of the country that shares a day with it is changed, not doubled."""
    store, again = app.store, f"{ASK} set CC START END TOTAL within|extra [CREATIVE ...] --note NAME [--set roas=N|cost=N] [--set stop=yes|no]"
    s, day = store.settings(), _day(app, store.settings())
    cc, first, end_ = _span(s, rest, again, said := {})
    if len(rest) < 5 or rest[4] not in ("within", "extra"):
        raise Refusal("bad_order", tr("要写大促一共多少钱，再写 within（算在每月上限里）或 extra（在上限外另加）；客户没说清楚就先问"), again)
    total, top = _money(s, rest[3]), rest[4] == "extra"
    same = [x for x in sales(s, cc) if not over(x, day) and x["start"] <= end_.isoformat() and x["end"] >= first.isoformat()]
    if len(same) > 1:
        raise Refusal("overlap", tr("这几天已经有 {n} 个大促：{list}，先取消一个", n=len(same), list=tr('、').join(x['id'] for x in same)), f"{ASK} no {same[0]['id']}")
    old = same[0] if same else {}
    if old and on(old, day):
        first = date.fromisoformat(old["start"])    # it has begun: the days gone stay its days
        said = {**{k: v for k, v in said.items() if k == "to"}, **({"from": old["from"]} if old.get("from") else {})}
    elif first < day:
        raise Refusal("bad_days", tr("第一天已经过了；以前办过的大促用 past 记"), f"{ASK} past CC START END --note NAME")
    if top and gate.level(s) in gate.WRITES and total > (sum(old["days"].values()) if old.get("extra") else 0):          # on top of the month's money, so it raises that (R62)
        orders.admin_only(a.admin, tr("提高每月上限"))
    if end_ < day:
        raise Refusal("bad_days", tr("最后一天已经过了"), f"{ASK} end {old.get('id', 'ID')}")
    if (end_ - first).days >= LONGEST:
        raise Refusal("bad_days", tr("连已经过去的几天算，一次大促最多 {LONGEST} 天", LONGEST=LONGEST), again)
    wishes = _wishes(s, a.set, old)
    got = _estimate(app, s, store.peek(), cc, first, end_, total)
    days = {x["date"]: money.minor(x["amount"]["amount"], s["currency"]) for x in got["days"]}
    hopes = {x["date"]: [x["expectedPurchases"], money.minor(x["expectedValue"]["amount"], s["currency"])] for x in got["days"] if x.get("expectedPurchases") and x.get("expectedValue")}
    if old and list(old["days"]) == list(days) and sum(old["days"].values()) == total:
        days, hopes = old["days"], old.get("expect") or hopes          # only something else was said: the plan of the days stands
    if not days:
        raise Refusal("no_plan", tr("每天花多少没有算出来，没有记下"), "openmax-meta doctor --live")
    new = {"id": old.get("id") or f"{cc}-{first}", "country": cc, "name": (a.note or old.get("name") or tr("大促")).replace("|", "/")[:40], "start": first.isoformat(), "end": end_.isoformat(), "extra": top, "days": days, "expect": hopes, **wishes, **said,
           "creatives": sorted({*old.get("creatives", []), *rest[5:]}), "due": max(day, first - timedelta(days=3)).isoformat(), "state": "set", **({"fixed": old["fixed"]} if old.get("fixed") else {})}
    with store.lock(wait=10, name="settings"):
        s = store.settings()
        s["sales"] = [x for x in s.get("sales", []) if x["id"] != new["id"]] + [new]
        room = _room(s, store.peek(), cc, day, new)
        store.save_settings(s)
    return {"sale": _line(s, store.peek(), new), "plan": _shown(s, got), **room, **({"changed": old["id"]} if old else {}), **_now(app, a, s, new)}


def _room(s, state, cc, day, new):
    """What is left for the ordinary days of each month the sale touches; refused when a sale inside the cap does not fit in it."""
    monthly, out = money.minor(s["countries"][cc]["monthly"], s["currency"]), {}
    rec = state["campaigns"].get(cc) or {}
    for month in sorted({d[:7] for d in new["days"]}):
        this = month == f"{day:%Y-%m}"
        at = day if this else date.fromisoformat(month + "-01")
        mine = {"spent": rec.get("spent", 0), "went": rec.get("went", {}), "promo": rec.get("promo", {})} if this else {"spent": 0, "went": {}, "promo": {}}
        left = monthly - plain(s, cc, mine, at)["spent"]
        if left < 0 and not new["extra"]:
            raise Refusal("no_room", tr("{cc} {month} 的每月上限里放不下这么多，还差 {money}。问客户：少花一点，还是在上限外另加（extra）", cc=cc, month=month, money=money.shown(-left, s['currency'])), f"{ASK} set {cc} {new['start']} {new['end']} TOTAL extra")
        out[month] = {"cap": money.shown(monthly + extra(s, cc, mine, at), s["currency"]), "left_for_ordinary_days": money.shown(max(left, 0), s["currency"])}
    return {"months": out}


def _now(app, a, s, sale):
    """What touches today is done at once, not at the next run."""
    day = _day(app, s)
    had = app.store.peek()["sales"].get(sale["id"]) or {}
    if not s.get("started") or sale["start"] > (day + timedelta(days=1)).isoformat() and not (had.get("laid") or had.get("mine") or had.get("asked")):
        return {"then": tr("开始前一天排好加的钱和大促广告的起止时间，到点 Meta 自己投、自己停；开始后每 3 小时看一次")}
    try:
        app.round(a, only={sale["country"]}, make=False, pacing=True)
    except Refusal as e:
        raise Refusal("not_in_effect", tr("记下了，但还没有全部生效：{x}。下一次自动检查会接着做", x=e.text), f"{ASK} status") from None
    return _hand(app, s, sale) or {"in_effect": True}


def _hand(app, s, sale):
    """On `suggest` nothing was written: what the client may change themselves."""
    return {"suggested": gate.said(app.store.peek(), [sale["country"]])} if gate.level(s) == gate.SUGGEST else None


def add(app, a, rest):
    """Creatives of the sale, by their names on the shelf; before they are there too, so that their ads are never offered for opening."""
    if len(rest) < 2:
        raise Refusal("bad_order", tr("写大促编号和素材编号"), f"{ASK} add ID CREATIVE ...")
    with app.store.lock(wait=10, name="settings"):
        s = app.store.settings()
        sale = _find(s, rest)
        if sale["state"] != "set" or over(sale, _day(app, s)):
            raise Refusal("sale_over", tr("这个大促已经结束或取消了"), f"{ASK} status")
        sale["creatives"] = sorted({*sale["creatives"], *rest[1:]})
        app.store.save_settings(s)
    return {"sale": _line(s, app.store.peek(), sale), **_now(app, a, s, sale)}


def end(app, a, rest):
    """The client does not want it, or no longer: its ads stop now and the money goes back to the ordinary days."""
    with app.store.lock(wait=10, name="settings"):
        s = app.store.settings()
        sale, day = _find(s, rest), _day(app, s)
        if sale["state"] != "set" or over(sale, day):
            raise Refusal("sale_over", tr("这个大促已经结束或取消了"), f"{ASK} status")
        sale.update({"ended": day.isoformat()} if on(sale, day) else {"state": "no"})
        app.store.save_settings(s)
    b = app.store.peek()["sales"].get(sale["id"]) or {}
    return {"sale": _line(s, app.store.peek(), sale), **(_now(app, a, s, sale) if sale.get("ended") or b.get("laid") or b.get("mine") or b.get("asked") else {"then": tr("取消了，为它做的广告停着，要投请人打开")})}


def fixed(app, a, rest):
    """The client says the way to an order works again: what we paused goes on, and counting begins anew."""
    cc = (rest or [""])[0].upper()
    with app.store.lock(wait=10, name="settings"):
        s, state = app.store.settings(), app.store.peek()
        hit = [x for x in s.get("sales", []) if x["country"] == cc and (state["sales"].get(x["id"]) or {}).get("broken")]
        if not hit:
            raise Refusal("not_broken", tr("{x} 没有记着断了的", x=cc or tr('这个国家')), f"{ASK} status")
        for x in hit:
            x["fixed"] = app.now.isoformat()
        app.store.save_settings(s)
    try:
        app.round(a, only={cc}, make=False, pacing=True)
    except Refusal as e:
        raise Refusal("not_in_effect", tr("记下了，但还没有全部生效：{x}。下一次自动检查会接着做", x=e.text), f"{ASK} status") from None
    return {"country": cc, "in_effect": True}


def was(app, a, rest):
    """A sale the shop held before, so that the next one can be told from it."""
    with app.store.lock(wait=10, name="settings"):
        s = app.store.settings()
        cc, first, end_ = _span(s, rest, f"{ASK} past CC START END --note NAME")
        if end_ >= _day(app, s):
            raise Refusal("bad_days", tr("past 只记已经过去的大促"), f"{ASK} set CC START END TOTAL within|extra --note NAME")
        new = {"id": f"{cc}-{first}", "country": cc, "name": (a.note or tr("大促")).replace("|", "/")[:40], "start": first.isoformat(), "end": end_.isoformat(), "extra": False, "days": {}, "creatives": [], "due": "", "state": "past"}
        if any(x["id"] == new["id"] and x["state"] != "no" for x in s.get("sales", [])):
            raise Refusal("sale_known", tr("已经记过了：{id}", id=new['id']), f"{ASK} status")
        s["sales"] = [x for x in s.get("sales", []) if x["id"] != new["id"]] + [new]
        app.store.save_settings(s)
    return {"saved": new["id"]}


# --- looking ---
def _line(s, state, x):
    b = state["sales"].get(x["id"]) or {}
    return {"id": x["id"], "country": x["country"], "name": x["name"], "days": [x["start"], last(x)], "state": {"no": tr("取消"), "past": tr("以前的")}.get(x["state"]) or (tr("提前结束") if x.get("ended") else tr("定好了")),
            "total": money.shown(sum(x["days"].values()), s["currency"]), "money": tr("在每月上限外另加") if x["extra"] else tr("算在每月上限里"), "creatives_due": x["due"],
            "creatives": {i: tr(STAGE[b.get("ads", {}).get(i, "none")]) if shelf.short(i) in state["codes"] else tr("素材还没有放进来") for i in x["creatives"]}, "still_to_stop": len({*b.get("mine", []), *b.get("asked", [])}) if x.get("ended") else 0,
            "daily": {d: money.shown(n, s["currency"]) for d, n in {**x["days"], **b.get("amounts", {})}.items()}, "begins_and_ends": [f"{t:%Y-%m-%d %H:%M %z}" for t in span(s, x)],
            "target": tr("每花 1 元至少带回 {roas} 元", roas=t['roas']) if (t := x.get("target") or {}).get("roas") else tr("一单最多花 {money}", money=money.shown(t['cost'], s['currency'])) if t.get("cost") else tr("客户没有给"),
            "may_pause_when_broken": bool(x.get("stop")), "laid_ahead": {d: money.shown(y["add"], s["currency"]) for d, y in b.get("laid", {}).items() if not y.get("theirs")},
            "forecast": b.get("why") or None, "broken": (b.get("broken") or {}).get("step"), "result": b.get("result")}


def status(app, _a, _rest):
    s, state = app.store.settings(), app.store.peek()
    return {"sales": [_line(s, state, x) for x in s.get("sales", [])], "pace": {cc: p.get("state") for cc, p in state["pace"].items()}, "told": [n["text"] for n in state["notes"].values() if n["text"]]}


def check(app, a, _rest):
    """Every three hours. Without a sale that is on, or one whose ads are still to be stopped, Meta is not asked at all."""
    s = orders.kept(app.store)
    if not s.get("started"):
        return {"idle": tr("客户还没有点头，没有跑")}
    day, had = _day(app, s), app.store.peek()["sales"]

    def open_(x):
        """It begins tomorrow at the latest and is not over; or something of it is still at Meta."""
        b = had.get(x["id"]) or {}
        return x["state"] == "set" and not over(x, day) and x["start"] <= (day + timedelta(days=1)).isoformat() or bool(b.get("mine") or b.get("asked") or b.get("laid")) or x["state"] == "set" and over(x, day) and bool(b) and not b.get("closed")
    lands = {x["country"] for x in s.get("sales", []) if x["state"] in ("set", "no") and x["country"] in s["countries"] and open_(x)}
    return app.round(a, only=lands, make=False, pacing=True) if lands else {"idle": tr("现在没有大促")}


# --- the morning message ---
def calendar(state, hub):
    """Keep the shop's calendar with ours: what it no longer lists was still a sale."""
    rows, base = {(x["market"], x["name"], x["start"]): x for x in state["calendar"]}, hub / "exchange" / "promo.calendar" / "1"
    if files := sorted(base.glob("*/*.json"), key=lambda p: (p.stem, p.parent.name)):
        for x in json.loads(files[-1].read_text("utf-8").removeprefix("# promo.calendar/1\n"))["rows"]:
            rows[x["market"], x["name"], x["start"]] = {k: str(x.get(k) or "") for k in ("market", "name", "kind", "start", "end", "source")}
    state["calendar"] = sorted(rows.values(), key=lambda x: (x["start"], x["market"], x["name"]))[-500:]


def news(app, store, s):
    """(the lines for the client, what to write down once they were sent)."""
    state, day, lines, notes, results = store.state, _day(app, s), [], [], {}
    calendar(state, app.hub)
    for x in state["calendar"]:
        key = f"cand:{x['market']}:{x['name']}:{x['start']}"
        if x["market"] in s["countries"] and x["market"] not in s["stopped"] and day.isoformat() <= x["start"] <= (day + timedelta(days=SOON)).isoformat() and key not in state["notes"] and len(notes) < MOST \
                and not any(y["country"] == x["market"] and y["start"] <= x["end"] and y["end"] >= x["start"] for y in s.get("sales", [])):
            lines.append(tr("{market} {start} 到 {end} 有「{name}」，要做大促吗？要做，请说哪几天、打几折、哪些商品，我按以前的成绩估一个预算给您定。不回就不做。", market=x['market'], start=x['start'][5:], end=x['end'][5:], name=x['name']))
            notes.append(key)
    for x in s.get("sales", []):
        if x["state"] != "set" or x["country"] not in s["countries"]:
            continue
        if day.isoformat() < x["start"]:
            eve = day == date.fromisoformat(x["start"]) - timedelta(days=1)
            key = f"{x['id']}:{x['start']}:" + ("eve" if eve else "due")
            if (eve or day.isoformat() >= x["due"]) and key not in state["notes"]:
                lines.append(_ready(app, s, state, x, eve))
                notes.append(key)
        elif over(x, day) and ((gap := (day - date.fromisoformat(last(x))).days) <= 3 or 7 <= gap <= 10 and not ((state["sales"].get(x["id"]) or {}).get("result") or {}).get("whole")) and (got := _result(app, s, state, x)):
            results[x["id"]] = {**got, "whole": gap >= 7}          # a week later once more: orders come in late
            if (key := x["id"] + ":result") not in state["notes"]:
                lines.append(got["text"])
                notes.append(key)

    def told():
        for k in notes:
            state["notes"][k] = {"day": day.isoformat(), "text": "", "told": True}
        for i, got in results.items():
            book(state, {"id": i})["result"] = got
    return "".join(f"\n{x}" for x in lines), told


def _ready(app, s, state, x, eve):
    """What is still missing for a sale that comes: the money, the ads, their review, the stock."""
    cc, b, lacks = x["country"], state["sales"].get(x["id"]) or {}, []
    said = Counter(tr("还没有放进来") if shelf.short(i) not in state["codes"] else tr(STAGE[b.get("ads", {}).get(i, "none")]) for i in x["creatives"])
    if not x["creatives"]:
        lacks.append(tr("还没有一份大促素材"))
    lacks += [tr("{n} 份素材{k}", n=n, k=k) for k, n in said.items() if k not in (tr(STAGE["ready"]), tr(STAGE["running"]))]
    if out := lacking(state, cc, x):
        lacks.append(tr("{list} 缺货或货不够，它的广告不会跑", list=tr('、').join(out[:3])))
    try:
        app._account(s)
    except Refusal as e:
        lacks.append(e.text)
    if (state["count"].get(cc) or {}).get("status") not in (None, ads.ACTIVE) or cc in s["stopped"]:
        lacks.append(tr("广告系列现在停着，要先打开"))
    head = tr("{cc} 大促「{name}」{x}：", cc=cc, name=x['name'], x=tr('明天开始') if eve else x['start'][5:] + tr(' 开始'))
    good = said[tr(STAGE["ready"])] + said[tr(STAGE["running"])]
    return head + (tr("都准备好了，到时候自动投。") if not lacks else tr("还差 ") + tr("；").join(lacks) + tr("。") + (tr("已经好的 {good} 份会照常开始。", good=good) if good else tr("一条能投的都没有的话，到时候不会多花钱。")))


def _result(app, s, state, x):
    """What a sale came to: planned and spent, orders, return, how it compares with the days before it, and its creatives that earned."""
    cc, cur = x["country"], s["currency"]
    if not (camp := (state["campaigns"].get(cc) or {}).get("id")):
        return None
    first, end_, meta = date.fromisoformat(x["start"]), date.fromisoformat(last(x)), app.meta(s["account"])
    rows = insights.by_day(meta, camp, first - timedelta(days=14), end_, cur)
    a, before = (money.total([n for d, n in rows.items() if (d >= x["start"]) == inside]) for inside in (True, False))
    n, quiet_days = (end_ - first).days + 1, len([d for d, v in rows.items() if d < x["start"] and v["spend"]])
    times = round(a["spend"] / n / (before["spend"] / quiet_days), 1) if quiet_days else None
    by, names, target = {}, {shelf.short(i): i for i in x["creatives"]}, float(money.target(s, cc)) if any(at.get(k) for at in (s, s["countries"].get(cc, {})) for k in ("target_roas", "stop_roas")) else None
    of = {v["id"]: names[k.split()[1]] for k, v in state["made"].items() if " " in k and k.split()[1] in names}
    for r in insights.ads(meta, {camp}, first, end_):
        if r["ad"] in of:
            by.setdefault(of[r["ad"]], Counter()).update(spend=r["spend"], sales=r["sales"], orders=r["orders"])
    good = [i for i, c in sorted(by.items(), key=lambda kv: -kv[1]["sales"]) if target and c["orders"] >= 3 and c["sales"] >= target * c["spend"]]
    planned, b, aimed = sum(x["days"].values()), state["sales"].get(x["id"]) or {}, x.get("target") or {}
    reached = "" if not aimed else tr("，您定的目标是{x}", x=tr('每花 1 元带回 ') + aimed['roas'] + tr(' 元') if aimed.get('roas') else tr('一单 ') + money.shown(aimed['cost'], cur) + tr(' 以内')) + (
        tr("，这次一单花了 {money}", money=money.shown(a['spend'] // a['orders'], cur)) if aimed.get("cost") and a["orders"] else "")
    rest = "" if a["spend"] >= 0.9 * planned else tr("没花完，因为") + (tr("达不到目标，省下了") if b.get("why") == "under_target" else tr("您让提前结束") if x.get("ended") else tr("这个国家中途暂停过") if b.get("since") or b.get("broken") else tr("Meta 没有花出去")) + tr("。")
    hours = kept(_hours, app, s, camp, first, end_)
    text = tr("{cc} 大促「{name}」结束了：定了 {money}，花了 {money2}，{orders} 单，每花 1 元带回 {ratio} 元{reached}。每天平均花 {money3}", cc=cc, name=x['name'], money=money.shown(planned, cur), money2=money.shown(a['spend'], cur), orders=a['orders'], ratio=money.ratio(a['sales'], a['spend']), reached=reached, money3=money.shown(a['spend'] // n, cur)) \
           + (tr("，是平常的 {times} 倍", times=times) if times else "") + tr("。") + rest + (tr("卖得好的素材：{list}，下次可以照着做。", list=tr('、').join(good[:3])) if good else tr("没有哪份素材单独看得出好。")) + tr("大促广告已停，预算回到平常。")
    return {"planned": planned, "spent": a["spend"], "orders": a["orders"], "sales": a["sales"], "daily": a["spend"] // n, "times_ordinary": times, "good": good, "best_hours": hours, "changes": b.get("changes", 0), "text": text}
