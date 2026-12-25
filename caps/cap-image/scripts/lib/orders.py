"""The contract files of pictures made on order: `import image.edit_order/1` and `import spend.grant/1` keep what a role wrote;
`export image.edit_result/1` draws what one order asks (scripts/lib/draw.py) and writes the answer with the new files beside it; a job that
edits a picture is refused, the image-edit capability does those;
`export spend.quote/1` writes what each provider callable here costs and what the open orders would."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from lib import contracts, db, draw, frames, providers as catalog
from lib.demand import when
from lib.errors import Refused

ORDER, RESULT, GRANT, QUOTE = "image.edit_order/1", "image.edit_result/1", "spend.grant/1", "spend.quote/1"
PRODUCER = "image"
DRAWING = ("portrait", "still")                  # the other jobs of image.edit_order/1 edit a picture


def _beside(folder: Path, wanted: set[str]) -> dict[str, bytes]:
    """The files in `folder` that are among `wanted` by sha256."""
    found = {}
    for path in folder.iterdir() if wanted else ():
        if path.is_file():
            data = path.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            if sha in wanted:
                found[sha] = data
    return found


def take_order(path: Path, given: list[Path] | None = None) -> dict:
    """Keeps the order and the reference pictures it names by sha256, found beside it or named with --picture."""
    body, sha = contracts.read(path, ORDER)
    wanted = {r for item in body["items"] for r in item.get("references") or []}
    found = _beside(path.parent, wanted)
    for p in given or []:
        try:
            data = p.read_bytes()
        except OSError as e:
            raise Refused("file_unreadable", f"{p} cannot be read: {e}", file=str(p)) from None
        found[hashlib.sha256(data).hexdigest()] = data
    for data in found.values():
        draw.keep(data)
    producer, order = body["producer"], body["order"]
    with db.session() as con:
        held = con.execute("SELECT produced_at FROM orders WHERE producer = ? AND order_id = ?", (producer, order)).fetchone()
        stale = held is not None and when(held["produced_at"]) > when(body["produced_at"])
        if not stale:
            con.execute("INSERT OR REPLACE INTO orders VALUES (?,?,?,?)",
                        (producer, order, body["produced_at"], json.dumps(body, ensure_ascii=False)))
    return {"file": {"path": str(path), "sha256": sha}, "order": order, "items": len(body["items"]), "stale": stale,
            "references_missing": sorted(r for r in wanted if draw.kept(r) is None)}


def take_grant(path: Path, producer: str | None = None) -> dict:
    """Keeps a role's newest grants. The document does not name its writer: it is the exchange folder's, or --from."""
    body, sha = contracts.read(path, GRANT)
    folder = path.resolve().parent
    if producer is None and folder.parent.parent.name == "spend.grant":
        producer = re.sub(r"-r\d\d$", "", folder.name).split(".")[0]
    if not producer:
        raise Refused("producer_unknown", "name the role that wrote the grants: --from ROLE", ["--from video-creative"])
    with db.session() as con:
        held = con.execute("SELECT issued_at FROM grant_documents WHERE producer = ?", (producer,)).fetchone()
        stale = held is not None and when(held["issued_at"]) > when(body["issued_at"])
        if not stale:
            con.execute("INSERT OR REPLACE INTO grant_documents VALUES (?,?,?)", (producer, body["issued_at"], json.dumps(body)))
    draw.known_grants(producer)                       # remembers each id's content from the first time it is seen
    return {"file": {"path": str(path), "sha256": sha}, "from": producer, "grants": len(body["grants"]), "stale": stale}


def _unchecked(providers: list[dict]) -> list[dict]:
    """What is offered at which price, whenever the price was read."""
    return [{k: v for k, v in p.items() if k != "checked_at"} for p in providers]


def _said(body: dict) -> dict:
    """A document without the times it was made at: two that say the same are one."""
    return {**body, "produced_at": None, **({"providers": _unchecked(body["providers"])} if "providers" in body else {})}


def _folder(base: Path, body: dict, cid: str, day: str) -> tuple[Path, bool]:
    """(the folder to write `day`.json into, whether the day's newest document says that already): a document is written once, so a
    different one of the same day goes into the next -rNN folder (protocol 3.5)."""
    folders = [base, *(base.with_name(f"{base.name}-r{n:02d}") for n in range(2, 100))]
    there = [f for f in folders if (f / f"{day}.json").exists()]
    if there and _said(contracts.read(there[-1] / f"{day}.json", cid)[0]) == _said(body):
        return there[-1], True
    if len(there) == len(folders):
        raise Refused("exchange_full", f"{base} holds 99 documents of {day}", dir=str(base))
    return folders[len(there)], False


def _write(base: Path, body: dict, cid: str, files: dict[str, str]) -> dict:
    """The document and the files beside it, {name: sha256 of a held picture}; the document last."""
    folder, there = _folder(base, body, cid, body["produced_at"][:10])
    path = folder / f"{body['produced_at'][:10]}.json"
    if not there:
        for name, sha in files.items():
            data = draw.kept(sha).read_bytes()
            if not (folder / name).is_file() or (folder / name).read_bytes() != data:       # written once
                contracts.put(folder / name, data)
        contracts.put(path, contracts.render(cid, body))
    data = path.read_bytes()
    return {"files": [{"path": str(path), "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "written": not there}]}


def _hub(hub: Path | None) -> Path:
    raw = hub or os.environ.get("UG_HUB_DIR", "").strip()
    if not raw:
        raise Refused("no_destination", "name the exchange: --hub DIR or UG_HUB_DIR")
    return Path(raw)


def _held(order: str, producer: str | None) -> dict:
    with db.session() as con:
        rows = [r for r in con.execute("SELECT producer, doc FROM orders WHERE order_id = ?", (order,))
                if producer in (None, r["producer"])]
    if len(rows) != 1:
        raise Refused("order_unknown" if not rows else "order_ambiguous",
                      f"no imported order {order}" if not rows else f"several roles have an order {order}: --from ROLE",
                      [f"python3 scripts/image.py import {ORDER} FILE"], order=order)
    return json.loads(rows[0]["doc"])


def _not_here(item: dict) -> dict:
    return {"item": item["item"], "state": "refused", "code": "job_not_done_here",
            "why": f"{item['job']} edits a picture; this capability only draws new ones, order it from the image-edit capability"}


def export_result(order: str, *, hub: Path | None = None, producer: str | None = None, providers: dict | None = None,
                  look=draw.measure) -> dict:
    """Draws what the order asks, paying only what its grants cover, and answers. Run again it pays nothing twice."""
    root = _hub(hub)
    doc = _held(order, producer)
    drawing = [i for i in doc["items"] if i["job"] in DRAWING]
    drawn = iter(draw.draw({**doc, "items": drawing}, providers=providers, look=look) if drawing else [])
    results = [next(drawn) if i["job"] in DRAWING else _not_here(i) for i in doc["items"]]
    files = {}
    for r in results:
        if "file" in r:
            ext = "jpg" if draw.kept(r["file"]).read_bytes().startswith(b"\xff\xd8") else "png"
            r["name"] = f"{r['file'][:16]}.{ext}"
            files[r["name"]] = r["file"]
    body = {"producer": PRODUCER, "produced_at": draw.now(), "order": order, "results": results}
    spend = draw.spend_of(doc["producer"], order)
    if drawing or spend:                                       # image.edit_result/1: a result with a drawing job carries it
        body["spend"] = spend
    # one document answers one order, in a folder of its own: the order id when it can be a folder key, else its digest
    key = order if re.fullmatch(r"[a-z0-9_]+", order) else hashlib.sha256(order.encode()).hexdigest()[:12]
    out = _write(root / "exchange" / "image.edit_result" / "1" / f"{PRODUCER}.{key}", body, RESULT, files)
    return {**out, "order": order, "results": results, "spend": spend}


def export_quote(*, hub: Path | None = None, providers: dict | None = None) -> dict:
    """The providers whose key is set, each with its price when one is confirmed, and what the pictures still to be drawn
    would cost. A picture already paid for, a real person's own photo and a refused item cost nothing. No quote is written while
    the video gateway of this install cannot say its price."""
    root = _hub(hub)
    catalogue = catalog.CATALOG if providers is None else providers
    callable_ = {k: p for k, p in catalogue.items() if os.environ.get(p.key_env, "").strip()}
    if providers is None:
        callable_ |= frames.offered()
    public = [p.public() for p in callable_.values()]
    units: dict = {}
    with db.session() as con:
        docs = [json.loads(r["doc"]) for r in con.execute("SELECT doc FROM orders ORDER BY producer, order_id")]
    for doc in docs:
        for item, row in zip(doc["items"], draw.plan_of(doc, catalogue)):
            provider = callable_.get(item.get("provider"))
            if row["action"] != "generate" or provider is None or "unit_amount" not in provider.public():
                continue                                    # no confirmed price: the role counts it as unconfirmed
            with db.session() as con:
                if draw.paid(con, draw.key_of(doc["producer"], doc["order"], row["item"], row["take"])) is not None:
                    continue
            at = (doc["order"], item["request"]["request_id"], provider.id)
            units[at] = units.get(at, 0) + 1
    estimates = [{"order": o, "request_id": r, "provider": p, "units": n, "currency": callable_[p].currency,
                  "amount": round(n * callable_[p].unit_amount, 6)} for (o, r, p), n in units.items()]
    number = "q-" + hashlib.sha256(json.dumps(_unchecked(public), sort_keys=True).encode()).hexdigest()[:12]
    body = {"contract": QUOTE, "producer": PRODUCER, "produced_at": draw.now(), "quote": number, "providers": public,
            "estimates": estimates}
    out = _write(root / "exchange" / "spend.quote" / "1" / PRODUCER, body, QUOTE, {})
    return {**out, "quote": number, "providers": len(public), "estimates": estimates}
