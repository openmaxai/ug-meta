"""`export shop.costs/1`: what one unit of each SKU costs the shop, as the shop states it, one row per row of catalog/1 that has a
cost. A SKU with no cost stated has no row. The figure is internal to the shop, so it is a contract of its own and never part of
catalog/1. It needs no stock and no location, so it is handed over even where the catalogue is refused for them."""

from __future__ import annotations

from . import cache, catalog, clock
from .contract import PACK

CONTRACT = "shop.costs/1"


def build(c: cache.Cache, a) -> dict:
    c.need_catalog()
    market = catalog.market_of(c, a.market)
    products = {p["product_id"]: p for p in c.rows("SELECT * FROM products")}
    variants = c.rows("SELECT * FROM variants ORDER BY product_id, variant_id")
    sku = catalog.skus(variants)          # over every variant, as catalog/1 does: the two join on it
    out, uncosted = [], 0
    for v in variants:
        p = products[v["product_id"]]
        if catalog.not_for_sale(v, p):
            continue
        if v["unit_cost"] is None:
            uncosted += 1
            continue
        row = {"sku": sku[v["variant_id"]], "market": market, "currency": c.info["currency"], "unit_cost": v["unit_cost"]}
        if p["handle"]:
            row["group"] = p["handle"]
        out.append(row)
    body = {"producer": PACK, "produced_at": clock.utc(clock.instant(c.info["catalog_at"])), "costs": out}
    return {"body": body, "narrowed": False, "warnings": [], "skipped": {"no_cost": uncosted} if uncosted else {}}
