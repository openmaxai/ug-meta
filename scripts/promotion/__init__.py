"""Sales the client agreed to (flows 16 and 17, R39). What the client decided is in the settings ("sales"): the days, the money of each day, the
creatives, the target. What was done of it is in the state ("sales", "pace", "notes", "calendar"). The rounds ask this module what a sale changes: the money
of its days (`days`), the caps, which ads run, whether the funnel broke (`funnel`). Every amount is the core's; a sale runs in the country's own campaign."""

import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from adrun import Refusal, ads, gate, money, say, shelf
from adrun.words import theirs, tr
from ug_meta_api import schedule
from ug_meta_api.graph import MetaError, OutOfTime, Unknown

WAITS = {"PENDING_REVIEW", "IN_PROCESS", "PREAPPROVED", "WITH_ISSUES", "PENDING_BILLING_INFO"}          # Meta has not said yes yet
KEPT, AWAKE = 60, range(8, 22)                      # days a thing that was told is remembered; the hours the client is told in
FAILED = (MetaError, Unknown, OSError, LookupError, TypeError, ValueError, AttributeError, Refusal)          # one part of one country


# --- what the client decided ---
def sales(s, cc):
    return [x for x in s.get("sales", []) if x["country"] == cc and x["state"] == "set"]


def last(sale):
    """Its last day; one the client ended early has the day they said so."""
    return sale.get("ended") or sale["end"]


def on(sale, day):
    return not sale.get("ended") and sale["start"] <= day.isoformat() <= sale["end"]


def over(sale, day):
    return bool(sale.get("ended")) or sale["state"] == "no" or sale["end"] < day.isoformat()


def span(s, sale):
    """(the moment it begins, the moment it is over): as the client said, by the country's clock, or whole days of the account."""
    def at(said, day):
        return datetime.fromisoformat(said) if said else datetime.combine(day, time(), ZoneInfo(s["zone"]))
    return at(sale.get("from"), date.fromisoformat(sale["start"])), at(sale.get("to"), date.fromisoformat(sale["end"]) + timedelta(days=1))


def today(s, cc, day):
    return next((x for x in sales(s, cc) if on(x, day)), None)


def part(sale, day):
    """{date: money} of the sale's days that lie in the month of `day`: a month's cap and its sale money never lend to another month."""
    return {d: n for d, n in sale["days"].items() if d[:7] == f"{day:%Y-%m}"}


def quiet(s, cc, day):
    """A day of a sale, or the one after it: its money says nothing of the ordinary days."""
    return any(x["start"] <= day.isoformat() <= (date.fromisoformat(last(x)) + timedelta(days=1)).isoformat() for x in sales(s, cc))


def mark(s, cc):
    """What of the sales the ordinary days' amount depends on: [] without any, so that a plan made before there were sales stands."""
    return [[[x["id"], x["start"], last(x), x["extra"], sum(x["days"].values())] for x in got]] if (got := sales(s, cc)) else []


def held(s, cc, key):
    """The sale this ad ("<code> <creative>") was made for, until that is over: only the sale opens it, and nobody is asked to. None for any other ad."""
    return next((x for x in sales(s, cc) if not x.get("ended") and key.split()[1] in map(shelf.short, x["creatives"])), None)


# --- the month's money ---
def went(s, cc, days):
    """{date: money} of what the country spent on days of a sale."""
    return {d: n for d, n in days.items() if any(x["start"] <= d <= last(x) for x in sales(s, cc))}


def _went(rec, sale):
    return sum(n for d, n in rec.get("promo", {}).items() if sale["start"] <= d <= last(sale))


def extra(s, cc, rec, day):
    """What the sales add to this month's cap: those the client pays on top. A sale that is over adds what it spent, so what it left is not spent after it."""
    return sum(min(_went(rec, x), n) if over(x, day) else n for x in sales(s, cc) if x["extra"] and (n := sum(part(x, day).values())))


def plain(s, cc, rec, day):
    """`rec` as the ordinary days are to see it: without the sale money on top, and with the sale money that is still to come out of the cap set aside."""
    spent, by_day = rec["spent"], dict(rec["went"])
    for x in sales(s, cc):
        n, gone = sum(part(x, day).values()), _went(rec, x)
        if x["extra"]:
            spent -= min(gone, n)
        elif not over(x, day):
            spent += max(n - gone, 0)
        if x["start"] <= day.isoformat() <= last(x):
            by_day[day.isoformat()] = 0             # also on the day the client ended it: that money was the sale's
    return {**rec, "spent": max(spent, 0), "went": by_day}


