"""The cache, rebuilt whole from raw after every pull (protocol 12.1 (a), 12.18): delete it and the next read makes it again, so it
has no migrations. A cache of an older layout is deleted and rebuilt; one of a newer layout is refused and left as it is. The newest reading of the shop, its locations and products wins; every stock reading is kept; an order is taken
from the newest reading that holds it. Also: which days the readings cover.

Ported from shopify-skill-pack@5924212:scripts/ingest_shop.py, scripts/_lib/schema_shopify.py and scripts/_lib/shop_export.py.
"""

from __future__ import annotations

import datetime
import json
import os
import sqlite3
from decimal import Decimal, InvalidOperation

from . import clock, store
from .errors import Refusal

VERSION = 5          # of the table layout, in PRAGMA user_version: raise it with every change of TABLES or of what fills them
TABLES = {
    "info": "timezone currency taxes_included country_code domain discounts shipping catalog_at pulled_at",
    "locations": "location_id name country_code active",
    "ships": "location_id country_code province_code profile_id",
    "products": "product_id title handle status product_type description published_at pulled_at",
    "variants": "variant_id product_id sku inventory_item_id unit_cost price compare_at_price barcode inventory_management inventory_policy image_id",
    "images": "product_id image_id position src",
    "options": "variant_id position name value",
    "price_rules": "rule_id title value_type value target_type target_selection starts_on ends_on entitled_products entitled_variants entitled_collections conditional",
    "stock": "taken_at inventory_item_id location_id available",
    "orders": "order_id created_at day hour customer_id status country billing_country region utm revenue tax shipping currency bare_refunds read_at entry_handle",
    "order_lines": "line_id order_id variant_id product_id quantity gross discount tax gift_card",
    "refund_lines": "refund_id line_item_id order_id quantity subtotal tax restock_type",
    "reads": "file pulled_at from_day all_history through",
    "funnel": "day utm_content utm_term sessions cart_sessions checkout_sessions completed_sessions",
    "funnel_reads": "file pulled_at from_day all_history through",
    "connection": "read_at granted why",
}
ZERO = Decimal(0)


def dec(v) -> Decimal:
    try:
        return Decimal(str(v)) if v not in (None, "") else ZERO
    except InvalidOperation:
        return ZERO


def money(d: Decimal) -> float:
    return float(d.quantize(Decimal("0.01")))


def _num(v) -> float | None:
    return None if v in (None, "") else float(dec(v))


def _id(v) -> str | None:
    return None if v in (None, "") else str(v)


def order_rows(o: dict, zone, read_at: str) -> tuple[dict, list[dict], list[dict]]:
    """(the order, its lines, its refund lines). revenue = gross less discounts, less the lines' tax when prices include it, before
    refunds and without shipping; a gift card sold is money taken in advance, not a sale of goods."""
    local = clock.instant(o["created_at"]).astimezone(zone)
    lines, gross, disc, tax = [], ZERO, ZERO, ZERO
    for li in o.get("lines") or []:
        q = int(li.get("quantity") or 0)
        g, d, t = dec(li.get("price")) * q, sum(map(dec, li.get("discount") or []), ZERO), sum(map(dec, li.get("tax") or []), ZERO)
        lines.append({"line_id": _id(li.get("id")), "order_id": _id(o["id"]), "variant_id": _id(li.get("variant_id")), "product_id": _id(li.get("product_id")),
                      "quantity": q, "gross": money(g), "discount": money(d), "tax": money(t), "gift_card": int(bool(li.get("gift_card")))})
        if not li.get("gift_card"):
            gross, disc, tax = gross + g, disc + d, tax + t
    refunds = [{"refund_id": _id(r.get("id")), "line_item_id": _id(x.get("line_item_id")), "order_id": _id(o["id"]), "quantity": int(x.get("quantity") or 0),
                "subtotal": money(dec(x.get("subtotal"))), "tax": money(dec(x.get("tax"))), "restock_type": str(x.get("restock_type") or "")}
               for r in o.get("refunds") or [] for x in r.get("lines") or []]
    row = {"order_id": _id(o["id"]), "created_at": clock.utc(clock.instant(o["created_at"])), "day": local.date().isoformat(), "hour": local.hour,
           "customer_id": _id(o.get("customer_id")), "status": "test" if o.get("test") else "cancelled" if o.get("cancelled_at") else "counted",
           "country": o.get("country") or None, "billing_country": o.get("billing_country") or None, "region": o.get("region") or None,
           "utm": json.dumps(o.get("tags") or {}, ensure_ascii=False, sort_keys=True),
           "revenue": money(gross - disc - (tax if o.get("taxes_included") else ZERO)), "tax": money(tax), "shipping": money(dec(o.get("shipping"))),
           "currency": o.get("currency"), "entry_handle": o.get("entry_handle"), "bare_refunds": sum(1 for r in o.get("refunds") or [] if not r.get("lines")), "read_at": read_at}
    return row, lines, refunds


def _run(name: str) -> str:
    return name.split("-", 1)[0]


