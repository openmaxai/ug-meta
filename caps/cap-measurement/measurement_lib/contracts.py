"""The contract files this pack takes and gives (protocol 3.5, 12.2): read, held to the protocol package's schema, written once.

customer.value/1 goes to <hub>/exchange/customer.value/1/measurement/<as_of>.json, unit.economics/1 and tracking.orders_check/1 to the same
place under their own names, by the day they were written; a second, different document of one day goes to measurement-r02/ and on.

Ported from measurement-skill-pack@8a69fb0:scripts/import_meas.py (what a shop.cohorts/1 file is refused for).
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import ug_protocol

import contract_check
import contract_rules

from .errors import Refused

PACK = "measurement"
COHORTS = "shop.cohorts/1"
VALUE = "customer.value/1"
CATALOG = "catalog/1"
COSTS = "shop.costs/1"
INPUTS = "unit.inputs/1"
ECONOMICS = "unit.economics/1"
PURCHASES = "tracking.purchases/1"
ORDERS = "shop.orders/1"
ORDERS_CHECK = "tracking.orders_check/1"


def schema(cid: str) -> dict:
    name, major = cid.split("/")
    return json.loads((ug_protocol.CONTRACTS / f"{name}-{major}.schema.json").read_text(encoding="utf-8"))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def cohorts(data: bytes, name: str) -> dict:
    """The document of a shop.cohorts/1 file. The contract's mark transition: a first line `# shop.cohorts/1` is dropped, a
    file without it is read whole; either way `contract` must say shop.cohorts/1."""
    def refuse(why: str) -> Refused:
        return Refused("contract_invalid", f"{name} is not a {COHORTS} file: {why}",
                       ["ask shopify for a new `export shop.cohorts/1`"], contract=COHORTS, file=name)
    try:
        text = data.decode("utf-8-sig")
        first, _, rest = text.partition("\n")
        doc = json.loads(rest if first.rstrip("\r") == f"# {COHORTS}" else text)
    except ValueError as e:
        raise refuse(f"not a UTF-8 JSON document ({e})") from None
    shape = schema(COHORTS)
    problems = contract_check.validate(doc, shape, shape)
    if problems:
        raise refuse(problems[0])
    for field, keys in (("cohorts", ("market", "month")), ("days", ("day", "market"))):
        seen = set()
        for row in doc[field]:
            key = tuple(row[k] for k in keys)
            if key in seen:
                raise refuse(f"{field} holds {' / '.join(key)} twice")
            seen.add(key)
    if any(not days.isdigit() for row in doc["cohorts"] for days in row["horizons"]):
        raise refuse("a horizon key is not a number of days")
    if not doc["cohorts"]:
        raise refuse("it holds no cohort row")
    return doc


def request(data: bytes, name: str, cid: str, gives: str) -> dict:
    """The document of a request file, a `cid` the caller asks `gives` with (its first line names it); refused whole when any part of it
    does not fit."""
    def refuse(why: str) -> Refused:
        return Refused("contract_invalid", f"{name} is not a {cid} file: {why}",
                       [f"correct the file and run `export {gives} --inputs FILE` again"], contract=cid, file=name)

    def not_a_number(word: str):
        raise ValueError(f"{word} is not a number")

    try:
        text = data.decode("utf-8-sig")
        problems = contract_check.check_document(text, cid, schema(cid))
        if problems:
            raise refuse(problems[0])
        doc = json.loads(text.partition("\n")[2], parse_constant=not_a_number)
    except ValueError as e:
        raise refuse(f"not a UTF-8 JSON document ({e})") from None
    if cid == INPUTS:
        ids = [item["id"] for item in doc["items"]]
        if len(set(ids)) < len(ids):
            raise refuse(f"items holds the id {next(i for i in ids if ids.count(i) > 1)} twice")
    elif problems := contract_rules.problems(cid, doc, read=True):
        raise refuse(problems[0])
    return doc


def render(cid: str, body: dict) -> bytes:
    text = f"# {cid}\n" + json.dumps(body, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    problems = contract_check.check_document(text, cid, schema(cid))
    if problems:
        raise AssertionError(f"this pack made a {cid} its own schema refuses: {problems[0]}")
    return text.encode("utf-8")


def _said(data: bytes) -> dict:
    """What a document says, apart from when it was written."""
    doc = json.loads(data.decode("utf-8").split("\n", 1)[1])
    doc.pop("produced_at", None)
    return doc


def write_once(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "xb") as f:
            f.write(data)
    except FileExistsError:
        raise Refused("file_exists", f"{path} exists: a contract file is written once", ["give another --out"],
                      file=str(path)) from None


def latest_cohorts(hub: Path) -> tuple[Path, bytes, dict, list[str]]:
    """(path, bytes, document, the unreadable newer files) of the newest shop.cohorts/1 in the exchange that this pack takes
    (protocol 3.5: by day, then folder; an unreadable one falls back to the next). `shop` is the old pack's folder."""
    root = hub / "exchange" / "shop.cohorts" / "1"
    folders = re.compile(r"(shopify|shop)(-r\d\d)?")
    found = sorted((p for p in root.glob("*/????-??-??.json") if folders.fullmatch(p.parent.name)),
                   key=lambda p: (p.stem, p.parent.name), reverse=True)
    skipped, first = [], None
    for path in found:
        try:
            data = path.read_bytes()
            return path, data, cohorts(data, path.name), skipped
        except (OSError, Refused) as e:
            skipped.append(f"{path.parent.name}/{path.name}")
            first = first or e
    if isinstance(first, Refused):
        raise first
    raise Refused("cohorts_none", f"no readable {COHORTS} in the exchange, so no {VALUE} is handed over",
                  ["ask shopify for `export shop.cohorts/1`"], contract=COHORTS)