def used_up(s, cc, rec, monthly, day):
    """Is the month's money gone? On a sale's days all of it counts; before them, what is set aside for the sale is not there to be spent."""
    return rec["spent"] >= monthly + extra(s, cc, rec, day) or not today(s, cc, day) and plain(s, cc, rec, day)["spent"] >= monthly


def top(s, cc, rec, monthly, day):
    """The most the country may have spent this month. During a sale that is what was spent before it and the sale's total, so that Meta itself stops there."""
    whole, sale = monthly + extra(s, cc, rec, day), today(s, cc, day)
    return min(whole, rec["spent"] - _went(rec, sale) + sum(part(sale, day).values())) if sale else whole


def least_return(r, cc):
    """What an ad must bring back at least: the client's ordinary number, or the sale's target while that is lower."""
    plain_, sale = r.s.get("stop_roas"), today(r.s, cc, r.day)
    aim, order = (sale or {}).get("target") or {}, r.state["campaigns"][cc].get("order")
    aim = Decimal(aim["roas"]) if aim.get("roas") else Decimal(str(round(order / aim["cost"], 2))) if aim.get("cost") and order else None
    return plain_ if not plain_ or aim is None else str(min(Decimal(plain_), aim))


def ours(r, cc, have):
    """Is this an amount the round wrote for a day of a sale? Going back from it to the ordinary one is part of the plan the client agreed to."""
    return have in {n for x in sales(r.s, cc) for n in (r.state["sales"].get(x["id"]) or {}).get("amounts", {}).values()}


def after(r, cc):
    """The core gave no amount for today. What Meta has stays (None), but for the amount of a sale that is over: then the last ordinary one."""
    rec, have = r.state["campaigns"][cc], int(r.live.get(cc, {}).get("campaign", {}).get("daily_budget") or 0)
    return rec.get("usual") if ours(r, cc, have) and not today(r.s, cc, r.day) else None


# --- a round ---
def book(state, sale):
    b = state["sales"].setdefault(sale["id"], {})
    for k, v in {"amounts": {}, "mine": [], "asked": [], "ads": {}, "closed": False, "plan": None, "laid": {}, "way": "ahead", "hours": {}, "judged": "", "used": False, "why": "", "changes": 0,
                 "broken": None, "step": None, "since": None}.items():
        b.setdefault(k, v)
    return b


def note(state, key, day, text, urgent=False):
    """Something the client is told, once; what is urgent at night too."""
    state["notes"].setdefault(key, {"day": day.isoformat(), "text": text, "told": False, **({"urgent": True} if urgent else {})})


def kept(read, *asked):
    """What `read` gives, or None when it could not be read: the console says so, and has all its other numbers."""
    try:
        return read(*asked)
    except (*FAILED, OutOfTime):
        return None


def awake(now):
    return now.hour in AWAKE


def tell(state, now):
    """Tell the client what is new, by day only, but for what is urgent. Why it could not be told, or None."""
    state["notes"] = {k: n for k, n in state["notes"].items() if not n["told"] or n["day"] >= (now.date() - timedelta(days=KEPT)).isoformat()}
    fresh = [n for _k, n in sorted(state["notes"].items()) if not n["told"] and (awake(now) or n.get("urgent"))]
    why = say.tell(["client"], "\n\n".join(n["text"] for n in fresh), about=tr("广告花费有反常")) if fresh else None
    for n in fresh:
        n["told"] = why is None
    return why


def step(r, cc):
    """The first thing a round does for a country: the ads of its sales, whether it spends and sells as usual, and the money of the sale's days."""
    from . import days, funnel, pace
    funnel.mend(r, cc)
    try:
        open_and_close(r, cc)
    except FAILED as e:
        r._failed(cc, "promo", tr("{cc}：开停大促的广告没做成：{x}", cc=cc, x=theirs(getattr(e, 'text', None) or str(e))), e)
    try:
        pace.look(r, cc)
    except FAILED as e:                             # a hint only: the round is whole without it
        r.bad(cc, "pace", tr("{cc}：花得快慢这次没有看成：{e}", cc=cc, e=theirs(str(e))))
        r._stop_if_fatal(e)
    try:
        days.arrange(r, cc)
    except FAILED as e:
        r._failed(cc, "promo", tr("{cc}：大促的钱没有排成，下一次接着排：{x}", cc=cc, x=theirs(getattr(e, 'text', None) or str(e))), e)


