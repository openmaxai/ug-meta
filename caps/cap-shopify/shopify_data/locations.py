"""Which locations stand behind a destination's stock: the delivery profiles' answer, and the caller's override.

A destination (`CC` or `CC-RR`) is served, in order, by: `override` (the request names its locations with `--serve`), `ships`
(every active location the shop's delivery profiles say ships there), `default` (the locations the shop sells from, when the
profiles were not read). With no `--serve` in the request the standing answer in `SHOPIFY_SERVE` stands in for it: that is what the
scheduled tasks use, whose command line nobody writes. Out of stock for a destination means out in every inventory that ships there; nothing is guessed.

Ported from shopify-skill-pack@5924212:scripts/_lib/shop_shipping.py, scripts/_lib/shop_geo.py and
scripts/_lib/shop_destination.py.
"""

from __future__ import annotations

import os
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from .errors import Refusal

ENV = "SHOPIFY_SERVE"           # GEO=ID[+ID];GEO=ID[+ID]: the client's standing answer, one --serve after another
ROW = "*"                       # the rest of the world
GEO = re.compile(r"^[A-Z]{2}(-[A-Z0-9]{1,3})?$")
MAX_PAGES = 20
OVERRIDE, SHIPS, DEFAULT = "override", "ships", "default"


def by_id(ids) -> list[str]:
    return sorted(ids, key=lambda i: (len(i), i))


# ------------------------------------------------------------------ the delivery profiles as the shop answers them

def _gid(v: Any) -> str:
    return str(v or "").rsplit("/", 1)[-1]


def _answer(body: dict) -> tuple[str, list[dict], str | None]:
    """(why it failed or '', profiles, next cursor) of one page."""
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    conn = data.get("deliveryProfiles")
    if body.get("errors") and not conn:
        return " ".join(str(e.get("message") if isinstance(e, dict) else e) for e in body["errors"])[:200] or "an error", [], None
    if not isinstance(conn, dict) or not isinstance(conn.get("nodes"), list):
        return "the answer has no deliveryProfiles list", [], None
    for p in conn["nodes"]:
        for g in p.get("profileLocationGroups") or []:
            cut = (((g.get("locationGroup") or {}).get("locations") or {}).get("pageInfo") or {}, (g.get("locationGroupZones") or {}).get("pageInfo") or {})
            if any(c.get("hasNextPage") for c in cut):
                return f"profile {p.get('name')!r} has more locations or zones than one read returns", [], None
    page = conn.get("pageInfo") or {}
    return "", conn["nodes"], (str(page.get("endCursor")) if page.get("hasNextPage") and page.get("endCursor") else None)


def _profile_rows(p: dict) -> list[dict]:
    out: dict[tuple, dict] = {}
    pid = _gid(p.get("id"))
    for g in p.get("profileLocationGroups") or []:
        locs = [str(n.get("legacyResourceId") or _gid(n.get("id"))) for n in ((g.get("locationGroup") or {}).get("locations") or {}).get("nodes") or []]
        for zn in (g.get("locationGroupZones") or {}).get("nodes") or []:
            for c in (zn.get("zone") or {}).get("countries") or []:
                code = c.get("code") or {}
                cc = ROW if code.get("restOfWorld") else str(code.get("countryCode") or "").upper()
                provinces = [str(x["code"]).upper() for x in c.get("provinces") or [] if x.get("code")] if cc != ROW else []
                for loc in locs if cc else []:
                    for pr in provinces or [""]:
                        out[(loc, cc, pr, pid)] = {"location_id": loc, "country_code": cc, "province_code": pr, "profile_id": pid}
    return [out[k] for k in sorted(out)]


def read_profiles(conn) -> dict:
    """`{read, rows[, why]}`: a connection without the scope or a cut answer is told in the reading, never a partial table."""
    rows: list[dict] = []
    after = None
    try:
        for _ in range(MAX_PAGES):
            body, _h = conn.get("shopify-delivery/list-profiles", {"after": after} if after else {})
            why, profiles, after = _answer(body)
            if why:
                return {"read": False, "rows": [], "why": why}
            for p in profiles:
                rows += _profile_rows(p)
            if not after:
                return {"read": True, "rows": rows}
    except Refusal as e:
        return {"read": False, "rows": [], "why": e.code}
    return {"read": False, "rows": [], "why": f"more than {MAX_PAGES} pages"}


# ------------------------------------------------------------------ geography

