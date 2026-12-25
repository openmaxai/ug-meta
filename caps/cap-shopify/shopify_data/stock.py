"""`export stock.verdict/1`: the stock facts of each product for one destination and the option values an ad pins: the demand
share of its unavailable variants, the share not read, the key option values with no variant left, each variant's units,
availability and demand weight, and a `state` against the params `stock_unavailable_share_max`, `stock_unavailable_share_resume`
and `stock_pause_on_key_out`, with the values used and their source in `rules`. Whether to pause, hold or resume an ad is the
reading role's call. Which option values are key is the request's (`--key-values OPTION=V1,V2`).

A variant is available when units at the serving locations are above zero, or the shop sells on at zero, or does not count it;
a stock not read is never out. Weights follow demand: `equal` under too few units sold; `history` (units per in-stock day) when
the stock was read on enough days; else `pooled` (the product's own curve of each option). Recent sales alone would weigh a
sold-out variant at nothing.

Ported from shopify-skill-pack@5924212:scripts/_lib/shop_stockverdict.py and scripts/_lib/shop_stockverdict_read.py.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from . import cache, catalog, clock, locations
from .errors import Refusal, warning

CONTRACT = "stock.verdict/1"


def cf(text) -> str:
    return str(text or "").strip().casefold()


def availability(v: dict, latest: dict) -> tuple[bool | None, str, int | None]:
    units = latest.get(v["inventory_item_id"])
    if v["inventory_policy"] == "continue":
        return True, "continue", units
    if not v["inventory_management"]:
        return True, "untracked", None
    if units is None:
        return None, "not_read", None
    return (True, "in_stock", units) if units > 0 else (False, "zero", units)


def _history(variants: list[dict], sold_by_day: dict, hist: dict, days: list[str], reading_days: set[str]):
    """({variant: units per in-stock day}, evidence), or None when a counted variant has no reading in the window."""
    rates, evidence = {}, {}
    for v in variants:
        vid, item = v["variant_id"], v["inventory_item_id"]
        always = v["inventory_policy"] == "continue" or not v["inventory_management"]
        if not always and not set(hist.get(item, {})) & set(days):
            return None
        seen = [d for d in days if (d in reading_days if always else hist[item].get(d, 0) > 0)]
        units = sum(sold_by_day.get(vid, {}).get(d, 0) for d in seen)
        evidence[vid] = {"in_stock_days": len(seen), "units_in_stock": units}
        if seen:
            rates[vid] = units / len(seen)
    if not rates:
        return None
    mean = sum(rates.values()) / len(rates)
    for v in variants:
        if v["variant_id"] not in rates:
            rates[v["variant_id"]] = mean
            evidence[v["variant_id"]]["imputed"] = True
    return rates, evidence


def _pooled(variants: list[dict], sold: dict, avail: dict):
    """({variant: the product of the shares of its option values}, the imputed values). A value with no sale that is out
    everywhere is given the mean share of the values that sold."""
    total = sum(sold.get(v["variant_id"], 0) for v in variants)
    share: dict[tuple, float] = defaultdict(float)
    gone: dict[tuple, bool] = {}
    for v in variants:
        for pos, (_name, value) in enumerate(v["options"]):
            k = (pos, cf(value))
            share[k] += sold.get(v["variant_id"], 0) / total
            gone[k] = gone.get(k, True) and avail[v["variant_id"]] is False
    imputed = []
    for pos in sorted({p for p, _ in share}):
        sold_values = [s for (p, _), s in share.items() if p == pos and s > 0]
        mean = sum(sold_values) / len(sold_values) if sold_values else 0.0
        for k in [k for k in share if k[0] == pos and share[k] == 0 and gone[k]]:
            share[k] = mean
            imputed.append({"position": pos + 1, "value": k[1]})
    weights = {}
    for v in variants:
        w = 1.0
        for pos, (_name, value) in enumerate(v["options"]):
            w *= share[(pos, cf(value))]
        weights[v["variant_id"]] = w
    return weights, imputed


def weigh(variants, avail, sold, sold_by_day, hist, days, reading_days, *, min_units: int, min_days: int) -> tuple[dict, dict]:
    units = sum(sold.get(v["variant_id"], 0) for v in variants)
    basis = {"kind": "equal", "window_days": len(days), "units": units, "min_units": min_units}
    if units < min_units:
        return {v["variant_id"]: 1.0 for v in variants}, {**basis, "reason": "few_units"}
    read = len(reading_days & set(days))
    basis.update({"reading_days": read, "min_days": min_days})
    if read >= min_days:
        got = _history(variants, sold_by_day, hist, days, reading_days)
        if got:
            return got[0], {**basis, "kind": "history", "per_variant": got[1]}
    weights, imputed = _pooled(variants, sold, avail)
    return weights, {**basis, "kind": "pooled", "imputed": imputed}


def state_of(rules: dict, *, unavailable: float, unread: float, untracked: bool, key_hit: bool) -> tuple[str, str]:
    """(state, reason) of the shares under `rules`: out at `share_max` or a key value gone, ok at or below `share_resume`,
    short between the two; a stock not read is unknown unless what was read already makes it out."""
    share_out = unavailable >= rules["share_max"] - 1e-9
    key_pause = key_hit and rules["pause_on_key_out"]
    if share_out or key_pause:
        return "out", "share_and_key_out" if share_out and key_pause else "share" if share_out else "key_out"
    if untracked:
        return "unknown", "untracked"
    if unread > 0:
        return "unknown", "not_read" if unread >= 1 - 1e-9 else "partly_not_read"
    within = unavailable <= rules["share_resume"] + 1e-9
    if within and not key_hit:
        return "ok", "within_resume"
    return "short", "key_out_not_paused" if within else "between_resume_and_max"


def facts(variants, latest, scope: dict, key_values: list[dict], sold, sold_by_day, hist, days, reading_days, *, min_units: int, min_days: int,
          served: bool = True, rules: dict) -> dict | None:
    """The facts of one product for the variants in scope; None when none is."""
    avail = {v["variant_id"]: availability(v, latest) if served else (None, "not_read", None) for v in variants}
    raw, basis = weigh(variants, {k: a[0] for k, a in avail.items()}, sold, sold_by_day, hist, days, reading_days, min_units=min_units, min_days=min_days)
    scoped = [v for v in variants if all({cf(n): cf(x) for n, x in v["options"]}.get(k) == x for k, x in scope.items())]
    if not scoped:
        return None
    total = sum(raw[v["variant_id"]] for v in scoped)
    w = {v["variant_id"]: raw[v["variant_id"]] / total if total > 0 else 1.0 / len(scoped) for v in scoped}
    if total <= 0 and basis["kind"] != "equal":
        basis = {**basis, "scope_weights": "equal"}
    key_out = []
    for entry in key_values:
        for value in entry["values"]:
            hit = [(v, n, x) for v in scoped for n, x in v["options"] if cf(n) == cf(entry["option"]) and cf(x) == cf(value)]
            if hit and all(avail[v["variant_id"]][0] is False for v, _, _ in hit):
                key_out.append({"option": hit[0][1], "value": hit[0][2]})
    rows = []
    for v in scoped:
        available, why, units = avail[v["variant_id"]]
        rows.append({"variant_id": v["variant_id"], "sku": v["sku"] or "", "options": [{"name": n, "value": x} for n, x in v["options"]],
                     "stock": units, "available": available, "reason": why, "weight": round(w[v["variant_id"]], 4)})
    unavailable = sum(w[v["variant_id"]] for v in scoped if avail[v["variant_id"]][0] is False)
    unread = sum(w[v["variant_id"]] for v in scoped if avail[v["variant_id"]][0] is None)
    state, reason = state_of(rules, unavailable=unavailable, unread=unread, key_hit=bool(key_out),
                             untracked=all(avail[v["variant_id"]][1] == "untracked" for v in scoped))
    return {"state": state, "reason": reason, "unavailable_share": min(1.0, round(unavailable, 4)), "unread_share": min(1.0, round(unread, 4)),
            "key_out": key_out, "basis": basis, "variants": rows}


def parse_scope(pairs: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in pairs or []:
        name, eq, value = pair.partition("=")
        k, v = cf(name), cf(value)
        if not eq or not k or not v or out.get(k, v) != v:
            raise Refusal("scope_invalid", f"--scope {pair!r} is not one NAME=VALUE per option (like Color=Black)", value=pair)
        out[k] = v
    return out


def parse_key_values(pairs: list[str] | None) -> list[dict]:
    out: dict[str, dict] = {}
    for pair in pairs or []:
        name, eq, text = pair.partition("=")
        values = [x.strip() for x in text.split(",") if x.strip()]
        if not eq or not name.strip() or not values or cf(name) in out:
            raise Refusal("key_values_invalid", f"--key-values {pair!r} is not OPTION=V1,V2, each option once", value=pair)
        out[cf(name)] = {"option": name.strip(), "values": values}
    return [out[k] for k in sorted(out)]


def build(c: cache.Cache, a) -> dict:
    c.need_catalog()
    asked = (a.geo or "").strip().upper() or None
    if asked and not locations.GEO.fullmatch(asked):
        raise Refusal("geo_invalid", f"--geo {a.geo!r} is not a country like AU or a region like AU-NSW")
    scope, key_values = parse_scope(a.scope), parse_key_values(a.key_values)
    resume, most = a.params["stock_unavailable_share_resume"], a.params["stock_unavailable_share_max"]
    if resume > most:          # between the two is `short`: crossed, that band would vanish without a word
        raise Refusal("param_invalid", f"stock_unavailable_share_resume ({resume}) is above stock_unavailable_share_max ({most})",
                      name="stock_unavailable_share_resume")
    window = a.params["stock_weight_window_days"]
    today = clock.today(c.zone)
    last = today - timedelta(days=1)
    first = last - timedelta(days=window - 1)
    days = clock.days_of(first, last)
    warnings: list[dict] = []

    plan = locations.plan(c.rows("SELECT * FROM locations"), c.rows("SELECT * FROM ships"), chosen=a.locations, serve=a.serve)
    serving = plan.serving(asked)
    ids, key, basis = serving["ids"], serving["geo"], serving["basis"]
    if not ids:
        warnings.append(warning("geo_unserved", f"no active location ships to {asked}: no stock can be counted, every variant is unread"))
    elif asked and basis == locations.DEFAULT:
        warnings.append(warning("shipping_unread", f"the delivery profiles were not read: {asked} is judged by the locations the shop sells from"))

    taken = c.rows("SELECT MAX(taken_at) AS t FROM stock")[0]["t"]
    latest: dict[str, int] = {}
    by_location: dict[str, dict] = defaultdict(dict)
    for r in c.rows("SELECT * FROM stock WHERE taken_at=?", (taken,)):
        latest.setdefault(r["inventory_item_id"], 0)
        if r["location_id"] in ids:
            latest[r["inventory_item_id"]] += max(0, r["available"])
            by_location[r["inventory_item_id"]][r["location_id"]] = max(0, r["available"])
    if not taken:
        warnings.append(warning("no_stock_reading", "the shop's stock has not been read: every variant is unread until `pull shop`"))
    elif clock.day_of(taken, c.zone) < today.isoformat():
        warnings.append(warning("stock_old", f"the stock was read on {clock.day_of(taken, c.zone)}, before today ({today}): units may have moved; pull the shop again"))
    lower = clock.utc(clock.midnight(first, c.zone) - timedelta(days=1))
    reading_days: set[str] = set()
    levels: dict[tuple, int] = defaultdict(int)
    for r in c.rows("SELECT * FROM stock WHERE taken_at>=?", (lower,)):
        reading_days.add(clock.day_of(r["taken_at"], c.zone))
        if r["location_id"] in ids:
            levels[(r["inventory_item_id"], r["taken_at"])] += max(0, r["available"])
    hist: dict[str, dict[str, int]] = defaultdict(dict)
    for (item, stamp), n in levels.items():
        day = clock.day_of(stamp, c.zone)
        hist[item][day] = max(hist[item].get(day, 0), n)

    options: dict[str, list] = defaultdict(list)
    for o in c.rows("SELECT * FROM options ORDER BY position"):
        options[o["variant_id"]].append((o["name"], o["value"]))
    goods = c.rows("SELECT v.*, p.handle, p.title, p.product_type FROM variants v JOIN products p USING(product_id) WHERE p.status='active' "
                   "ORDER BY p.handle, v.variant_id")
    if a.product:
        goods = [g for g in goods if g["handle"] == a.product]
        if not goods:
            raise Refusal("product_unknown", f"No active product has the handle {a.product!r}", handle=a.product)

    cover = c.cover()
    unread = [d for d in days if not cache.read_day(cover, date.fromisoformat(d), c.zone)]
    if unread:
        warnings.append(warning("window_unread", f"no orders reading covers {clock.spans(unread)} through its end: the sales of those days are missing"))
    country, _, region = (key or "").partition("-")
    sold: dict[str, int] = defaultdict(int)
    sold_by_day: dict[str, dict] = defaultdict(lambda: defaultdict(int))
    for li in c.rows("SELECT l.variant_id, l.quantity, o.day, o.country, o.billing_country, o.region FROM order_lines l JOIN orders o USING(order_id) "
                     "WHERE o.status='counted' AND l.gift_card=0 AND o.day BETWEEN ? AND ?", (first.isoformat(), last.isoformat())):
        cc, rr = locations.destination(li)
        if country and (cc != country or (region and rr != region)):
            continue
        sold[li["variant_id"]] += li["quantity"]
        sold_by_day[li["variant_id"]][li["day"]] += li["quantity"]

    given = {pair.partition("=")[0] for pair in a.param or []}
    sources = {name: "shop" if param in given else "default" for name, param in
               (("pause_on_key_out", "stock_pause_on_key_out"), ("unavailable_share_max", "stock_unavailable_share_max"),
                ("unavailable_share_resume", "stock_unavailable_share_resume"))}
    rules = {"key_values": key_values, "pause_on_key_out": a.params["stock_pause_on_key_out"], "share_max": a.params["stock_unavailable_share_max"],
             "share_resume": a.params["stock_unavailable_share_resume"], "sources": {"key_values": "shop" if key_values else "default", **sources}}
    by_product: dict[str, list] = defaultdict(list)
    for g in goods:
        by_product[g["handle"]].append({**g, "options": options.get(g["variant_id"], [])})
    verdicts, skipped = [], 0
    for handle, variants in by_product.items():
        got = facts(variants, latest, scope, key_values, sold, sold_by_day, hist, days, reading_days, min_units=a.params["stock_weight_min_units"],
                    min_days=a.params["stock_history_min_days"], served=bool(ids), rules=rules)
        if got is None:
            skipped += 1
            continue
        item_of = {v["variant_id"]: v["inventory_item_id"] for v in variants}
        for row in got["variants"]:
            held = by_location.get(item_of[row["variant_id"]], {})
            row["by_location"] = [{"location_id": i, "units": held[i]} for i in ids if i in held]
        verdicts.append({"product": handle, "style": catalog.style_of(variants[0]["title"], handle), "title": variants[0]["title"] or "",
                         "product_type": variants[0]["product_type"] or "", "rules": rules, **got})
    if not verdicts:
        raise Refusal("scope_empty", "No variant of an active product has every pinned value: check the option and value names as the product writes them")
    units = defaultdict(int)
    active = {r["inventory_item_id"] for r in c.rows("SELECT v.inventory_item_id FROM variants v JOIN products p USING(product_id) WHERE p.status='active'")}
    for r in c.rows("SELECT * FROM stock WHERE taken_at=?", (taken,)):
        if r["inventory_item_id"] in active:
            units[r["location_id"]] += max(0, r["available"])
    geo = {"asked": asked, "geo": key, "level": ("region" if "-" in key else "country") if key else "default" if asked else "shop",
           "source": {locations.OVERRIDE: "market_locations", locations.SHIPS: "delivery_profile", locations.DEFAULT: "catalog_locations"}[basis],
           "basis": basis, "shipping": "read" if plan.ships else "unread",
           "serving": [{"location_id": i, "name": plan.names.get(i) or i, "units": units[i]} for i in ids]}
    through = max((r["through"] for r in c.rows("SELECT through FROM reads")), default=None)
    body = {"contract": CONTRACT, "geo": geo, "scope": [{"option": k, "value": v} for k, v in scope.items()],
            "read": {"stock_taken_at": taken, "stock_taken_day": clock.day_of(taken, c.zone), "orders_through": through,
                     "window": {"from": first.isoformat(), "to": last.isoformat(), "days": len(days), "unread_days": len(unread)}},
            "verdicts": verdicts, "summary": {"products": len(verdicts), "out_of_scope": skipped,
                                              **{s: sum(1 for v in verdicts if v["state"] == s) for s in ("out", "short", "ok", "unknown")}},
            "warnings": [w["message"] for w in warnings], "warning_codes": [{"code": w["code"]} for w in warnings]}
    return {"body": body, "narrowed": bool(asked or scope or a.product), "warnings": warnings}
