"""`export handoff.originals/1`: per product the original photos a maker may use, from the shelf or from the shop, or why it is held.

  * Source: the shelf's photos when enough of them are usable, else the shop's when enough are, else the product is held.
  * A photo a person stopped (`record rights <sha256> not_cleared`) is nobody's original; the client's stop on a whole source
    (`record ad_use shelf|shop withdrawn`) withdraws every product that takes from it.
  * A size chart is not a photo of the product, and a gift card is no product to photograph.
  * What a creator handed in says so (voice creator, their id, never their name) and carries the reminder that their rights are
    unstated until a person says owned or licensed. A product held for want of photos still lists its videos as clips.
  * The ask for what is missing is one message per round, the most wanted products first (ads.demand/1); this capability contacts nobody.

From asset-skill-pack@3c0559c2:scripts/export_originals.py, scripts/_lib/originals_doc.py, originals_all.py, originals_ask.py,
originals_demand.py and item_core.py (the GTIN check).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import urllib.parse
from collections import Counter
from pathlib import Path, PurePosixPath

from assetlib import exchange, folder, needs, shelf, shop, store
from assetlib.core import PACK, Refusal, now, stamp

CONTRACT = "handoff.originals/1"
DEMAND = "ads.demand/1"
PLACE = "originals/style_photos"
PAYLOAD = "originals"
ORIGINS = ("shelf", "shop")


def gtin_ok(value: str) -> bool:
    """Digits, 8, 12, 13 or 14 long, with a correct GS1 check digit."""
    if not (value.isascii() and value.isdigit() and len(value) in (8, 12, 13, 14)):
        return False
    body, check = [int(c) for c in value[:-1]], int(value[-1])
    total = sum(d * (3 if (len(body) - i) % 2 == 1 else 1) for i, d in enumerate(body))
    return (10 - total % 10) % 10 == check


def item_map(note: str | None) -> tuple[dict[str, dict], list[str]]:
    """({item_id or handle: item}, warnings) of the shelf's items.json: {items: [{item_id, title?, refs: [{platform, kind, value}]}]}."""
    try:
        doc = json.loads(note or "{}")
    except ValueError as e:
        raise Refusal("items_invalid", f"items.json is not JSON: {e}") from e
    items = doc.get("items", []) if isinstance(doc, dict) else None
    if not isinstance(items, list):
        raise Refusal("items_invalid", 'items.json is not {"items": [{"item_id": ...}]}')
    out, warnings = {}, []
    for n, item in enumerate(items, 1):
        if not (isinstance(item, dict) and isinstance(item.get("item_id"), str) and item["item_id"].strip()):
            raise Refusal("items_invalid", f"items.json: item {n} has no item_id")
        refs = []
        for r in item.get("refs", []):
            if r.get("kind") == "gtin" and not gtin_ok(str(r.get("value", ""))):
                warnings.append(f"{item['item_id']}: {r.get('value')} is not a GTIN")
                continue
            if all(str(r.get(k, "")).strip() for k in ("platform", "kind", "value")):
                refs.append({k: str(r[k]) for k in ("platform", "kind", "value")})
        entry = {"item_id": item["item_id"], "title": item.get("title"), "refs": refs}
        out[item["item_id"]] = entry
        for r in refs:
            if r["kind"] == "handle":
                out[r["value"]] = entry
    return out, warnings


def _latest(history: list[dict]) -> str | None:
    """The word in force: a stop counts the moment it is written, anything that raises trust only once a person confirmed it."""
    if history and history[-1]["value"] in ("not_cleared", "withdrawn"):
        return history[-1]["value"]
    return next((r["value"] for r in reversed(history) if r["confirmed_by"]), None)


