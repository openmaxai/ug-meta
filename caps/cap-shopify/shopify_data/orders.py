"""`export shop.orders/1`: one row per order of the days the shop was read, with its money after refunds, its landing tags, the
product page it came in on and its lines, and no person: a customer appears only as the pseudonymous `customer_key`.

Ported from shopify-skill-pack@5924212:scripts/export_orders.py and scripts/_lib/shop_orders.py.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal

from . import cache, clock, store
from .contract import PACK
from .errors import Refusal, warning

CONTRACT = "shop.orders/1"
COUNTRY = re.compile(r"[A-Z]{2}")


def _d(x) -> Decimal:
    return Decimal(str(x if x is not None else 0))


def day_range(c: cache.Cache, from_day: str | None, to_day: str | None, covers: list, floor: str | None, pull: str) -> tuple[date, date]:
    """The shop days a windowed document takes: the asked range, every day of it read, else the last unbroken run of read days.
    A day is read when every cover holds it. Readings that hold the whole history reach back without end, so there the run stops
    at `floor`, the earliest day anything happened."""
    today = clock.today(c.zone)

    def read(d: date) -> bool:
        return all(cache.read_day(cv, d, c.zone) for cv in covers)

    if from_day or to_day:
        last = clock.parse_day(to_day, "--to") if to_day else today - timedelta(days=1)
        first = clock.parse_day(from_day, "--from") if from_day else date.fromisoformat(floor or last.isoformat())
        if last < first or last >= today:
            raise Refusal("range_invalid", f"{first}..{last} is not a range of shop days that are over (today is {today})")
        unread = [d for d in clock.days_of(first, last) if not read(date.fromisoformat(d))]
        if unread:
            raise Refusal("days_not_read", f"No reading covers {clock.spans(unread)} through its end: a day of zero rows would say nothing happened",
                          [f"openmax-shopify {pull} --from {unread[0]}"])
        return first, last
    ends = [b for cv in covers for _, b in cv]
    if not ends:
        raise Refusal("days_not_read", "No reading covers any whole shop day yet", [f"openmax-shopify {pull}"])
    last = min(today - timedelta(days=1), max(ends).astimezone(c.zone).date())
    stop = max(ends).astimezone(c.zone).date() - timedelta(days=3650)
    while not read(last):
        last -= timedelta(days=1)
        if last < stop:
            raise Refusal("days_not_read", "No reading covers any whole shop day yet", [f"openmax-shopify {pull}"])
    first = last
    whole = all(cv and cv[0][0] is None for cv in covers)
    while read(first - timedelta(days=1)) and not (whole and (floor is None or (first - timedelta(days=1)).isoformat() < floor)):
        first -= timedelta(days=1)
    return first, last


def order_index(orders: list[dict]) -> dict[str, int]:
    """{order_id: its place among the customer's counted orders, 1 for the first}."""
    by: dict[str, list] = defaultdict(list)
    for o in orders:
        if o["status"] == "counted" and o["customer_id"]:
            by[o["customer_id"]].append((o["created_at"], o["order_id"]))
    return {oid: i for rows in by.values() for i, (_, oid) in enumerate(sorted(rows), start=1)}


def rows(orders: list[dict], lines: list[dict], refunds: list[dict], *, zone, currency: str, taxes_included: bool,
         index: dict[str, int] | None, key_of, products: dict[str, str] | None = None) -> list[dict]:
    lines_of: dict[str, list] = defaultdict(list)
    for li in lines:
        if not li["gift_card"]:
            lines_of[li["order_id"]].append(li)
    back_line: dict[str, Decimal] = defaultdict(Decimal)
    back_order: dict[str, Decimal] = defaultdict(Decimal)
    for r in refunds:
        v = _d(r["subtotal"]) - (_d(r["tax"]) if taxes_included else 0)
        back_line[r["line_item_id"]] += v
        back_order[r["order_id"]] += v
    out = []
    for o in sorted(orders, key=lambda o: (o["created_at"], o["order_id"])):
        row = {"order_id": o["order_id"], "created_at": clock.instant(o["created_at"]).astimezone(zone).isoformat(timespec="seconds"),
               "day": o["day"], "hour": o["hour"], "status": o["status"], "currency": o["currency"] or currency,
               "net_revenue": cache.money(_d(o["revenue"]) - back_order.get(o["order_id"], 0)), "utm": json.loads(o["utm"] or "{}")}
        if o["customer_id"]:
            row["customer_key"] = key_of(o["customer_id"])
        if index is not None and o["order_id"] in index:
            row["customer_order_index"] = index[o["order_id"]]
        entry = o.get("entry_handle")          # None: not read, or no handle to tell a product by
        if entry == "":
            row["entry_product_id"] = ""
        elif entry and entry in (products or {}):          # a handle no product has now (deleted, renamed) says nothing
            row["entry_product_id"] = products[entry]
        if COUNTRY.fullmatch((o["country"] or "").upper()):
            row["country"] = o["country"].upper()
        row["lines"] = []
        for li in sorted(lines_of.get(o["order_id"], []), key=lambda li: li["line_id"]):
            net = _d(li["gross"]) - _d(li["discount"]) - (_d(li["tax"]) if taxes_included else 0) - back_line.get(li["line_id"], 0)
            line = {"quantity": li["quantity"], "net": cache.money(net)}
            for k in ("product_id", "variant_id"):          # a custom line has neither: kept, so the lines still add up
                if li[k]:
                    line[k] = li[k]
            row["lines"].append(line)
        out.append(row)
    return out


def read(c: cache.Cache, from_day: str | None, to_day: str | None) -> dict:
    """The document's body for the days asked."""
    every = c.rows("SELECT * FROM orders")
    cover = c.cover()
    oldest = min((o["day"] for o in every), default=None)
    first, last = day_range(c, from_day, to_day, [cover], oldest, "pull shop")
    history = cache.covered(cover, None, clock.midnight(last + timedelta(days=1), c.zone))
    chosen = [o for o in every if first.isoformat() <= o["day"] <= last.isoformat()]
    ids = {o["order_id"] for o in chosen}
    secret = store.customer_secret()
    products = {str(p["handle"]).casefold(): p["product_id"] for p in c.rows("SELECT handle, product_id FROM products") if p["handle"]}
    body = {"producer": PACK, "produced_at": clock.utc(max(b for _, b in cover)),
            "meta": {"timezone": c.info["timezone"], "from": first.isoformat(), "to": last.isoformat(), "history_complete": history},
            "orders": rows(chosen, [x for x in c.rows("SELECT * FROM order_lines") if x["order_id"] in ids],
                           [x for x in c.rows("SELECT * FROM refund_lines") if x["order_id"] in ids], zone=c.zone, currency=c.info["currency"],
                           taxes_included=bool(c.info["taxes_included"]), index=order_index(every) if history else None,
                           key_of=lambda cid: store.customer_key(secret, cid), products=products)}
    return body


def build(c: cache.Cache, a) -> dict:
    body = read(c, a.from_day, a.to_day)
    warnings = [] if body["meta"]["history_complete"] else [warning("history_incomplete", "the readings do not hold the shop's whole history: no order carries `customer_order_index`")]
    return {"body": body, "narrowed": bool(a.from_day or a.to_day), "warnings": warnings,
            "status": dict(sorted(Counter(r["status"] for r in body["orders"]).items()))}
