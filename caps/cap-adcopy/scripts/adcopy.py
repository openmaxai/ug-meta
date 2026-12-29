#!/usr/bin/env python3
"""adcopy: the verbs of protocol 12.9. With --json, stdout is one document (the protocol's invocation/result-1.schema.json);
exit 0 done, 2 refused (code, error, next), 1 a defect.

    adcopy.py import <contract> <file>          adcopy.check/1, adcopy.request/1, channels/1, handoff.batch/1, ads.results/2
    adcopy.py export adcopy.findings/1 --draft ID (--hub DIR | --out FILE) [--day YYYY-MM-DD]
    adcopy.py export adcopy.findings/1 (--text TEXT | --text-file FILE) --market GB --language en-GB [--category C] [--draft ID]
                                        (--hub DIR | --out FILE)        a short ad text, no shop and no database
    adcopy.py export adcopy.proposals/1 (--hub DIR | --out FILE) [--candidates FILE] [--category C] [--market CC-lang]
                                        [--channel ID ...] [--cta WORD] [--day YYYY-MM-DD]
    adcopy.py export kb.writes/1 --page FILE --hub DIR [--day YYYY-MM-DD]      a change of one product's copy page, for the capability kb
    adcopy.py export adcopy.proposals/1 --agreed --hub DIR [--day YYYY-MM-DD]  what stands on the copy pages: the texts the client keeps
    adcopy.py pull storefront --shop-url https://HOST
    adcopy.py doctor
    adcopy.py db migrate
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from adcopy_lib import ROOT, contracts, copypage, draft, formulas, proposals, rules, store, storefront, verticals  # noqa: E402
from adcopy_lib.errors import Refused  # noqa: E402

PATTERN_LISTS = ("draft_question.patterns.json", "never.patterns.json", "superlatives.patterns.json", "promo.patterns.json",
                 "backed_words.patterns.json", "rewrite_ends.patterns.json")


def _read(path: str) -> bytes:
    try:
        return Path(path).read_bytes()
    except OSError as e:
        raise Refused("file_unreadable", f"{path} cannot be read ({e.strerror})", ["give a file that exists"], file=path) from None


def _file(path: Path, data: bytes) -> dict:
    return {"path": str(path), "sha256": contracts.sha256(data), "bytes": len(data)}


def do_import(a) -> dict:
    if a.contract not in contracts.ACCEPTS:
        raise Refused("contract_not_accepted", f"adcopy does not take {a.contract}", [f"import {c} FILE" for c in contracts.ACCEPTS],
                      contract=a.contract)
    data = _read(a.file)
    body = contracts.parse(data, a.contract, Path(a.file).name)
    if a.contract == contracts.RESULTS:           # a TSV names no writer and no time of its own: its platforms and its newest row
        rows = body["rows"]
        producer = "+".join(sorted({r["platform"] for r in rows}))
        try:
            produced_at = max((r["exported_at"] for r in rows), default=store.now(), key=store.moment)
        except ValueError as e:
            raise Refused("contract_invalid", f"{a.file}: exported_at is not an ISO 8601 time ({e})", ["ask its writer"],
                          contract=a.contract, file=a.file) from None
    else:
        producer, produced_at = body["producer"], body["produced_at"]
        try:
            store.moment(produced_at)
        except ValueError as e:
            raise Refused("contract_invalid", f"{a.file}: produced_at is not an ISO 8601 time ({e})", ["ask its writer"],
                          contract=a.contract, file=a.file) from None
    with closing(store.Store()) as db:
        db.keep_document(contracts.sha256(data), a.contract, producer, produced_at, body)
    return {"contract": a.contract, "file": _file(Path(a.file).resolve(), data)}


def _place(a) -> str | None:
    hub = a.hub or os.environ.get("UG_HUB_DIR")
    if not a.out and not hub:
        raise Refused("hub_missing", "no place to write: give --hub, --out or UG_HUB_DIR", [f"export {a.contract} --out FILE"])
    return hub


def _day(a) -> str:
    day = a.day or datetime.date.today().isoformat()
    try:
        datetime.date.fromisoformat(day)
    except ValueError:
        raise Refused("day_invalid", f"{day} is not a day (YYYY-MM-DD)", ["--day YYYY-MM-DD"], day=day) from None
    return day


def _write(a, hub: str | None, day: str, document: dict, draft_id: str | None = None) -> dict:
    """The `files` entry of the one contract file written to --out or into the hub."""
    if a.out:
        path, data, written = Path(a.out), contracts.render(a.contract, document), True
        try:
            with open(path, "xb") as f:
                f.write(data)
        except FileExistsError:
            raise Refused("file_exists", f"{path} exists: a contract file is written once", ["give another --out"], file=str(path)) from None
    else:
        path, data, written = contracts.exchange_write(Path(hub), a.contract, day, document, draft_id)
    return {**_file(path.resolve(), data), "written": written}


def _not_for(a, *names: str) -> None:
    given = [f"--{n}" for n in names if getattr(a, n)]
    if given:
        raise Refused("usage", f"{', '.join(given)} is not an option of export {a.contract}", ["--help"])


def _short_text(a) -> str:
    """(the text, where it came from) of a short ad text given on the command line or in a file."""
    if a.text is not None and a.text_file:
        raise Refused("usage", "give --text or --text-file, not both", ["--help"])
    text = a.text if a.text is not None else _read(a.text_file).decode("utf-8-sig")
    if not text.strip():
        raise Refused("text_empty", "the text to check is empty", ["--text TEXT"])
    return text


def do_text_findings(a) -> dict:
    """A short ad text and its category, checked with no shop and no database: what a role without a storefront asks for."""
    _not_for(a, "candidates", "channel", "cta")
    text = _short_text(a)
    market = rules.market_of(a.market)
    if market is None:
        raise Refused("market_missing", "name the market of the text (--market GB)", ["--market GB"])
    if not (a.language or "").strip():
        raise Refused("language_missing", "name the language of the text (--language en-GB)", ["--language en-GB"])
    category = rules.category_of(a.category)
    hub, day = _place(a), _day(a)
    sha = contracts.sha256(text.encode("utf-8"))
    draft_id = a.draft or f"text-{sha[:12]}" + (f"-{category}" if category != rules.ANY else "")
    found = draft.findings(text, market=market.upper(), language=a.language, category=category)
    document = {"producer": contracts.PACK, "produced_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                "draft": draft_id, "text_sha256": sha, "findings": found}
    checked = draft.checked(found)
    if not checked:
        warnings = [{"code": "draft_not_checked", "params": {"market": market.upper(), "language": a.language}}]
    else:
        warnings = [{"code": "category_not_given", "params": {}}] if category == rules.ANY else []
    return {"contract": a.contract, "files": [_write(a, hub, day, document, draft_id)], "as_of": day, "draft": draft_id,
            "text_sha256": sha, "checked": checked, "category": category, "findings": found, "warnings": warnings,
            "summary": {k: sum(f["severity"] == k for f in found) for k in ("blocking", "advice")}}


def do_findings(a) -> dict:
    if a.text is not None or a.text_file:
        return do_text_findings(a)
    _not_for(a, "candidates", "category", "market", "channel", "cta", "language")
    if not a.draft:
        raise Refused("draft_missing", "name the draft to answer", [f"export {contracts.FINDINGS} --draft ID"])
    hub, day = _place(a), _day(a)
    with closing(store.Store()) as db:
        asked = db.newest_check(a.draft)
    if asked is None:
        raise Refused("draft_unknown", f"no {contracts.CHECK} of draft {a.draft} was imported",
                      [f"import {contracts.CHECK} FILE"], draft=a.draft)
    found = draft.findings(asked["text"], market=asked.get("market"), language=asked["language"])
    sha = contracts.sha256(asked["text"].encode("utf-8"))
    document = {"producer": contracts.PACK, "produced_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                "draft": a.draft, "text_sha256": sha, "findings": found}
    warnings = [] if draft.checked(found) else [{"code": "draft_not_checked", "params": {
        "market": asked.get("market", ""), "language": asked["language"]}}]
    return {"contract": a.contract, "files": [_write(a, hub, day, document, a.draft)], "as_of": day, "draft": a.draft,
            "text_sha256": sha, "checked": draft.checked(found), "warnings": warnings,
            "summary": {k: sum(f["severity"] == k for f in found) for k in ("blocking", "advice")}}


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat()


def _hub(a) -> Path:
    _not_for(a, "out", "candidates", "category", "market", "channel", "cta", "draft", "text", "text_file", "language")
    return Path(_place(a))


def do_page(a) -> dict:
    """One change of a copy page, handed to the capability kb; the page itself is only written by kb."""
    hub, day = _hub(a), _day(a)
    if not a.page:
        raise Refused("usage", "say what changes on the page (--page FILE)", ["see schemas/adcopy.page_change-1.schema.json"])
    wanted = _held(a.page, "adcopy.page_change-1.schema.json", "change_invalid")
    with closing(store.Store()) as db:
        made = copypage.change(db, hub, wanted, _now())
    order, files = made.pop("order"), []
    body = made.pop("body").encode("utf-8")
    if order:
        root = hub / "exchange" / "kb.writes" / "1" / f"{contracts.PACK}.{order['request']}"
        root.mkdir(parents=True, exist_ok=True)
        (root / f"{contracts.sha256(body)}.md").write_bytes(body)          # the body first: a reader starts from the document
        path, data = root / f"{day}.json", contracts.render(contracts.WRITES, order)
        path.write_bytes(data)
        files = [{**_file(path.resolve(), data), "written": True}]
    return {"contract": a.contract, "files": files, "as_of": day, **({"request": order["request"]} if order else {}), "item": wanted["item"], **made}


def do_agreed(a) -> dict:
    hub, day = _hub(a), _day(a)
    with closing(store.Store()) as db:
        made = copypage.agreed(db, hub, _now())
    if made["document"] is None:
        return {"contract": a.contract, "files": [], "as_of": day, "warnings": [{"code": "no_copy_page", "params": {}}]}
    path, data, written = contracts.exchange_write(hub, a.contract, day, made["document"], partition=contracts.AGREED)
    out = {"contract": a.contract, "files": [{**_file(path.resolve(), data), "written": written}], "as_of": day, "warnings": [],
           "summary": dict(Counter(p["status"] for p in made["document"]["proposals"]))}
    if made["unread"]:                                                     # the others are written; someone is told of these
        failed = Refused("page_unread", f"the copy page of {', '.join(made['unread'])} cannot be read; what was agreed before stands",
                         ["run kb's sync", "ask the client to put the table back"], items=made["unread"])
    elif made["rows"]:
        failed = Refused("page_rows_unread", f"rows of no known field: {', '.join(made['rows'])}", ["ask the client: 正文, 标题 or 描述"], rows=made["rows"])
    else:
        return out
    failed.extra = out
    raise failed


def do_export(a) -> dict:
    if a.contract == contracts.WRITES:
        return do_page(a)
    if a.contract == contracts.PROPOSALS and a.agreed:
        return do_agreed(a)
    if a.contract == contracts.FINDINGS:
        return do_findings(a)
    if a.contract != contracts.PROPOSALS:
        raise Refused("contract_not_provided", f"adcopy gives only {', '.join(contracts.PROVIDES)}",
                      [f"export {c}" for c in contracts.PROVIDES], contract=a.contract)
    _not_for(a, "draft", "text", "text_file", "language")
    hub = _place(a)
    vertical = verticals.resolve(a.category)
    category = rules.ANY if vertical else rules.category_of(a.category, verticals.words())
    rules.market_of(a.market)
    day = _day(a)
    with closing(store.Store()) as db:
        if a.candidates:
            db.keep_candidates(candidates_of(a.candidates))
        if not db.newest(contracts.CHANNELS):
            raise Refused("channels_missing", "no channels/1 was imported: the limits a text must keep are the channel's",
                          [f"import {contracts.CHANNELS} FILE"])
        made = proposals.build(db, category=category, market_word=a.market, channels=a.channel,
                               produced_at=datetime.datetime.now().astimezone().isoformat(timespec="seconds"), day=day, cta=a.cta,
                               vertical=vertical)
    document = made.pop("document")
    written = _write(a, hub, day, document)
    made["summary"] = {"proposals": len(document["proposals"]), **Counter(p["status"] for p in document["proposals"])}
    return {"contract": contracts.PROPOSALS, "files": [written], "as_of": day, **made}


def candidates_of(path: str) -> dict:
    return _held(path, "adcopy.candidates-1.schema.json", "candidates_invalid")


def _held(path: str, name: str, code: str) -> dict:
    """The JSON file the Agent wrote, held to its schema of schemas/."""
    import contract_check
    schema = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
    try:
        doc = json.loads(_read(path).decode("utf-8-sig"))
    except ValueError as e:
        raise Refused(code, f"{path} is not JSON ({e})", ["fix the file"], file=path) from None
    problems = contract_check.validate(doc, schema, schema)
    if problems:
        raise Refused(code, f"{path}: {problems[0]}", [f"see schemas/{name}"], file=path)
    return doc


def do_pull(a) -> dict:
    if a.source != "storefront":
        raise Refused("source_unknown", f"{a.source} is not a source", ["pull storefront --shop-url https://HOST"], source_name=a.source)
    shop = storefront.shop_base(a.shop_url)
    found = storefront.products(shop)
    categories = storefront.categories(shop)
    pages = storefront.pages(found, shop, categories)
    if not pages:
        raise Refused("shop_empty", f"{shop} lists no product with a handle and a title", ["check the shop address"], shop=shop)
    day = datetime.date.today().isoformat()
    data = json.dumps({"shop": shop, "read_on": day, "products": found}, ensure_ascii=False).encode("utf-8")
    raw = store.data_dir() / "raw" / "storefront"
    raw.mkdir(parents=True, exist_ok=True)
    path = raw / f"{day}.{contracts.sha256(data)[:12]}.json"
    path.write_bytes(data)
    with closing(store.Store()) as db:
        db.keep_pages(shop, pages, day)
    return {"source": "storefront", "fetched": [_file(path, data)], "as_of": day,
            "summary": {"products": len(pages), "described": sum("description" in p for p in pages),
                        "categorized": sum("category" in p for p in pages)},
            "warnings": [] if categories is not None else [{"code": "shop_categories_not_read", "params": {}}]}


def do_doctor(a) -> dict:
    import ug_protocol
    checks = []

    def run(cid, fn):
        try:
            checks.append({"id": cid, "ok": True, "detail": fn()})
        except Exception as e:                      # a check says what it found; it never stops the others
            checks.append({"id": cid, "ok": False, "detail": str(e)[:200]})

    def protocol():
        return "protocol " + ug_protocol.__version__

    def tables():
        rules.categories(), rules.market_words()
        for name in PATTERN_LISTS:
            rules.patterns(name)
        return (f"{len(rules.banned_terms())} banned-term rows, {sum(r['status'] == 'confirmed' for r in rules.banned_terms())} confirmed; "
                f"{len(rules.draft_rules())} long-draft rows; {len(formulas.registry())} angles; {len(verticals.profiles())} category profiles; "
                f"{len(verticals.claim_rows())} category claim rows")

    def schemas():
        for cid in (*contracts.ACCEPTS, *contracts.PROVIDES):
            contracts.schema(cid)
        return f"{len(contracts.ACCEPTS) + len(contracts.PROVIDES)} contract schemas"

    def data():
        store.data_dir().mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=store.data_dir()):
            pass
        return str(store.data_dir())

    def database():
        done = store.migrate()
        return f"schema {done['to']}"

    for cid, fn in (("protocol", protocol), ("rule_tables", tables), ("contract_schemas", schemas), ("data_dir", data),
                    ("database", database)):
        run(cid, fn)
    if all(c["ok"] for c in checks):
        return {"checks": checks}
    failed = Refused("doctor_failed", ", ".join(c["id"] for c in checks if not c["ok"]) + " failed", ["doctor"])
    failed.extra = {"checks": checks}
    raise failed


def do_db(a) -> dict:
    return store.migrate()


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused("usage", message, ["--help"])


def parser() -> Parser:
    p = Parser(prog="adcopy", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="verb", required=True, parser_class=Parser)
    s = sub.add_parser("import")
    s.add_argument("contract"), s.add_argument("file"), s.set_defaults(fn=do_import)
    s = sub.add_parser("export")
    s.add_argument("contract")
    s.add_argument("--hub"), s.add_argument("--out"), s.add_argument("--candidates"), s.add_argument("--category")
    s.add_argument("--market"), s.add_argument("--channel", action="append"), s.add_argument("--cta"), s.add_argument("--day")
    s.add_argument("--draft"), s.add_argument("--text"), s.add_argument("--text-file"), s.add_argument("--language")
    s.add_argument("--page"), s.add_argument("--agreed", action="store_true")
    s.set_defaults(fn=do_export)
    s = sub.add_parser("pull")
    s.add_argument("source"), s.add_argument("--shop-url", required=True), s.set_defaults(fn=do_pull)
    sub.add_parser("doctor").set_defaults(fn=do_doctor)
    s = sub.add_parser("db")
    s.add_argument("what", choices=["migrate"]), s.set_defaults(fn=do_db)
    return p


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    argv = [x for x in argv if x != "--json"]
    head = {"verb": argv[0] if argv else "", "pack": contracts.PACK}
    if len(argv) > 1 and head["verb"] == "pull":
        head["source"] = argv[1]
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


if __name__ == "__main__":
    raise SystemExit(main())
