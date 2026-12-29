"""`export shop.funnel/1`: per shop day and landing utm_content x utm_term, the human visits and their three funnel steps from
ShopifyQL, and the counted orders whose landing page carried the same tags. A tag is joined byte for byte; nothing reads it.

Ported from shopify-skill-pack@5924212:scripts/export_funnel.py and scripts/_lib/shop_funnel_rows.py.
"""

from __future__ import annotations

import json

from . import cache, clock, orders
from .contract import PACK
from .errors import Refusal

CONTRACT = "shop.funnel/1"
KEYS = ("sessions", "sessions_with_cart", "sessions_reached_checkout", "sessions_completed_checkout", "orders")


def rows(funnel: list[dict], placed: list[dict], days: set[str]) -> list[dict]:
    """A key only one source holds has 0 in the other's columns."""
    out: dict[tuple, dict] = {}

    def at(day: str, content: str, term: str) -> dict:
        return out.setdefault((day, content, term), {"day": day, "utm_content": content, "utm_term": term, **{k: 0 for k in KEYS}})

    for r in funnel:
        if r["day"] in days:
            row = at(r["day"], r["utm_content"], r["utm_term"])
            for k, column in zip(KEYS, ("sessions", "cart_sessions", "checkout_sessions", "completed_sessions")):
                row[k] += r[column]
    for o in placed:
        if o["day"] in days and o["status"] == "counted":
            tags = json.loads(o["utm"] or "{}")
            at(o["day"], str(tags.get("utm_content") or ""), str(tags.get("utm_term") or ""))["orders"] += 1
    return [out[k] for k in sorted(out)]


def build(c: cache.Cache, a) -> dict:
    reads = c.rows("SELECT * FROM funnel_reads")
    if not reads:
        raise Refusal("funnel_not_read", "This pack has not read the funnel yet", ["openmax-shopify pull funnel --days 14"])
    floor = min(r["from_day"] for r in reads)
    first, last = orders.day_range(c, a.from_day, a.to_day, [c.cover(), c.cover("funnel_reads")], floor, "pull funnel")
    days = set(clock.days_of(first, last))
    produced = max(clock.instant(r["through"]) for r in reads + c.rows("SELECT * FROM reads"))
    body = {"contract": CONTRACT, "producer": PACK, "produced_at": clock.utc(produced),
            "meta": {"timezone": c.info["timezone"], "from": first.isoformat(), "to": last.isoformat(),
                     "sources": {"visits": "ShopifyQL sessions, human visits, by the landing page's utm_content and utm_term",
                                 "orders": "the shop's counted orders by the landing page's utm_content and utm_term"}},
            "rows": rows(c.rows("SELECT * FROM funnel"), c.rows("SELECT day, status, utm FROM orders"), days)}
    return {"body": body, "narrowed": bool(a.from_day or a.to_day), "warnings": []}
