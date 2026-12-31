"""Every morning, country by country: one step up, down or none, by what the last days brought (flow 8, R30). The core decides, and says when to ask the client about the month's money (R35); here are the readings and the words. The next round writes the day's amount to Meta."""

from datetime import date, timedelta

import promotion
import shop_check
from ug_meta_api import insights

from . import ads, money, tracking, week
from .words import theirs, tr

LONG = 14                                           # days read: what the core is given, and what a question to the client tells
TOLD = {"YESTERDAY_BRAKE": "但昨天突然变差，今天不加", "MONEY_NOT_LIMITING": "但昨天的预算没花到九成，加了也花不掉", "RETURN_NEAR_LINE": "离目标不到一成，不动",
        "CLIENT_OVERRIDE_ACTIVE": "昨天的预算是人手改的，不动", "TRACKING_UNTRUSTED": "但整个账户 7 天没有一次购买，可能是像素坏了，不动", "READINGS_EXPIRED": "但昨天的预算没有记录，不动",
        "OVER_REPORTED": "但 Meta 报的单比店里的多，查清之前不加", "up": "加一步", "down": "减一步", "RESTING": "但刚动过，先看 3 天", "AT_UPPER_LIMIT": "已经加到头了，不再动", "AT_LOWER_LIMIT": "已经减到头了，不再动"}


def check(r):
    """`r`: a Round, of which only the reading is used. Returns what could not be read."""
    missed, today = [], r.day.isoformat()
    for cc, rec in sorted((cc, r.state["campaigns"][cc]) for cc in r.s["countries"] if cc in r.state["campaigns"] and cc not in r.s["stopped"]):
        if rec.get("checked") == today:
            continue
        try:
            _country(r, cc, rec, money.minor(r.s["countries"][cc]["monthly"], r.cur))
            rec["checked"] = today
        except Exception as e:                      # one country alone: the others go on, and a step taken stands
            if rec.get("checked") != today:
                rec["said"] = tr("成绩没有读到，今天不加不减")
            missed.append(tr("{cc} 的预算检查没有读完：{x}", cc=cc, x=theirs(getattr(e, 'text', None) or str(e))))
    return missed


def _country(r, cc, rec, monthly):
    """What the console says, the step and the question to the client. Everything is read before the step is taken."""
    today = r.day.isoformat()
    sale, live = promotion.quiet(r.s, cc, r.day), r.meta.get(rec["id"], fields="status")["status"] == ads.ACTIVE
    if (held := tracking.broken(r.state, r.day)) or sale or not live or rec.get("amount", [None])[0] != monthly:
        rec["said"] = tr("Meta 记的购买数现在不可信，不加不减") if held else tr("大促期间不加不减") if sale else tr("每月的钱刚改过，先照新的数花") if live else tr("广告系列没有开着，没有看")
        return
    days = {d: x for d, x in insights.by_day(r.meta, rec["id"], r.day - timedelta(days=LONG), r.day - timedelta(days=1), r.cur).items() if d not in promotion.dates(r.state, r.s, cc, r.day)}
    asked = _facts(r, cc, rec, monthly, days)
    r.spent(cc, rec)

    def ask(**more):
        if r.plan(cc, monthly) is None:             # also what the console shows of today, before the round writes it
            raise RuntimeError(r.found[f"{cc}:week"])
        return week.core("meta_decide_country_step", {**asked, "heldByMonth": rec["short"], **more})

    got, said = ask(), tr("近 14 天花的钱还少，看不准，不动")
    if over := (shop_check.gap(r.state, r.day) or {}).get("state") == "over_reported":          # its return looks better than it is: down as ever, never up (R61)
        got = {**got, **({"action": "keep", "reasons": [{"code": "OVER_REPORTED"}]} if got["action"] == "up" else {})}
    if n := got.get("readingDays"):
        read = _sum(r, days, n)
        said = tr("近 {n} 天每花 1 元带回 {ratio} 元，目标 {x}，{x2}", n=n, ratio=money.ratio(read['sales'], read['spend']), x=money.target(r.s, cc), x2=tr(TOLD.get(got['action']) or TOLD.get(got['reasons'][0]['code'], "不动")))
    rec["said"] = said
    if got["action"] != "keep":
        rec["moves"], rec["step"] = [*rec.get("moves", []), [today, rec.get("step", 0), got["step"], said]][-10:], got["step"]
        r.state["journal"].append({"at": r.now.isoformat(), "country": cc, "text": tr("每天的预算加了一步：{said}", said=said) if got["action"] == "up" else tr("每天的预算减了一步：{said}", said=said)})
        rec["checked"] = today                      # the step stands, also when what follows does not answer
        got = ask(step=rec["step"], lastMoveDate=today)              # of this only the question
    if (say := got.get("ask")) and not (over and say["kind"] == "raise_month"):
        long = _sum(r, days, LONG)
        rec["ask"] = {"day": today, "monthly": monthly, "to": None, "spend": long["spend"], "sales": long["sales"],
                      **({"to": money.minor(say["raiseTo"]["amount"], r.cur), "last": _since(r, rec)} if say["kind"] == "raise_month" else {})}


def _sum(r, days, n):
    return money.total([x for d, x in days.items() if d >= (r.day - timedelta(days=n)).isoformat()])


def _facts(r, cc, rec, monthly, days):
    """What the core is told, but for the month's hold on the money."""
    had, moves, old = rec.get("real", {}).get((r.day - timedelta(days=1)).isoformat()), rec.get("moves"), rec.get("ask")
    dark = f"{cc}:tracking" in r.state["problems"]
    return {"asOfDate": r.day.isoformat(), "monthBudget": week.cash(monthly, r.cur), "step": rec.get("step", 0), "amountChangedDate": rec["amount"][1],
            "lastMoveDate": moves[-1][0] if moves else None, "lastAskedDate": old["day"] if old else None,
            "days": [{"date": d, "spend": week.cash(x["spend"], r.cur), "purchaseValue": week.cash(x["sales"], r.cur), "purchases": x["orders"]} for d, x in sorted(days.items())],
            "orderValue": week.cash(rec["order"], r.cur) if rec.get("order") else None, "budgetYesterday": None if had is None else week.cash(had, r.cur),
            "targetRoas": float(money.target(r.s, cc)), "minimumRoas": float(low) if (low := money.least(r.s, cc)) else None, "clientOverrideActive": bool(rec.get("hand")), "trackingFlagged": dark,
            "accountPurchasedRecently": None if dark or _sum(r, days, 7)["orders"] else bool(insights.happened(r.meta, r.day, "purchase"))}


def _since(r, rec):
    """What the last change of the month's money brought: [the day, days on each side, more spent, more sold]; None when it cannot be told."""
    since = date.fromisoformat(rec["amount"][1])
    n = min(LONG, (r.day - since).days)
    rows = insights.by_day(r.meta, rec["id"], since - timedelta(days=n), since + timedelta(days=n - 1), r.cur) if n >= 7 else {}
    was, then = (money.total([x for d, x in rows.items() if (d >= since.isoformat()) == after]) for after in (False, True))
    return [since.isoformat(), n, then["spend"] - was["spend"], then["sales"] - was["sales"]] if was["spend"] and then["spend"] > was["spend"] else None
