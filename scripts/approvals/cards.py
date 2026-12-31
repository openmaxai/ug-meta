"""Build the workbench's waiting cards from local state."""

import re
from datetime import date, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from adrun import Refusal, gate, money
from adrun.words import tr

from .spend import iso_minor, seven_days, stopping_cost

TODAY = {"waste", "stock", "poor"}
THIS_WEEK = {"week", "open", "cap", "back", "look"}
OBJECT_LEVEL = {"waste": "ad", "poor": "ad", "withdrawn": "ad", "stock": "adset", "back": "adset", "goods": "adset"}


def shop_id(settings):
    value = settings.get("shop_id")
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.myshopify\.com", value):
        raise Refusal("no_shop_id", tr("投放设置缺店铺永久地址 shop_id"), "openmax-meta setup --file FILE")
    return value


def _expiry(row, zone):
    return datetime.combine(date.fromisoformat(row["sent"] or row["given"]) + timedelta(days=1), time.min, zone)


def _impact(row, state, settings, day):
    kind = row["kind"]
    if kind not in TODAY:
        return None
    subject = row["key"].split(":", 2)[-1]
    target = {"adset": subject} if kind == "stock" else {"ad": subject}
    return seven_days(state.get("approval_spend", {}), day, settings["account"], settings["currency"], **target)


def _cost(row, settings, impact):
    kind, currency = row["kind"], settings["currency"]
    amount = 0
    unit = "per_day"
    none = tr("不超过现有预算")
    if kind in TODAY:
        if impact is None:
            none = tr("算不出近 7 天的花费")
        else:
            amount = stopping_cost(impact)
    elif kind == "week":
        amount = row.get("more", 0)
    elif kind == "cap":
        if row.get("cap_before"):
            unit, amount = "at_most", row["cap_after"] - row["cap_before"]
        else:
            none = tr("原来没有花费上限")
    elif kind == "sale" and row.get("sale_add"):
        unit, amount = "at_most", row["sale_add"]
    elif kind in ("open", "look") and row.get("first_daily") is not None:
        amount = row["first_daily"]
    normalized = iso_minor(amount, currency)
    if not normalized:
        return {"kind": "none", "amount": 0, "currency": currency, "text": none}
    return {"kind": unit, "amount": normalized, "currency": currency, "text": money.shown(abs(amount), currency)
            + (tr("（减少）") if amount < 0 else tr("（增加）"))}


def _topic(row, settings):
    kind, country, *subject = row["key"].split(":", 2)
    if kind in OBJECT_LEVEL and subject:
        return f"{kind}:{OBJECT_LEVEL[kind]}:{subject[0]}"
    identifier = f"{kind}:country:{settings['account']}:{country}"
    return f"{identifier}:{subject[0]}" if subject else identifier


def _text(value, limit):
    return value if len(value) <= limit else value[:limit - 1] + "…"


def _card(row, state, settings, now, expiry):
    kind = row["kind"]
    spend = _impact(row, state, settings, now.date())
    currency = settings["currency"]
    button = "done" if gate.level(settings) == gate.SUGGEST else "approve"
    undo = {"can": "yes", "days": gate.QUIET} if button == "approve" else {"can": "no", "lost": tr("这是您自己改的，程序不能替您退回。要退回请在广告管理工具里改")}
    return {
        "producer": "meta",
        "module": "meta_ads",
        "shop": {"platform": "shopify", "id": settings["shop_id"]},
        "topic": _topic(row, settings),
        "language": settings.get("language") or "zh",
        "what": _text(row["what"], 120),
        "why": _text(row["why"], 500),
        "cost": _cost(row, settings, spend),
        "undo": undo,
        "urgency": "today" if kind in TODAY else "this_week" if kind in THIS_WEEK else "whenever",
        "changes": [{"what": _text(row["what"], 200), "before": row.get("was"), "after": row["to"]}],
        "impact": None if spend is None else {"amount": iso_minor(spend, currency), "currency": currency},
        "expires_at": expiry.isoformat(),
        "status": "waiting",
        "button": button,
    }


def refresh(state, settings, at):
    """Assign versions while the writer holds the state lock."""
    if not settings.get("shop_id") or gate.level(settings) == gate.AUTO:
        return
    zone = ZoneInfo(settings["zone"])
    now = at.astimezone(zone)
    for row in gate.rows(state):
        expiry = _expiry(row, zone)
        if not row.get("to") or expiry <= now:
            row.pop("approval_card", None)
            continue
        if state.get("approval_build_pending") and row["kind"] == "ad" and row.get("approval_card"):
            continue
        card = _card(row, state, settings, now, expiry)
        identity = [settings["account"], card["shop"], row["key"], row["parts"], row["what"],
                    row.get("was"), row["to"], [card["cost"][key] for key in ("kind", "amount", "currency")], card["button"], row["given"]]
        previous = row.get("approval_card") or {}
        if previous.get("identity") == identity:
            doc = previous["document"]
            card.update(id=doc["id"], produced_at=doc["produced_at"])
        else:
            card.update(id=str(uuid4()), produced_at=at.isoformat())
        row["approval_card"] = {"identity": identity, "document": card}


def snapshot(store, settings, at):
    """Read cards using the same atomic state file the writer publishes."""
    payload = {"cards": [], "produced_at": at.isoformat()}
    if gate.level(settings) == gate.AUTO:
        return payload
    identity = shop_id(settings)
    zone = ZoneInfo(settings["zone"])
    now = at.astimezone(zone)
    rows = [row for row in gate.rows(store.peek(require_existing=True)) if _expiry(row, zone) > now]
    for rank, row in enumerate(rows, 1):
        saved = row.get("approval_card")
        card = saved["document"] if saved else None
        if (not row.get("to") or not card or card["shop"]["id"] != identity
                or saved["identity"][0] != settings["account"]
                or card["button"] != ("done" if gate.level(settings) == gate.SUGGEST else "approve")):
            raise Refusal("approvals_not_ready", tr("第 {no} 条（{cc}）还没有完整的工作台数据，下一轮重算后再取", no=row["no"], cc=row["country"]),
                          "openmax-meta round")
        payload["cards"].append({**card, "rank": rank})
    return payload
