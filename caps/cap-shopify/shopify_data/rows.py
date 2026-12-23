"""What of Shopify's answers is kept. Raw never holds a person: an order keeps its id, the customer's id, times, money in the
shop's currency, lines, refunds, country and province codes, the landing page's `utm_*` tags and the handle of the product page it is (if it is one); names, emails, phones,
addresses, IPs and notes are dropped before the pull writes a byte.

Ported from shopify-skill-pack@5924212:scripts/_lib/shopify_rows.py.
"""

from __future__ import annotations

import html
import re
from urllib.parse import parse_qsl, unquote, urlsplit


def _money(obj: dict | None, plain=None) -> str | None:
    """The shop-currency amount of a `*_set` object, else the plain field."""
    v = (((obj or {}).get("shop_money")) or {}).get("amount")
    v = plain if v is None else v
    return None if v is None else str(v)


def landing_tags(landing: str | None) -> dict[str, str]:
    """The `utm_*` parameters of the landing page (names lower-cased, values as sent), nothing else of the URL."""
    try:
        q = parse_qsl(urlsplit(str(landing or "")).query, keep_blank_values=False)
    except ValueError:
        return {}
    return {k.lower(): v for k, v in q if k.lower().startswith("utm_")}


# a product's page, alone or inside a collection, behind a language prefix or not: /en-au/collections/x/products/<handle>
PRODUCT_PAGE = re.compile(r"(?:/[a-z]{2}(?:-[a-z0-9]{2,4})?)?(?:/collections/[^/]+)?/products/([^/]+)/?", re.I)


def landing_product(landing: str | None) -> str | None:
    """The handle of the product page the visit landed on, "" when the landing page is another page, None when none could be read."""
    try:
        url = urlsplit(str(landing or ""))
    except ValueError:
        return None
    path = url.path
    if not path:          # an address with a host or a query and no path is the home page; nothing at all was not read
        return "" if url.netloc or url.query else None
    page = PRODUCT_PAGE.fullmatch(path)
    if not page:
        return ""
    handle = unquote(page.group(1)).casefold()
    return handle if re.fullmatch(r"[\w-]+", handle) else None          # anything else is no handle, and is not written to raw


def _line(li: dict) -> dict:
    return {"id": li.get("id"), "product_id": li.get("product_id"), "variant_id": li.get("variant_id"), "quantity": li.get("quantity"),
            "price": _money(li.get("price_set"), li.get("price")),
            "discount": [_money(a.get("amount_set"), a.get("amount")) for a in li.get("discount_allocations") or []],
            "tax": [_money(t.get("price_set"), t.get("price")) for t in li.get("tax_lines") or []],
            "gift_card": bool(li.get("gift_card"))}


def _refund(r: dict) -> dict:
    return {"id": r.get("id"), "created_at": r.get("created_at"),
            "lines": [{"line_item_id": x.get("line_item_id"), "quantity": x.get("quantity"),
                       "subtotal": _money(x.get("subtotal_set"), x.get("subtotal")), "tax": _money(x.get("total_tax_set"), x.get("total_tax")),
                       "restock_type": x.get("restock_type")}
                      for x in r.get("refund_line_items") or []]}


def order(o: dict) -> dict:
    ship = o.get("shipping_address") or {}
    entry = landing_product(o.get("landing_site"))
    return {**({} if entry is None else {"entry_handle": entry}),
            "id": o.get("id"), "created_at": o.get("created_at"), "cancelled_at": o.get("cancelled_at"), "test": bool(o.get("test")),
            "currency": o.get("currency"), "taxes_included": bool(o.get("taxes_included")),
            "customer_id": (o.get("customer") or {}).get("id"), "country": ship.get("country_code"), "region": ship.get("province_code"),
            "billing_country": (o.get("billing_address") or {}).get("country_code"),
            "tags": landing_tags(o.get("landing_site")),
            "shipping": _money(o.get("total_shipping_price_set")),
            "lines": [_line(li) for li in o.get("line_items") or []],
            "refunds": [_refund(r) for r in o.get("refunds") or []]}


_TAGS = re.compile(r"<[^>]*>")
_BREAKS = re.compile(r"<\s*(br|/p|/div|/li|/h[1-6])\b[^>]*>", re.I)


def text_of(markup) -> str:
    """A product description as plain text: tags dropped, entities read, one line break at a paragraph's end."""
    s = html.unescape(_TAGS.sub("", _BREAKS.sub("\n", str(markup or ""))))
    return "\n".join(" ".join(line.split()) for line in s.splitlines() if line.strip())


def product(p: dict) -> dict:
    """`published_at` is kept only when the reading carries it (null says: on no sales channel)."""
    out = {"id": p.get("id"), "title": p.get("title"), "handle": p.get("handle"), "status": p.get("status"), "product_type": p.get("product_type"),
           "description": text_of(p.get("body_html")),
           "options": [{"name": o.get("name"), "position": o.get("position")} for o in p.get("options") or []],
           "variants": [{k: v.get(k) for k in ("id", "sku", "option1", "option2", "option3", "inventory_item_id", "price", "compare_at_price",
                                               "barcode", "inventory_management", "inventory_policy", "image_id")}
                        for v in p.get("variants") or []],
           "images": [{k: i.get(k) for k in ("id", "position", "src")} for i in p.get("images") or []]}
    if "published_at" in p:
        out["published_at"] = p["published_at"]
    return out


def price_rule(r: dict) -> dict:
    """Its name, what it takes off, whom it reaches and its window; no customer and no code. `conditional`: it needs more than the code."""
    cond = any(r.get(k) for k in ("prerequisite_subtotal_range", "prerequisite_quantity_range", "prerequisite_shipping_price_range",
                                  "prerequisite_product_ids", "prerequisite_variant_ids", "prerequisite_collection_ids", "prerequisite_customer_ids",
                                  "prerequisite_to_entitlement_quantity_ratio", "prerequisite_to_entitlement_purchase")) \
        or str(r.get("customer_selection") or "all") != "all"
    out = {k: r.get(k) for k in ("id", "title", "value_type", "value", "target_type", "target_selection", "starts_at", "ends_at")}
    for k in ("entitled_product_ids", "entitled_variant_ids", "entitled_collection_ids"):
        out[k] = [str(x) for x in r.get(k) or []]
    return {**out, "conditional": bool(cond)}


def location(x: dict) -> dict:
    return {"id": x.get("id"), "name": x.get("name"), "country_code": x.get("country_code"), "active": bool(x.get("active"))}


def item(x: dict) -> dict:
    return {"id": x.get("id"), "cost": x.get("cost")}


def level(x: dict) -> dict:
    return {"inventory_item_id": x.get("inventory_item_id"), "location_id": x.get("location_id"), "available": x.get("available")}
