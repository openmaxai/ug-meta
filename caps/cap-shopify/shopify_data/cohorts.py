"""`export shop.cohorts/1`: the shop's customers as aggregates by market and month of first order, and one row per shop day and
market. It needs the shop's whole history. No customer id, name or order id is in it.

Ported from shopify-skill-pack@5924212:scripts/export_cohorts.py and scripts/_lib/shop_cohorts.py.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from . import cache, orders
from .contract import PACK
from .errors import Refusal

CONTRACT = "shop.cohorts/1"
HORIZONS = (30, 60, 90, 180, 365)
WEEKS = 53
SUMS = ("revenue", "revenue_sq", "revenue_costed", "cost")


def aggregate(placed: list[dict], customer_of: dict[str, str], unit_cost: dict[str, float], to_day: date) -> dict:
    """`placed`: shop.orders/1 rows; `customer_of` groups a customer's orders and is never written. A customer's market is the
    ship-to country of the first order."""
    counted = [o for o in placed if o["status"] == "counted"]
    by_customer: dict[str, list] = defaultdict(list)
    for o in counted:
        if customer_of.get(o["order_id"]):
            by_customer[customer_of[o["order_id"]]].append(o)
    cells: dict[tuple, dict] = {}
    for mine in by_customer.values():
        mine.sort(key=lambda o: (o["created_at"], o["order_id"]))
        d0 = date.fromisoformat(mine[0]["day"])
        key = (mine[0].get("country") or "unknown", mine[0]["day"][:7])
        cell = cells.setdefault(key, {"market": key[0], "month": key[1], "customers": 0, "first_revenue": 0.0,
                                      "horizons": {str(h): {"eligible": 0, "repeat": 0, "third": 0, **{k: 0.0 for k in SUMS}} for h in HORIZONS},
                                      "second_weeks": [0] * WEEKS})
        cell["customers"] += 1
        cell["first_revenue"] += mine[0]["net_revenue"]
        after = [(date.fromisoformat(o["day"]) - d0).days for o in mine]
        if len(mine) > 1:
            cell["second_weeks"][min(after[1] // 7, WEEKS - 1)] += 1
        for h in HORIZONS:
            if (to_day - d0).days < h:
                continue
            within = [o for o, n in zip(mine, after) if n <= h]
            x = cell["horizons"][str(h)]
            x["eligible"] += 1
            x["repeat"] += len(within) > 1
            x["third"] += len(within) > 2
            value = sum(o["net_revenue"] for o in within)
            x["revenue"] += value
            x["revenue_sq"] += value * value
            for li in (li for o in within for li in o["lines"]):
                cost = unit_cost.get(li.get("variant_id"))
                if cost is not None:
                    x["revenue_costed"] += li["net"]
                    x["cost"] += cost * li["quantity"]
    for cell in cells.values():
        cell["first_revenue"] = round(cell["first_revenue"], 2)
        for x in cell["horizons"].values():
            x.update({k: round(x[k], 2) for k in SUMS})
    days: dict[tuple, dict] = {}
    for o in counted:
        k = (o["day"], o.get("country") or "unknown")
        d = days.setdefault(k, {"day": k[0], "market": k[1], "orders": 0, "new": 0, "revenue": 0.0, "new_revenue": 0.0})
        d["orders"] += 1
        d["revenue"] += o["net_revenue"]
        if o.get("customer_order_index") == 1:
            d["new"] += 1
            d["new_revenue"] += o["net_revenue"]
    for d in days.values():
        d["revenue"], d["new_revenue"] = round(d["revenue"], 2), round(d["new_revenue"], 2)
    return {"cohorts": [cells[k] for k in sorted(cells)], "days": [days[k] for k in sorted(days)]}


def build(c: cache.Cache, a) -> dict:
    body = orders.read(c, None, a.to_day)
    meta = body["meta"]
    if not meta["history_complete"]:
        raise Refusal("history_incomplete", "The readings do not hold the shop's whole history: a customer's first order cannot be told",
                      ["openmax-shopify pull shop --all"])
    customer_of = {r["order_id"]: r["customer_id"] for r in c.rows("SELECT order_id, customer_id FROM orders WHERE customer_id IS NOT NULL")}
    unit_cost = {r["variant_id"]: r["unit_cost"] for r in c.rows("SELECT variant_id, unit_cost FROM variants WHERE unit_cost IS NOT NULL")}
    doc = {"contract": CONTRACT, "producer": PACK, "produced_at": body["produced_at"],
           "meta": {"timezone": meta["timezone"], "currency": c.info["currency"], "from": meta["from"], "to": meta["to"], "history_complete": True,
                    "horizons": list(HORIZONS), "market_rule": "ship_to_country_of_first_order"},
           **aggregate(body["orders"], customer_of, unit_cost, date.fromisoformat(meta["to"]))}
    return {"body": doc, "narrowed": bool(a.to_day), "warnings": []}
