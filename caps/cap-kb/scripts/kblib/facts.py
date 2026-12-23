"""client.facts/1, received: what a person confirmed about what the client sells, handed back by a role. Only the keys this pack reads
are used (line.offering, exclusion.offering, offering.lines, offering.excluded); the rest of a document is kept and ignored."""

from __future__ import annotations

from datetime import datetime

from kblib import exchange, store

CONTRACT = "client.facts/1"
LINE, EXCLUSION, WHOLE, NONE_LEFT_OUT = "line.offering", "exclusion.offering", "offering.lines", "offering.excluded"
KEYS = (LINE, EXCLUSION, WHOLE, NONE_LEFT_OUT)


def import_facts(path: str) -> dict:
    doc, file = exchange.read(path, CONTRACT)
    con = store.open_db()
    try:
        with con:
            store.keep_import(con, CONTRACT, file["sha256"], doc)
    finally:
        con.close()
    return file


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def in_force(documents: list[dict]) -> tuple[dict, int]:
    """({(key, entity): entry}, how many entries of these keys are for one market only and so are not read: offering/1 has no market).
    The newest document of each producer is that role's whole word; across roles the later confirmed_at wins, a person over an agent
    at the same moment (the contract's x-rules)."""
    newest: dict[str, dict] = {}
    for doc in documents:
        held = newest.get(doc["producer"])
        if held is None or _time(doc["produced_at"]) >= _time(held["produced_at"]):
            newest[doc["producer"]] = doc
    out: dict = {}
    by_market = 0
    for producer, doc in sorted(newest.items()):
        for entry in doc["entries"]:
            if entry["key"] not in KEYS:
                continue
            if entry.get("market"):
                by_market += 1
                continue
            slot = (entry["key"], entry.get("entity"))
            rank = (_time(entry["confirmed_at"]), entry["confirmed_by"]["kind"] == "person")
            if slot not in out or rank > out[slot]["rank"]:
                out[slot] = {**entry, "producer": producer, "rank": rank}
    return out, by_market
