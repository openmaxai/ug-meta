"""`headline`: a title and a line of text, the words as given, nothing else written or drawn. Two ways: on a colour over one picture or four
(4:5), or straight over one photo (`--over`) where no box that must stay whole is."""

from __future__ import annotations

import hashlib
import re
import tempfile
from pathlib import Path

from lib import contracts, fit, ground, work
from lib.errors import Refused

FONTS = Path(__file__).resolve().parent / "fonts"


BLOCK_GROUND = "#0F2B2B"


def luminance(rgb: list[int]) -> float:
    c = [v / 255 / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def headline(on: list[Path], title: str, line: str, colour: str | None, ink: str, out: Path, *, over: Path | None = None,
             keep: list[str] | None = None) -> dict:
    if over is not None:
        if on:
            raise Refused("bad_arguments", "headline takes --on (words on a colour over pictures) or --over (words on the photo), not both")
        return overlay(over, keep or [], title, line, colour or BLOCK_GROUND, ink, out)
    if keep:
        raise Refused("bad_arguments", "--keep goes with --over: the words on a colour never touch the picture")
    if not on:
        raise Refused("bad_arguments", "headline needs --on (words on a colour over pictures) or --over (words on the photo)")
    colour = colour or BLOCK_GROUND
    if len(on) not in (1, 4):
        raise Refused("pictures_count", f"--on was given {len(on)} times; one picture or four go under the words", count=len(on))
    title, line = (re.sub(r"[ \t\r\n\f\v]+", " ", x).strip(" ") for x in (title, line))       # a no-break space stays
    if not title.replace("\u00ad", "").strip():
        raise Refused("title_missing", "--title is empty")
    if out.suffix.lower() != ".png":
        raise Refused("out_not_png", f"--out is {out}; it is a .png file", file=str(out))
    back, front = ground.colour(colour), ground.colour(ink)
    for path in on:
        if not path.is_file():
            raise Refused("file_unreadable", f"{path} is not a file here", file=str(path))
        if work.same(out, path):
            raise Refused("source_in_out", f"{out} is a picture this reads: name another file", file=str(out))
    work.require()
    with tempfile.TemporaryDirectory() as tmp:
        made = Path(tmp) / "made.png"
        got = work.run(on[0], made, {"op": "headline", "more": [str(p) for p in on[1:]], "title": title, "line": line,
                                     "ground": back, "ink": front, "fonts": str(FONTS)})
        if got is None:
            raise Refused("headline_failed", "the work did not finish on this host (is there enough memory?)")
        if got["kind"] != "picture":
            raise Refused("source_unreadable", "one of the pictures cannot be read as a picture", files=[str(p) for p in on])
        if got.get("why") == "letters_missing":
            raise Refused("letters_missing", f"the font has no {' '.join(got['what'])}", letters=got["what"])
        if got.get("why"):
            raise Refused("words_too_long", "the words do not fit: shorten them, or put a soft hyphen (U+00AD) where a long word may break")
        body = made.read_bytes()
    try:
        contracts.put(out, body)
    except OSError as e:
        raise Refused("out_unwritable", f"{out} cannot be written: {e.__class__.__name__}", file=str(out)) from None
    return {"files": [{"path": str(out), "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body), "written": True}],
            "px": {"width": got["size"][0], "height": got["size"][1]}, "scale": got["scale"], "title_px": got["title_px"]}


def overlay(over: Path, keep: list[str], title: str, line: str, colour: str, ink: str, out: Path) -> dict:
    """The words straight on `over`, never on a keep box; `colour` is what backs them only where they would not read."""
    title, line = (re.sub(r"[ \t\r\n\f\v]+", " ", x).strip(" ") for x in (title, line))
    if not title.replace("\u00ad", "").strip():
        raise Refused("title_missing", "--title is empty")
    if out.suffix.lower() != ".png":
        raise Refused("out_not_png", f"--out is {out}; it is a .png file", file=str(out))
    if not keep:
        raise Refused("keep_missing", "--over needs at least one --keep: the box that must stay whole (LEFT,TOP,RIGHT,BOTTOM as shares)")
    boxes = [fit.box(text, "keep", "a box that must stay whole") for text in keep]
    back, front = ground.colour(colour), ground.colour(ink)
    if max(luminance(back), luminance(front)) + 0.05 < 3 * (min(luminance(back), luminance(front)) + 0.05):
        raise Refused("colours_too_close", f"--ink {ink} cannot be read on --ground {colour}, which backs the words where the photo is too busy: "
                      "take colours that differ more")
    if not over.is_file():
        raise Refused("file_unreadable", f"{over} is not a file here", file=str(over))
    if work.same(out, over):
        raise Refused("source_in_out", f"{out} is the picture this reads: name another file", file=str(out))
    work.require()
    with tempfile.TemporaryDirectory() as tmp:
        made = Path(tmp) / "made.png"
        got = work.run(over, made, {"op": "overlay", "keep": boxes, "title": title, "line": line, "ground": back, "ink": front,
                                    "fonts": str(FONTS)})
        if got is None:
            raise Refused("headline_failed", "the work did not finish on this host (is there enough memory?)")
        if got["kind"] != "picture":
            raise Refused("source_unreadable", f"{over} cannot be read as a picture", file=str(over))
        if got.get("why") == "letters_missing":
            raise Refused("letters_missing", f"the font has no {' '.join(got['what'])}", letters=got["what"])
        if got.get("why") == "words_too_long":
            raise Refused("words_too_long", "the words do not fit even with no box to keep: shorten them, or put a soft hyphen (U+00AD) where a "
                          "long word may break")
        if got.get("why") == "no_room_for_words":
            most = {"width": 1.0, "height": got["most"]}
            raise Refused("no_room_for_words", "no room is left for the words beside the boxes that must stay whole: a smaller box, fewer of them, "
                          f"or shorter words; one box up to {most['height']:.3f} of the picture's height leaves room wherever it stands",
                          keep_most=most)
        body = made.read_bytes()
    try:
        contracts.put(out, body)
    except OSError as e:
        raise Refused("out_unwritable", f"{out} cannot be written: {e.__class__.__name__}", file=str(out)) from None
    return {"files": [{"path": str(out), "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body), "written": True}],
            "px": {"width": got["size"][0], "height": got["size"][1]}, "title_px": got["title_px"], "words": got["words"],
            "backing": got["backing"]}
