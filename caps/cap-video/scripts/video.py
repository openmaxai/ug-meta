#!/usr/bin/env python3
"""The video capability's verbs (protocol 12.9). With --json, stdout holds one JSON document; exit 0 done, 2 a named refusal.

    openmax-video export vrec.dissect/1 --video FILE (--out FILE | --hub DIR) [--lang auto] [--model small]
    openmax-video export vrec.elements/1 --video FILE (--out FILE | --hub DIR)
    openmax-video export recipe/2 --reading FILE --niche ID [--platform-posted P] [--results FILE] (--out FILE | --hub DIR)
                                            the forms taken-apart videos show; with ads.results/2 (--results, else the imported ones), which did well
    openmax-video export remake.brief/1 --reading FILE --brief FILE (--out FILE | --hub DIR)
                                            one taken-apart video as a remake brief, with how each shot is made
    openmax-video export shelf.delivery/1 --video FILE --product ID --platform ID --shelf DIR [--cover FILE] [--prefix VID]
                                            a finished video goes onto the shelf and gets the code it keeps
    openmax-video export shelf.delivery/1 --fit FILE --product ID --out DIR [--marks FILE [--without SIZE] [--accept PRINT [--refuse SIZE] [--approved-by WHO]]]
                                            a finished video in the sizes it lacks (4:5, 9:16): its shots are listed, marked, then
                                            a draft is made, looked at, and accepted before it is delivered
    openmax-video import creative.order/1 FILE      the orders of a creative role
    openmax-video export shelf.delivery/1 --batch ID --shelf DIR [--sources DIR] [--hub DIR] [--only ID]
                                            an order's creatives[] are cut from the client's files, words and AI mark drawn; a scene that
                                            `speaks` is made by the video gateway and paid under the grant; the rest is not_made
    openmax-video export spend.quote/1 (--out FILE | --hub DIR)           what a second of a speaking piece costs here now
    openmax-video import spend.grant/1 FILE [--from ROLE]      what a role lets this pack pay
    openmax-video export video.reuse_result/1 --order FILE (--out FILE | --hub DIR)   does a batch reuse more shots than the client's cap
    openmax-video export ads.creatives/1 (--out FILE | --hub DIR)          every video given a code
    openmax-video export adcut.delivery/1 (--out FILE | --hub DIR) [--date YYYY-MM-DD]     one day's videos with their files
    openmax-video import channels/1 FILE    what the channel role says a video must be (a misfit is said, never blocked)
    openmax-video import ads.results/2 FILE            the account's own results, kept for export recipe/2
    openmax-video import creative.learnings/1 FILE     the operator's won / lost per creative, kept (no verb reads it yet)
    openmax-video pull speech_model [--model small]      the model the speech reader hears with, once per host
    openmax-video music [--file FILE]                    how fast a track is and where to start it; without a file, the tracks anyone may use
    openmax-video pull music --id ID                     one of those tracks, once it is wanted
    openmax-video motions --form worn|held|placed [--proves WHAT]     the small movements that show one thing about a product, the tried ones
                                            first; nothing is made or paid
    openmax-video export motion.cards/1 --form worn|held|placed (--out FILE | --hub DIR)       every card of one form, as a file
    openmax-video doctor [--live]          the data folder, the tools, the readers, and whether the video gateway answers; --live asks the core too
    openmax-video db migrate

--hub defaults to $UG_HUB_DIR. VIDEO_DATA_DIR (absolute) holds the pack's own database and working folders.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sqlite3
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from videolib import brief, channels, contracts, core as core_door, creatives, db, dissect, elements_run, feedback, fit, gateway, limits, media, money, motions, music, orders, quote, readers, recipe, render, reuse, shelf, speech  # noqa: E402
from videolib.errors import CLI, Refused, warning  # noqa: E402


EXPORTS = (creatives.CREATIVES, creatives.DELIVERY, dissect.CONTRACT, elements_run.CONTRACT, recipe.CONTRACT, brief.CONTRACT, shelf.CONTRACT,
           quote.CONTRACT, reuse.CONTRACT, motions.CONTRACT)
IMPORTS = {channels.CONTRACT: channels.take, orders.CONTRACT: orders.take, feedback.RESULTS: feedback.take_results,
           feedback.LEARNINGS: feedback.take_learnings, money.GRANT: money.take_grant}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused("bad_arguments", message, [f"{self.prog} --help"])


def parser() -> Parser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    top = Parser(prog=CLI, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = top.add_subparsers(dest="verb", required=True, parser_class=Parser)
    exp = sub.add_parser("export", parents=[common])
    exp.add_argument("contract", choices=sorted(EXPORTS))
    exp.add_argument("--out", type=Path)
    exp.add_argument("--hub", type=Path)
    exp.add_argument("--video", type=Path, help="the video file to read")
    exp.add_argument("--lang", default="auto", help="vrec.dissect/1: the language spoken (en, zh ... or auto)")
    exp.add_argument("--model", default=speech.DEFAULT_MODEL, choices=speech.MODELS, help="vrec.dissect/1: the speech model")
    exp.add_argument("--product", help="shelf.delivery/1: the product's id")
    exp.add_argument("--platform", help="shelf.delivery/1: where the video goes (the ad side's platform id)")
    exp.add_argument("--shelf", type=Path, help="shelf.delivery/1: the asset shelf's folder")
    exp.add_argument("--cover", type=Path, help="shelf.delivery/1: a cover picture the client gave")
    exp.add_argument("--batch", help="shelf.delivery/1: make the order of this batch")
    exp.add_argument("--fit", type=Path, help="shelf.delivery/1: a finished video to have in 4:5 and 9:16, into --out/<id>/")
    exp.add_argument("--marks", type=Path, help="shelf.delivery/1 --fit: per view, the boxes that must not be cut (a JSON file)")
    exp.add_argument("--without", action="append", default=[], metavar="SIZE",
                     help="shelf.delivery/1 --fit: a size the client does not want (4x5 or 9x16)")
    exp.add_argument("--accept", metavar="PRINT", help="shelf.delivery/1 --fit: deliver the draft with this fingerprint")
    exp.add_argument("--refuse", action="append", default=[], metavar="SIZE",
                     help="shelf.delivery/1 --fit --accept: a size of the draft that is not good enough")
    exp.add_argument("--approved-by", metavar="WHO",
                     help="shelf.delivery/1 --fit --accept: who said yes to the sizes made (needed when one is delivered)")
    exp.add_argument("--only", action="append", default=[], metavar="ID",
                     help="shelf.delivery/1 --batch: make only this creative of the order now, the others in a later run")
    exp.add_argument("--order", type=Path, help="video.reuse_result/1: the video.reuse_order/1 file to judge")
    exp.add_argument("--sources", type=Path, action="append", default=[],
                     help="shelf.delivery/1 --batch: where the client's files are (default: the shelf)")
    exp.add_argument("--prefix", default=shelf.DEFAULT_PREFIX, help="shelf.delivery/1: the prefix of a new code")
    exp.add_argument("--reading", type=Path, help="recipe/2, remake.brief/1: the beats reading (beats/1)")
    exp.add_argument("--brief", type=Path, help="remake.brief/1: the brief's body, as the agent judged it")
    exp.add_argument("--niche", help="recipe/2: the niche the forms belong to")
    exp.add_argument("--platform-posted", dest="posted", action="append", default=[], help="recipe/2: a platform the videos were posted on")
    exp.add_argument("--results", type=Path, help="recipe/2: an ads.results/2 file, to say which forms did well (default: the imported results)")
    exp.add_argument("--form", choices=motions.FORMS, help="motion.cards/1: how the shot shows the product")
    exp.add_argument("--date", help="adcut.delivery/1: the delivery day (default today)")
    imp = sub.add_parser("import", parents=[common])
    imp.add_argument("contract", choices=sorted(IMPORTS))
    imp.add_argument("file", type=Path)
    imp.add_argument("--from", dest="role", help="spend.grant/1: the role that wrote the grants (default: its exchange folder's)")
    pull = sub.add_parser("pull", parents=[common])
    pull.add_argument("source", choices=["speech_model", "music"])
    pull.add_argument("--model", default=speech.DEFAULT_MODEL, choices=speech.MODELS)
    pull.add_argument("--id", action="append", default=[], help="pull music: a track `music` lists; may be repeated")
    song = sub.add_parser("music", parents=[common])
    song.add_argument("--file", type=Path, action="append", default=[], help="measure this file; may be repeated (default: the tracks anyone may use)")
    move = sub.add_parser("motions", parents=[common])
    move.add_argument("--form", required=True, choices=motions.FORMS, help="how the shot shows the product")
    move.add_argument("--proves", choices=sorted(motions.book()["proves"]), help="what the shot has to show (default: every card)")
    look = sub.add_parser("doctor", parents=[common])
    look.add_argument("--live", action="store_true", help="also call the core once (without it: only whether it is set up)")
    data = sub.add_parser("db", parents=[common])
    data.add_argument("action", choices=["migrate"])
    return top


def need(a, *names) -> None:
    gone = [f"--{n}" for n in names if getattr(a, n) is None]
    if gone:
        raise Refused("bad_arguments", f"export {a.contract} needs {', '.join(gone)}", [f"{CLI} export --help"])


def export(a) -> dict:
    if a.contract == quote.CONTRACT:
        return quote.export(out=a.out, hub=a.hub)
    if a.contract == motions.CONTRACT:
        need(a, "form")
        return motions.export(a.form, out=a.out, hub=a.hub)
    if a.contract == reuse.CONTRACT:
        need(a, "order")
        return reuse.export(a.order, out=a.out, hub=a.hub)
    if a.contract == creatives.CREATIVES:
        return creatives.export_creatives(out=a.out, hub=a.hub)
    if a.contract == creatives.DELIVERY:
        return creatives.export_delivery(day=a.date, out=a.out, hub=a.hub)
    if a.contract == shelf.CONTRACT and a.fit:
        need(a, "product", "out")
        return fit.export(a.fit, marks=a.marks, without=a.without, accept=a.accept, refuse=a.refuse, approved_by=a.approved_by, product=a.product, out=a.out)
    if a.contract == shelf.CONTRACT:                    # its file lives in the creative's folder on the shelf, nowhere else
        if a.batch is not None:
            need(a, "shelf")
            return orders.make(a.batch, shelf_dir=a.shelf, sources=a.sources, hub=a.hub, only=a.only)
        need(a, "video", "product", "platform", "shelf")
        return shelf.export(a.video, product=a.product, platform=a.platform, shelf_dir=a.shelf, cover=a.cover, prefix=a.prefix)
    if a.contract == recipe.CONTRACT:
        need(a, "reading", "niche")
        return recipe.export(a.reading, niche=a.niche, platforms=a.posted, results=a.results, out=a.out, hub=a.hub)
    if a.contract == brief.CONTRACT:
        need(a, "reading", "brief")
        return brief.export(a.reading, a.brief, out=a.out, hub=a.hub)
    need(a, "video")
    if a.contract == dissect.CONTRACT:
        return dissect.export(a.video, lang=a.lang, model=a.model, out=a.out, hub=a.hub)
    return elements_run.export(a.video, out=a.out, hub=a.hub)


def doctor(live: bool = False) -> dict:
    """What every verb needs is a check, the readers too: they come with the pack (the host installs them as the release
    lists them), so one missing is a broken install. The speech model and a font are warnings with the command that fetches them: the
    verbs say so too."""
    checks, warnings, todo = [], [], []

    def check(name: str, fn):
        try:
            ok, detail = fn()
        except (Refused, OSError, ValueError, sqlite3.Error, core_door.CoreError) as e:
            ok, detail = False, str(e)
            todo.extend(getattr(e, "next", []))
        checks.append({"id": name, "ok": ok, "detail": detail})

    def optional(name: str, fn, fix: str):
        try:
            found = fn()
        except (Refused, OSError):
            found = None
        if found:
            checks.append({"id": name, "ok": True, "detail": found})
        else:
            warnings.append(warning(f"{name}_missing", next=fix))

    def video_gateway():
        """Never a failed check: without one the pack still does everything but speaking pieces and generated clips, and it can be away for a while."""
        if not gateway.is_set():
            warnings.append(warning("video_gateway_missing", next=f"set {' and '.join(gateway.NAMES)} to have speaking pieces and generated clips made"))
            return
        try:
            rows = quote.rows(gateway.connect().usage())
        except Refused as e:
            warnings.append(warning("video_gateway_unusable", reason=e.code, detail=e.error))
            return
        priced = [r["id"] for r in rows if "unit_amount" in r]
        if priced:
            checks.append({"id": "video_gateway", "ok": True, "detail": f"answers; a price for {', '.join(priced)}"})
        else:
            warnings.append(warning("video_gateway_unusable", reason="price_not_configured",
                                    detail="it answers and has no price for a speaking video: none is made"))

    def protocol():
        import ug_protocol
        return True, f"protocol {ug_protocol.__version__} installed"

    def database():
        with db.session() as con:
            return True, f"{db.NAME} at version {db.version(con)}"

    def tool(name):
        path = media.find_tool(name)
        if not path:
            todo.append(f"install ffmpeg, or export VIDEO_{name.upper()}=/absolute/path/to/{name}")
        return bool(path), path or f"{name} not found"

    def reader(name, found):
        if not found:
            todo.append(readers.install())
        return bool(found), (found if isinstance(found, str) else name) if found else f"{name} not installed"

    def numbers():
        return True, f"{len(limits.numbers())} method numbers read"

    def core():
        door = core_door.connect()
        if not live:
            return True, "set up; not called (doctor --live calls it once)"
        door.call("video_check_shot_reuse", {"batch": [{"film": "doctor", "shots": ["1"]}]})
        return True, "the core answers"

    check("protocol", protocol)
    check("core", core)
    if core_door.key_not_kept():
        warnings.append(warning("core_key_not_kept", next=f"in this pack's folder: python3 scripts/host.py connections set {core_door.KEY} --stdin (the "
                                "key on standard input): only this session has it, a call from the background has none"))
    check("data_dir", database)
    check("method_numbers", numbers)
    for name in media.TOOLS:
        check(name, lambda name=name: tool(name))
    check("cut_reader", lambda: reader("PySceneDetect and OpenCV", dissect.scene_reader()))
    check("text_reader", lambda: reader("RapidOCR", elements_run.reader_ready()))
    check("speech_reader", lambda: reader("faster-whisper", speech.reader_version()))
    check("drawing", lambda: reader("Pillow", render.drawable()))
    optional("text_font", render.find_font, "export VIDEO_FONT=/absolute/path/to/a font with Chinese characters")
    optional("speech_model", lambda: f"{speech.DEFAULT_MODEL}: present" if speech.model_present(speech.DEFAULT_MODEL) else None,
             speech.FETCH)
    video_gateway()
    doc = {"checks": checks, "warnings": warnings}
    if not all(c["ok"] for c in checks):
        doc.update(ok=False, code="doctor_failed", error="a check failed", next=list(dict.fromkeys(todo)))
    return doc


def run(a) -> dict:
    if a.verb == "export":
        return {"contract": a.contract, **export(a)}
    if a.verb == "import":
        return {"contract": a.contract, **IMPORTS[a.contract](a.file, *([a.role] if a.role and a.contract == money.GRANT else []))}
    if a.verb == "pull" and a.source == "music":
        return {"source": a.source, "tracks": music.fetch(a.id)}
    if a.verb == "pull":
        fetched = speech.fetch(a.model)
        return {"source": a.source, "fetched": [{"path": str(p), "sha256": contracts.file_sha(p)} for p in fetched]}
    if a.verb == "music":
        return {"fps": render.FPS, **(music.files(a.file) if a.file else music.library())}
    if a.verb == "motions":
        return motions.find(a.form, a.proves)
    if a.verb == "doctor":
        return doctor(a.live)
    with contextlib.closing(db.open_file()) as con:
        done = db.migrate(con)
    return {"version": done["to"], **done}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    verb = next((w for w in argv if not w.startswith("-")), "doctor")
    a = None
    try:
        a = parser().parse_args(argv)
        doc = {"ok": True, "verb": a.verb, "pack": contracts.PACK, **run(a)}
    except Refused as e:
        doc = {"ok": False, "verb": verb, "pack": contracts.PACK, "code": e.code, "error": e.error, "next": e.next, "params": e.params,
               **({"source": a.source} if getattr(a, "source", None) else {})}
    if "--json" in argv:
        print(json.dumps(doc, ensure_ascii=False))
    else:
        print(json.dumps(doc, ensure_ascii=False, indent=1), file=sys.stdout if doc["ok"] else sys.stderr)
    return 0 if doc["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
