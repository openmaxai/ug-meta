#!/usr/bin/env python3
"""The kb capability's command.

Protocol verbs (12.9):
    kb export offering/1 [--out FILE] [--json]         write what the client sells (to --out, else the hub's exchange folder, UG_HUB_DIR)
    kb export client.facts/1 [--out FILE] [--json]     write what every role confirmed, put together (same two places)
    kb export source.reads/1 --request ID [--out FILE] [--json]
                                                       write what was read in the files for one request (same two places)
    kb import client.facts/1 <file> [--json]           check what a role handed back as confirmed and keep it
    kb setup root NAME KB-ID (NODE-ID | --whole-kb) --confirmed-by PERSON [--org ID] [--source-only] [--replace]
                                                       register the client's folder a person confirmed (or an old folder files are
                                                       moved out of); nothing is written to the knowledge base
    kb apply kb.writes/1 --request ID [--producer ROLE] [--file FILE] [--dry-run]
                                                       do a role's order in the registered folder (without KB_ALLOW_WRITES=1 or with
                                                       --dry-run: only say the steps)
    kb export kb.receipts/1 --request ID [--producer ROLE] [--out FILE] [--json]
                                                       what became of each step of the order
    kb sync [--json]                                   the hourly task: apply the write orders that wait, then scan and export
    kb scan [--dry-run] [--export] [--json]            look through the registered folder for changes (read only) and, when
                                                       ASSET_SHELF_DIR is set, keep the local copy of it; --export also writes
                                                       kb.changes/1
    kb export kb.changes/1 [--out FILE] [--json]       what changed since the document before
    kb doctor [--json]
For the agent (not a protocol interface):
    kb record line ID JSON --source WHERE              what you read about one product line
    kb record exclusion ID JSON --source WHERE         what you read the client does not sell
    kb record brand company JSON --source WHERE        what the brand stands for, in the client's words
    kb record reads REQUEST-ID FILE.json               what you read in the files about a product: a JSON array of
                                                       {item, field, value, unit?, file, page, lang, doc_kind}; replaces the
                                                       request's earlier record whole
    kb db migrate

From ug/capabilities/asset@3556ccd:scripts/asset.py.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kblib import apply, changes, doctor, facts, offering, orders, reads, receipts, roots, scan, store, sync  # noqa: E402
from kblib.core import PACK, Refusal, alone  # noqa: E402


def _contract(value: str, known: tuple, verb: str) -> str:
    if value not in known:
        raise Refusal("contract_unknown", f"`kb {verb}` knows {' and '.join(known)}, not {value}", contract=value)
    return value


def _export(a) -> dict:
    by_request = {reads.CONTRACT: reads.export, receipts.CONTRACT: receipts.export}
    cid = _contract(a.contract, (offering.CONTRACT, facts.CONTRACT, changes.CONTRACT, *by_request), "export")
    if (cid in by_request) != (a.request is not None):
        raise Refusal("usage", f"--request goes with {' and '.join(by_request)}, and they need it", ["kb --help"])
    if a.producer and cid != receipts.CONTRACT:
        raise Refusal("usage", f"--producer goes with {receipts.CONTRACT}", ["kb --help"])
    if cid == changes.CONTRACT:
        with alone(*scan.LOCK):
            files, report = changes.export(a.out)
        return {"contract": cid, "files": files, **report}
    if cid == receipts.CONTRACT:
        file, report = receipts.export(a.request, a.out, a.producer)
    else:
        whole = {offering.CONTRACT: offering.export, facts.CONTRACT: facts.export}
        file, report = by_request[cid](a.request, a.out) if cid in by_request else whole[cid](a.out)
    return {"contract": cid, "files": [file], **report}


def _sync() -> dict:
    found = sync.sync()
    unread = [p for r in found.get("roots", {}).values() for p in r.get("remind", [])]
    failing = found.get("failing", [])
    if not unread and not failing:
        return found
    # exit non-zero is what makes the host tell the task's operator; everything above was done all the same
    words = [f"{len(unread)} not readable for 24 hours or more: {', '.join(unread[:10])}"] if unread else []
    words += [f"failing for 24 hours or more: {'; '.join(failing[:10])}"] if failing else []
    return {**found, "ok": False, "code": "sync_failing" if failing else "files_unreadable", "next": ["openmax-kb doctor"],
            "error": ". ".join(words)}


def run(a) -> dict:
    if a.verb == "export":
        return _export(a)
    if a.verb == "import":
        cid = _contract(a.contract, (facts.CONTRACT,), "import")
        file, gaps = facts.import_facts(a.file)
        return {"contract": cid, "file": file, **({"gaps": gaps} if gaps else {})}
    if a.verb == "doctor":
        checks = doctor.checks()
        if all(c["ok"] for c in checks):
            return {"checks": checks}
        return {"ok": False, "checks": checks, "code": "doctor_failed", "error": "a check failed", "next": []}
    if a.verb == "scan":
        with alone(*scan.LOCK):
            found = scan.scan(a.dry_run)
            if a.export and not a.dry_run:
                found["files"] = changes.export()[0]
        return found
    if a.verb == "sync":
        return _sync()
    if a.verb == "apply":
        cid = _contract(a.contract, (orders.CONTRACT,), "apply")
        if not (a.request or a.file):
            raise Refusal("usage", "apply needs --request or --file", ["kb --help"])
        return {"contract": cid, **apply.apply(a.request, a.file, a.dry_run, a.producer)}
    if a.verb == "setup":
        if (a.node is None) != a.whole_kb or a.node == "":
            raise Refusal("usage", "name the folder by its node id, or say --whole-kb when the knowledge base itself is the root", ["kb --help"])
        return roots.register(a.alias, a.kb, a.node or "", a.confirmed_by, a.org, a.source_only, a.replace)
    if a.verb == "db":
        return store.migrate()
    if a.kind == reads.KIND:
        return {"kept": reads.record(a.entity, a.value, a.source), "request": a.entity}
    offering.record(a.kind, a.entity, a.value, a.source)
    return {"kept": 1}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refusal("usage", message, ["kb --help"])


def parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print one JSON document")
    p = Parser(prog="kb", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="verb", required=True, parser_class=Parser)
    e = sub.add_parser("export", parents=[common])
    e.add_argument("contract")
    e.add_argument("--out")
    e.add_argument("--request", help="source.reads/1, kb.receipts/1: the request id")
    e.add_argument("--producer", help="kb.receipts/1: the role, when two have a request of that id")
    i = sub.add_parser("import", parents=[common])
    i.add_argument("contract")
    i.add_argument("file")
    sub.add_parser("doctor", parents=[common])
    w = sub.add_parser("apply", parents=[common])
    w.add_argument("contract")
    w.add_argument("--request")
    w.add_argument("--file")
    w.add_argument("--producer", help="the role that wrote the order, when two have a request of that id")
    w.add_argument("--dry-run", action="store_true")
    c = sub.add_parser("scan", parents=[common])
    c.add_argument("--dry-run", action="store_true")
    c.add_argument("--export", action="store_true")
    sub.add_parser("sync", parents=[common])
    s = sub.add_parser("setup", parents=[common])
    s.add_argument("what", choices=("root",))
    s.add_argument("alias")
    s.add_argument("kb")
    s.add_argument("node", nargs="?")
    s.add_argument("--whole-kb", action="store_true", help="the knowledge base itself is the root (no node id)")
    s.add_argument("--confirmed-by", required=True)
    s.add_argument("--org")
    s.add_argument("--source-only", action="store_true")
    s.add_argument("--replace", action="store_true")
    d = sub.add_parser("db", parents=[common])
    d.add_argument("action", choices=("migrate",))
    r = sub.add_parser("record", parents=[common])
    r.add_argument("kind", choices=(*offering.KINDS, reads.KIND))
    r.add_argument("entity", help="the line's or exclusion's id; for brand, company; for reads, the request id")
    r.add_argument("value", help="a JSON object, or null to take a draft back; for reads, the path of the JSON array file")
    r.add_argument("--source", help="where it was read (needed for line, exclusion and brand; each read names its own file)")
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
        if verb == "doctor":
            out["checks"] = []
    out = {"verb": verb, "pack": PACK, **out}
    if as_json or out["ok"]:
        print(json.dumps(out, ensure_ascii=False, indent=None if as_json else 1))
    else:
        print(f"{out['code']}: {out['error']}", file=sys.stderr)
        for line in out["next"]:
            print(f"  next: {line}", file=sys.stderr)
    return 0 if out["ok"] else 2


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    raise SystemExit(main())
