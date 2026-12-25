"""source.reads/1, handed out: what the agent read in the files about a product, each value with where it stands.

Reading the files is the agent's craft (SKILL.md). This module checks a record against the contract, keeps it and hands it out as it was
written: nothing is translated, converted or corrected. A record of a request replaces the earlier one of that request whole. A record is
kept as a draft of kind `reads` (appended, the last one of a request stands), so the database needs no new table.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from kblib import exchange, store
from kblib.core import PACK, Refusal, contract_check, stamp

CONTRACT = "source.reads/1"
KIND = "reads"
PLAIN_KEY = re.compile(r"[a-z0-9_]{1,64}")


def partition(request: str) -> str:
    """The partition key of a request (protocol 3.5): the id itself when it is lower-case letters, digits and underscores only, else the
    first 12 hex digits of its sha256, so two ids never share a folder (as image.edit_result/1 does with an order id)."""
    return request if PLAIN_KEY.fullmatch(request) else hashlib.sha256(request.encode("utf-8")).hexdigest()[:12]


def _request(request: str) -> str:
    if not request.strip():
        raise Refusal("usage", "the request id is empty", ["kb --help"])
    return request


def problems(reads) -> list[str]:
    """Why the array cannot be kept: [] when every entry is one read of the contract."""
    if not isinstance(reads, list):
        return ["the file is not a JSON array with one object for each value read"]
    schema = exchange.schema(CONTRACT)
    item = schema["properties"]["reads"]["items"]
    out = []
    for n, read in enumerate(reads):
        who = f"reads[{n}]"
        out += contract_check.validate(read, item, schema, who)
        if not isinstance(read, dict):
            continue
        out += [f"{who}: {k!r} is not a field of a read" for k in sorted(set(read) - set(item["properties"]))]
        out += [f"{who}: {k} is blank (a value that could not be read is left out whole)"
                for k, v in read.items() if isinstance(v, str) and v and not v.strip()]
    return out


def record(request: str, path: str, source: str | None = None) -> int:
    """Keep the file's reads for the request, all of them or none. Returns how many."""
    _request(request)
    try:
        reads = json.loads(Path(path).read_text("utf-8-sig"))
    except (OSError, ValueError) as e:
        raise Refusal("file_unreadable", f"{path}: {e}", file=path) from e
    found = problems(reads)
    if found:
        raise Refusal("record_invalid", f"reads {request}: {found[0]}", entity=request, problems=found[:10])
    con = store.open_db()
    try:
        with con:
            store.add_draft(con, KIND, request, reads, (source or "").strip() or str(Path(path).resolve()))
    finally:
        con.close()
    return len(reads)


def export(request: str, out: str | None = None) -> tuple[dict, dict]:
    """(file facts, report) of the request's reads. Nothing unchecked reaches the disk."""
    _request(request)
    con = store.open_db()
    try:
        held = store.drafts(con, KIND).get(request)
    finally:
        con.close()
    if held is None:
        raise Refusal("reads_none", f"nothing is recorded for the request {request}", [f"kb record reads {request} <file.json>"],
                      request=request)
    doc = {"producer": PACK, "produced_at": stamp(), "request": request, "reads": held["value"]}
    found = exchange.problems(CONTRACT, doc)
    if found:
        raise Refusal("reads_rules_broken", f"the reads break the rules of {CONTRACT}: {'; '.join(found[:8])}", problems=found[:8])
    return exchange.write(CONTRACT, doc, out, partition(request)), {"request": request, "reads": len(doc["reads"])}
