"""The contract files of editing on order: `import image.edit_order/1` keeps what a role wrote, `export image.edit_result/1` does one
order's jobs (lib/edit.py) and writes the answer with the new files beside it."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path

from lib import contracts, data, edit
from lib.errors import Refused

ORDER, RESULT = "image.edit_order/1", "image.edit_result/1"
PRODUCER = "image"                                  # the writer the contract names; its folder is image.<key>


def _beside(folder: Path, wanted: set[str]) -> dict[str, bytes]:
    """The files in `folder` that are among `wanted` by sha256."""
    found = {}
    for path in folder.iterdir() if wanted else ():
        if path.is_file():
            blob = path.read_bytes()
            sha = hashlib.sha256(blob).hexdigest()
            if sha in wanted:
                found[sha] = blob
    return found


def take_order(path: Path, given: list[Path] | None = None) -> dict:
    """Keeps the order and the source files it names by sha256, found beside it or named with --picture."""
    body, sha = contracts.read(path, ORDER)
    sources = {i["source"]["file"] for i in body["items"] if "source" in i and edit.SHA.fullmatch(i["source"]["file"])}
    found = _beside(path.parent, sources)
    for p in given or []:
        try:
            blob = p.read_bytes()
        except OSError as e:
            raise Refused("file_unreadable", f"{p} cannot be read: {e}", file=str(p)) from None
        found[hashlib.sha256(blob).hexdigest()] = blob
    for blob in found.values():
        edit.keep(blob)
    producer, order = body["producer"], body["order"]
    held = data.data_dir() / "orders" / (hashlib.sha256(f"{producer}\0{order}".encode()).hexdigest()[:24] + ".json")
    stale = held.is_file() and (dt.datetime.fromisoformat(json.loads(held.read_text("utf-8"))["produced_at"])
                                > dt.datetime.fromisoformat(body["produced_at"]))
    if not stale:
        contracts.put(held, json.dumps(body, ensure_ascii=False).encode("utf-8"))
    return {"file": {"path": str(path), "sha256": sha}, "order": order, "items": len(body["items"]), "stale": stale,
            "sources_missing": sorted(r for r in sources if edit.kept(r) is None)}


def _said(body: dict) -> dict:
    """A document without the time it was made at: two that say the same are one."""
    return {**body, "produced_at": None}


def _folder(base: Path, body: dict, day: str) -> tuple[Path, bool]:
    """(the folder to write `day`.json into, whether the day's newest document says that already): a document is written once, so a
    different one of the same day goes into the next -rNN folder (protocol 3.5)."""
    folders = [base, *(base.with_name(f"{base.name}-r{n:02d}") for n in range(2, 100))]
    there = [f for f in folders if (f / f"{day}.json").exists()]
    if there and _said(contracts.read(there[-1] / f"{day}.json", RESULT)[0]) == _said(body):
        return there[-1], True
    if len(there) == len(folders):
        raise Refused("exchange_full", f"{base} holds 99 documents of {day}", dir=str(base))
    return folders[len(there)], False


def _held(order: str, producer: str | None) -> dict:
    docs = [json.loads(p.read_text("utf-8")) for p in sorted((data.data_dir() / "orders").glob("*.json"))]
    rows = [d for d in docs if d["order"] == order and producer in (None, d["producer"])]
    if len(rows) != 1:
        raise Refused("order_unknown" if not rows else "order_ambiguous",
                      f"no imported order {order}" if not rows else f"several roles have an order {order}: --from ROLE",
                      [f"openmax-image-edit import {ORDER} FILE"], order=order)
    return rows[0]


def export_result(order: str, *, hub: Path | None = None, producer: str | None = None) -> dict:
    """Does what the order asks and answers. Run again it writes nothing new."""
    raw = hub or os.environ.get("UG_HUB_DIR", "").strip()
    if not raw:
        raise Refused("no_destination", "name the exchange: --hub DIR or UG_HUB_DIR")
    root, doc = Path(raw), _held(order, producer)
    results, files = edit.run(doc["items"], root), {}
    for item, r in zip(doc["items"], results):
        if "file" in r and item["job"] != "print_resolution_check":        # that one makes no picture: `file` is the source
            ext = "jpg" if edit.kept(r["file"]).read_bytes().startswith(b"\xff\xd8") else "png"
            r["name"] = f"{r['file'][:16]}.{ext}"
            files[r["name"]] = r["file"]
    body = {"producer": PRODUCER, "produced_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "order": order,
            "results": results}
    # one document answers one order, in a folder of its own: the order id when it can be a folder key, else its digest
    key = order if re.fullmatch(r"[a-z0-9_]+", order) else hashlib.sha256(order.encode()).hexdigest()[:12]
    folder, there = _folder(root / "exchange" / "image.edit_result" / "1" / f"{PRODUCER}.{key}", body, body["produced_at"][:10])
    path = folder / f"{body['produced_at'][:10]}.json"
    if not there:
        for name, sha in files.items():
            blob = edit.kept(sha).read_bytes()
            if not (folder / name).is_file() or (folder / name).read_bytes() != blob:       # written once
                contracts.put(folder / name, blob)
        contracts.put(path, contracts.render(RESULT, body))
    blob = path.read_bytes()
    return {"files": [{"path": str(path), "sha256": hashlib.sha256(blob).hexdigest(), "bytes": len(blob), "written": not there}],
            "order": order, "results": results}
