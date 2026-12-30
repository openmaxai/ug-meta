#!/usr/bin/env python3
"""The asset capability's command.

Protocol verbs (12.9):
    asset export <contract> [--out FILE] [--json]      write a contract file (to --out, else the hub's exchange folder, UG_HUB_DIR)
    asset import <contract> <file> [--json]            check a contract file against its schema and keep it
    asset pull shelf [--dir DIR] [--export CONTRACT]... [--json]
                                                       read the ad asset shelf (assetlib/shelf.py says the layout; DIR else
                                                       ASSET_SHELF_DIR), read only; then hand over each --export, with the
                                                       default parameters. An empty shelf hands over nothing; an unchanged
                                                       document is not written again, and the result says so
    asset pull shop --url URL | --dir DIR [--json]     read the shop's public product list (or a saved copy), read only
    asset pull folder --dir DIR [--json]               read a folder of the client's other material, read only
    asset doctor [--json]
For the agent (not a protocol interface):
    asset show files                                   each picture and video: finished or raw, ratio, product, 可直接投 / 待做创意
    asset show needs [--campaign NAME]                 each need's state and the one message to send per subject
    asset show originals                               the products held for want of photos and this round's one message
    asset show inputs                                  what is still to draft and the drafts to ask the client about
    asset record looks FILE                            what the agent saw in files: a JSON list of looks
    asset record <ask|waiver|renewal|answer|holder|proof|rights|ad_use|input> ENTITY VALUE [--confirmed-by NAME] [--words TEXT]
    asset db migrate
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from assetlib import batch, channels, coverage, doctor, files, folder, ideas, inputs, ledger, originals, shelf, shop, store  # noqa: E402
from assetlib.core import PACK, Refusal, params  # noqa: E402

EXPORTS = {batch.CONTRACT: lambda a: batch.export(params(a.params), a.out),
           coverage.CONTRACT: lambda a: coverage.export(a.reader or "seo", a.campaign, params(a.params), a.out),
           ideas.CONTRACT: lambda a: ideas.export(a.out),
           inputs.CONTRACT: lambda a: inputs.export(params(a.params), a.out),
           originals.CONTRACT: lambda a: originals.export(params(a.params), a.out)}
IMPORTS = {channels.CONTRACT: lambda a: channels.import_channels(a.file),
           originals.DEMAND: lambda a: originals.import_demand(a.file),
           ledger.NEEDS: lambda a: ledger.import_needs(a.file),
           ledger.OFFERING: lambda a: ledger.import_offering(a.file)}
SOURCES = {"folder": "intake", "shelf": shelf.SOURCE}


def _contract(value: str, table: dict, verb: str) -> str:
    if value not in table:
        raise Refusal("contract_unknown", f"`asset {verb}` knows {', '.join(table)}, not {value}", contract=value)
    return value


def pull_shelf(a) -> dict:
    """`pull shelf`, then the exports asked for. A refused export does not hold back the others."""
    wanted = [_contract(c, EXPORTS, "export") for c in a.export or []]
    directory = a.dir or os.environ.get("ASSET_SHELF_DIR")
    if not directory:
        raise Refusal("usage", "pull shelf needs --dir or ASSET_SHELF_DIR", ["asset --help"])
    fetched, warnings = batch.pull_shelf(directory)
    out = {"source": a.source, "fetched": fetched}
    written, refused = [], []
    warnings += ideas.keep(directory)
    if wanted and not fetched:
        warnings.append({"code": "shelf_empty", "params": {"dir": directory}})
        wanted = [c for c in wanted if c == ideas.CONTRACT]          # an empty shelf has ideas too: pages, none, or those taken away
    defaults = argparse.Namespace(params=None, out=None, reader=None, campaign=None)
    for cid in wanted:
        try:
            file = EXPORTS[cid](defaults)
        except Refusal as r:
            refused.append((cid, r))
            continue
        warnings += file.pop("warnings", [])
        written.append(file)
        if not file["written"]:
            warnings.append({"code": "contract_unchanged", "params": {"contract": cid, "file": file["path"]}})
    if a.export:
        out["files"] = written
    if warnings:
        out["warnings"] = warnings
    if refused:
        first = refused[0][1]
        out.update(ok=False, code=first.code, error="; ".join(f"{cid}: {r.error}" for cid, r in refused), next=first.next,
                   params=first.params)
    return out


def run(a) -> dict:
    if a.verb == "export":
        cid = _contract(a.contract, EXPORTS, "export")
        file = EXPORTS[cid](a)
        warnings = file.pop("warnings", [])
        return {"contract": cid, "files": [file], **({"warnings": warnings} if warnings else {})}
    if a.verb == "import":
        cid = _contract(a.contract, IMPORTS, "import")
        return {"contract": cid, "file": IMPORTS[cid](a)}
    if a.verb == "pull":
        if a.source == "shop":
            return {"source": a.source, "fetched": shop.pull(a.url or os.environ.get("ASSET_SHOP_URL"), a.dir)}
        if a.source == "shelf":
            return pull_shelf(a)
        if a.export:
            raise Refusal("usage", "--export goes with pull shelf", ["asset --help"])
        if not a.dir:
            raise Refusal("usage", f"pull {a.source} needs --dir", ["asset --help"])
        return {"source": a.source, "fetched": folder.pull(a.dir, SOURCES[a.source])}
    if a.verb == "doctor":
        checks = doctor.checks()
        if all(c["ok"] for c in checks):
            return {"checks": checks}
        return {"ok": False, "checks": checks, "code": "doctor_failed", "error": "a check failed", "next": []}
    if a.verb == "db":
        return store.migrate()
    if a.verb == "show":
        if a.what == "files":
            return files.recognise(params(a.params))
        if a.what == "originals":
            return originals.asks(params(a.params))
        if a.what == "inputs":
            return inputs.show(params(a.params))
        return ledger.evaluate(a.campaign, params(a.params))
    if a.kind == "looks":
        try:
            looks = json.loads(Path(a.entity).read_text("utf-8"))
        except (OSError, ValueError) as e:
            raise Refusal("file_unreadable", f"{a.entity}: {e}", file=a.entity) from e
        return {"kept": ledger.add_looks(looks)}
    if a.value is None:
        raise Refusal("record_invalid", "a record needs ENTITY and VALUE")
    ledger.add_record(a.kind, a.entity, a.value, a.confirmed_by, a.words)
    return {"kept": 1}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refusal("usage", message, ["asset --help"])


def parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print one JSON document")
    p = Parser(prog="asset", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="verb", required=True, parser_class=Parser)
    e = sub.add_parser("export", parents=[common])
    e.add_argument("contract")
    e.add_argument("--out")
    e.add_argument("--params", help="a role's values for params/asset.params-1.schema.json (JSON or YAML)")
    e.add_argument("--for", dest="reader", choices=coverage.READERS, help="handoff.coverage/1: who reads it (default seo)")
    e.add_argument("--campaign", help="handoff.coverage/1: whose needs (default: the one imported last; required with --for catalog)")
    i = sub.add_parser("import", parents=[common])
    i.add_argument("contract")
    i.add_argument("file")
    u = sub.add_parser("pull", parents=[common])
    u.add_argument("source", choices=(*SOURCES, "shop"))
    u.add_argument("--url", help="pull shop: the shop's address (else ASSET_SHOP_URL)")
    u.add_argument("--dir")
    u.add_argument("--export", action="append", help="pull shelf: hand over this contract after the read")
    sub.add_parser("doctor", parents=[common])
    d = sub.add_parser("db", parents=[common])
    d.add_argument("action", choices=("migrate",))
    s = sub.add_parser("show", parents=[common])
    s.add_argument("what", choices=("files", "needs", "originals", "inputs"))
    s.add_argument("--campaign")
    s.add_argument("--params")
    r = sub.add_parser("record", parents=[common])
    r.add_argument("kind", choices=("looks", *ledger.KEYS))
    r.add_argument("entity", help="looks: the JSON file; else what the record is about")
    r.add_argument("value", nargs="?")
    r.add_argument("--confirmed-by")
    r.add_argument("--words")
    return p


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    verb = argv[0] if argv else ""
    try:
        a = parser().parse_args(argv)
        out = {"ok": True, **run(a)}
    except Refusal as r:
        out = {"ok": False, "code": r.code, "error": r.error, "next": r.next, "params": r.params}
        if verb == "pull":
            out["source"] = next((x for x in argv[1:] if not x.startswith("-")), "folder")
        if verb == "doctor":
            out["checks"] = []
    out = {"verb": verb, "pack": PACK, **out}
    if as_json or out["ok"]:
        print(json.dumps(out, ensure_ascii=False, indent=None if as_json else 1))
    else:
        print(f"{out['code']}: {out['error']}", file=sys.stderr)
        for line in out.get("next", []):
            print(f"  next: {line}", file=sys.stderr)
    return 0 if out["ok"] else 2


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    raise SystemExit(main())
