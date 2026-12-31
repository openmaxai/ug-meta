"""`export customer.value/1`: from the newest shop.cohorts/1 held, what a new customer is worth per market and where they pay back.
It carries facts and no decision: no rule moves money on the line. A market whose unit economics the request gives also carries
its break-even ROAS (break_even.py), history or none, and on request what one unit of each product leaves (products.py).

Ported from measurement-skill-pack@8a69fb0:scripts/compute_value.py and scripts/export_value.py.
"""

from __future__ import annotations

import datetime
from datetime import date

from . import break_even, contracts, products, store, value
from .errors import Refused


def build(params: dict[str, dict], *, variable_cost_share: float | None = None, market: str | None = None,
          unit_economics: list[str] | None = None, shop: tuple[dict, dict] | None = None) -> dict:
    """`shop`: the (catalog/1, shop.costs/1) documents the products are worked out from, for the markets of `unit_economics`."""
    if variable_cost_share is not None and not 0 <= variable_cost_share < 1:
        raise Refused("share_invalid", f"{variable_cost_share} is not a share of the price from 0 to below 1",
                      ["--variable-cost-share 0.1"], value=variable_cost_share)
    asked = break_even.parse(unit_economics)
    outside = sorted(set(asked) - {market}) if market else []
    if outside:
        raise Refused("break_even_invalid", f"--break-even {outside[0]}: the request is narrowed to {market}", [f"--market {outside[0]}"],
                      market=outside[0], problem="not the requested market")
    cohorts = store.newest(contracts.COHORTS)
    bare = cohorts is None and market in asked and not shop      # one market's own order needs no history: a shop just connected has none
    if cohorts is None and not bare:
        raise Refused("cohorts_none", "no shop.cohorts/1 has been imported", [f"import {contracts.COHORTS} FILE"])
    now = datetime.datetime.now(datetime.timezone.utc)
    meta = {"to": now.date().isoformat()} if bare else cohorts["meta"]
    k = {name: p["value"] for name, p in params.items()}
    if not bare and k["payback_days_main"] not in meta["horizons"]:
        raise Refused("horizon_not_held", f"the cohorts hold the horizons {meta['horizons']}, not {k['payback_days_main']} days",
                      [f"--param payback_days_main={meta['horizons'][0]}"], days=k["payback_days_main"])
    found = {"markets": [], "since_month": None} if bare else value.value(
        cohorts["cohorts"], date.fromisoformat(meta["to"]), k=k, variable_cost_share=variable_cost_share)
    if market:
        found["markets"] = [m for m in found["markets"] if m["market"] == market]
        if not found["markets"] and market not in asked:
            raise Refused("market_unknown", f"{market} has no first orders in the shop's cohorts",
                          [f"export {contracts.VALUE}"], market=market)
    said = value.notes(found["markets"], min_events=k["value_min_events"], variable_cost_share=variable_cost_share)
    if bare:
        said = [("no_cohorts", "no shop.cohorts/1 is held yet: only the break-even of the order given is here, no customer value", {})]
    for code, inputs in asked.items():
        row = next((m for m in found["markets"] if m["market"] == code), None)
        if row is None:                                      # no history here: nothing is borrowed from another market
            row = {"market": code, "payback_line": []}
            found["markets"].append(row)
        line = break_even.work_out(inputs)
        if line:
            row["break_even"] = line
        else:
            said.append(("break_even_nothing_left", f"{code}: one order leaves nothing before ads, so there is no break-even ROAS",
                         {"market": code}))
        if shop:
            row["products"], left_out = products.work_out(code, inputs, shop[0]["products"], shop[1]["costs"], meta.get("currency"))
            said += left_out
    return {"contract": contracts.VALUE, "producer": contracts.PACK,
            "produced_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "as_of": meta["to"], "currency": meta.get("currency"), "since_month": found["since_month"],
            "payback_days_main": k["payback_days_main"],
            "variable_cost_share": {"value": variable_cost_share, "state": "none" if variable_cost_share is None else "confirmed"},
            "markets": found["markets"],
            "notes": [sentence for _, sentence, _ in said],
            "note_codes": [{"code": code, "params": params_} for code, _, params_ in said],
            "thresholds": params,
            "sources": [*([] if bare else [{"table": "cohorts", "pulled_on": cohorts["produced_at"]}]),
                        *({"table": cid, "pulled_on": doc["produced_at"]} for cid, doc in zip((contracts.CATALOG, contracts.COSTS), shop or ()))]}
