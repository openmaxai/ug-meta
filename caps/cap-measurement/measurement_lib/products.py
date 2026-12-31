"""`markets[].products` of customer.value/1: what one unit of each product leaves before ads. Its price is catalog/1's, its goods cost
shop.costs/1's; tax, returns, shipping and fees are the market's `--break-even` inputs. Nothing is estimated: a product with no stated
cost, or priced in another currency than the shop's, has no row and is counted in a note, and so is a variant its
product's row leaves out. The costs are read for the sum and not kept.
"""

from __future__ import annotations

from .break_even import c, one_order


def _mean(rows: list[tuple[float, float, int]], i: int) -> float:
    """Weighted by units sold; a plain average when none sold."""
    sold = sum(r[2] for r in rows)
    return sum(r[i] * r[2] for r in rows) / sold if sold else sum(r[i] for r in rows) / len(rows)


def work_out(market: str, inputs: dict, catalog: list[dict], costs: list[dict], currency: str | None) -> tuple[list[dict], list[tuple]]:
    """(one row per product of the market, what was left out: [(code, sentence, params)])."""
    cost = {r["sku"]: r for r in costs if r["market"] == market}
    groups: dict[str, list] = {}
    unnamed = 0
    for p in catalog:
        if p["market"] == market and not p.get("gift_card"):
            if "group" in p:
                groups.setdefault(p["group"], []).append(p)
            else:
                unnamed += 1
    out, no_cost, foreign, partly = [], 0, 0, 0
    for group, variants in sorted(groups.items()):
        stated = [(p, cost[p["sku"]]) for p in variants if p["sku"] in cost and p["price"] > 0]
        rows = [(p["price"], k["unit_cost"], p.get("sold", {}).get("units", 0)) for p, k in stated
                if currency and p["currency"] == k["currency"] == currency]
        if len(rows) < len(stated):                         # no rate is known here: a part of the variants would be a wrong average
            foreign += 1
        elif not rows:
            no_cost += 1
        else:
            partly += len(variants) - len(stated)
            v = _mean(rows, 0)
            left = c(one_order(v, inputs, _mean(rows, 1))[4])
            out.append({"group": group, "value": c(v), "left": left, **({"roas": round(v / left, 2)} if left > 0 else {})})
    said = [(code, f"{market}: {n} {why}", {"market": market, "count": n}) for code, n, why in (
        ("products_no_cost", no_cost, "products have no stated unit cost (or a price of 0), so they have no row"),
        ("products_variants_no_cost", partly, "variants have no stated unit cost (or a price of 0), so their product's row leaves them out"),
        ("products_other_currency", foreign, "products have a price or a cost in another currency than the shop's, so they have no row"),
        ("products_no_group", unnamed, "SKUs name no product (`group`), so they are in no row")) if n]
    if not groups and not unnamed:
        said.append(("products_none", f"{market}: catalog/1 has no product of this market", {"market": market}))
    return out, said
