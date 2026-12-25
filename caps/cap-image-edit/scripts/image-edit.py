#!/usr/bin/env python3
"""The image editing capability's verbs (protocol 12.9): pictures worked on this host with its own algorithms and models; nothing new is
drawn and nothing is paid. With --json, stdout holds one JSON document; exit 0 done, 2 a named refusal.

    openmax-image-edit export shelf.delivery/1 --fit FILE --product ID --out DIR [--marks FILE [--without SIZE] [--accept PRINT [--refuse SIZE] [--approved-by WHO]]]
                                              a finished picture in the sizes it lacks (4:5, 9:16): it is shown with a grid, marked,
                                              then a draft is made, looked at, and accepted before it is delivered
             [--frame L,T,R,B] [--ground white|#RRGGBB]
                                              use only that part of it; one colour behind the subject in place of the photo's own
    openmax-image-edit import image.edit_order/1 FILE [--picture FILE]
                                              the editing jobs a role orders, and the source files they name by sha256 (beside the
                                              order, or given with --picture)
    openmax-image-edit export image.edit_result/1 --order ID [--from ROLE] [--hub DIR]
                                              does the order's jobs (cutout, unify_background, crop_from_page, print_resolution_check;
                                              what needs a paid model or a drawing is refused item by item) and answers
    openmax-image-edit pull background-model            fetches, once, the model --ground and place need (1.1 GB)
    openmax-image-edit place --on FILE --product FILE --box L,T,R,B --out FILE.png
                                              a product picture laid into a box of another picture: free, its own pixels
    openmax-image-edit place --on SCENE --product FILE --foot X,Y --horizon Y --height-mm N --camera-mm N [--frame L,T,R,B] --out FILE.png
                                              the product standing on the floor of a scene, as big as it is there, with its shadow
    openmax-image-edit headline --on FILE [--on FILE x3] --title TEXT [--line TEXT] [--ground #RRGGBB] [--ink #RRGGBB] --out FILE.png
                                              a title and a line over one picture or four, 1080x1350; only the words given
    openmax-image-edit headline --over FILE --keep L,T,R,B [--keep ...] --title TEXT [--line TEXT] [--ground #RRGGBB] [--ink #RRGGBB] --out FILE.png
                                              the words straight on one photo, in the room no --keep box (a share box that must stay whole,
                                              as in --marks) reaches; --ground backs them only where they would not read; no room: no_room_for_words
    openmax-image-edit doctor [--live]        self-check; only --live asks the core service (one made-up question)

IMAGE_EDIT_DATA_DIR (absolute) holds the background model and the drafts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import core, data, edit, fit, ground, headline, orders, place, reader, shelf, work  # noqa: E402
from lib.errors import Refused  # noqa: E402

PACK = "image-edit"
CLI = "openmax-image-edit"


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused("bad_arguments", message, [f"{CLI} {self.prog.split()[-1]} --help"])


def parser() -> Parser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    top = Parser(prog=CLI, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = top.add_subparsers(dest="verb", required=True, parser_class=Parser)
    imp = sub.add_parser("import", parents=[common])
    imp.add_argument("contract", choices=[orders.ORDER])
    imp.add_argument("file", type=Path)
    imp.add_argument("--picture", type=Path, action="append", help="a source file the order names by sha256")
    exp = sub.add_parser("export", parents=[common])
    exp.add_argument("contract", choices=[shelf.CONTRACT, orders.RESULT])
    exp.add_argument("--order", help="image.edit_result/1: the order to answer")
    exp.add_argument("--from", dest="role", help="image.edit_result/1: whose order, when two roles use one id")
    exp.add_argument("--hub", type=Path, help="image.edit_result/1: the exchange (default $UG_HUB_DIR)")
    exp.add_argument("--fit", type=Path, help="shelf.delivery/1: a finished picture to have in 4:5 and 9:16, into --out/<id>/")
    exp.add_argument("--product", help="shelf.delivery/1: the product's id")
    exp.add_argument("--out", type=Path, help="shelf.delivery/1: where the delivery goes")
    exp.add_argument("--marks", type=Path, help="the boxes that must not be cut (a JSON file)")
    exp.add_argument("--without", action="append", default=[], metavar="SIZE", help="a size the client does not want (4x5 or 9x16)")
    exp.add_argument("--accept", metavar="PRINT", help="deliver the draft with this fingerprint")
    exp.add_argument("--refuse", action="append", default=[], metavar="SIZE", help="with --accept: a size of the draft that is not good enough")
    exp.add_argument("--approved-by", metavar="WHO", help="with --accept: who said the made sizes are good (needed when one is delivered)")
    exp.add_argument("--frame", metavar="L,T,R,B", help="the only part of the picture that may be used")
    exp.add_argument("--ground", metavar="COLOUR", help="white or #RRGGBB behind the subject, in place of what is there")
    pull = sub.add_parser("pull", parents=[common])
    pull.add_argument("source", choices=[ground.SOURCE])
    put = sub.add_parser("place", parents=[common], help="lay a product picture into a box of another picture: free, its own pixels")
    put.add_argument("--on", type=Path, required=True, help="the picture it goes on")
    put.add_argument("--product", type=Path, required=True, help="the product alone, see-through or on one plain colour")
    put.add_argument("--box", metavar="L,T,R,B", help="where it goes, as shares of the picture (0 to 1)")
    put.add_argument("--foot", metavar="X,Y", help="in place of --box: the middle of its foot on the floor, as shares of the picture")
    put.add_argument("--horizon", type=float, metavar="Y", help="with --foot: how far down the scene's horizon is, as a share")
    put.add_argument("--height-mm", type=float, metavar="N", help="with --foot: how tall the product is")
    put.add_argument("--camera-mm", type=float, metavar="N", help="with --foot: how high the camera stood when the product was photographed")
    put.add_argument("--frame", metavar="L,T,R,B", help="with --foot: the only part of the scene that is kept (the other shares stay the whole scene's)")
    put.add_argument("--out", type=Path, required=True, help="the .png to write")
    words = sub.add_parser("headline", parents=[common], help="a title and a line over one picture or four (1080x1350), or straight on one photo")
    words.add_argument("--on", type=Path, action="append", default=[], help="the picture under the words; given four times, four small ones")
    words.add_argument("--over", type=Path, help="in place of --on: the one photo the words are laid straight on, which keeps its size")
    words.add_argument("--keep", action="append", default=[], metavar="L,T,R,B", help="with --over: a box that must stay whole (the product, a face, "
                                                                                      "a mark), shares of the photo; given as often as needed")
    words.add_argument("--title", required=True)
    words.add_argument("--line", default="")
    words.add_argument("--ground", metavar="COLOUR", default=None, help="behind the words (default #0F2B2B), or with --over what backs "
                                                                         "them where the photo is too busy to read them on: white or #RRGGBB")
    words.add_argument("--ink", metavar="COLOUR", default="white", help="the words: white or #RRGGBB")
    words.add_argument("--out", type=Path, required=True, help="the .png to write")
    check = sub.add_parser("doctor", parents=[common], help="self-check of this install")
    check.add_argument("--live", action="store_true", help="also ask the core service, with one made-up question (needs its key)")
    return top


def doctor(live: bool = False) -> dict:
    """A protocol or a library that is not installed, or numbers that do not read, fail it; a missing background model is a warning.
    The core's key is needed only by the jobs of an editing order: without it doctor passes and says which jobs those are.
    The core is asked only with `live`; without it the key is read and nothing is sent."""
    checks, warnings = [], []

    def check(name: str, fn):
        try:
            ok, detail = fn()
        except (Refused, OSError, ValueError) as e:
            ok, detail = False, str(e)
        checks.append({"id": name, "ok": ok, "detail": detail})

    def protocol():
        import ug_protocol
        return True, f"protocol {ug_protocol.__version__} installed"

    def numbers():
        fit.limits()
        return True, "the numbers of --fit read"

    def libraries():
        gone = reader.missing(tuple(dict.fromkeys(reader.NEED + work.NEED + edit.NEED)))
        return not gone, f"not installed: {', '.join(gone)} (next: {reader.install()})" if gone else "the picture libraries are present"

    def core_answers():
        if not live:
            core.call(None)
            return True, "没有实测，加 --live 才测"
        core.call("image_judge_cutout", {"plainShare": 0.5, "subjectShare": 0.5})
        return True, "the core answers"

    check("protocol", protocol)
    check("data_dir", lambda: (True, str(data.data_dir())))
    check("numbers", numbers)
    check("libraries", libraries)
    try:
        have = ground.have()
    except Refused:
        have = True                                         # the data folder is already said to be wrong
    if not have:
        warnings.append({"code": "background_model_missing", "params": {"next": ground.NEXT[0]}})
    if core.key_missing():
        warnings.append({"code": "core_key_missing", "params": {"needed_by": core.NEEDED_BY, "not_needed_by": core.NOT_NEEDED_BY, "next": core.SET}})
    else:
        check("core", core_answers)
        if core.key_not_kept():
            warnings.append({"code": "core_key_not_kept", "params": {"next": core.SET}})
    doc = {"checks": checks, "warnings": warnings}
    if not all(c["ok"] for c in checks):
        doc.update(ok=False, code="doctor_failed", error="a check failed", next=[f"{CLI} doctor{' --live' if live else ''} --json"])
    return doc


def need(a, *names) -> None:
    gone = [f"--{n}" for n in names if getattr(a, n) is None]
    if gone:
        raise Refused("bad_arguments", f"export {a.contract} needs {', '.join(gone)}", [f"{CLI} export --help"])


def run(a) -> dict:
    if a.verb == "import":
        return {"contract": a.contract, **orders.take_order(a.file, a.picture)}
    if a.verb == "export" and a.contract == orders.RESULT:
        need(a, "order")
        return {"contract": a.contract, **orders.export_result(a.order, hub=a.hub, producer=a.role)}
    if a.verb == "export":
        need(a, "fit", "product", "out")
        return {"contract": a.contract, **fit.export(a.fit, marks=a.marks, without=a.without, accept=a.accept, refuse=a.refuse,
                                                     product=a.product, out=a.out, frame=a.frame, ground=a.ground,
                                                     approved_by=a.approved_by)}
    if a.verb == "pull":
        got = ground.pull()
        got["fetched"] = [{"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in got["fetched"]]
        return {"source": a.source, **got}
    if a.verb == "place":
        return place.place(a.on, a.product, a.out, a.box, a.foot, a.horizon, a.height_mm, a.camera_mm, a.frame)
    if a.verb == "headline":
        return headline.headline(a.on, a.title, a.line, a.ground, a.ink, a.out, over=a.over, keep=a.keep)
    return doctor(a.live)


def _source(argv: list[str]) -> str:
    """The source of a pull the parser refused: the first word after `pull` shaped like a source's name (result-1), else "unknown"."""
    words = [w for w in argv if not w.startswith("-")][1:]
    return next((w for w in words if re.fullmatch(r"[a-z][a-z0-9_-]*", w)), "unknown")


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