def shop_file(hub: Path, cid: str, key: str | None = None) -> dict | None:
    """The newest document of one contract that shopify wrote in the exchange (protocol 3.5: by day, then folder). The newest is taken or
    refused: an older price, cost or order is never used in its place. `key` names the rows of catalog/1 or shop.costs/1, a sku once per
    market; there having no file is a refusal, and without `key` (shop.orders/1) it is None."""
    name, major = cid.split("/")
    found = sorted((p for p in (hub / "exchange" / name / major).glob("*/????-??-??.json") if re.fullmatch(r"shopify(-r\d\d)?", p.parent.name)),
                   key=lambda p: (p.stem, p.parent.name))
    ask = [f"ask shopify for `export {cid}`"]
    if not found:
        if key is None:
            return None
        raise Refused("shop_file_none", f"no {cid} from shopify in the exchange, so no product is worked out", ask, contract=cid)
    where = f"{found[-1].parent.name}/{found[-1].name}"
    try:
        text = found[-1].read_text("utf-8-sig")
        problems = contract_check.check_document(text, cid, schema(cid))
        doc = {} if problems else json.loads(text.partition("\n")[2])
        keys = [(r["market"], r["sku"]) for r in doc.get(key, [])] if key else []
        if len(set(keys)) < len(keys):
            problems = ["a sku is there twice in one market"]
    except (OSError, ValueError) as e:
        problems = [str(e)]
    if problems:
        raise Refused("contract_invalid", f"{where} is not a {cid} file: {problems[0]}", ask, contract=cid, file=where)
    return doc


def own_files(hub: Path, cid: str, day: str) -> list[Path]:
    """This pack's files of one day in the exchange, oldest first."""
    name, major = cid.split("/")
    mine = re.compile(rf"{PACK}(-r\d\d)?")
    found = (p for p in (hub / "exchange" / name / major).glob(f"*/{day}.json") if mine.fullmatch(p.parent.name))
    return sorted(found, key=lambda p: p.parent.name)


def made_from(path: Path) -> str | None:
    """The produced_at of the cohorts a customer.value/1 file was worked out from; None when it cannot be told."""
    try:
        return json.loads(path.read_text("utf-8").split("\n", 1)[1])["sources"][0]["pulled_on"]
    except (OSError, ValueError, LookupError, TypeError):
        return None


def exchange_write(hub: Path, cid: str, day: str, body: dict) -> tuple[Path, bytes, bool]:
    """(path, its bytes, written). Not written when this pack's newest file of that day already says the same."""
    name, major = cid.split("/")
    root = hub / "exchange" / name / major
    folders = [PACK] + [f"{PACK}-r{n:02d}" for n in range(2, 100)]
    data = render(cid, body)
    have = own_files(hub, cid, day)
    if have:
        last = have[-1].read_bytes()
        try:
            if _said(last) == _said(data):
                return have[-1], last, False
        except (ValueError, IndexError):
            pass                                          # an unreadable newest file is simply superseded
        folders = folders[folders.index(have[-1].parent.name) + 1:]
    if not folders:
        raise Refused("exchange_full", f"{day} already has 99 files of {cid}", ["use --out"], day=day)
    path = root / folders[0] / f"{day}.json"
    write_once(path, data)
    return path, data, True
