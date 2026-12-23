"""`export shop.connection/1`: the app's access scopes as the last `pull connection` read them. Who installed the ad pixel and the
conversion interface and whether the checkout page's events are sent have no read in the shop's API that this pack could find, so
they are said as unread with why, never as installed or absent (protocol contract x-rules)."""

from __future__ import annotations

import json

from . import cache, clock
from .contract import PACK
from .errors import Refusal, warning

CONTRACT = "shop.connection/1"
# What the pack's reads need; a granted write_x covers read_x (Shopify then does not list the read).
NEEDED = ("read_all_orders", "read_inventory", "read_locations", "read_orders", "read_price_rules", "read_products", "read_reports", "read_shipping")
UNREADABLE = {
    "pixel": "not read: no Admin API read of the pixels other apps or theme code installed was found, and the Meta channel's data-sharing level is a merchant setting",
    "conversions_api": "not read: no Admin API read of who sends server-side events was found, and the Meta channel's data-sharing level is a merchant setting",
    "checkout_events": "not read: no Admin API read of whether the checkout page's events are sent was found",
}


def missing(granted: list[str]) -> list[str]:
    have = set(granted)
    return [s for s in NEEDED if s not in have and s.replace("read_", "write_", 1) not in have]


def build(c: cache.Cache, a) -> dict:
    got = c.rows("SELECT * FROM connection")
    if not got:
        raise Refusal("no_connection_reading", "This pack has not read the connection yet", ["openmax-shopify pull connection"])
    read_at = got[0]["read_at"]
    warnings: list[dict] = []
    if got[0]["granted"] is None:
        scopes = {"state": "unread", "read_at": read_at, "why": got[0]["why"]}
        warnings.append(warning("scopes_unread", got[0]["why"]))
    else:
        granted = json.loads(got[0]["granted"])
        scopes = {"state": "read", "read_at": read_at, "granted": granted, "missing": missing(granted)}
    body = {"producer": PACK, "produced_at": clock.utc(clock.now()), "scopes": scopes,
            **{item: {"state": "unread", "read_at": read_at, "why": why} for item, why in UNREADABLE.items()}}
    return {"body": body, "narrowed": False, "warnings": warnings, "as_of": read_at}