def whole_runs(docs: dict) -> dict:
    """The catalogue readings of the runs that reached their stock, the last thing a pull reads of the catalogue: a pull that
    broke off must not join new products to old stock."""
    done = {_run(n) for n, _ in docs.get("stock") or []}
    return {kind: [(n, d) for n, d in got if _run(n) in done] if kind in ("locations", "products", "price_rules", "shipping", "costs") else got
            for kind, got in docs.items()}


def _catalog(docs: dict, t: dict) -> None:
    name, d = docs["products"][-1]
    t["info"][0]["catalog_at"] = d["pulled_at"]
    same = {kind: doc for kind in ("costs", "price_rules") for n, doc in docs.get(kind) or [] if _run(n) == _run(name)}
    costs = {_id(x.get("id")): x.get("cost") for x in same.get("costs", {}).get("items") or []}
    for p in d.get("products") or []:
        t["products"].append({"product_id": _id(p.get("id")), "title": p.get("title"), "handle": p.get("handle"), "status": p.get("status"),
                              "product_type": str(p.get("product_type") or "").strip(), "description": p.get("description") or "",
                              "published_at": (p.get("published_at") or None) if "published_at" in p else "", "pulled_at": d["pulled_at"]})
        t["images"] += [{"product_id": _id(p.get("id")), "image_id": _id(i.get("id")), "position": int(i.get("position") or 0), "src": str(i.get("src") or "").strip()}
                        for i in p.get("images") or []]
        for v in p.get("variants") or []:
            item = _id(v.get("inventory_item_id"))
            t["variants"].append({"variant_id": _id(v.get("id")), "product_id": _id(p.get("id")), "sku": v.get("sku"), "inventory_item_id": item,
                                  "unit_cost": _num(costs.get(item)), "price": _num(v.get("price")), "compare_at_price": _num(v.get("compare_at_price")),
                                  "barcode": str(v.get("barcode") or "").strip(), "inventory_management": str(v.get("inventory_management") or ""),
                                  "inventory_policy": str(v.get("inventory_policy") or ""), "image_id": _id(v.get("image_id"))})
            for o in p.get("options") or []:
                pos, opt = int(o.get("position") or 0), str(o.get("name") or "").strip()
                if pos in (1, 2, 3) and opt:
                    t["options"].append({"variant_id": _id(v.get("id")), "position": pos, "name": opt, "value": str(v.get(f"option{pos}") or "").strip()})
    rules = same.get("price_rules")
    if rules is None:
        return
    head = t["info"][0]
    head["discounts"] = "read" if rules.get("read") else "unavailable"
    zone = clock.zone(head["timezone"])
    t["price_rules"] = [{"rule_id": _id(r.get("id")), "title": r.get("title"), "value_type": r.get("value_type"), "value": _num(r.get("value")),
                         "target_type": r.get("target_type"), "target_selection": r.get("target_selection"),
                         "starts_on": clock.day_of(r.get("starts_at"), zone), "ends_on": clock.day_of(r.get("ends_at"), zone),
                         "entitled_products": json.dumps(r.get("entitled_product_ids") or []), "entitled_variants": json.dumps(r.get("entitled_variant_ids") or []),
                         "entitled_collections": json.dumps(r.get("entitled_collection_ids") or []), "conditional": int(bool(r.get("conditional")))}
                        for r in rules.get("rules") or []]


def _funnel(docs: list, t: dict) -> None:
    """A day is taken whole from the newest reading that spans it."""
    by_day: dict[str, dict[tuple, dict]] = {}
    for name, d in docs:
        for day in clock.days_of(datetime.date.fromisoformat(d["from"]), datetime.date.fromisoformat(d["to"])):
            by_day[day] = {}
        for r in d.get("rows") or []:            # ShopifyQL gives a null tag and an empty one as two rows: one key here, summed
            at, key = by_day.setdefault(r["day"], {}), (r["utm_content"], r["utm_term"])
            if key in at:
                for column in ("sessions", "cart_sessions", "checkout_sessions", "completed_sessions"):
                    at[key][column] += r[column]
            else:
                at[key] = dict(r)
        t["funnel_reads"].append({"file": name, "pulled_at": d["pulled_at"], "from_day": d["from"], "all_history": 0, "through": d["through"]})
    t["funnel"] = [r for day in sorted(by_day) for r in by_day[day].values()]