def collect(con, params: dict) -> dict:
    """{items [one per product, with its status], warnings, root} from what was pulled."""
    shelf_rows = folder.rows(con, shelf.SOURCE)
    notes = folder.notes(con, shelf.SOURCE)
    products = shop.rows(con)
    if not shelf_rows and not products:
        raise Refusal("originals_none", "neither a shelf nor a shop has been read",
                      ["asset pull shelf --dir <folder>", "asset pull shop --url <shop address>"])
    said = {sha: _latest(h) for sha, h in store.records(con, "rights").items()}
    stopped = {sha for sha, word in said.items() if word == "not_cleared"}
    cleared = {sha for sha, word in said.items() if word in ("owned", "licensed")}
    ad_use = {origin: _latest(h) for origin, h in store.records(con, "ad_use").items()}
    known, warnings = item_map(notes.get("items.json"))
    min_side, needed = params["photo_min_side_px"], params["photo_min_images"]

    def key(name: str) -> str:
        return known[name]["item_id"] if name in known else name

    found: dict[str, dict] = {}

    def slot(name: str) -> dict:
        return found.setdefault(key(name), {"handle": name, "title": None, "colour": None, "shelf": [], "shop": [], "clips": []})

    for r in shelf_rows:
        where = shelf.place(r["path"])
        if not where or where["what"] != "original" or r["sha256"] in stopped:
            continue
        entry = slot(where["product"])
        if shelf.kind_of(r["path"]) == "video":
            bucket = entry["clips"]
        elif r["width"] and min(r["width"], r["height"]) >= min_side:
            bucket = entry["shelf"]
        else:
            continue
        if r["sha256"] not in {x["sha256"] for x in bucket}:
            bucket.append({**r, "creator": where["creator"], "cleared": r["sha256"] in cleared})
    for p in products:
        if shop.is_gift_card(p, params["gift_card_product_types"]):
            found.pop(key(p["handle"]), None)
            continue
        entry = slot(p["handle"])
        entry.update(handle=p["handle"], title=p["title"] or None, colour=p["colour"])
        entry["shop"] = [i for i in p["images"] if not shop.size_chart(i) and i["width"] and i["height"]
                         and min(i["width"], i["height"]) >= min_side]
    items = []
    for name, entry in sorted(found.items()):
        origin = next((o for o in ORIGINS if len(entry[o]) >= needed), None)
        item = {"item": entry["handle"], "status": "ready", "originals": [], "rights": "cleared"}
        mapped = known.get(name)
        if mapped:
            item["item_id"] = mapped["item_id"]
            if mapped["refs"]:
                item["refs"] = mapped["refs"]
        title = (mapped or {}).get("title") or entry["title"]
        if title:
            item["title"] = title
        if entry["colour"]:
            item["variant"] = {"axis": "colour", "value": entry["colour"]}
        used = origin or ("shelf" if entry["shelf"] or entry["clips"] else "shop")
        if ad_use.get(used) == "withdrawn":
            item["rights"] = "withdrawn"
        elif ad_use.get(used) != "cleared" and params["rights_unconfirmed_originals"] == "block":
            item["rights"] = "unknown"
        if origin is None:
            item.update(status="held", held_code="photos_not_enough",
                        held_params={"usable": max(len(entry["shelf"]), len(entry["shop"])), "needed": needed})
        items.append({"doc": item, "origin": origin, "entry": entry})
    return {"items": items, "warnings": warnings, "root": notes.get("root")}


def _original(origin: str, position: int, r: dict) -> dict:
    if origin == "shop":
        suffix = PurePosixPath(urllib.parse.urlsplit(r["url"]).path).suffix.lower()
        suffix = suffix if re.fullmatch(r"\.[a-z0-9]{1,5}", suffix) else ".jpg"
        return {"id": f"shop:{r['id']}", "origin": "shop", "origin_ref": r["id"], "position": position, "width": r["width"],
                "height": r["height"], "bytes": r["bytes"], "sha256": r["sha256"],
                "locator": {"kind": "file", "value": f"{PAYLOAD}/{r['sha256']}{suffix}"}}
    out = {"id": f"shelf:{r['sha256'][:16]}", "origin": "shelf", "origin_ref": r["path"], "position": position, "bytes": r["bytes"],
           "sha256": r["sha256"], "locator": {"kind": "file", "value": f"{PAYLOAD}/{r['sha256']}{PurePosixPath(r['path']).suffix.lower()}"}}
    for key in ("width", "height", "duration_s"):
        if r[key] is not None:
            out[key] = r[key]
    if r["creator"]:
        out.update(origin_ref=shelf.public_path(r["path"], r["sha256"]), voice="creator", person_ref=shelf.person_ref(r["creator"]))
        if not r["cleared"]:
            out["rights_code"] = "kb_koc_rights_unstated"
    return out


def _fetched(entry: dict, warnings: list[dict], deadline: float) -> list[dict]:
    """The shop photos of a product that could be downloaded, each with the sha256 and size of its file and where it is kept;
    one that could not is a warning, and is no original."""
    got = []
    for r in entry["shop"]:
        try:
            path = shop.fetch_image(r["url"], deadline)
        except shop.NotFetched as e:
            warnings.append({"code": "shop_photo_not_fetched", "params": {"item": entry["handle"], "photo": r["id"], "url": r["url"], "why": str(e)}})
            continue
        got.append({**r, "file": path, "sha256": folder.sha256_of(path), "bytes": path.stat().st_size})
    return got