def pause_for(r, cc, rec, monthly):
    """(why the country may not run now, how the records say it), or two times None."""
    from . import funnel
    why = "client" if cc in r.s["stopped"] else "month" if used_up(r.s, cc, rec, monthly, r.day) else "broken" if funnel.halted(r.state, r.s, cc) else None
    return why, {"client": tr("客户要停"), "month": tr("这个月的钱花完了"), "broken": tr("大促期间从点击到购买断了，客户授权过自动停")}.get(why)


def open_and_close(r, cc):
    """Give a sale's ads their hours the day before, so that Meta starts and stops them by itself; where it does not take hours, open them on time. Stop
    those we opened when it is over. An ad a person opened is theirs; one a person paused stays paused."""
    c, live, day = r.live[cc]["campaign"], r.live[cc]["ads"], r.day
    for sale in [x for x in r.s.get("sales", []) if x["country"] == cc and (x["state"] == "set" or x["state"] == "no" and x["id"] in r.state["sales"])]:
        b, (start, stop) = book(r.state, sale), span(r.s, sale)
        if over(sale, day) or r.here >= stop:
            if not b["closed"]:
                _close(r, cc, sale, b, {a["id"]: (k, a) for k, a in live.items()})
            continue
        b["closed"] = False                         # given new days after it was over
        mine, begun = {i: _ads(live, i) for i in sale["creatives"]}, r.here >= start
        shut = c["status"] != ads.ACTIVE and c["id"] not in r.state["off"]          # a person paused the country: theirs to open
        if r.here >= start - timedelta(days=1) and cc not in r.s["stopped"] and not shut:
            for k, a in [x for rows in mine.values() for x in rows]:
                _open(r, cc, sale, b, k, a, begun, int(stop.timestamp()))
        b["ads"] = {i: got if (got := _stage(rows)) != "running" or begun else "ready" for i, rows in mine.items()}
        if begun and cc not in r.s["stopped"] and (shut or "running" not in b["ads"].values()):
            why = "广告系列有人暂停着，程序不会打开" if shut else "广告还在等 Meta 审核，审过了自动打开" if "review" in b["ads"].values() else "大促广告还停着，怎么打开已经列在待您拍板里" if r.gate.level == gate.SUGGEST and "ready" in b["ads"].values() else "没有一条能投的大促广告"
            note(r.state, f"{sale['id']}:none:{why[:4]}", day, tr("{cc} 的大促「{name}」已经开始，但{why}。现在没有多花钱。\n", cc=cc, name=sale['name'], why=tr(why)) + (
                tr("要投，请在 Meta 上打开这个系列；不做了，说「{cc} 大促不做了」。", cc=cc) if shut else tr("要多投几条，把大促素材发来；不做了，说「{cc} 大促不做了」。", cc=cc)))
    r.store.save()


def _ads(live, creative):
    return [(k, a) for k, a in live.items() if k.split()[1] == shelf.short(creative)]


def _stage(rows):
    """How far a creative's ads are: none, refused, review, ready or running; the furthest one counts."""
    said = {"running" if a["status"] == ads.ACTIVE and a.get("effective_status") not in {*WAITS, "DISAPPROVED"} else "refused" if (e := a.get("effective_status")) == "DISAPPROVED" else "review" if e in WAITS else "ready" for _k, a in rows}
    return next((x for x in ("running", "ready", "review", "refused") if x in said), "none")


def _has(b, a, start, stop):
    """Does Meta hold these hours for the ad already?"""
    had = b["hours"].get(a["id"])
    return bool(had) and had[1] == stop and (had[0] == start or start is None)


