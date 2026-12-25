#!/usr/bin/env python3
"""The image capability's verbs (protocol 12.9). With --json, stdout holds one JSON document; exit 0 done, 2 a named refusal.

    image.py import ads.demand/1 FILE         what the operator wants made; answers with the open picture requests
    image.py import ads.library/1 FILE        other advertisers' image ads, to learn their layouts
    image.py import channels/1 FILE           where the channel's interface covers a picture
    image.py import ads.results/2 FILE        the operator's scores of the account's creatives
    image.py import creative.learnings/1 FILE the operator's won / lost
    image.py import image.edit_order/1 FILE [--picture FILE]
                                              pictures a role orders edited or drawn; the files it names by sha256 (reference
                                              photos, sources) lie beside FILE or are named
    image.py import spend.grant/1 FILE [--from ROLE]
                                              what a role lets this capability pay for them
    image.py export image.edit_result/1 --order ID [--from ROLE] [--hub DIR]
                                              edits and draws one order, paying only what a grant covers, and answers
    image.py export spend.quote/1 [--hub DIR] what each provider here costs and what the open orders would
    image.py pull shelf --dir DIR             which creative was made from which form (delivery notes, read only)
    image.py export image.recipe/1 --niche ID (--out FILE | --hub DIR) [--params FILE]
    image.py export shelf.delivery/1 --picture FILE [--picture FILE] --shelf DIR (--product ID | --request ID)
             [--words FILE] [--claims FILE] [--form ID] [--maker NAME --source FILE] [--prefix IMG]
                                              finished pictures of one creative go onto the shelf and get the code they keep
    image.py doctor
    image.py db migrate

--hub defaults to $UG_HUB_DIR. IMAGE_DATA_DIR (absolute) holds the pack's own database and the library pictures.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import channels, db, delivery, demand, feedback, library, orders, params, reader, recipe  # noqa: E402
from lib import frames, gateway  # noqa: E402
from lib.errors import Refused  # noqa: E402

PACK = "image"
ROOT = Path(__file__).resolve().parents[1]
IMPORTS = {"ads.demand/1": demand.take, "ads.library/1": library.take, "ads.results/2": feedback.take_results, "channels/1": channels.take,
           "creative.learnings/1": feedback.take_learnings, orders.ORDER: orders.take_order, orders.GRANT: orders.take_grant}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused("bad_arguments", message, [f"python3 scripts/image.py {self.prog.split()[-1]} --help"])


PULL_SOURCES = ["shelf"]

def parser() -> Parser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    top = Parser(prog="image.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = top.add_subparsers(dest="verb", required=True, parser_class=Parser)
    imp = sub.add_parser("import", parents=[common])
    imp.add_argument("contract", choices=sorted(IMPORTS))
    imp.add_argument("file", type=Path)
    imp.add_argument("--picture", type=Path, action="append", help="image.edit_order/1: a reference picture it names by sha256")
    imp.add_argument("--from", dest="role", help="spend.grant/1: the role that wrote the grants")
    exp = sub.add_parser("export", parents=[common])
    exp.add_argument("contract", choices=[recipe.CONTRACT, delivery.CONTRACT, orders.RESULT, orders.QUOTE])
    exp.add_argument("--niche", help="image.recipe/1: which niche the forms are for")
    exp.add_argument("--out", type=Path)
    exp.add_argument("--hub", type=Path)
    exp.add_argument("--params", help="image.recipe/1: the role's params/image.yaml")
    exp.add_argument("--picture", type=Path, action="append", help="shelf.delivery/1: a finished picture, once per size")
    exp.add_argument("--shelf", type=Path, help="shelf.delivery/1: the asset shelf's folder")
    exp.add_argument("--product", help="shelf.delivery/1: the product's id (default: the request's)")
    exp.add_argument("--request", help="shelf.delivery/1: the ads.demand/1 request this creative answers")
    exp.add_argument("--words", type=Path, help='shelf.delivery/1: JSON {"<picture file name>": [{"text": ..., "lang": ...}]}')
    exp.add_argument("--claims", type=Path, help="shelf.delivery/1: JSON list of what the picture states (promotion, date, price)")
    exp.add_argument("--form", help="shelf.delivery/1: the image.recipe/1 form it was made from")
    exp.add_argument("--maker", default="person", help="shelf.delivery/1: who made it (default person)")
    exp.add_argument("--source", type=Path, action="append", help="shelf.delivery/1: a picture it was made from")
    exp.add_argument("--prefix", default=delivery.DEFAULT_PREFIX, help="shelf.delivery/1: the prefix of a new code")
    exp.add_argument("--order", help="image.edit_result/1: the order to answer")
    exp.add_argument("--from", dest="role", help="image.edit_result/1: whose order, when two roles use one id")
    pull = sub.add_parser("pull", parents=[common])
    pull.add_argument("source", choices=PULL_SOURCES)
    pull.add_argument("--dir", type=Path)
    sub.add_parser("doctor", parents=[common])
    data = sub.add_parser("db", parents=[common])
    data.add_argument("action", choices=["migrate"])
    return top


def need(a, *names) -> None:
    gone = [f"--{n}" for n in names if getattr(a, n) is None]
    if gone:
        raise Refused("bad_arguments", f"export {a.contract} needs {', '.join(gone)}", ["python3 scripts/image.py export --help"])


def export(a) -> dict:
    if a.contract == delivery.CONTRACT:                 # its file lives in the creative's folder on the shelf, nowhere else
        need(a, "picture", "shelf")
        return delivery.export(a.picture, shelf_dir=a.shelf, product=a.product, request_id=a.request, words=a.words,
                               claims=a.claims, form=a.form, maker=a.maker, sources=a.source, prefix=a.prefix)
    if a.contract == orders.RESULT:
        need(a, "order")
        return orders.export_result(a.order, hub=a.hub, producer=a.role)
    if a.contract == orders.QUOTE:
        return orders.export_quote(hub=a.hub)
    need(a, "niche")
    hub = a.hub or (None if a.out else os.environ.get("UG_HUB_DIR", "").strip() or None)
    return recipe.export(niche=a.niche, params=params.load(a.params), out=a.out, hub=Path(hub) if hub else None)


def doctor() -> dict:
    """A protocol or a reading library that is not installed, or a broken database, fails it (the libraries are runtime
    dependencies the host installs with the pack); a video gateway that is not set or cannot be used now is a warning."""
    checks, warnings = [], []

    def check(name: str, fn):
        try:
            ok, detail = fn()
        except (Refused, OSError, ValueError, sqlite3.Error) as e:
            ok, detail = False, str(e)
        checks.append({"id": name, "ok": ok, "detail": detail})

    def protocol():
        import ug_protocol
        return True, f"protocol {ug_protocol.__version__} installed"

    def database():
        with db.session() as con:
            have = db.version(con)
        return True, f"{db.NAME} at version {have}"

    def numbers():
        reader.numbers(), reader.patterns()
        return True, "reader numbers and patterns read"

    check("protocol", protocol)
    check("data_dir", database)
    check("reader_numbers", numbers)
    gone = reader.missing()
    checks.append({"id": "reader_libraries", "ok": not gone,
                   "detail": f"not installed: {', '.join(gone)} (next: {reader.install()})" if gone else "image reader libraries present"})
    try:                                                    # reading what the account pays costs nothing
        offer = frames.Route().provider()
        if offer is None or offer.unit_amount is None:
            warnings.append({"code": "gateway_price_missing", "params": {"provider": frames.ID, "sku": "enabled, no price" if offer else "none enabled"}})
        else:
            checks.append({"id": "video_gateway", "ok": True, "detail": f"the video gateway answers: {offer.unit_amount} CNY a picture"})
    except gateway.GatewayError as e:
        warnings.append({"code": e.code, "params": {"provider": frames.ID, "why": e.error}})
    doc = {"checks": checks, "warnings": warnings}
    if not all(c["ok"] for c in checks):
        doc.update(ok=False, code="doctor_failed", error="a check failed", next=[f"python3 {__file__} doctor --json"])
    return doc


def run(a) -> dict:
    if a.verb == "import":
        extra = {orders.ORDER: (a.picture,), orders.GRANT: (a.role,)}.get(a.contract, ())
        got = IMPORTS[a.contract](a.file, *extra)
        return {"contract": a.contract, **got}
    if a.verb == "export":
        return {"contract": a.contract, **export(a)}
    if a.verb == "pull":
        if a.dir is None:
            raise Refused("bad_arguments", "pull shelf needs --dir", ["python3 scripts/image.py pull shelf --dir DIR"])
        got = feedback.pull_shelf(a.dir)
        got["fetched"] = [{"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in got["fetched"]]
        return {"source": a.source, **got}
    if a.verb == "doctor":
        return doctor()
    con = sqlite3.connect(db.data_dir() / db.NAME) if (db.data_dir() / db.NAME).is_file() else None
    if con is None:
        with db.session() as made:
            return {"version": db.version(made), "from": 0, "to": db.version(made), "backup": None}
    try:
        moved = db.migrate(con)
        return {"version": moved["to"], **moved}
    finally:
        con.close()


def _source(argv: list[str]) -> str:
    """The source of a pull the parser refused: the first declared one named after `pull`, else the first word after it that is
    shaped like a source's name (result-1), else "unknown"."""
    words = [w for w in argv if not w.startswith("-")][1:]
    return next((w for w in words if w in PULL_SOURCES), next((w for w in words if re.fullmatch(r"[a-z][a-z0-9_-]*", w)), "unknown"))


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    verb = next((w for w in argv if not w.startswith("-")), "doctor")
    a = None
    try:
        a = parser().parse_args(argv)
        doc = {"ok": True, "verb": a.verb, "pack": PACK, **run(a)}
    except Refused as e:
        doc = {"ok": False, "verb": verb, "pack": PACK, "code": e.code, "error": e.error, "next": e.next, "params": e.params}
        if verb == "pull":                                 # result-1 wants the source on every pull, a refusal too
            doc["source"] = getattr(a, "source", "") or _source(argv)
    if "--json" in argv:
        print(json.dumps(doc, ensure_ascii=False))
    else:
        print(json.dumps(doc, ensure_ascii=False, indent=1), file=sys.stdout if doc["ok"] else sys.stderr)
    return 0 if doc["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