def build(params: dict) -> tuple[dict, list[tuple[dict, str]], str | None, list[dict]]:
    """(document, [(photo row, payload name)] to place beside it, the shelf's folder, warnings)."""
    con = store.open_db()
    try:
        got = collect(con, params)
    finally:
        con.close()
    items, payload, warnings = [], [], []
    deadline = shop.monotonic() + shop.DOWNLOAD_BUDGET_S
    for one in got["items"]:
        item, origin, entry = one["doc"], one["origin"], one["entry"]
        if origin == "shop" and item["rights"] == "withdrawn":
            origin = None                                  # the client took the shop's photos back: nothing is downloaded, and a held item lists none
            item.update(status="held", held_code="ad_use_withdrawn", held_params={"origin": "shop"})
        elif origin == "shop":
            entry["shop"] = _fetched(entry, warnings, deadline)
            if len(entry["shop"]) < params["photo_min_images"]:
                origin = None
                item.update(status="held", held_code="photos_not_enough",
                            held_params={"usable": len(entry["shop"]), "needed": params["photo_min_images"]})
        if origin:
            item["originals"] = [_original(origin, n, r) for n, r in enumerate(entry[origin], 1)]
            payload += [(r, o["locator"]["value"]) for r, o in zip(entry[origin], item["originals"])]
        if entry["clips"]:
            item["clips"] = [_original("shelf", n, r) for n, r in enumerate(entry["clips"], 1)]
            payload += [(r, o["locator"]["value"]) for r, o in zip(entry["clips"], item["clips"])]
        items.append(item)
    return {"contract": CONTRACT, "producer": PACK, "produced_at": stamp(), "items": items}, payload, got["root"], warnings


def export(params: dict, out: str | None = None) -> dict:
    """The document, and beside it the bytes of the shelf's originals, so a maker reads them without reaching the shelf."""
    doc, payload, root, warnings = build(params)
    written = exchange.write(CONTRACT, doc, out)
    base = Path(written["path"]).parent
    for row, name in payload:
        target = base / name
        if target.exists():
            continue
        if "file" in row:                                     # a shop photo: its bytes were downloaded and measured just now
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(row["file"], target)
            continue
        source = Path(root or "") / row["path"]
        if not (root and source.is_file() and folder.sha256_of(source) == row["sha256"]):
            raise Refusal("shelf_changed", f"{row['path']} is not the file that was read", ["asset pull shelf --dir <folder>"])
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(source, target)
        except OSError:
            shutil.copyfile(source, target)
    return {**written, "warnings": warnings} if warnings else written


def import_demand(path: str) -> dict:
    """What the ad desk asked for: it orders which missing originals are asked for first."""
    doc, file = exchange.read(path, DEMAND)
    ids = [r["request_id"] for r in doc["requests"]]
    if len(ids) != len(set(ids)):
        raise Refusal("demand_invalid", f"{path}: a request_id appears twice", file=path)
    con = store.open_db()
    with con:
        store.keep_import(con, DEMAND, file["sha256"], doc)
    con.close()
    return file


def asks(params: dict) -> dict:
    """The products held for want of photos that have no finished creative, and this round's one message: the most wanted first."""
    con = store.open_db()
    try:
        got = collect(con, params)
        wanted: Counter = Counter()
        for doc in store.latest_imports(con, DEMAND):
            for r in doc["requests"]:
                if r.get("product"):
                    wanted[r["product"]] += r["count"]
        asked = store.records(con, "ask")
        made = {w["product"] for r in folder.rows(con, shelf.SOURCE) if (w := shelf.place(r["path"])) and w["what"] == "creative"}
    finally:
        con.close()
    rows = []
    for one in got["items"]:
        item = one["doc"]
        names = {item["item"], item.get("item_id", item["item"])}
        asked_as = names | {r["value"] for r in item.get("refs", [])}          # the ad desk may name a product by any of its references
        if item["status"] != "held" or item["rights"] == "withdrawn" or names & made:
            continue
        entity = f"{PLACE}:{item.get('item_id', item['item'])}"
        state, rounds = needs.ask_state(asked.get(entity, []), params["need_ask_wait_days"], now().date())
        rows.append({"item": item.get("item_id", item["item"]), "title": item.get("title", item["item"]), "entity": entity,
                     "requested": sum(wanted[n] for n in asked_as), "lacks": item["held_params"]["needed"] - item["held_params"]["usable"],
                     "state": state, "round": rounds})
    rows.sort(key=lambda r: (-r["requested"], r["item"]))
    send = [r for r in rows if r["state"] in ("to_ask", "due")][:params["originals_round_size"]]
    side = params["photo_min_side_px"]
    text_zh = "缺原图，商品还上不了广告。请补：\n" + "\n".join(f"- {r['title']}：还差 {r['lacks']} 张" for r in send) + f"\n每张短边不少于 {side} 像素。"
    text_en = "These products cannot be advertised for want of photos. Please send:\n" \
        + "\n".join(f"- {r['title']}: {r['lacks']} more" for r in send) + f"\nEach at least {side} px on the shorter side."
    return {"blocked": rows, "send": [r["entity"] for r in send], "text_zh": text_zh if send else "", "text_en": text_en if send else "",
            "warnings": got["warnings"]}
