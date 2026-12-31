"""`export tracking.orders_check/1`: the purchases an ad platform reports (tracking.purchases/1) held against the shop's own orders of the
same days (the exchange's newest shop.orders/1). This file counts the orders; whether the gap is wide is judged by ug/base/mcp-server's module
`measurement` at the hosted service (`[core]` of skill-pack.toml, with this install's key). No answer is a refusal, never a result.
"""

from __future__ import annotations

from . import ROOT, contracts
from .errors import Refused

KEY = "UG_MCP_KEY_MEASUREMENT"
SET_KEY = f"python3 {ROOT / 'scripts' / 'host.py'} connections set {KEY} --stdin"
TOOL = "measurement_check_shop_orders"
PARAMS = ("orders_gap_min", "orders_gap_share")     # the core's parameters the tool judges by; their values are not in this pack


def count(orders: list[dict], since: str, until: str, tags: list[dict]) -> tuple[int, int, int | None]:
    """(orders placed in the online shop, orders of which the channel is not known, those of both that an ad's link brought; None with no
    `tags`). What is not known makes the first two larger and the last smaller, so it never makes a gap: an unknown channel, an order at
    nothing of which the money before refunds is not known, a cancelled order (the platform may have counted it)."""
    marks = [(t["tag"], {v.strip().lower() for v in t["values"]}) for t in tags]
    online = unplaced = tagged = 0
    for o in orders:
        channel, before = o.get("sales_channel"), o.get("revenue_before_refunds")
        if not since <= o["day"] <= until or o["status"] == "test" or channel not in (None, "online_store") or before == 0:
            continue
        online, unplaced = online + (channel is not None), unplaced + (channel is None)
        paid = o["status"] == "counted" and (o["net_revenue"] if before is None else before) > 0
        utm = o.get("utm") or {}
        tagged += paid and all(str(utm.get(tag, "")).strip().lower() in values for tag, values in marks)
    return online, unplaced, tagged if marks else None


def core(role: str, args: dict) -> dict:
    from ug_mcp_server import call                  # here: a broken install costs this answer and not the pack's other verbs

    try:
        return call.connect(ROOT, role=role).call(TOOL, args)
    except call.CoreError as e:
        if KEY in str(e) or e.detail == "HTTP_401":
            fix = [SET_KEY]
        elif e.code == "config":
            fix = ["doctor"]
        elif e.detail == "HTTP_403":
            fix = [f"ask whoever gave you the key to register this install for module measurement and role {role}"]
        else:
            fix = ["run the same export again later"]
        raise Refused("core_unavailable", f"the core did not answer, so nothing was judged ({e.code}): {e}", fix, reason=e.code,
                      **({"detail": e.detail} if e.detail else {})) from None


def build(asked: dict, orders: dict | None) -> dict:
    """`asked`: a tracking.purchases/1 document; `orders`: the shop's shop.orders/1, None when there is none."""
    out = {k: asked[k] for k in ("platform", "zone", "window", "from", "to")} | {"reported": asked["purchases"], "params": {}}
    since, until = asked["from"], asked["to"]
    if orders:
        out |= {"shop_zone": orders["meta"]["timezone"], "orders_produced_at": orders["produced_at"]}
    if not orders or orders["meta"]["from"] > since or orders["meta"]["to"] < until:
        return out | {"state": "not_compared", "reason": "days_not_covered" if orders else "orders_missing",
                      "online": None, "unplaced": None, "tagged": None}
    online, unplaced, tagged = count(orders["orders"], since, until, asked["link_tags"])
    # With no mark on the links nobody can tell which orders the ads brought: 0 is then no finding, as fewer than 0 is never reported.
    said = core(asked["producer"], {"reportedPurchases": asked["purchases"], "onlineOrders": online + unplaced, "taggedOrders": tagged or 0})
    return out | {"state": said["state"], "online": online, "unplaced": unplaced, "tagged": tagged,
                  "params": {k: said["paramsSource"].get(k, {"source": "default"}) for k in PARAMS}}


def reach() -> tuple[str, list[dict]]:
    """For doctor: (what was found, warnings). Without its key the pack does everything but this export, so that is a warning; a broken
    install raises. Nothing is sent."""
    from ug_mcp_server import call

    try:
        return call.connect(ROOT).mode, []
    except call.CoreError as e:
        if KEY not in str(e):
            raise
        return "no key", [{"code": "core_key_missing", "message": f"{KEY} is missing or not a key: {contracts.ORDERS_CHECK} is refused, all else works",
                           "params": {"key": KEY, "next": SET_KEY}}]