def ships_to(rows: list[dict], geo: str) -> list[str]:
    country, _, region = geo.partition("-")
    return by_id({r["location_id"] for r in rows if r["country_code"] == ROW
                  or (r["country_code"] == country and (not region or not r["province_code"] or r["province_code"] == region))})


def destination(order: dict) -> tuple[str | None, str | None]:
    """(country, region) an order shipped to: the ship-to country, else the bill-to (which has no region)."""
    ship = (order.get("country") or "").strip().upper() or None
    if not ship:
        return (order.get("billing_country") or "").strip().upper() or None, None
    return ship, (order.get("region") or "").strip().upper() or None


def sold_by_geo(lines: list[dict], geos: list[str]) -> dict[str, dict[str, int]]:
    """{geo: {variant_id: units}}: a country counts every order to it, a region the orders to that region."""
    out: dict[str, dict[str, int]] = {g: defaultdict(int) for g in geos}
    for li in lines:
        country, region = destination(li)
        for g in (country, f"{country}-{region}" if region else None):
            if g in out:
                out[g][li["variant_id"]] += int(li.get("quantity") or 0)
    return out


def parse_serve(pairs: list[str] | None, known: set[str]) -> dict[str, list[str]]:
    """{geo: [location ids]} of the repeated `--serve GEO=ID[+ID]`."""
    out: dict[str, list[str]] = {}
    for pair in pairs or []:
        geo, eq, ids = pair.partition("=")
        geo = geo.strip().upper()
        listed = [x.strip() for x in ids.split("+") if x.strip()]
        unknown = [x for x in listed if x not in known]
        if not eq or not GEO.fullmatch(geo) or not listed or unknown or geo in out:
            raise Refusal("serve_invalid", f"--serve (or {ENV}) {pair!r} is not one GEO=ID[+ID] (a geo like AU or AU-NSW, once, with location ids the shop lists"
                          f"{'; unknown: ' + ', '.join(unknown) if unknown else ''})", known=by_id(known))
        out[geo] = by_id(set(listed))
    return out


@dataclass
class Plan:
    names: dict[str, str]
    active: list[str]
    sells_from: list[str]                                   # the locations the online shop sells from
    override: dict[str, list[str]] = field(default_factory=dict)
    ships: list[dict] = field(default_factory=list)         # empty when the profiles were not read

    def serving(self, geo: str | None) -> dict:
        """{ids, basis, geo}: the locations behind a destination (None: the whole shop) and the row that chose them."""
        if geo:
            for key in (geo, geo.split("-")[0]):
                if key in self.override:
                    return {"ids": list(self.override[key]), "basis": OVERRIDE, "geo": key}
            if self.ships:
                return {"ids": [i for i in ships_to(self.ships, geo) if i in self.active], "basis": SHIPS, "geo": geo}
        return {"ids": list(self.sells_from), "basis": DEFAULT, "geo": None}

    def geos(self) -> list[str]:
        return sorted(set(self.override) | {r["country_code"] for r in self.ships if r["country_code"] != ROW})


def plan(locations: list[dict], ships: list[dict], *, chosen: str | None, serve: list[str] | None) -> Plan:
    """`locations` and `ships` are the cache's rows. The locations the shop sells from are the request's `--locations ID[+ID]`,
    else every active location that ships somewhere, else every active one that `serve` names, else the only active location; with several and nothing to tell them apart
    the request is refused."""
    names = {x["location_id"]: x["name"] for x in locations}
    active = by_id(x["location_id"] for x in locations if x["active"])
    override = parse_serve(serve or [x for x in (os.environ.get(ENV) or "").split(";") if x.strip()], set(names))
    if chosen:
        ids = by_id({x.strip() for x in chosen.split("+") if x.strip()})
        if not ids or set(ids) - set(names):
            raise Refusal("locations_invalid", f"--locations {chosen!r} names a location the shop does not list", known=names)
    else:
        shipping = {r["location_id"] for r in ships}
        named = {i for ids in override.values() for i in ids}
        ids = [i for i in active if i in shipping] or [i for i in active if i in named] or (active if len(active) == 1 else [])
        if not ids:
            raise Refusal("locations_needed", f"The shop has {len(active)} active locations and its delivery profiles were not read: say which the online shop "
                          f"sells from", [f"set {ENV} on the host to the locations behind each country, once: GEO=ID[+ID];GEO=ID[+ID]",
                                                     "for one request: ... --locations ID[+ID]"], known=names)
    return Plan(names=names, active=active, sells_from=ids, override=override, ships=ships)
