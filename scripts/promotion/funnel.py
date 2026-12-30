"""Does the way from a click to an order still work during a sale (flow 17 B1, G3, B3)? The core judges. The client is told at once; the country is paused only
where they said beforehand that it may be, and goes on when they say it is mended."""

from datetime import datetime, time, timedelta

from adrun import Refusal, ads, money, week
from adrun.words import tr

from . import book, note, span, today

LATE, SPANS = 3, (6, 12, 24)    # orders come in late: the last hours are left out; the spans looked at
STEPS = {"pageViews": "打开页面", "carts": "加购", "checkouts": "结账", "purchases": "购买"}
KEYS = ("clicks", "views", "cart", "checkout", "orders")


def counts(rows):
    """One day's or one span's steps, added up."""
    return [sum(x.get(k, 0) for x in rows) for k in KEYS]


def _named(n):
    return dict(zip(("clicks", *STEPS), n, strict=True))


def mend(r, cc):
    """What was broken is over when the client says so, or when a person opened the country again: counting begins anew."""
    c = r.live[cc]["campaign"]
    for sale in r.s.get("sales", []):
        b = r.state["sales"].get(sale["id"]) if sale["country"] == cc else None
        if not b or not (x := b.get("broken")):
            continue
        on_ = c["status"] == ads.ACTIVE
        if x["stop"] and not on_:
            x["done"] = True
        if x.get("done") and on_ or (sale.get("fixed") or "") > x["at"]:
            b.update(broken=None, step=None, since=r.now.isoformat(), judged="")
            r.store.save()


def halted(state, s, cc):
    """Is the country paused by us because its funnel broke?"""
    return any(((state["sales"].get(x["id"]) or {}).get("broken") or {}).get("stop") for x in s.get("sales", []) if x["country"] == cc)


def look(r, cc, hours, past):
    """`hours`: the last days by the hour, {day: {hour: steps}}; `past`: {day: its steps added up}."""
    sale = today(r.s, cc, r.day)
    if not sale or not r.pacing or r.live[cc]["campaign"]["status"] != ads.ACTIVE:
        return
    start, stop = span(r.s, sale)
    if not start <= r.here < stop:                  # its day, but not its hours: no leave to pause anything
        return
    b, end = book(r.state, sale), r.here.replace(minute=0, second=0, microsecond=0, tzinfo=None) - timedelta(hours=LATE)
    since, first = datetime.fromisoformat(b["since"]).astimezone(r.here.tzinfo).replace(tzinfo=None) if b["since"] else None, datetime.combine(r.day - timedelta(days=2), time())
    spans = {}
    for n in SPANS:
        if end - timedelta(hours=n) >= max(first, since or first):
            spans[n] = [hours.get(f"{t:%Y-%m-%d}", {}).get(t.hour, {}) for t in (end - timedelta(hours=i + 1) for i in range(n))]
    weeks = [counts([dict(zip(KEYS, x, strict=True)) for d, x in past.items() if d >= (r.day - timedelta(days=n)).isoformat()]) for n in (7, 28)]
    if not spans:
        return
    try:
        got = week.core("meta_check_funnel", {"recent": [{"hours": n, **_named(counts(x))} for n, x in spans.items()], "lastWeek": _named(weeks[0]), "lastFourWeeks": _named(weeks[1]),
                                              **({"stepBefore": b["step"]} if b["step"] else {})})
    except Refusal as e:
        return r.bad(cc, "pace", tr("{cc}：从点击到购买有没有断，这次没有判：{x}", cc=cc, x=e.text))
    b["step"] = got.get("step")
    if got["state"] != "broken":
        b["broken"] = None
        return
    leave, step, n = bool(sale.get("stop")), tr(STEPS[got["step"]]), got["hours"]
    b["broken"] = {"step": got["step"], "at": r.now.isoformat(), "stop": leave}         # the round pauses the country by this
    r.store.save()
    an_hour = money.shown(sum(x.get("spend", 0) for x in spans[n]) // n, r.cur)
    note(r.state, f"{cc}:broken:{r.day}", r.day, tr("{cc} 大促「{name}」：有人点广告，但「{step}」这一步断了，{n} 小时里平常该有 {expected:g} 个左右，一个都没有。\n", cc=cc, name=sale['name'], step=step, n=n, expected=got['expected'])
         + (tr("照您授权的，已经暂停 {cc}，没花的钱留着。请先自己下一单试试；修好了说「{cc} 修好了」，马上恢复。", cc=cc) if leave else
            tr("广告还在跑，每小时大约花 {an_hour}，没有自动停。请先自己下一单试试；要停，回「停 {cc}」。", an_hour=an_hour, cc=cc)), urgent=True)
