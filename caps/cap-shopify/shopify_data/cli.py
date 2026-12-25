"""The verbs of protocol 12.9: `export <contract>`, `pull <source>`, `doctor`. With `--json`, one result document on stdout
(protocol/invocation/result-1.schema.json); exit 0 ok, 2 a refusal the pack recognises, 1 anything else."""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import cache, catalog, clock, cohorts, connection, connector, contract, costs, doctor, funnel, onboard, orders, params, promo, pull, stock, store
from .contract import PACK
from .conn import ENV, Conn
from .errors import Refusal, warning

EXPORTS = {"catalog/1": catalog, "onboard.reads/1": onboard, "promo.calendar/1": promo, "shop.cohorts/1": cohorts,
           "shop.connection/1": connection, "shop.costs/1": costs,
           "shop.funnel/1": funnel, "shop.orders/1": orders, "stock.verdict/1": stock}
SOURCES = {"shop": 60, "funnel": 14, "connection": None}          # the source and its default window in days


def _flag(*names, **kw):
    return names, kw


OPTIONS = {
    "catalog/1": [_flag("--market"), _flag("--locations", help="ID[+ID]: the locations the online shop sells from"),
                  _flag("--serve", action="append", help="GEO=ID[+ID]: the locations behind a destination")],
    "onboard.reads/1": [_flag("--country")],
    "promo.calendar/1": [_flag("--market", help="the market of the shop's price rules"),
                         _flag("--window", action="append", help="MARKET,KIND,START,END,NAME"),
                         _flag("--public-days", action="append", help="CC: add the public calendar's candidates (needs --out)")],
    "shop.cohorts/1": [_flag("--to", dest="to_day")],
    "shop.connection/1": [],
    "shop.costs/1": [_flag("--market", help="the market of the catalogue rows these join to")],
    "shop.funnel/1": [_flag("--from", dest="from_day"), _flag("--to", dest="to_day")],
    "shop.orders/1": [_flag("--from", dest="from_day"), _flag("--to", dest="to_day")],
    "stock.verdict/1": [_flag("--geo"), _flag("--product"), _flag("--scope", action="append", help="NAME=VALUE an ad pins"),
                        _flag("--key-values", action="append", help="OPTION=V1,V2 whose absence makes a product unsellable"),
                        _flag("--locations"), _flag("--serve", action="append")],
}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refusal("usage", message, [f"{self.prog} --help"])


def parser() -> Parser:
    root = Parser(prog=f"openmax-{PACK}", description="One shop's facts, read-only, as contracts.")
    verbs = root.add_subparsers(dest="verb", required=True, parser_class=Parser)
    export = verbs.add_parser("export").add_subparsers(dest="contract", required=True, parser_class=Parser)
    for cid in EXPORTS:
        p = export.add_parser(cid)
        for names, kw in OPTIONS[cid]:
            p.add_argument(*names, **kw)
        p.add_argument("--param", action="append", help="NAME=VALUE: override a business parameter")
        p.add_argument("--out")
        p.add_argument("--json", action="store_true")
    sources = verbs.add_parser("pull").add_subparsers(dest="source", required=True, parser_class=Parser)
    for name, days in SOURCES.items():
        p = sources.add_parser(name)
        if days:
            window = p.add_mutually_exclusive_group()
            window.add_argument("--days", type=int, default=days)
            window.add_argument("--from", dest="from_day")
        if name == "shop":
            window.add_argument("--all", action="store_true", help="every order the shop ever took")
            part = p.add_mutually_exclusive_group()
            part.add_argument("--no-catalog", action="store_true", help="orders only")
            part.add_argument("--no-orders", action="store_true", help="products and stock only: the hourly reading")
        p.add_argument("--export", action="append", choices=list(EXPORTS), default=[], help="after the reading succeeded, hand this contract over (repeatable)")
        p.add_argument("--scheduled", action="store_true", help="a run of the host's schedule: with no way to read the shop, end 0 with a warning")
        p.add_argument("--json", action="store_true")
    verbs.add_parser("doctor").add_argument("--json", action="store_true")
    return root


