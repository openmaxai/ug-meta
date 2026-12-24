"""`pull shop`, `pull funnel` and `pull connection`: read the shop, read-only, into write-once raw files (a catalogue-only reading: into now.json,
over the one before), then rebuild the cache from all of them.

Ported from shopify-skill-pack@5924212:scripts/pull_shop.py, scripts/pull_funnel.py and scripts/_lib/shop_funnel.py.
"""

from __future__ import annotations

import datetime

from . import cache, clock, locations, rows, store
from .conn import PAGE, Conn
from .errors import Refusal, warning

SHOP_FIELDS = "id,iana_timezone,currency,taxes_included,country_code,domain"
IDS_PER_CALL = 100
LEVEL_IDS_PER_CALL = 50
FUNNEL_MAX_DAYS = 90
FUNNEL_PAGE, FUNNEL_PAGES = 1000, 20
FUNNEL_METRICS = {"sessions": "sessions", "sessions_with_cart_additions": "cart_sessions",
                  "sessions_that_reached_checkout": "checkout_sessions", "sessions_that_completed_checkout": "completed_sessions"}
FUNNEL_TAGS = ("utm_content", "utm_term")


def _shop(conn: Conn) -> tuple[dict, "datetime.tzinfo"]:
    body, _ = conn.get("shopify-shop/get", {"fields": SHOP_FIELDS})
    shop = body.get("shop") or {}
    info = {"timezone": shop.get("iana_timezone"), "currency": shop.get("currency"), "taxes_included": bool(shop.get("taxes_included")),
            "country_code": shop.get("country_code"), "domain": shop.get("domain")}
    return info, clock.zone(info["timezone"])


def _first_day(days: int | None, from_day: str | None, today: datetime.date) -> datetime.date:
    first = clock.parse_day(from_day, "--from") if from_day else today - datetime.timedelta(days=(days or 0) - 1)
    if first > today:
        raise Refusal("range_invalid", f"The window starts on {first}, after the shop's today {today}")
    return first


