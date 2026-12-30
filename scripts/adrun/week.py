"""The week's money, day by day. The core weighs the weekdays by past weeks and splits the money (R35: the rules are the service's); here it is asked, and the week is shown."""

from datetime import timedelta
from pathlib import Path

from . import Refusal, money
from .words import tr

KEY = "在本包的文件夹里跑 python3 scripts/host.py connections set UG_MCP_KEY_META --stdin"
PACK = Path(__file__).resolve().parents[2]
EVEN, NAMES = [1.0] * 7, ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
WHY = {"TOO_FEW_WEEKS": "账户在这个国家还没有一个每天都花了钱的整周，先每天一样多", "NO_RETURN": "过去几周看不出哪天更好，每天一样多", "TOO_FEW_ORDERS": "过去几周的单数太少，看不出哪天更好，先每天一样多", "NOT_SETTLED": "过去几周看不出哪天更好，每天一样多"}


def begin(day):
    """The Tuesday the week of money begins on. Sales count within a day of the click, so last week, Monday to Sunday, is complete by then."""
    return day - timedelta(days=(day.weekday() - 1) % 7)


def core(tool, args):
    """The service's answer. With no `tool` it is only looked at whether it can be asked, and nothing is sent."""
    from ug_mcp_server import call              # here, so that a broken install costs the answer and not the round
    try:
        door = call.connect(PACK, role="meta")
        return door.call(tool, args) if tool else None
    except call.CoreError as e:
        key = e.code == "config" or e.detail in ("HTTP_401", "HTTP_403")
        raise Refusal("core_key" if key else "core_failed", tr("算预算、判好坏的服务{x}（{code}{x2}）", x=tr('没有钥匙，或者不认这把钥匙') if key else tr('没有答上来'), code=e.code, x2=tr("，{detail}", detail=e.detail) if e.detail else ''), tr(KEY) if key else "openmax-meta doctor --live") from None


def cash(n, cur):
    """As the core takes it: a JSON number with no more decimals than the currency has, so it is the same amount again when it comes back."""
    return {"amount": float(money.plain(n, cur)), "currency": cur}


def weigh(days, start, monthly, cur, sales=()):
    """(seven weights, Monday first, 1 being an even day; why) for the week that begins on `start`, from one country's `days`; the days in `sales` are left out."""
    got = core("meta_plan_week_budget", {
        "asOfDate": start.isoformat(), "monthBudget": cash(monthly, cur), "spentThisMonth": cash(0, cur), "saleDates": list(sales),
        "days": [{"date": d, "spend": cash(r["spend"], cur), "purchaseValue": cash(r["sales"], cur), "purchases": r["orders"]} for d, r in sorted(days.items())]})
    code = got["reasons"][0]["code"]
    if code == "BY_RESULTS" and len(set(got["weights"])) == 1:
        code = "NO_RETURN"
    return got["weights"], tr(WHY[code]) if code in WHY else tr("按账户在这个国家过去 {weeksRead} 周里每个星期几花 1 元带回多少定的", weeksRead=got['weeksRead'])


def spread(rec, day, monthly, least, cur):
    """({date: amount} from `day` to the Monday the week ends on, the level, is the month's money what holds it back). The core splits it, one rule for every case (R30, R35)."""
    today = day.isoformat()
    got = core("meta_split_week_budget", {"asOfDate": today, "monthBudget": cash(monthly, cur), "spentThisMonth": cash(rec["spent"], cur), "spentToday": cash(rec["went"].get(today, 0), cur),
                                          "minimumMonthBudget": cash(least, cur), "weights": rec["weights"], "step": rec.get("step", 0), "previousLevel": rec.get("last")})
    return {d["date"]: money.minor(d["amount"]["amount"], cur) for d in got["days"]}, got["level"], got["heldByMonth"]


def table(rec, day):
    """This week as it stands: [{date, name, today, plan, spent}]. `plan` is what Meta had on a day gone by (a day without a round kept the amount before it) and has today (a person's amount too: it holds for that day only), then, and before the day's first round, what is planned."""
    out, real = [], rec.get("real", {})
    had = real.get((begin(day) - timedelta(days=1)).isoformat())
    for i in range(7):
        d = begin(day) + timedelta(days=i)
        had = real.get(d.isoformat(), had)
        plan = had if d < day or d.isoformat() in real else rec.get("days", {}).get(d.isoformat(), had if d == day else None)
        out.append({"date": d, "name": tr(NAMES[d.weekday()]), "today": d == day, "plan": plan, "spent": rec.get("went", {}).get(d.isoformat(), 0) if d <= day else None})
    return out