def _on(r, cc, sale, a, start, stop):
    """The pass to give an ad of the sale its hours and open it: the client agreed to the sale. On `suggest` they get the steps."""
    zone = ZoneInfo(r.s["zone"])
    first, end = (f"{datetime.fromtimestamp(t, zone):%m-%d %H:%M}" if t else tr("现在") for t in (start, stop))
    return r.gate.ask("sale", cc, tr("打开大促「{name}」的广告「{name2}」", name=sale['name'], name2=a['name']), tr("大促从 {first} 投到 {end}，钱照大促的计划", first=first, end=end), key=a["id"] + ":on", free=True,
                      how=tr("在 Ads Manager 搜广告编号 {id}，把排期写成 {first} 到 {end}（{zone} 时间），再打开", id=a['id'], first=first, end=end, zone=r.s['zone']))


def _timed(r, b, a, start, stop):
    """Has Meta taken these hours for the ad? Asked once: where it does not, the runs open and stop it."""
    had = b["hours"].get(a["id"])
    if _has(b, a, start, stop):
        return True
    want = [start or schedule.quarter(r.now.timestamp()), stop]
    if had is False or want[0] >= stop:             # in the sale's last quarter of an hour there is nothing left to write
        return False
    try:
        took = schedule.ad_hours(r.meta, a["id"], *want)
    except MetaError as e:
        if e.fatal or e.throttled:
            raise
        took = False
    b["hours"][a["id"]] = want if took else False
    r.store.save()
    return took


def _open(r, cc, sale, b, k, a, begun, stop):
    ours, start = a["id"] in b["mine"], None if begun else int(span(r.s, sale)[0].timestamp())
    if a["status"] == ads.ACTIVE:
        if not ours or _has(b, a, start, stop) or begun and b["hours"].get(a["id"]) is False or not (ok := _on(r, cc, sale, a, start, stop)):
            return
        with ok:
            if _timed(r, b, a, start, stop) or begun:                   # else the sale got other days
                return
            r.meta.post(a["id"], {"status": ads.PAUSED})                # it would run before the sale
        a["status"] = a["effective_status"] = ads.PAUSED
        r.state["made"][k]["opened"] = False
        return
    if r.state["made"][k].get("opened") or a["id"] in r.state["waste"]:
        return
    if (state := a.get("effective_status")) == "DISAPPROVED":
        return note(r.state, f"{sale['id']}:refused:{a['id']}", r.day, tr("{cc} 大促「{name}」的广告「{name2}」没过 Meta 的审核，没有打开，别的照跑。请换一份素材，或让 Agent 查是哪一条没过。", cc=cc, name=sale['name'], name2=a['name']))
    if state in WAITS:
        return                                      # the next run opens it
    if not begun and b["hours"].get(a["id"]) is False:
        return                                      # the first run of the sale opens it
    if not (ok := _on(r, cc, sale, a, start, stop)):
        if r.gate.level == gate.SUGGEST and a["id"] not in b["asked"]:
            b["asked"].append(a["id"])              # they open it by our word, and are told when it is to stop
        return
    try:
        with ok:
            if not _timed(r, b, a, start, stop) and not begun:
                return                              # the first run of the sale opens it
            if not ours:
                b["mine"].append(a["id"])           # written down first: if the answer is lost, the end of the sale still stops it
                r.store.save()
            ok.write(a["id"], a, status=ads.ACTIVE)
    except FAILED as e:
        if isinstance(e, MetaError) and a["id"] in b["mine"]:           # Meta said no: whoever opens it now, it was not us
            b["mine"].remove(a["id"])
        return r._failed(cc, "sale:" + a["id"], tr("{cc}：大促广告「{name}」没打开：{e}", cc=cc, name=a['name'], e=theirs(str(e))), e)
    a["status"], a["effective_status"], r.state["made"][k]["opened"] = ads.ACTIVE, ads.ACTIVE, True
    r.did(cc, tr("打开了大促「{name}」的广告「{name2}」", name=sale['name'], name2=a['name']) + ("" if begun else tr("，到开始那一刻 Meta 才投")))