def export_one(a) -> dict:
    a.params = params.load(a.param)
    c = cache.Cache()
    got = EXPORTS[a.contract].build(c, a)
    file = contract.deliver(a.contract, got.pop("body"), day=clock.today(c.zone), out=a.out, narrowed=got.pop("narrowed"))
    return {"ok": True, "contract": a.contract, "files": [file], **got,
            "as_of": clock.utc(clock.instant(got.get("as_of") or c.info["pulled_at"]))}


def hand_over(cids: list[str], pulled: dict) -> dict:
    """The standing documents after a reading that succeeded (a failed one raised before this: nothing old goes out). One refused
    contract does not hold back the others; the result then carries the first refusal's code and names every one."""
    files, warnings, refused = [], list(pulled["warnings"]), []
    for cid in cids:
        try:
            got = export_one(parser().parse_args(["export", cid]))
        except Refusal as e:
            refused.append((cid, e))
            continue
        files += got["files"]
        warnings += [w for w in got.get("warnings", []) if w not in warnings]
    out = {**pulled, "files": files, "warnings": warnings}
    if refused:
        out.update(ok=False, code=refused[0][1].code, error="; ".join(f"{cid}: {e.error}" for cid, e in refused),
                   next=list(dict.fromkeys(line for _, e in refused for line in e.next)))
    return out


def run(a, conn: Conn) -> dict:
    if a.verb == "doctor":
        checks, warnings = doctor.run()
        ok = all(c["ok"] for c in checks)
        return {"ok": ok, "checks": checks, "warnings": warnings, **({} if ok else {"code": "doctor_failed", "error": "A check failed", "next": []})}
    if a.verb == "pull":
        try:
            if a.source == "shop":
                got = pull.shop(conn, days=a.days, from_day=a.from_day, everything=a.all, catalog=not a.no_catalog, orders=not a.no_orders)
            elif a.source == "funnel":
                got = pull.funnel(conn, days=a.days, from_day=a.from_day)
            else:
                got = pull.connection(conn)
        except Refusal as e:
            # Only a host that was never set up to read a shop: one that has read it, or was told how, has lost its connector.
            if not a.scheduled or e.code != "conn_no_command" or store.has_readings() or any(os.environ.get(k) for k in (ENV, connector.CLI_ENV)):
                raise
            got = {"fetched": [], "warnings": [warning(e.code, e.error)]}          # a host with no connector is not told every hour
        done = {"ok": True, "source": a.source, **got}
        return hand_over(a.export, done) if a.export and got["fetched"] else done          # nothing read: nothing to hand over
    return export_one(a)


def main(argv: list[str] | None = None, conn: Conn | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    verb = argv[0] if argv and argv[0] in ("export", "pull", "doctor") else "doctor"
    try:
        a = parser().parse_args(argv)
        result = run(a, conn or Conn())
    except Refusal as e:
        result = {"ok": False, "code": e.code, "error": e.error, "next": e.next, **({"params": e.params} if e.params else {})}
    result = {"ok": result.pop("ok"), "verb": verb, "pack": PACK, **result}
    if "--json" in argv:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    elif not result["ok"]:
        print(f"{result['code']}: {result['error']}", file=sys.stderr)
        for line in [*result.get("next", []), *[f"{c['id']}: {c['detail']}" for c in result.get("checks", []) if not c["ok"]]]:
            print(f"  {line}", file=sys.stderr)
    else:
        for f in [*result.get("files", []), *result.get("fetched", [])]:
            print(f"{'wrote' if f['written'] else 'already there:'} {f['path']}")
        for c in result.get("checks", []):
            print(f"ok {c['id']}: {c['detail']}")
        for w in result.get("warnings", []):
            print(f"warning {w['code']}: {w['message']}", file=sys.stderr)
    return 0 if result["ok"] else 2
