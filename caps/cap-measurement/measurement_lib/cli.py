"""measurement: the verbs of protocol 12.9. With --json, stdout is one document (protocol/invocation/result-1.schema.json);
exit 0 done, 2 refused (code, error, next), 1 a defect.

    openmax-measurement import shop.cohorts/1 <file>
    openmax-measurement export customer.value/1 (--hub DIR | --out FILE) [--market CC] [--variable-cost-share X]
                                           [--param NAME=VALUE ... --role ROLE]
                                           [--break-even MARKET:value=..,tax=..,tax_in_value=..,cogs_share=..,return_rate=..,
                                                         shipping=..,fee_share=..,fee_fixed=.. ...]
                                           [--products]    (with --break-even: each product of those markets too, from the
                                                            exchange's newest catalog/1 and shop.costs/1)
    openmax-measurement export unit.economics/1 --inputs FILE (--hub DIR | --out FILE)    (FILE is a unit.inputs/1; nothing is kept)
    openmax-measurement export tracking.orders_check/1 --inputs FILE [--hub DIR] [--out FILE]    (FILE is a tracking.purchases/1; the orders
                                                                         are the exchange's newest shop.orders/1; nothing is kept)
    openmax-measurement export customer.value/1 --latest [--hub DIR]    (the scheduled task: take the exchange's newest
                                                                         shop.cohorts/1, hand over only what is new)
    openmax-measurement doctor
    openmax-measurement db migrate
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

import ug_protocol

from . import ROOT, break_even, contracts, export_value, orders_check, params, store, unit
from .errors import Refused


def _file(path: Path, data: bytes) -> dict:
    return {"path": str(path), "sha256": contracts.sha256(data), "bytes": len(data)}


def _read(file: str) -> bytes:
    try:
        return Path(file).read_bytes()
    except OSError as e:
        raise Refused("file_unreadable", f"{file} cannot be read ({e.strerror})", ["give a file that exists"], file=file) from None


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


REQUESTS = {contracts.INPUTS: contracts.ECONOMICS, contracts.PURCHASES: contracts.ORDERS_CHECK}    # request: what it is answered with


def do_import(a) -> dict:
    if a.contract in REQUESTS:
        raise Refused("inputs_not_kept", f"{a.contract} is not imported: it goes with the export that reckons from it",
                      [f"export {REQUESTS[a.contract]} --inputs {a.file} --out FILE"], contract=a.contract)
    if a.contract != contracts.COHORTS:
        raise Refused("contract_not_accepted", f"measurement does not take {a.contract}", [f"import {contracts.COHORTS} FILE"],
                      contract=a.contract)
    data = _read(a.file)
    doc = contracts.cohorts(data, Path(a.file).name)
    store.keep(contracts.sha256(data), a.contract, doc["meta"]["to"], doc["produced_at"], doc)
    return {"contract": a.contract, "file": _file(Path(a.file).resolve(), data), "as_of": doc["meta"]["to"]}


def do_export_asked(a, hub: str | None) -> dict:
    """unit.economics/1 or tracking.orders_check/1, from the request file's own figures: no database is read and nothing is kept."""
    cid, usage = a.contract, [f"export {a.contract} --inputs FILE --out FILE"]
    if a.latest or a.products or a.market or a.role or a.param or a.break_even or a.variable_cost_share is not None or not a.inputs:
        raise Refused("usage", f"{cid} takes --inputs FILE and --out FILE or --hub DIR", usage)
    if not a.out and not hub:
        raise Refused("hub_missing", "no place to write: give --hub, --out or UG_HUB_DIR", usage)
    if cid == contracts.ORDERS_CHECK and not hub:
        raise Refused("hub_missing", f"no exchange to read {contracts.ORDERS} from: give --hub or UG_HUB_DIR", [usage[0] + " --hub DIR"])
    asked_by = next(k for k, v in REQUESTS.items() if v == cid)
    asked = contracts.request(_read(a.inputs), Path(a.inputs).name, asked_by, cid)
    if cid == contracts.ECONOMICS:
        found = unit.reckon(asked)
    else:
        found = {"contract": cid, "warnings": [], **orders_check.build(asked, contracts.shop_file(Path(hub), contracts.ORDERS))}
    warnings = found.pop("warnings")
    document = {"producer": contracts.PACK, "produced_at": _now(), **found}
    if a.out:
        path, data, written = Path(a.out), contracts.render(cid, document), True
        contracts.write_once(path, data)
    else:
        path, data, written = contracts.exchange_write(Path(hub), cid, document["produced_at"][:10], document)
    return {"contract": cid, "files": [{**_file(path.resolve(), data), "written": written}],
            "as_of": asked["produced_at"], "warnings": warnings}