def _close(r, cc, sale, b, there):
    for i in dict.fromkeys([*b["mine"], *b["asked"]]):
        k, a = there.get(i, (None, None))
        if a and a["status"] == ads.ACTIVE and f"sale:{cc}:{i}:off" not in r.state["declined"]:        # a no: they want it to go on
            if not (ok := r.gate.ask("sale", cc, tr("停大促广告「{name}」", name=a['name']), tr("大促「{name}」已经过了，它还在投", name=sale['name']), key=i + ":off", free=True, tell=True, how=tr("在 Ads Manager 搜广告编号 {i}，把它关掉", i=i))):
                continue                            # stays on the list
            try:
                with ok:
                    ok.write(i, a, status=ads.PAUSED)
            except FAILED as e:                     # stays on the list: the next run stops it
                r._failed(cc, "sale:" + i, tr("{cc}：大促「{name}」过了，广告「{name2}」没停成：{e}", cc=cc, name=sale['name'], name2=a['name'], e=theirs(str(e))), e)
                continue
            a["status"], a["effective_status"] = ads.PAUSED, ads.PAUSED
            r.state["made"][k]["opened"] = False    # it was us, not a person: another sale may open it again
            r.did(cc, tr("大促「{name}」过了，停了广告「{name2}」", name=sale['name'], name2=a['name']))
        b["mine"], b["asked"] = ([x for x in b[k] if x != i] for k in ("mine", "asked"))
        r.store.save()
    b["closed"] = not (b["mine"] or b["asked"])


def usable(r, cc, sale, begun):
    """Is there an ad of the sale that runs, or before it begins one that can, in an ad set that is on?"""
    on_, good = {k for k, a in r.live[cc]["sets"].items() if a["status"] == ads.ACTIVE}, ("running",) if begun else ("running", "ready")
    return any(_stage([x]) in good and x[0].split()[0] in on_ for i in sale["creatives"] for x in _ads(r.live[cc]["ads"], i))


def lacking(state, cc, sale):
    """The products of the sale's ads that cannot be advertised for their stock: out of it, or not yet back at enough (R50)."""
    codes = {k.split()[0] for k, v in state["made"].items() if " " in k and v.get("country") == cc and k.split()[1] in map(shelf.short, sale["creatives"])}
    return [g["name"] for g in (state["goods"].get(cc) or {}).values() if g["code"] in codes and g["why"] == "stock"]


def amount(r, cc, usual):
    """The daily budget today: the ordinary one, for what a sale gets more Meta adds by itself (`days`). Where it cannot, the sale's amount; the least once the total is gone."""
    if cc not in r.live or not (sale := today(r.s, cc, r.day)):
        return usual
    b, (start, stop) = book(r.state, sale), span(r.s, sale)
    if b["used"]:
        return max(money.daily(r.s["least"], r.day), 1)
    return b["amounts"].get(r.day.isoformat(), usual) if b["way"] == "daily" and start <= r.here < stop and usable(r, cc, sale, True) else usual


# --- the past ---
def past(state, s, cc, day):
    """[(first day, last day)] of the country's sales that are over: those the client ran here, and the shop's own discounts. A discount of more than
    three weeks is a price, not a sale."""
    rows = [(x["start"], last(x)) for x in s.get("sales", []) if x["country"] == cc and (x["state"] == "past" or x["state"] == "set" and over(x, day))]
    rows += [(x["start"], x["end"]) for x in state["calendar"] if x["market"] in (cc, "*") and x["kind"] == "sale" and re.match("shopify price rule", x["source"]) and x["end"] < day.isoformat()
             and (date.fromisoformat(x["end"]) - date.fromisoformat(x["start"])).days < 21]
    out = []
    for a, b in sorted(rows):                       # two that overlap are one
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out[-40:]


def dates(state, s, cc, day):
    """Every day of those sales in the last year, and of the one that is on."""
    now = today(s, cc, day)
    got = {(date.fromisoformat(a) + timedelta(days=i)).isoformat() for a, b in [*past(state, s, cc, day), *([(now["start"], day.isoformat())] if now else [])] for i in range((date.fromisoformat(b) - date.fromisoformat(a)).days + 1)}
    return sorted(d for d in got if d >= (day - timedelta(days=370)).isoformat())


def blocks(b, cc):
    """For the console's page of countries, from a board.Board: the sales that are on or to come."""
    return [{"type": "note", "text": tr("{cc} 大促「{name}」{start} 到 {x}，一共 {money}（{x2}）", cc=cc, name=x['name'], start=x['start'][5:], x=last(x)[5:], money=b.m(sum(x['days'].values())), x2=tr('在每月上限外另加') if x['extra'] else tr('算在每月上限里')) + (tr("，到现在花了 {money}", money=b.m(_went(b.rec(cc), x))) if on(x, b.day) else tr("，到时候自动开始")) + tr("。")}
            for x in sales(b.s, cc) if not over(x, b.day)]
