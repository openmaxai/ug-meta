"""`export onboard.reads/1`: what the shop already tells about the client. Scope `account`: currency, time zone, whether prices
include tax. Scope a country (`--country CC`): average order value and total, tax share, cost coverage and cost-of-goods share,
and the return rate of the orders old enough to have been returned. A value is what was read, never a confirmed one; a figure
the readings cannot give is left out. Unit costs come out only as these two shares.

Ported from shopify-skill-pack@5924212:scripts/onboard_read.py and scripts/_lib/shop_returns.py.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal

from . import cache, clock
from .contract import PACK
from .errors import Refusal, warning

CONTRACT = "onboard.reads/1"


def _d(x) -> Decimal:
    return Decimal(str(x if x is not None else 0))


def _share(part: Decimal, whole: Decimal) -> float:
    return float((part / whole).quantize(Decimal("0.0001")))


def country_of(o: dict) -> str | None:
    """An order's ship-to country, else its bill-to."""
    for key in ("country", "billing_country"):
        c = str(o.get(key) or "").strip().upper()
        if len(c) == 2 and c.isalpha():
            return c
    return None


def returns(placed: list[dict], refunds: list[dict], *, cutoff: str, settle_days: int, taxes_included: bool) -> dict:
    """{n, early, sales, refunded} over the settled orders: placed on or before `cutoff` AND last read after the settle lag had
    passed (a later refund is in the reading only then). A refund that named no line has no value here."""
    back: dict[str, Decimal] = {}
    for r in refunds:
        back[r["order_id"]] = back.get(r["order_id"], Decimal(0)) + _d(r["subtotal"]) - (_d(r["tax"]) if taxes_included else 0)
    out = {"n": 0, "early": 0, "sales": Decimal(0), "refunded": Decimal(0)}
    for o in placed:
        if o["day"] > cutoff:
            continue
        if clock.instant(o["read_at"]) < clock.instant(o["created_at"]) + timedelta(days=settle_days):
            out["early"] += 1
            continue
        out["n"] += 1
        out["sales"] += _d(o["revenue"])
        out["refunded"] += back.get(o["order_id"], Decimal(0))
    return out


def country_values(c: cache.Cache, country: str, a, warnings: list[dict]) -> list[tuple]:
    """[(param, value, what, evidence)] of one country."""
    days, settle, least = a.params["onboard_read_days"], a.params["return_settle_days"], a.params["return_min_orders"]
    incl = bool(c.info["taxes_included"])
    today = clock.today(c.zone)
    start, cutoff = today - timedelta(days=days - 1), today - timedelta(days=settle)
    span = (start.isoformat(), today.isoformat())
    mine = [o for o in c.rows("SELECT * FROM orders WHERE status='counted' AND day BETWEEN ? AND ?", span) if country_of(o) == country]
    ids = {o["order_id"] for o in mine}
    lines = [x for x in c.rows("SELECT l.*, v.unit_cost FROM order_lines l LEFT JOIN variants v USING(variant_id) WHERE l.gift_card=0") if x["order_id"] in ids]
    unread = [d for d in clock.days_of(start, today - timedelta(days=1)) if not cache.read_day(c.cover(), date.fromisoformat(d), c.zone)]
    if unread:
        warnings.append(warning("window_unread", f"no orders reading covers {clock.spans(unread)} through its end: the orders of those days are missing from the values"))
    n = len(mine)
    window = f"{span[0]}..{span[1]} ({days} days)"
    evidence = f"{n} counted orders of {country} (ship-to, else bill-to) placed {window}; amounts in {c.info['currency']}"
    out: list[tuple] = []
    if not n:
        warnings.append(warning("no_orders", f"{country} has no counted order in {window}: nothing of it is read"))
        return out
    revenue = sum(_d(o["revenue"]) for o in mine)
    tax = sum(_d(o["tax"]) for o in mine)
    paid = revenue + tax + sum(_d(o["shipping"]) for o in mine)
    out.append(("avg_order_value", cache.money(revenue / n), "shop.orders: mean revenue per order, before refunds, without shipping", evidence))
    out.append(("avg_order_total", cache.money(paid / n), "shop.orders: mean of revenue + tax + shipping per order, what the customer paid", evidence))
    if revenue > 0:
        out.append(("tax_share", _share(tax, revenue), "shop.orders: tax over revenue", evidence))
    net = [(x, _d(x["gross"]) - _d(x["discount"]) - (_d(x["tax"]) if incl else 0)) for x in lines]
    total = sum((v for _, v in net), Decimal(0))
    costed = sum((v for x, v in net if x["unit_cost"] is not None), Decimal(0))
    if total > 0:
        out.append(("cost_coverage", _share(costed, total), "shop.lines: share of net line revenue whose variant states a unit cost", evidence))
    if costed > 0:
        cogs = sum((_d(x["unit_cost"]) * x["quantity"] for x, _ in net if x["unit_cost"] is not None), Decimal(0))
        out.append(("cogs_share", _share(cogs, costed), "shop.lines: unit cost x quantity over the net revenue of the lines with a unit cost", evidence))
    else:
        warnings.append(warning("costs_missing", f"no sold line of {country} is on a variant that states a unit cost: cogs_share is not read"))
    got = returns(mine, c.rows("SELECT * FROM refund_lines"), cutoff=cutoff.isoformat(), settle_days=settle, taxes_included=incl)
    if got["early"]:
        warnings.append(warning("returns_read_early", f"{got['early']} orders were last read before their {settle}-day lag had passed: left out of the return rate; pull the window again"))
    if got["n"] < least or got["sales"] <= 0:
        warnings.append(warning("return_sample_thin", f"{country} has {got['n']} settled orders, fewer than the {least} a return rate needs: return_rate is not read"))
    else:
        out.append(("return_rate", _share(got["refunded"], got["sales"]), "shop.returns: value refunded over the net sales of the settled orders",
                    f"{got['n']} settled orders of {country} placed {start.isoformat()}..{cutoff.isoformat()}, settle lag {settle} days"))
    return out


def build(c: cache.Cache, a) -> dict:
    country = (a.country or "").strip().upper() or None
    if country and not re.fullmatch(r"[A-Z]{2}", country):
        raise Refusal("country_invalid", f"--country {a.country!r} is not a two-letter country code")
    warnings: list[dict] = []
    as_of = clock.today(c.zone).isoformat()
    if country:
        values = country_values(c, country, a, warnings)
    else:
        shop = f"the shop's own setting, as read {c.info['pulled_at']}"
        values = [("shop_currency", c.info["currency"], "shop.info: currency", shop), ("shop_timezone", c.info["timezone"], "shop.info: time zone", shop),
                  ("prices_include_tax", bool(c.info["taxes_included"]), "shop.info: taxes included", shop)]
    body = {"producer": PACK, "scope": country or "account", "as_of": as_of,
            "reads": [{"param": p, "value": v, "what": what, "evidence": ev, "as_of": as_of} for p, v, what, ev in values]}
    return {"body": body, "narrowed": bool(country), "warnings": warnings}
