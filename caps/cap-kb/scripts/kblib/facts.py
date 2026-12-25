"""client.facts/1: what a person confirmed about one client, in and out (protocol 12.15 and the contract's x-rules).

In: each role's own files in the hub's exchange folder (protocol 3.5) and the ones handed over with `import`. Out: the merged
document of all roles, `producer: kb`, for any role to read before it asks the client. kb confirms nothing and never takes in its
own document. offering/1 reads the same merged entries, only the keys about what the client sells.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from kblib import exchange, store
from kblib.core import PACK, Refusal, in_turn, stamp

CONTRACT = "client.facts/1"
LINE, EXCLUSION, WHOLE, NONE_LEFT_OUT = "line.offering", "exclusion.offering", "offering.lines", "offering.excluded"
KEYS = (LINE, EXCLUSION, WHOLE, NONE_LEFT_OUT)
ENTRY_FIELDS = ("key", "kind", "entity", "market", "value", "confirmed_by", "confirmed_at", "basis")


def _broken(doc: dict) -> str | None:
    """What the schema lets through and would stop the merge: a day or an hour that does not exist, a number that is no JSON,
    half a character. None when the document can be used."""
    try:
        for value in (doc["produced_at"], *(entry["confirmed_at"] for entry in doc["entries"])):
            _time(value)
        json.dumps(doc, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except ValueError as e:
        return str(e).encode("utf-8", "backslashreplace").decode("utf-8")
    return None


def _read(path: str) -> tuple[dict, dict]:
    doc, file = exchange.read(path, CONTRACT)
    problem = _broken(doc)
    if problem:
        raise Refusal("contract_invalid", f"{path} is not {CONTRACT}: {problem}", file=path, contract=CONTRACT, problems=[problem])
    return doc, file


def import_facts(path: str) -> tuple[dict, list[dict]]:
    """(file facts, gaps). The hand back is kept first: a merged file that cannot be written now is written by the hourly task."""
    doc, file = _read(path)
    if doc["producer"] == PACK:
        raise Refusal("own_document", f"{path} is the merged document kb wrote: it is not taken back in", file=path)
    con = store.open_db()
    try:
        with con:
            store.keep_import(con, CONTRACT, file["sha256"], doc)
    finally:
        con.close()
    if not os.environ.get("UG_HUB_DIR"):
        return file, []
    try:
        export()
    except (Refusal, OSError) as e:
        return file, [{"code": "merged_not_written", "message": f"the hand back is kept, the merged file is not written yet: {e}"}]
    return file, []


def _exchange_documents(gaps: list) -> list[dict]:
    """The newest readable file of each role's folder in the hub (protocol 3.5: <producer>[-rNN]/<day>.json)."""
    hub = os.environ.get("UG_HUB_DIR")
    if not hub:
        return []
    folders: dict[str, list[Path]] = {}
    for path in (Path(hub).expanduser() / "exchange" / "client.facts" / "1").glob("*/*.json"):
        producer = re.sub(r"-r\d\d$", "", path.parent.name)
        if producer != PACK:
            folders.setdefault(producer, []).append(path)
    out = []
    for producer, paths in sorted(folders.items()):
        for path in sorted(paths, key=lambda p: (p.stem, p.parent.name), reverse=True):
            try:
                out.append(_read(str(path))[0])
                break
            except Refusal as e:
                gaps.append({"code": "document_unusable", "message": e.error, "file": str(path)})
    return out


def documents() -> tuple[list[dict], list[dict]]:
    """(every document a role's word may be in, the gaps: what could not be read)."""
    con = store.open_db()
    try:
        kept = store.imports(con, CONTRACT)
    finally:
        con.close()
    gaps: list[dict] = []
    held = []
    for doc in kept:                        # kept under an earlier schema: a value's shape may have changed since (a draft contract)
        broken = _broken(doc)
        found = [broken] if broken else exchange.problems(CONTRACT, doc)
        if found:
            gaps.append({"code": "document_unusable", "message": f"a file {doc['producer']} handed over is not used: {found[0]}"})
        else:
            held.append(doc)
    return held + _exchange_documents(gaps), gaps


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def merged(docs: list[dict]) -> dict:
    """{(key, entity, market): entry with its producer}. The newest document of each producer is that role's whole word; across
    roles the later confirmed_at wins, a person over an agent at the same moment (the contract's x-rules)."""
    newest: dict[str, dict] = {}
    for doc in docs:
        held = newest.get(doc["producer"])
        if doc["producer"] != PACK and (held is None or _time(doc["produced_at"]) >= _time(held["produced_at"])):
            newest[doc["producer"]] = doc
    out: dict = {}
    ranks: dict = {}
    for producer, doc in sorted(newest.items()):
        for entry in doc["entries"]:
            slot = (entry["key"], entry.get("entity"), entry.get("market"))
            rank = (_time(entry["confirmed_at"]), entry["confirmed_by"]["kind"] == "person")
            if slot not in out or rank > ranks[slot]:
                out[slot], ranks[slot] = {**entry, "producer": producer}, rank
    return out


def in_force(docs: list[dict]) -> tuple[dict, int]:
    """({(key, entity): entry} of the keys about what the client sells, how many are for one market only and so are not read:
    offering/1 has no market)."""
    out, by_market = {}, 0
    for (key, entity, market), entry in merged(docs).items():
        if key not in KEYS:
            continue
        if market:
            by_market += 1
        else:
            out[(key, entity)] = entry
    return out, by_market


def export(out: str | None = None) -> tuple[dict, dict]:
    """(file facts, report): the merged document. Only keys the contract registers are carried, and only the fields it names.
    Read and written in one turn: a slower writer never puts an older state over a newer one."""
    with in_turn("facts.lock"):
        return _export(out)


def _export(out: str | None) -> tuple[dict, dict]:
    docs, gaps = documents()
    registered = set(exchange.schema(CONTRACT)["x-vocabulary"]["key"])
    entries, left, producers = [], set(), set()
    for slot, entry in sorted(merged(docs).items(), key=lambda item: tuple(part or "" for part in item[0])):
        if entry["key"] not in registered:
            left.add(entry["key"])
            continue
        kept = {k: entry[k] for k in ENTRY_FIELDS if k in entry}
        kept["confirmed_by"] = {k: entry["confirmed_by"][k] for k in ("kind", "name")}
        entries.append(kept)
        producers.add(entry["producer"])
    if left:
        gaps.append({"code": "keys_unregistered", "message": f"keys the contract does not register are not carried: {', '.join(sorted(left))}",
                     "keys": sorted(left)})
    doc = {"contract": CONTRACT, "producer": PACK, "produced_at": stamp(), "entries": entries}
    found = exchange.problems(CONTRACT, doc)
    if found:
        raise Refusal("facts_rules_broken", f"the merged facts break the rules of {CONTRACT}: {'; '.join(found[:8])}", problems=found[:8])
    return exchange.write(CONTRACT, doc, out), {"entries": len(entries), "producers": sorted(producers), "gaps": gaps}