def do_export(a) -> dict:
    hub = a.hub or os.environ.get("UG_HUB_DIR")
    if a.contract in REQUESTS.values():
        return do_export_asked(a, hub)
    if a.contract != contracts.VALUE:
        raise Refused("contract_not_provided", f"measurement gives {contracts.VALUE}, {contracts.ECONOMICS} and {contracts.ORDERS_CHECK}",
                      [f"export {contracts.VALUE}", *(f"export {cid} --inputs FILE --out FILE" for cid in REQUESTS.values())], contract=a.contract)
    if a.inputs:
        raise Refused("usage", f"--inputs goes with {' or '.join(REQUESTS.values())} only",
                      [f"export {cid} --inputs FILE --out FILE" for cid in REQUESTS.values()])
    if a.latest:
        return do_latest(a, hub)
    if a.market and not a.out:
        raise Refused("out_required", "one market is not the standing document: name where it goes", ["--out FILE"])
    if not a.out and not hub:
        raise Refused("hub_missing", "no place to write: give --hub, --out or UG_HUB_DIR", [f"export {contracts.VALUE} --out FILE"])
    shop = None
    if a.products:
        if not a.break_even:
            raise Refused("usage", "--products needs the market's order: give --break-even", [break_even.USAGE + " --products"])
        if not hub:
            raise Refused("hub_missing", "no exchange to read the products from: give --hub or UG_HUB_DIR", ["--products --hub DIR"])
        shop = contracts.shop_file(Path(hub), contracts.CATALOG, "products"), contracts.shop_file(Path(hub), contracts.COSTS, "costs")
    document = export_value.build(params.load(a.param, a.role), variable_cost_share=a.variable_cost_share, market=a.market,
                                  unit_economics=a.break_even, shop=shop)
    if a.out:
        path, data, written = Path(a.out), contracts.render(contracts.VALUE, document), True
        contracts.write_once(path, data)
    else:
        path, data, written = contracts.exchange_write(Path(hub), contracts.VALUE, document["as_of"], document)
    return {"contract": contracts.VALUE, "files": [{**_file(path.resolve(), data), "written": written}], "as_of": document["as_of"]}


def do_latest(a, hub: str | None) -> dict:
    """The standing document from the newest cohorts of the exchange. Nothing new since the one handed over: nothing is written."""
    if a.out or a.market or a.role or a.param or a.break_even or a.products or a.variable_cost_share is not None:
        raise Refused("usage", "--latest hands over the standing document: it takes only --hub", ["export customer.value/1 --latest"])
    if not hub:
        raise Refused("hub_missing", "no exchange to read: give --hub or UG_HUB_DIR", ["export customer.value/1 --latest --hub DIR"])
    path, data, doc, skipped = contracts.latest_cohorts(Path(hub))
    store.keep(contracts.sha256(data), contracts.COHORTS, doc["meta"]["to"], doc["produced_at"], doc)
    warnings = [{"code": "cohorts_unreadable", "message": f"{name} is not a readable {contracts.COHORTS} file; an older one is used",
                 "params": {"file": name}} for name in skipped]
    held = store.newest(contracts.COHORTS)
    day, pulled = held["meta"]["to"], held["produced_at"]
    have = contracts.own_files(Path(hub), contracts.VALUE, day)
    if have and contracts.made_from(have[-1]) == pulled:
        warnings.append({"code": "cohorts_not_new", "params": {"data_to": day, "pulled_on": pulled},
                         "message": f"no newer {contracts.COHORTS} than the one already handed over (to {day}): nothing is written"})
        path, data, written = have[-1], have[-1].read_bytes(), False
    else:
        document = export_value.build(params.load())
        path, data, written = contracts.exchange_write(Path(hub), contracts.VALUE, document["as_of"], document)
    return {"contract": contracts.VALUE, "files": [{**_file(path.resolve(), data), "written": written}], "as_of": day,
            "warnings": warnings}


