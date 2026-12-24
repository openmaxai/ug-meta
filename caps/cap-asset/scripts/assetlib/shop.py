"""`pull shop`: the shop's public product list, read only. Nothing is downloaded: an image is listed with its address and the size the list says.
`export handoff.originals/1` downloads the photos it picks (`fetch_image`), once each: the file is kept in the data folder.

From asset-skill-pack@3c0559c2:scripts/_lib/shop_list.py, shop_scan.py (the product), shop_core.py (size chart, colour) and gift_card.py.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from assetlib import store
from assetlib.core import Refusal, data_dir

PAGE, MAX_PAGES, PAUSE = 250, 100, 0.5
MAX_IMAGE = 20 * 1024 * 1024
DOWNLOAD_BUDGET_S = 300     # one export starts no new download after this many seconds (the hourly task has 15 minutes)
monotonic = time.monotonic  # a test replaces it
USER_AGENT = "asset-capability (reads this shop's public product list)"
CHART_NAME = re.compile(r"size[ _-]?chart", re.IGNORECASE)
CHART_ALT = re.compile(r"^\s*size[ _-]?chart\s*$", re.IGNORECASE)
COLOUR = re.compile(r"^colou?rs?$", re.IGNORECASE)


def _fetch(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise Refusal("shop_http_error", f"the shop did not answer with its product list: {type(e).__name__}") from None


class NotFetched(Exception):
    """A photo that could not be downloaded; the words say why, for a person."""


def download(url: str) -> bytes:
    """The bytes at an https address, at most MAX_IMAGE of them; anything else raises NotFetched."""
    if urllib.parse.urlsplit(url).scheme != "https":
        raise NotFetched("not an https address")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if urllib.parse.urlsplit(response.geturl()).scheme != "https":
                raise NotFetched("redirected away from https")
            data = response.read(MAX_IMAGE + 1)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise NotFetched(type(e).__name__) from None
    if len(data) > MAX_IMAGE:
        raise NotFetched("larger than 20 MB")
    if not is_picture(data):
        raise NotFetched("not a picture")
    return data


def is_picture(data: bytes) -> bool:
    """The file's first bytes say JPEG, PNG, GIF, WebP or AVIF; a page the shop answered with 200 is none of them."""
    return data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:6] in (b"GIF87a", b"GIF89a") \
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP") or (data[4:8] == b"ftyp" and data[8:12] in (b"avif", b"avis"))


def fetch_image(url: str, deadline: float | None = None) -> Path:
    """The photo's file in the data folder, downloaded the first time only (its address carries the shop's version, so a changed photo is a new address).
    Past `deadline` (a `monotonic()` time) no new download starts: the photo is taken next round, from where this one left off."""
    path = data_dir() / "shop_images" / hashlib.sha256(url.encode("utf-8")).hexdigest()
    if path.is_file():
        return path
    if deadline is not None and monotonic() >= deadline:
        raise NotFetched("this round's download time ran out; the next round continues")
    data = download(url)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    part.replace(path)
    return path


def from_address(url: str) -> list[dict]:
    u = urllib.parse.urlsplit(url.strip())
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise Refusal("shop_bad_address", "the shop's address is an https:// address with a host")
    out = []
    for page in range(1, MAX_PAGES + 1):
        if page > 1:
            time.sleep(PAUSE)
        doc = _fetch(f"https://{u.netloc}/products.json?limit={PAGE}&page={page}")
        items = doc.get("products") if isinstance(doc, dict) else None
        if not isinstance(items, list):
            raise Refusal("shop_bad_reply", "the reply is not a list of products")
        out += items
        if len(items) < PAGE:
            break
    return out


def from_folder(directory: str) -> list[dict]:
    """A saved copy of the list: every *.json of the folder, a later file's product replacing an earlier one's."""
    by_id = {}
    paths = sorted(Path(directory).expanduser().glob("*.json"))
    if not paths:
        raise Refusal("folder_missing", f"{directory} holds no .json file", dir=directory)
    for p in paths:
        try:
            doc = json.loads(p.read_text("utf-8-sig"))
        except (OSError, ValueError) as e:
            raise Refusal("file_unreadable", f"{p.name}: {e}", file=str(p)) from e
        for item in (doc.get("products") if isinstance(doc, dict) else doc) or []:
            by_id[item.get("id")] = item
    return list(by_id.values())


def reduce(product: dict) -> dict:
    """What is kept of one product. A product the list gives no handle for is a refusal, never a hole."""
    if not (isinstance(product, dict) and isinstance(product.get("handle"), str) and product["handle"].strip()):
        raise Refusal("shop_bad_reply", "the list holds a product with no handle")
    images = []
    for n, im in enumerate(product.get("images") or [], 1):
        src = urllib.parse.urlsplit(str(im.get("src") or ""))
        if src.scheme != "https" or im.get("id") is None:
            raise Refusal("shop_bad_reply", f"{product['handle']}: an image with no id or https address")
        keep = [(k, v) for k, v in urllib.parse.parse_qsl(src.query) if k == "v"]
        images.append({"id": str(im["id"]), "position": im.get("position") or n, "width": im.get("width"), "height": im.get("height"),
                       "name": src.path.rsplit("/", 1)[-1].rsplit(".", 1)[0], "alt": im.get("alt") or "",
                       "url": urllib.parse.urlunsplit(("https", src.netloc, src.path, urllib.parse.urlencode(keep), ""))})
    colours = []
    for o in product.get("options") or []:
        if COLOUR.match(str(o.get("name", "")).strip()):
            colours = [v.strip() for v in dict.fromkeys(o.get("values") or []) if isinstance(v, str) and v.strip()]
    return {"handle": product["handle"].strip(), "title": str(product.get("title") or ""),
            "product_type": str(product.get("product_type") or ""), "gift_card": product.get("gift_card") is True,
            "options": [str(o.get("name", "")) for o in product.get("options") or [] if isinstance(o, dict)],
            "colour": colours[0] if len(colours) == 1 else None, "images": images}


def is_gift_card(product: dict, words: list[str]) -> bool:
    """A gift card is no physical thing: no original is asked for and nothing is made of it."""
    named = {w.casefold() for w in words}
    return product["gift_card"] or product["product_type"].strip().casefold() in named \
        or any(o.strip().casefold() == "denominations" for o in product["options"])


def size_chart(image: dict) -> bool:
    return bool(CHART_NAME.search(image["name"]) or CHART_ALT.match(image["alt"]))


def pull(url: str | None, directory: str | None) -> list[dict]:
    if not (url or directory):
        raise Refusal("shop_bad_address", "give --url or --dir", ["asset pull shop --url <shop address>"])
    products = [reduce(p) for p in (from_folder(directory) if directory else from_address(url))]
    con = store.open_db()
    with con:
        con.execute("DELETE FROM shop_product")
        con.executemany("INSERT OR REPLACE INTO shop_product VALUES (?, ?)",
                        [(p["handle"], json.dumps(p, ensure_ascii=False)) for p in products])
    con.close()
    data = json.dumps(products, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return [{"path": "shop_product", "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}]


def rows(con) -> list[dict]:
    return [json.loads(r["doc"]) for r in con.execute("SELECT doc FROM shop_product ORDER BY handle")]