def build(docs: dict) -> dict[str, list[dict]]:
    t: dict[str, list[dict]] = {name: [] for name in TABLES}
    docs = whole_runs(docs)
    if docs.get("shop"):
        _, s = docs["shop"][-1]
        t["info"] = [{**s["shop"], "taxes_included": int(bool(s["shop"].get("taxes_included"))), "discounts": "", "shipping": "", "pulled_at": s["pulled_at"]}]
    if docs.get("locations"):
        _, d = docs["locations"][-1]
        t["locations"] = [{"location_id": _id(x.get("id")), "name": x.get("name"), "country_code": x.get("country_code"), "active": int(bool(x.get("active")))}
                          for x in d.get("locations") or []]
    if docs.get("products") and t["info"]:
        _catalog(docs, t)
    if docs.get("shipping") and t["info"]:
        _, d = docs["shipping"][-1]
        t["info"][0]["shipping"] = "read" if d.get("read") else "unavailable"
        t["ships"] = d.get("rows") or []
    for _, d in docs.get("stock") or []:
        t["stock"] += [{"taken_at": d["taken_at"], "inventory_item_id": _id(x.get("inventory_item_id")), "location_id": _id(x.get("location_id")),
                        "available": int(x["available"])} for x in d.get("levels") or [] if x.get("available") is not None]
    newest: dict[str, tuple] = {}
    for name, d in docs.get("orders") or []:
        zone = clock.zone(d.get("timezone"))
        t["reads"].append({"file": name, "pulled_at": d["pulled_at"], "from_day": d.get("from"), "all_history": int(bool(d.get("all"))), "through": d["through"]})
        for o in d.get("orders") or []:
            newest[str(o["id"])] = (o, zone, d["pulled_at"])
    for o, zone, read_at in newest.values():
        row, lines, refunds = order_rows(o, zone, read_at)
        t["orders"].append(row)
        t["order_lines"] += lines
        t["refund_lines"] += refunds
    _funnel(docs.get("funnel") or [], t)
    if docs.get("connection"):
        _, d = docs["connection"][-1]
        t["connection"] = [{"read_at": d["pulled_at"], "granted": None if d["granted"] is None else json.dumps(d["granted"]), "why": d["why"]}]
    return t


def layout_of(path) -> int:
    """The layout a cache file says it has; 0 for a file that is no database, which is rebuilt like an old one."""
    con = sqlite3.connect(path)
    try:
        return con.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError:
        return 0
    finally:
        con.close()


def check_layout() -> int | None:
    """The cache's layout, None when there is none; a newer release's cache is refused before anything is read or written."""
    path = store.db_path()
    found = layout_of(path) if path.exists() else None
    if found is not None and found > VERSION:
        raise Refusal("schema_too_new", f"{path.name} has layout {found}, newer than this release's {VERSION}",
                      ["upgrade the pack", f"or delete {path.name}: it is rebuilt from raw/"], found=found, supported=VERSION)
    return found


def rebuild() -> None:
    check_layout()
    tables = build(store.raw_documents())
    path = store.db_path()
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        for name, text in TABLES.items():
            cols = text.split()
            con.execute(f"CREATE TABLE {name} ({', '.join(cols)})")
            con.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(cols))})", [tuple(r.get(c) for c in cols) for r in tables[name]])
        con.execute(f"PRAGMA user_version = {VERSION}")
        con.commit()
    finally:
        con.close()
    os.replace(tmp, path)


class Cache:
    """A read of the cache: `rows(sql)` as dicts, and the shop as its newest reading states it."""

    def __init__(self):
        path = store.db_path()
        layout = check_layout()
        if not store.has_readings():
            raise Refusal("no_reading", "This pack has not read the shop yet", ["openmax-shopify pull shop --all"])
        if layout != VERSION:
            rebuild()
        self.con = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        self.con.row_factory = sqlite3.Row
        found = self.rows("SELECT * FROM info")
        if not found:
            raise Refusal("no_reading", "This pack has not read the shop yet", ["openmax-shopify pull shop --all"])
        self.info = found[0]
        self.zone = clock.zone(self.info["timezone"])

    def need_catalog(self) -> None:
        """Orders alone say nothing of what is for sale: an empty list would read as an empty shop."""
        if not self.info["catalog_at"]:
            raise Refusal("no_catalog_reading", "The shop's products have not been read: pull the shop with its catalogue", ["openmax-shopify pull shop"])

    def rows(self, sql: str, args: tuple = ()) -> list[dict]:
        return [dict(r) for r in self.con.execute(sql, args)]

    def cover(self, table: str = "reads") -> list[tuple]:
        return read_cover(self.rows(f"SELECT * FROM {table}"), self.zone)


def read_cover(reads: list[dict], zone) -> list[tuple]:
    """The instants the readings cover, merged: [(start, or None for the shop's beginning; end)]."""
    spans = [(None if r["all_history"] else clock.midnight(datetime.date.fromisoformat(r["from_day"]), zone), clock.instant(r["through"]))
             for r in reads if r["all_history"] or r.get("from_day")]
    spans.sort(key=lambda s: (s[0] is not None, s[0] or datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)))
    merged: list[list] = []
    for a, b in spans:
        if merged and (a is None or a <= merged[-1][1]):
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def covered(cover: list[tuple], start, end) -> bool:
    """Whether one span holds [start, end] (start None: from the shop's beginning)."""
    return any((a is None or (start is not None and a <= start)) and b >= end for a, b in cover)


def read_day(cover: list[tuple], d: datetime.date, zone) -> bool:
    """A shop day is read when a reading covers it through its end."""
    return d < clock.today(zone) and covered(cover, clock.midnight(d, zone), clock.midnight(d + datetime.timedelta(days=1), zone))
