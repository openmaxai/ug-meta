"""The contract files this pack takes and gives (protocol 3.5, 12.2): read, held to the protocol's schema, written once.

An unknown first line or version is refused. A file this pack gives goes to <hub>/exchange/<kind>/1/adcopy/<day>.json;
a second, different file of one day goes to adcopy-r02/ and on.

From adcopy-skill-pack@239cf9fe:scripts/_lib/hub_proposals.py (write only when something changed).
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import contract_check
import contract_rules
import ug_protocol

from .errors import Refused

PACK = "adcopy"
REQUEST = "adcopy.request/1"
PROPOSALS = "adcopy.proposals/1"
CHANNELS = "channels/1"
BATCH = "handoff.batch/1"
RESULTS = "ads.results/2"
CHECK = "adcopy.check/1"
FINDINGS = "adcopy.findings/1"
WRITES = "kb.writes/1"
AGREED = f"{PACK}.agreed"             # the partition of the texts the client agreed to, apart from the ones on offer
ACCEPTS = (CHECK, REQUEST, RESULTS, CHANNELS, BATCH)
PROVIDES = (FINDINGS, PROPOSALS, WRITES)


def schema(cid: str) -> dict:
    name, major = cid.split("/")
    return json.loads((ug_protocol.CONTRACTS / f"{name}-{major}.schema.json").read_text(encoding="utf-8"))


def parse(data: bytes, cid: str, name: str) -> dict:
    """The document of one contract file; a TSV file reads as {"rows": [{column: cell}]}, blank cells left out."""
    def refuse(why: str) -> Refused:
        return Refused("contract_invalid", f"{name} is not a {cid} file: {why}", [f"ask its writer for a file that passes {cid}"],
                       contract=cid, file=name)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise refuse("not UTF-8") from None
    shape = schema(cid)
    problems = contract_check.check_document(text, cid, shape)
    if problems:
        raise refuse(problems[0])
    body = text.split("\n", 1)[1]
    if shape.get("x-format") == "tsv":
        lines = [ln.split("\t") for ln in body.splitlines() if ln]
        doc = {"rows": [{k: v for k, v in zip(lines[0], row) if v} for row in lines[1:]]}
        # the schema cannot say the cross-row rules; the vocabulary rules of the others bind their writer, not this reader
        crossed = contract_rules.problems(cid, doc, read=True)
        if crossed:
            raise refuse(crossed[0])
        return doc
    return json.loads(body)


def render(cid: str, body: dict) -> bytes:
    text = f"# {cid}\n" + json.dumps(body, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    problems = contract_check.check_document(text, cid, schema(cid))
    if problems:
        raise AssertionError(f"this pack made a {cid} its own schema refuses: {problems[0]}")
    return text.encode("utf-8")


def _said(data: bytes, cid: str) -> dict:
    """What a document says, apart from when it was written."""
    doc = parse(data, cid, "the exchange file")
    doc.pop("produced_at", None)
    return doc


def _draft_of(path: Path, cid: str) -> str | None:
    try:
        return parse(path.read_bytes(), cid, "the exchange file").get("draft")
    except (OSError, Refused):
        return None


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _files(hub: Path, cid: str, partition: str) -> list[Path]:
    """This pack's files of one partition, the newest last."""
    name, major = cid.split("/")
    mine = re.compile(rf"{re.escape(partition)}(-r\d\d)?")
    return sorted((p for p in (hub / "exchange" / name / major).glob("*/*.json") if mine.fullmatch(p.parent.name)), key=lambda p: (p.stem, p.parent.name))


def newest(hub: Path, cid: str, partition: str) -> dict | None:
    files = _files(hub, cid, partition)
    return parse(files[-1].read_bytes(), cid, files[-1].name) if files else None


def exchange_write(hub: Path, cid: str, day: str, body: dict, draft: str | None = None, partition: str = PACK) -> tuple[Path, bytes, bool]:
    """(path, its bytes, written). Not written when the newest file of this pack already says the same; with `draft` (a
    findings file answers one draft) the newest file about that draft."""
    name, major = cid.split("/")
    root, files = hub / "exchange" / name / major, _files(hub, cid, partition)
    data = render(cid, body)
    if draft is not None:
        files = [p for p in files if _draft_of(p, cid) == draft]
    if files:
        try:
            last = files[-1].read_bytes()
            if _said(last, cid) == _said(data, cid):
                return files[-1], last, False
        except Refused:
            pass                                      # an unreadable newest file is simply superseded
    for n in range(1, 100):
        path = root / (partition if n == 1 else f"{partition}-r{n:02d}") / f"{day}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(path, "xb") as f:
                f.write(data)
            return path, data, True
        except FileExistsError:
            continue
    raise Refused("exchange_full", f"{day} already has 99 files in {root}", ["export again tomorrow"], day=day)