def _levels(conn: Conn, item_ids: list, n_locations: int, warnings: list) -> list[dict]:
    """The stock action has no cursor: batches are sized so items x locations stay under a page, and one that fills it is halved."""
    size = max(1, min(LEVEL_IDS_PER_CALL, (PAGE - 1) // max(1, n_locations)))
    todo = [item_ids[i:i + size] for i in range(0, len(item_ids), size)][::-1]
    out: list[dict] = []
    while todo:
        batch = todo.pop()
        got, full = conn.one("shopify-inventory/list-levels", {"inventory_item_ids": ",".join(map(str, batch))}, "inventory_levels")
        if full and len(batch) > 1:
            todo += [batch[len(batch) // 2:], batch[:len(batch) // 2]]
            continue
        if full:
            warnings.append(warning("stock_page_filled", f"one item's stock filled a page of {len(got)} rows: it may be missing locations"))
        out += [rows.level(x) for x in got]
    return out


def shop(conn: Conn, *, days: int, from_day: str | None, everything: bool, catalog: bool = True, orders: bool = True) -> dict:
    """The orders of the window and, unless `catalog` is off, the locations, products, price rules, delivery profiles, unit costs and
    the stock now. Re-reading a window is how a late refund or a cancellation arrives: the newest reading of an order wins.
    With `orders` off (the hourly reading) no order is asked for, and the reading is kept only whole."""
    if orders and not everything and not from_day and days < 1:
        raise Refusal("range_invalid", f"--days {days} is not a number of days (1 or more)")
    cache.check_layout()
    started = clock.now()
    info, zone = _shop(conn)
    first = None if everything or not orders else _first_day(days, from_day, started.astimezone(zone).date())
    fetched: list[dict] = []
    warnings: list[dict] = []

    held: list[tuple[str, dict]] = []

    def keep(kind: str, doc: dict) -> None:
        name, doc = f"{store.stamp(started)}-{kind}.json", {"kind": kind, "pulled_at": clock.utc(started), **doc}
        if orders:
            fetched.append(store.save_raw(name, doc))
        else:
            held.append((name, doc))

    keep("shop", {"shop": info})
    if catalog:
        body, _ = conn.get("shopify-shop/list-locations", {})
        locs = [rows.location(x) for x in body.get("locations") or []]
        keep("locations", {"locations": locs})
        products = [rows.product(p) for p in conn.pages("shopify-products/list", {}, "products")]
        keep("products", {"products": products})
        try:
            keep("price_rules", {"read": True, "rules": [rows.price_rule(r) for r in conn.pages("shopify-price-rules/list", {}, "price_rules")]})
        except Refusal as e:             # a connection without the scope is the client's to widen, not a failed pull
            keep("price_rules", {"read": False, "rules": []})
            warnings.append(warning("price_rules_unread", f"price rules not read ({e.code}): promotions are unknown"))
        ships = locations.read_profiles(conn)
        keep("shipping", ships)
        if not ships["read"]:
            warnings.append(warning("shipping_unread", f"delivery profiles not read ({ships['why']}): which locations ship where is unknown"))
        item_ids = [v["inventory_item_id"] for p in products for v in p["variants"] if v.get("inventory_item_id")]
        items: list[dict] = []
        for i in range(0, len(item_ids), IDS_PER_CALL):
            body, _ = conn.get("shopify-inventory/list-items", {"ids": ",".join(map(str, item_ids[i:i + IDS_PER_CALL])), "limit": IDS_PER_CALL})
            items += [rows.item(x) for x in body.get("inventory_items") or []]
        keep("costs", {"items": items})
        taken = clock.now()
        keep("stock", {"taken_at": clock.utc(taken), "levels": _levels(conn, item_ids, len(locs), warnings)})
    read: list[dict] = []
    if orders:
        params = {"status": "any"}
        if first is not None:
            params["created_at_min"] = clock.midnight(first, zone).isoformat()
        read = [rows.order(o) for o in conn.pages("shopify-orders/list", params, "orders")]
        keep("orders", {"from": first.isoformat() if first else None, "all": first is None, "through": clock.utc(started),
                        "timezone": info["timezone"], "orders": read})
    else:
        fetched.append(store.save_now(held))
    cache.rebuild()
    return {"fetched": fetched, "as_of": clock.utc(started), "orders": len(read), "warnings": warnings}


def connection(conn: Conn) -> dict:
    """The access scopes the shop grants the app, and only that, so a connection that lost a scope still says so. A read the shop or
    the connector refuses is a reading too: unread, with why. Its words are kept out of it (they go to an exchange file). A host
    with no connector command is refused as usual: that says nothing about the shop."""
    cache.check_layout()
    started = clock.now()
    action = "shopify-access-scopes/list"
    granted, why, warnings = None, None, []
    try:
        body, _ = conn.get(action, {})
        items = conn.listing(body, "access_scopes", action)
        if not all(isinstance(x, dict) and x.get("handle") for x in items):
            raise Refusal("conn_bad_answer", f"The answer to {action} names a scope with no handle", action=action)
        granted = sorted({str(x["handle"]) for x in items})
    except Refusal as e:
        if e.code not in ("conn_http_error", "conn_failed", "conn_bad_answer"):
            raise
        status = e.params.get("status")
        why = f"the read of the app's access scopes failed ({e.code}{f', HTTP {status}' if status else ''})"
        warnings.append(warning("scopes_unread", why))
    fetched = [store.save_raw(f"{store.stamp(started)}-connection.json", {"kind": "connection", "pulled_at": clock.utc(started), "granted": granted, "why": why})]
    cache.rebuild()
    return {"fetched": fetched, "as_of": clock.utc(started), "warnings": warnings}


FUNNEL_ACTION = "shopify-reports/list-shopifyql"
NO_ACTION = (0, 404)               # what a connector answers for an action it does not have (0: the call never left it)


def funnel_query(day: datetime.date, offset: int) -> str:
    """ShopifyQL's human visits of one shop day by the landing page's tags: counts only, no customer and no session id."""
    d = day.isoformat()
    return (f"FROM sessions SHOW {', '.join(FUNNEL_METRICS)} WHERE human_or_bot_session = 'human' GROUP BY {', '.join(FUNNEL_TAGS)} "
            f"SINCE {d} UNTIL {d} ORDER BY {', '.join(FUNNEL_TAGS)} LIMIT {FUNNEL_PAGE} OFFSET {offset}")


def _count(v) -> int:
    try:
        return max(0, int(float(str(v))))
    except ValueError:
        return 0


def _funnel_rows(body: dict, day: datetime.date) -> list[dict]:
    errors = body.get("errors")
    data = ((body.get("data") or {}).get("shopifyqlQuery")) or {}
    said = "; ".join(str(e.get("message") if isinstance(e, dict) else e) for e in errors or data.get("parseErrors") or [])[:300]
    if errors and ("access" in said.lower() or "read_reports" in said):
        raise Refusal("funnel_scope_missing", f"Shopify refused the ShopifyQL read: {said}", ["the connection needs the read_reports access scope"])
    table = data.get("tableData")
    if said or not isinstance(table, dict):
        raise Refusal("funnel_read_failed", f"The ShopifyQL read failed: {said or 'the answer holds no tableData'}")
    got = [r for r in table.get("rows") or [] if isinstance(r, dict)]
    names = {c.get("name") for c in table.get("columns") or []}
    missing = [c for c in (*FUNNEL_TAGS, *FUNNEL_METRICS) if c not in names]
    if missing and (got or names):
        raise Refusal("funnel_read_failed", f"The ShopifyQL answer lacks the columns {', '.join(missing)}")
    return [{"day": day.isoformat(), **{t: str(r.get(t) or "") for t in FUNNEL_TAGS},
             **{name: _count(r.get(metric)) for metric, name in FUNNEL_METRICS.items()}} for r in got]


def funnel(conn: Conn, *, days: int, from_day: str | None) -> dict:
    cache.check_layout()
    started = clock.now()
    info, zone = _shop(conn)
    today = started.astimezone(zone).date()
    first = _first_day(days, from_day, today)
    span = (today - first).days + 1
    if span > FUNNEL_MAX_DAYS:
        raise Refusal("range_invalid", f"The window is {span} days: a funnel read takes at most {FUNNEL_MAX_DAYS}")
    out: list[dict] = []
    warnings: list[dict] = []
    for i in range(span):
        day = first + datetime.timedelta(days=i)
        for page in range(FUNNEL_PAGES):
            try:
                body, _ = conn.get(FUNNEL_ACTION, {"query": funnel_query(day, page * FUNNEL_PAGE)})
            except Refusal as e:
                # The shop answered just above, so the connector works. One that never gave this pack a funnel and did not bring the first
                # question to Shopify does not have the action: said, not failed, or the nightly task would fail every night (#11).
                if e.code == "conn_http_error" and e.params["status"] in NO_ACTION and not (i or page) and not store.has_read("funnel"):
                    why = f"the connector does not read the funnel: {FUNNEL_ACTION} answered {e.params['status']}"
                    return {"fetched": [], "as_of": clock.utc(started), "warnings": [warning("funnel_unread", why, action=FUNNEL_ACTION)]}
                if e.params.get("status") in (401, 403):
                    raise Refusal("funnel_scope_missing", e.error, ["the connection needs the read_reports access scope"]) from None
                raise
            got = _funnel_rows(body, day)
            out += got
            if len(got) < FUNNEL_PAGE:
                break
        else:
            warnings.append(warning("funnel_rows_capped", f"{day} has more tag combinations than {FUNNEL_PAGES * FUNNEL_PAGE}: the rest of the day is not read"))
    fetched = [store.save_raw(f"{store.stamp(started)}-funnel.json", {"kind": "funnel", "pulled_at": clock.utc(started), "from": first.isoformat(),
                                                                    "to": today.isoformat(), "through": clock.utc(started), "rows": out})]
    cache.rebuild()
    return {"fetched": fetched, "as_of": clock.utc(started), "rows": len(out), "warnings": warnings}
