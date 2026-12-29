"""`export catalog/1`: one row per variant of every product the shop offers, with price, stock (overall, per location, per
destination), units sold, the price-rule windows and pictures. Draft, archived and unpublished products are not for sale and are left out.
`item_id` and `line_id` are not written: no role step hands this pack the documents they come from.

Ported from shopify-skill-pack@5924212:scripts/export_catalog.py and scripts/_lib/shop_catalog.py.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from . import cache, clock, locations
from .contract import PACK
from .errors import Refusal, warning

CONTRACT = "catalog/1"


def skus(variants: list[dict]) -> dict[str, str]:
    """The shop's SKU when it is stated and no other variant states it, else the variant's id."""
    count = Counter((v["sku"] or "").strip() for v in variants)
    return {v["variant_id"]: ((v["sku"] or "").strip() if (v["sku"] or "").strip() and count[(v["sku"] or "").strip()] == 1 else v["variant_id"]) for v in variants}


def style_of(title: str | None, handle: str | None) -> str | None:
    """The style the colour listings of one item share: the product's title with its spaces made one, else the handle without a
    trailing -<n>."""
    return " ".join((title or "").split()) or re.sub(r"-\d+$", "", (handle or "").strip()) or None


def size_and_colour(options: list[dict]) -> tuple[str, str]:
    have = {o["name"].strip().lower(): o["value"] for o in options}
    return have.get("size", ""), have.get("color") or have.get("colour") or ""


def pictures(own: str | None, others: set[str], images: list[dict]) -> tuple[str | None, list[str]]:
    """(the main picture, the further ones) of a variant from its product's pictures in the shop's order. The main one is the
    variant's own picture, else the product's first. A picture that is another variant's own (`others`) and not this one's shows
    something else (another colour), so it is not a further picture. Only absolute http(s) addresses are handed out."""
    web = [i for i in images if re.fullmatch(r"https?://\S+", i["src"])]
    if not web:
        return None, []
    main = next((i["src"] for i in web if own and i["image_id"] == own), web[0]["src"])
    rest = [i["src"] for i in web if i["src"] != main and (i["image_id"] == own or i["image_id"] not in others)]
    return main, list(dict.fromkeys(rest))


def _ids(text: str | None) -> set[str]:
    return {str(x) for x in json.loads(text or "[]")}


def reaches(rule: dict, v: dict) -> bool | None:
    """Whether a price rule takes something off a variant; None when it entitles collections, which are not read."""
    if rule["target_type"] != "line_item":
        return False
    if rule["target_selection"] == "all" or v["variant_id"] in _ids(rule["entitled_variants"]) or v["product_id"] in _ids(rule["entitled_products"]):
        return True
    return None if _ids(rule["entitled_collections"]) else False


def promotions(v: dict, rules: list[dict]) -> tuple[list[dict], set[str]]:
    """(the windows of a variant, the rules that could not be told for it). A rule needs both ends to be a window, and gives no
    sale price: the shopper needs its code."""
    out, unresolved = [], set()
    for r in rules:
        if not r["starts_on"] or not r["ends_on"]:
            continue
        hit = reaches(r, v)
        if hit is None:
            unresolved.add(r["rule_id"])
        if not hit:
            continue
        p = {"promotion_id": f"pr-{r['rule_id']}", "starts_on": r["starts_on"], "ends_on": r["ends_on"], "label": r["title"] or f"price rule {r['rule_id']}",
             "conditional": bool(r["conditional"])}
        if r["value"] is not None and r["value_type"] in ("percentage", "fixed_amount"):
            p["discount"] = {"type": r["value_type"], "value": float(abs(Decimal(str(r["value"]))))}
        out.append(p)
    return sorted(out, key=lambda p: (p["starts_on"], p["promotion_id"])), unresolved


def market_of(c: cache.Cache, asked: str | None) -> str:
    """The market the rows are for: the request's, else the shop's country."""
    market = (asked or c.info["country_code"] or "").strip().upper()
    if not market:
        raise Refusal("market_missing", "The shop states no country: say which market the rows are for", ["... --market CC"])
    return market


def not_for_sale(v: dict, p: dict) -> str | None:
    """Why a variant of product `p` has no row, None when it has one."""
    return (p["status"] if p["status"] in ("draft", "archived") else "unpublished" if p["published_at"] is None else
            "no_price" if v["price"] is None else None)


def build(c: cache.Cache, a) -> dict:
    c.need_catalog()
    market = market_of(c, a.market)
    warnings: list[dict] = []
    products = {p["product_id"]: p for p in c.rows("SELECT * FROM products")}
    variants = c.rows("SELECT * FROM variants ORDER BY product_id, variant_id")
    options: dict[str, list[dict]] = defaultdict(list)
    for o in c.rows("SELECT * FROM options ORDER BY position"):
        options[o["variant_id"]].append(o)

    taken = c.rows("SELECT MAX(taken_at) AS t FROM stock")[0]["t"]
    tracked = any(v["inventory_management"] and products[v["product_id"]]["status"] == "active" for v in variants)
    plan, held = None, defaultdict(dict)
    if tracked and taken:
        plan = locations.plan(c.rows("SELECT * FROM locations"), c.rows("SELECT * FROM ships"), chosen=a.locations, serve=a.serve)
        for r in c.rows("SELECT * FROM stock WHERE taken_at=?", (taken,)):
            held[r["inventory_item_id"]][r["location_id"]] = r["available"]
    elif tracked:
        raise Refusal("no_stock_reading", "No stock reading: pull the shop with its catalogue", ["openmax-shopify pull shop"])

    reads = c.rows("SELECT * FROM reads")
    sold_end = max([clock.instant(r["through"]) for r in reads] or [clock.instant(c.info["pulled_at"])])
    produced = max([sold_end, clock.instant(c.info["pulled_at"])] + ([clock.instant(taken)] if taken else []))
    days = a.params["catalog_sold_days"]
    start = sold_end - timedelta(days=days)
    sold, sold_geo = None, {}
    geos = plan.geos() if plan else []
    if reads and cache.covered(c.cover(), start, sold_end):
        lines = c.rows("SELECT l.variant_id, l.quantity, o.country, o.billing_country, o.region FROM order_lines l JOIN orders o USING(order_id) "
                       "WHERE o.status='counted' AND l.gift_card=0 AND l.variant_id IS NOT NULL AND o.created_at > ? AND o.created_at <= ?",
                       (clock.utc(start), clock.utc(sold_end)))
        sold = Counter()
        for li in lines:
            sold[li["variant_id"]] += li["quantity"]
        sold_geo = locations.sold_by_geo(lines, geos)
    else:
        warnings.append(warning("sold_unread", f"no orders reading covers the {days} days up to {clock.utc(sold_end)}: `sold` is left out (not 0)"))
    rules = c.rows("SELECT * FROM price_rules") if c.info["discounts"] == "read" else None
    if rules is None:
        warnings.append(warning("price_rules_unread", "the price rules were not read: `promotions` is left out (unknown, not none)"))

    images: dict[str, list[dict]] = defaultdict(list)
    for i in c.rows("SELECT * FROM images ORDER BY position"):
        images[i["product_id"]].append(i)
    assigned: dict[str, set[str]] = defaultdict(set)
    for v in variants:
        if v["image_id"]:
            assigned[v["product_id"]].add(v["image_id"])

    sku = skus(variants)
    out, skipped, unresolved = [], Counter(), set()
    for v in variants:
        p = products[v["product_id"]]
        reason = not_for_sale(v, p)
        if reason:
            skipped[reason] += 1
            continue
        item = v["inventory_item_id"]
        levels = held.get(item, {})
        # an oversold location takes from the others in `stock`; per location a figure is never below 0
        stock = max(0, sum(n for loc, n in levels.items() if loc in plan.sells_from)) if plan and v["inventory_management"] else None
        levels = {loc: max(0, n) for loc, n in levels.items()}
        row = {"sku": sku[v["variant_id"]], "market": market, "currency": c.info["currency"], "price": v["price"], "store": "shopify",
               "availability": "in_stock" if stock is None or stock > 0 or v["inventory_policy"] == "continue" else "out_of_stock",
               "refs": [{"platform": "shopify", "kind": k, "value": x} for k, x in
                        (("product_id", v["product_id"]), ("handle", (p["handle"] or "").strip()), ("variant_id", v["variant_id"])) if x]}
        if p["title"]:
            row["title"] = p["title"]
        if style_of(p["title"], p["handle"]):
            row["style"] = style_of(p["title"], p["handle"])
        if p["handle"]:
            row["group"] = p["handle"]
            if c.info["domain"]:
                row["url"] = f"https://{c.info['domain']}/products/{p['handle']}"
        main, rest = pictures(v["image_id"], assigned[v["product_id"]], images[v["product_id"]])
        if main:
            row["image_url"] = main
        if rest:
            row["image_urls"] = rest
        if stock is not None:
            row["stock"] = stock
            row["stock_by_location"] = [{"location_id": i, "name": plan.names.get(i) or i, "stock": levels[i]} for i in locations.by_id(levels)]
            by_geo = []
            for geo in geos if levels else []:
                serving = plan.serving(geo)
                entry = {"geo": geo, "stock": sum(levels.get(i, 0) for i in serving["ids"]), "locations": serving["ids"], "basis": serving["basis"],
                         "by_location": [{"location_id": i, "units": levels[i]} for i in locations.by_id(levels) if i in serving["ids"]]}
                if sold is not None:
                    entry["sold"] = sold_geo[geo].get(v["variant_id"], 0)
                by_geo.append(entry)
            if by_geo:
                row["stock_by_geo"] = by_geo
        size, colour = size_and_colour(options[v["variant_id"]])
        if size or colour:
            row["option"] = {"name": "size" if size else "colour", "value": size or colour}
        if size and colour:
            row["colour"] = colour
        if sold is not None:
            row["sold"] = {"days": days, "units": sold[v["variant_id"]]}
        if v["compare_at_price"] is not None and v["compare_at_price"] > v["price"]:
            row["compare_at_price"] = v["compare_at_price"]
        if p["published_at"]:
            row["published_on"] = clock.day_of(p["published_at"], c.zone)
        if p["description"]:
            row["description"] = p["description"]
        if v["barcode"]:
            row["barcode"] = v["barcode"]
            row["barcodes"] = [v["barcode"]]
        if rules is not None:
            row["promotions"], missed = promotions(v, rules)
            unresolved |= missed
        out.append(row)
    if unresolved:
        warnings.append(warning("price_rules_unresolved", f"{len(unresolved)} price rules entitle collections, which are not read: which variants they reach is unknown"))
    return {"body": {"producer": PACK, "produced_at": clock.utc(produced), "products": out}, "narrowed": False, "warnings": warnings,
            "skipped": dict(skipped)}