def do_doctor(a) -> dict:
    checks, warnings = [], []

    def run(cid, fn):
        try:
            checks.append({"id": cid, "ok": True, "detail": fn()})
        except Exception as e:                      # a check says what it found; it never stops the others
            checks.append({"id": cid, "ok": False, "detail": str(e)[:200]})

    def protocol():
        for cid in (contracts.COHORTS, contracts.VALUE, contracts.CATALOG, contracts.COSTS, contracts.INPUTS, contracts.ECONOMICS,
                    contracts.PURCHASES, contracts.ORDERS, contracts.ORDERS_CHECK):
            contracts.schema(cid)
        return f"ug-protocol {ug_protocol.__version__}"

    def schemas():
        return f"{len(params.load())} params"

    def data():
        store.data_dir().mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=store.data_dir()):
            pass
        return str(store.data_dir())

    def core():
        found, said = orders_check.reach()
        warnings.extend(said)
        return found

    for cid, fn in (("protocol", protocol), ("schemas", schemas), ("core", core), ("data_dir", data),
                    ("database", lambda: f"schema {store.migrate()['to']}")):
        run(cid, fn)
    if all(c["ok"] for c in checks):
        return {"checks": checks, "warnings": warnings}
    failed = Refused("doctor_failed", ", ".join(c["id"] for c in checks if not c["ok"]) + " failed", ["doctor"])
    failed.extra = {"checks": checks}
    raise failed


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused("usage", message, ["--help"])


def parser() -> Parser:
    p = Parser(prog="measurement", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="verb", required=True, parser_class=Parser)
    s = sub.add_parser("import")
    s.add_argument("contract"), s.add_argument("file"), s.set_defaults(fn=do_import)
    s = sub.add_parser("export")
    s.add_argument("contract")
    s.add_argument("--hub"), s.add_argument("--out"), s.add_argument("--market"), s.add_argument("--role")
    s.add_argument("--variable-cost-share", type=float), s.add_argument("--param", action="append")
    s.add_argument("--break-even", action="append")
    s.add_argument("--inputs"), s.add_argument("--products", action="store_true")
    s.add_argument("--latest", action="store_true")
    s.set_defaults(fn=do_export)
    sub.add_parser("doctor").set_defaults(fn=do_doctor)
    s = sub.add_parser("db")
    s.add_argument("what", choices=["migrate"]), s.set_defaults(fn=lambda a: store.migrate())
    return p


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    argv = [x for x in argv if x != "--json"]
    head = {"verb": argv[0] if argv else "", "pack": contracts.PACK}
    try:
        args = parser().parse_args(argv)
        out, code = {"ok": True, **head, **args.fn(args)}, 0
    except Refused as e:
        out, code = {"ok": False, **head, "code": e.code, "error": e.error, "next": e.next, "params": e.params, **e.extra}, 2
    if as_json:
        print(json.dumps(out, ensure_ascii=False))
    elif code:
        print(f"{out['code']}: {out['error']}", file=sys.stderr)
        for c in out["next"]:
            print(f"next: {c}", file=sys.stderr)
    else:
        print(json.dumps({k: v for k, v in out.items() if k not in ("ok", "pack")}, ensure_ascii=False, indent=2))
    return code
