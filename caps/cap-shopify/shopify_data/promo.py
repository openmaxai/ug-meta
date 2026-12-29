"""`export promo.calendar/1`: the sale and festival windows of each market, each row marked by its source.

  * the shop's price rules that have both a start and an end (`shopify price rule <id>`);
  * the windows the request gives with `--window MARKET,KIND,START,END,NAME` (`given in the request`): what a person confirmed,
    which the role keeps; one bad window refuses the whole request;
  * on `--public-days CC`, the public calendar's candidates for the coming year (`public calendar candidate`): proposals to put
    to a person, so they go only to `--out`, never into the standing calendar.

Ported from shopify-skill-pack@5924212:scripts/export_promo_calendar.py, scripts/_lib/shop_catalog.py (the price-rule windows) and
skill-pack-playbook@3b521aba:kit/event_days.py (how a given window is checked).
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from . import cache, clock, holidays
from .contract import PACK
from .errors import Refusal, warning

CONTRACT = "promo.calendar/1"
KINDS = ("sale", "festival", "clearance", "other")
MARKET = re.compile(r"^[A-Z]{2}(-[A-Z0-9]{1,3})?$")
GIVEN = "given in the request"
PUBLIC = "public calendar candidate"
AHEAD_DAYS = 365


def given(windows: list[str] | None) -> list[dict]:
    out, seen = [], set()
    for text in windows or []:
        parts = [p.strip() for p in text.split(",", 4)]
        try:
            market, kind, first, last, name = parts
            start, end = date.fromisoformat(first), date.fromisoformat(last)
            ok = first == start.isoformat() and last == end.isoformat() and MARKET.match(market) and kind in KINDS and name and end >= start and (market, name, start) not in seen
        except ValueError:
            ok = False
        if not ok:
            raise Refusal("window_invalid", f"--window {text!r} is not MARKET,KIND,START,END,NAME (kind {'|'.join(KINDS)}, days YYYY-MM-DD, end not before "
                          f"start, each window once)", window=text)
        seen.add((market, name, start))
        out.append({"market": market, "name": name, "kind": kind, "start": first, "end": last, "source": GIVEN})
    return out


def from_rules(rules: list[dict], market: str) -> tuple[list[dict], int]:
    """(rows, rules left out for want of a start or an end): a rule with no end is no window, never an invented one."""
    rows, left = [], 0
    for r in rules:
        if not r["starts_on"] or not r["ends_on"] or r["ends_on"] < r["starts_on"]:
            left += 1
            continue
        rows.append({"market": market, "name": (r["title"] or "").strip() or f"price rule {r['rule_id']}",
                     "kind": "sale" if r["target_type"] == "line_item" else "other", "start": r["starts_on"], "end": r["ends_on"],
                     "source": f"shopify price rule {r['rule_id']}"})
    return rows, left


def public(markets: list[str], today: date) -> list[dict]:
    horizon = today + timedelta(days=AHEAD_DAYS)
    rows = []
    for market in markets:
        if not MARKET.match(market):
            raise Refusal("market_invalid", f"--public-days {market!r} is not a country code")
        for year in (today.year, today.year + 1):
            for c in holidays.candidates(market.split("-")[0], year):
                if c.end >= today and c.day <= horizon:
                    rows.append({"market": market, "name": c.name, "kind": "sale" if c.kind == "sale" else "festival",
                                 "start": c.day.isoformat(), "end": c.end.isoformat(), "source": f"{PUBLIC} ({c.basis})"})
    return rows


def merge(*sources: list[dict]) -> list[dict]:
    """A window two sources name (same market, name and start) is kept once, from the first that names it."""
    seen: dict[tuple, dict] = {}
    for rows in sources:
        for r in rows:
            seen.setdefault((r["market"], r["name"], r["start"]), r)
    return sorted(seen.values(), key=lambda r: (r["market"], r["start"], r["name"]))


def build(c: cache.Cache, a) -> dict:
    warnings: list[dict] = []
    mine = given(a.window)
    today = clock.today(c.zone)
    shop_rows: list[dict] = []
    if c.info["discounts"] == "read":
        market = (a.market or c.info["country_code"] or "").strip().upper()
        if not market:
            raise Refusal("market_missing", "The shop states no country: say which market its price rules are for", ["... --market CC"])
        shop_rows, left = from_rules(c.rows("SELECT * FROM price_rules"), market)
        if left:
            warnings.append(warning("rules_without_window", f"{left} price rules have no start or no end: they are no window"))
    else:
        warnings.append(warning("price_rules_unread", "the shop's price rules were not read: the calendar holds only what the request gives"))
        if not mine and not a.public_days:
            raise Refusal("calendar_no_source", "No window to write: the price rules were not read and the request gives none",
                          ["openmax-shopify pull shop  (the connection needs the price-rule scope)", "... --window MARKET,KIND,START,END,NAME"])
    body = {"producer": PACK, "produced_at": f"{today.isoformat()}T00:00:00Z", "rows": merge(mine, shop_rows, public(a.public_days or [], today))}
    return {"body": body, "narrowed": bool(a.public_days), "warnings": warnings}
