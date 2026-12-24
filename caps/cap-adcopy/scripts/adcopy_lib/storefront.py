"""`pull storefront`: a shop's public product list (<shop>/products.json), read only, as one page per product: item = the
shop's handle, url, title, description (its body_html as plain text). Only the markup is taken off; no word is added,
removed or reordered. No credential.

A product's category: that list has none, so it is asked of the shop's Storefront API, which answers the taxonomy category without
a token; a shop that does not answer leaves only its product_type, taken when it is a category's official name.

From adcopy-skill-pack@239cf9fe:scripts/_lib/storefront_text.py (the conversion; that pack read a file another pack had
pulled, this one pulls it itself).
"""

from __future__ import annotations

import http.client
import json
import re
import urllib.request
from html.parser import HTMLParser

from . import verticals
from .errors import Refused

BLOCK = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "table", "section", "article",
         "blockquote", "hr", "dl", "dt", "dd"}
SKIP = {"script", "style"}
SHOP = re.compile(r"https://[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+(:\d{1,5})?")
PER_PAGE, MOST_PAGES, MOST_BYTES = 250, 100, 20_000_000


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif tag in BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html or "")
    p.close()
    lines = (" ".join(x.split()) for x in "".join(p.parts).split("\n"))
    return "\n".join(x for x in lines if x)


def shop_base(value: str) -> str:
    v = (value or "").strip().rstrip("/").lower()
    if not SHOP.fullmatch(v):
        raise Refused("shop_url_invalid", f"{value!r} is not a shop address (https://host, no path)",
                      ["pull storefront --shop-url https://HOST"], url=value)
    return v


def pages(products: list, shop: str, categories: dict[str, str] | None = None) -> list[dict]:
    out, seen = [], set()
    for p in products:
        if not isinstance(p, dict):
            continue
        handle, title = str(p.get("handle") or "").strip(), " ".join(str(p.get("title") or "").split())
        if not handle or not title or "/" in handle or handle in seen:
            continue
        seen.add(handle)
        page = {"item": handle, "url": f"{shop}/products/{handle}", "title": title}
        body = html_to_text(p.get("body_html") if isinstance(p.get("body_html"), str) else "")
        if body:
            page["description"] = body
        kind = p.get("product_type")
        found = (categories or {}).get(handle) or verticals.resolve_name(kind if isinstance(kind, str) else None)
        if found:
            page["category"] = found
        out.append(page)
    return out


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "adcopy", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        data = answer.read(MOST_BYTES + 1)
    if len(data) > MOST_BYTES:
        raise OSError(f"{url} answered more than {MOST_BYTES} bytes")
    return data


API = "2026-07"                      # a version Shopify has retired is answered by the oldest one it still serves
QUERY = ("query($after: String) { products(first: 250, after: $after) "
         "{ pageInfo { hasNextPage endCursor } nodes { handle category { id } } } }")


def post(url: str, body: dict) -> bytes:
    request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                     headers={"User-Agent": "adcopy", "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        return answer.read(MOST_BYTES)


def categories(shop: str) -> dict[str, str] | None:
    """{handle: category id} as the shop's Storefront API names them; None when it does not answer."""
    out, after = {}, None
    try:
        for _ in range(MOST_PAGES):
            got = json.loads(post(f"{shop}/api/{API}/graphql.json", {"query": QUERY, "variables": {"after": after}}))["data"]["products"]
            for node in got["nodes"]:
                found = verticals.resolve_gid((node.get("category") or {}).get("id"))
                if found:
                    out[node["handle"]] = found
            if not got["pageInfo"]["hasNextPage"]:
                return out
            after = got["pageInfo"]["endCursor"]
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, AttributeError):
        return None
    return out


def products(shop: str, get=None) -> list:
    """Every product of the shop's public list. A page that cannot be read refuses the pull: half a list is not kept."""
    out: list = []
    for n in range(1, MOST_PAGES + 1):
        url = f"{shop}/products.json?limit={PER_PAGE}&page={n}"
        try:
            batch = json.loads((get or fetch)(url).decode("utf-8-sig"))["products"]
            if not isinstance(batch, list):
                raise ValueError("products is not a list")
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as e:
            raise Refused("shop_unreadable", f"{url} gave no product list ({e})", ["check the shop address, then pull again"],
                          url=url) from None
        out += batch
        if len(batch) < PER_PAGE:
            return out
    raise Refused("shop_too_large", f"{shop} has more than {MOST_PAGES * PER_PAGE} products; nothing was kept",
                  ["tell the owner"], shop=shop)
