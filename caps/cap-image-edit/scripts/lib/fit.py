"""`export shelf.delivery/1 --fit`: the sizes a client's finished picture lacks, 4:5 and 9:16, made from it and accepted before they are
delivered. Three runs of one command:

    (no --marks)        one picture of the whole, with a grid, for the Agent to mark
    --marks FILE        the tool picks how each size is made, writes a draft and check.jpg into its own data folder
    --accept PRINT      the draft the Agent looked at is delivered: <out>/FIT-<8 hex>/ with the size files, then sources.json

Each size is `whole` (the picture has it), `crop` (one window holds everything marked, and every word the text reader finds), `blur`
(the whole picture on its own blur, also where a cut to 9:16 would put a word under the app's own buttons) or `none` with a reason. The picture is never enlarged.

`--frame` names the only part of the picture that may be used: nothing outside it is in any size. `--ground` puts one colour behind the
subject (lib/ground.py); a size that needs more room then gets more of that colour (`ground`), not a blur.

The id comes from the picture's own bytes, with the frame, the ground and the sizes the client does not want when there are any, so
doing one again is no second creative. The video capability has the same commands, files, reasons and note fields, with one view per
shot.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

from lib import contracts, data as folders, fit_worker, reader, shelf, work
from lib import ground as behind
from lib.errors import Refused

CLI = "openmax-image-edit"
MAKER = "placement-fit"                         # who places the ads knows by it that a person looks before it runs
SIZES = {"4x5": (4, 5), "9x16": (9, 16)}
SUBJECT = 0.01, 0.97                            # the share of a photo its subject can take
MADE = ("crop", "blur", "ground")               # the sizes that are a new file
# what Reels lays its own buttons and texts over, as shares of a 9:16 from its top and its bottom. Several ad tools list these numbers;
# Meta's own help only says to keep the edges free. Stories covers less at the bottom, and the same file runs in both
COVERED = 0.14, 0.35
SHEET = Path(__file__).resolve().parent / "sheet_worker.py"
LIMITS = Path(__file__).resolve().parent / "limits.json"
LIMITS_SCHEMA = Path(__file__).resolve().parents[2] / "schemas" / "limits-1.schema.json"
COLOURS = {"frame": "#ffffff", "mark": "#00e000", "words": "#ffd000", "4x5": "#ff2020", "9x16": "#20b0ff", "covered": "#ff00ff"}
SHEET_HEIGHT = 960


def limits() -> dict:
    doc, schema = json.loads(LIMITS.read_text("utf-8")), json.loads(LIMITS_SCHEMA.read_text("utf-8"))
    if found := contracts.contract_check.validate(doc, schema, schema):
        raise ValueError(f"{LIMITS.name}: {'; '.join(found[:3])}")
    return doc


def box(text: str | None, name: str, what: str) -> list[float]:
    """LEFT,TOP,RIGHT,BOTTOM as shares of the picture, 0 to 1."""
    try:
        left, top, right, bottom = got = [float(x) for x in (text or "").split(",")]
        if 0 <= left < right <= 1 and 0 <= top < bottom <= 1:
            return got
    except ValueError:
        pass
    raise Refused(f"{name}_invalid", f"--{name} is {text!r}; it is {what}, LEFT,TOP,RIGHT,BOTTOM as shares of the "
                  "picture from its top left corner, such as 0.2,0,0.8,1", value=text)


def worked(source: Path, out: Path, cfg: dict) -> dict:
    got = work.run(source, out, cfg)
    if got is None or got["kind"] != "picture":
        raise Refused("source_unreadable", f"{source} cannot be read as a picture", file=str(source))
    return got


def hidden(h: int, to: tuple, said: list[list[float]]) -> bool:
    """Would the app cover a word of `said` (shares of a picture h high) once the cut `to` fills a phone's screen?"""
    top, high = to[1], to[3] - to[1]
    return any(b[1] * h < top + COVERED[0] * high or b[3] * h > top + (1 - COVERED[1]) * high for b in said)


def choose(w: int, h: int, size: str, keep: list[float], said: list[list[float]],
           declined: list[str]) -> tuple[str, tuple | None, str | None]:
    """(how, the cut in pixels, why none) of one size of a w x h picture; `keep` and the words `said` in shares of it."""
    how, to = fit_worker.shape(w, h, SIZES[size], keep)
    if how == "whole":
        return how, None, None
    if size in declined:
        return "none", None, "client_declined"
    least = limits()["fit_min_width"]
    if min(w, h) < least:
        return "none", None, "source_too_small"
    if how == "crop" and to[2] - to[0] >= least and not (size == "9x16" and hidden(h, to, said)):
        return how, to, None
    fw, fh = fit_worker.frame_of(w, h, SIZES[size])
    if w * h / (fw * fh) < limits()["fit_min_share"]:
        return "none", None, "share_too_small"
    return "blur", None, None


def sheet(cells: list[dict], label: str, out: Path, *, grid: bool = False) -> str:
    """One row of labelled pictures with boxes on them, as a JPEG (sheet_worker.py: this process imports no Pillow)."""
    job = json.dumps({"rows": [{"label": label, "cells": cells}], "height": SHEET_HEIGHT, "grid": grid, "out": str(out)})
    try:
        r = subprocess.run([reader.python(), "-I", str(SHEET)], input=job, capture_output=True, text=True, timeout=300)
        why = None if r.returncode == 0 and out.is_file() else (r.stderr.strip().splitlines() or ["no picture"])[-1][:200]
    except (OSError, subprocess.TimeoutExpired) as e:
        why = type(e).__name__
    if why:
        raise Refused("drawing_failed", f"the sheet could not be drawn: {why}", [reader.install()])
    return str(out)


def framed(part: list[float] | None) -> list[dict]:
    """The line round --frame on a sheet."""
    return [{"box": part, "colour": COLOURS["frame"]}] if part else []


# the words

def is_word(text: str) -> bool:
    """A lone Latin letter or digit is what the reader makes of a ring, a button or a lens; one Chinese character is a word."""
    said = [c for c in text if c.isalnum()]
    return len(said) > 1 or any(ord(c) >= 0x2E80 for c in said)


def union(boxes: list[list[float]]) -> list[float]:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def joined(boxes: list[list[float]]) -> list[list[float]]:
    """Boxes that overlap, as one."""
    out: list[list[float]] = []
    for new in boxes:
        while other := next((o for o in out if o[0] < new[2] and new[0] < o[2] and o[1] < new[3] and new[1] < o[3]), None):
            out.remove(other)
            new = union([other, new])
        out.append(new)
    return out


def words(picture: Path, part: list[float]) -> tuple[dict, list]:
    """({"1": boxes} of the words the text reader finds in the part of the picture that is used, the same words whole as they stand on
    the picture): a word the frame cuts through is held as far as it is inside, and check.jpg shows it whole across the frame's line.
    Tiny ones are left out. A reader that cannot run is a refusal."""
    if gone := reader.missing():
        raise Refused("ocr_missing", f"the text reader is not installed: {', '.join(gone)}", [reader.install()], missing=gone)
    try:
        lines = reader.lines(picture, limits()["ocr_max_side"], limits()["ocr_min_conf"])
    except ValueError as e:
        raise Refused("ocr_failed", f"the text reader could not read the picture: {e}", [reader.install()]) from None
    found, whole = [], []
    for line in lines:
        x, y, w, h = line["box"]
        got = [round(min(max(n, lo), hi), 4) for n, lo, hi in
               ((x, part[0], part[2]), (y, part[1], part[3]), (x + w, part[0], part[2]), (y + h, part[1], part[3]))]
        if is_word(line["text"]) and h >= limits()["fit_text_min_h"] and got[0] < got[2] and got[1] < got[3]:
            found.append(got)
            whole.append([x, y, x + w, y + h])
    return ({"1": joined(found)} if found else {}), whole


# the marks

def read_marks(path: Path, part: list[float]) -> dict:
    """{"marks": {"1": [[left, top, right, bottom], ...]}}, shares of the picture, at least one box, each inside --frame."""
    def invalid(why: str) -> Refused:
        return Refused("marks_invalid", f"{path}: {why}; it is {{\"marks\": {{\"1\": [[LEFT,TOP,RIGHT,BOTTOM], ...]}}}}, shares of "
                       "the picture 0 to 1 from its top left corner", file=str(path))
    try:
        marks = json.loads(path.read_text("utf-8-sig"))["marks"]
        if not isinstance(marks, dict):
            raise TypeError
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise invalid(f"cannot be read ({type(e).__name__})") from None
    if strange := sorted(set(marks) - {"1"}):
        raise invalid(f"there is no view {', '.join(strange)}")
    boxes = marks.get("1")
    if boxes is not None and not isinstance(boxes, list):
        raise invalid("view 1 is not a list of boxes")
    if not boxes:
        raise Refused("marks_missing", f"{path} has no marks for view 1: it says what must not be cut", views=[1])
    for mark in boxes:
        if not (isinstance(mark, list) and len(mark) == 4 and all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in mark)
                and 0 <= mark[0] < mark[2] <= 1 and 0 <= mark[1] < mark[3] <= 1):
            raise invalid(f"view 1: {mark} is not a box")
        if not (part[0] <= mark[0] and part[1] <= mark[1] and mark[2] <= part[2] and mark[3] <= part[3]):
            raise invalid(f"view 1: {mark} is not wholly inside --frame")
    return {"1": boxes}


# the draft and the delivery

def fingerprint(draft: dict) -> str:
    return hashlib.sha256(json.dumps(draft, sort_keys=True).encode()).hexdigest()[:16]


def replaced_by(out: Path, creative: str, sha: str, look: dict, base: str) -> str:
    """The older delivery of this picture, with the same frame and ground, the new one takes the place of: what this one already says,
    else the newest other one in `out`, else the one the picture has with every size."""
    notes = []
    for path in out.glob(f"FIT-*/{shelf.NOTE}"):
        try:
            note = contracts.read(path, shelf.CONTRACT)[0]
        except Refused:
            continue
        variant = note.get("variant", {})
        if (note.get("maker") == MAKER and note.get("sources") == [sha]
                and {k: variant[k] for k in ("frame", "ground") if k in variant} == look):
            if note.get("creative") == creative and note.get("replaces"):
                return note["replaces"]
            if note.get("creative") != creative:
                notes.append((note.get("made_at", ""), note["creative"]))
    return max(notes)[1] if notes else base


def on_size(marks: list[list[float]], part: list[float], how: str, used: list[int], size: list[int], ratio: tuple,
            cut: tuple | None) -> list[list[float]]:
    """The `marks` (shares of the whole picture) as shares of the file one size is: `part` is the frame, `used` its pixels, `size` the
    pixels of the file, `cut` the crop window in the frame's pixels. Where the frame lies in a blur or a ground is worked out as the pixel work
    puts it there: in the middle, shrunk first when the frame it needs would pass the limit."""
    inside = [fit_worker.within(b, part) for b in marks]
    uw, uh = used
    if how == "crop":
        x0, y0, x1, y1 = cut
        boxes = [[(b[0] * uw - x0) / (x1 - x0), (b[1] * uh - y0) / (y1 - y0), (b[2] * uw - x0) / (x1 - x0), (b[3] * uh - y0) / (y1 - y0)]
                 for b in inside]
    elif how in ("blur", "ground"):
        to = fit_worker.frame_of(uw, uh, ratio)
        fw, fh = (uw, uh) if size[0] == to[0] else (max(1, round(uw * size[0] / to[0])), max(1, round(uh * size[0] / to[0])))
        x, y = (size[0] - fw) // 2, (size[1] - fh) // 2
        boxes = [[(x + b[0] * fw) / size[0], (y + b[1] * fh) / size[1], (x + b[2] * fw) / size[0], (y + b[3] * fh) / size[1]] for b in inside]
    else:
        boxes = inside
    return [[round(min(max(v, 0), 1), 4) for v in b] for b in boxes]


def draft(picture: Path, dims: tuple, part: list[float], colour: list | None, marks: dict, declined: list[str],
          model: Path | None, folder: Path, facts: dict) -> tuple[dict, list[str]]:
    """Writes the sizes and check.jpg into `folder`, with draft.json that names them all."""
    said, whole_words = words(picture, part)
    stay = union([*marks["1"], *said.get("1", [])])
    left, top, right, bottom = fit_worker.part_of(*dims, part)
    w, h = right - left, bottom - top
    frame = None if part == [0, 0, 1, 1] else part
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    sizes, lines = [], []
    with tempfile.TemporaryDirectory() as tmp:
        from_ = picture
        if colour:
            from_ = Path(tmp) / "ground.png"
            got = work.run(picture, from_, {"op": "ground", "colour": colour, "model": str(model)})
            if got is None:
                raise Refused("ground_failed", "the ground could not be changed on this host (is there enough memory?)", file=str(picture))
            if got["kind"] != "picture":
                raise Refused("source_unreadable", f"{picture} cannot be read as a picture", file=str(picture))
            if not SUBJECT[0] <= got["subject"] <= SUBJECT[1]:
                raise Refused("subject_not_found", "nothing in the photo stands out from what is behind it", file=str(picture))
            dims = tuple(got["size"])               # a photo longer than the model's limit came back smaller: cut by what it is now
            left, top, right, bottom = fit_worker.part_of(*dims, part)
            w, h = right - left, bottom - top
        cut_from = {"op": "fit", "frame": frame, "pad": colour}
        for size, ratio in SIZES.items():
            how, to, why = choose(w, h, size, fit_worker.within(stay, part), [fit_worker.within(b, part) for b in said.get("1", [])], declined)
            row = {"size": size, "how": how, **({"reason": why} if why else {})}
            if how in MADE:
                got = worked(from_, folder / f"{size}.jpg", {**cut_from, "ratio": ratio, "how": how, "cut": to})
                row |= {"how": got["how"], "file": f"{size}.jpg", "px": {"width": got["size"][0], "height": got["size"][1]},
                        "marks": on_size(marks["1"], part, how, got["used"], got["size"], ratio, to)}
            elif how == "whole":
                row["marks"] = on_size(marks["1"], part, how, [w, h], [w, h], ratio, None)
            if how == "crop":
                x0, y0, x1, y1 = to
                lines.append({"box": [(left + x0) / dims[0], (top + y0) / dims[1], (left + x1) / dims[0], (top + y1) / dims[1]],
                              "colour": COLOURS[size]})
            sizes.append(row)
        # the picture itself as it is delivered: its own bytes, unless a frame or ground changes it or the shelf takes no such file
        own = {"file": None, "px": {"width": w, "height": h}}
        if frame or colour or picture.suffix.lower() not in shelf.EXTENSIONS:
            got = worked(from_, folder / "whole.jpg", {**cut_from, "how": "whole"})
            own = {"file": "whole.jpg", "px": {"width": got["size"][0], "height": got["size"][1]}}
    covered = [{"box": b, "colour": COLOURS["covered"]} for b in ([0, 0, 1, COVERED[0]], [0, 1 - COVERED[1], 1, 1])]
    cells = [{"path": str(picture), "label": "original", "boxes": [*framed(frame),
                                                                  *({"box": b, "colour": COLOURS["mark"]} for b in marks["1"]),
                                                                  *({"box": b, "colour": COLOURS["words"]} for b in whole_words),
                                                                  *lines]},
             *({"path": str(folder / s["file"]), "label": f"{s['size']} {s['how']}", "boxes": covered if s["size"] == "9x16" else []} for s in sizes if s["how"] in MADE)]
    if own["file"]:                                 # what is delivered in the picture's place is a new file: it is looked at too
        label = (", ".join(f"{s['size']} whole" for s in sizes if s["how"] == "whole")
                 or (", ".join(f"{s['size']} none" for s in sizes) if all(s["how"] == "none" for s in sizes)
                     else "delivered only if no size is left"))
        cells.append({"path": str(folder / own["file"]), "label": label, "boxes": []})
    check = sheet(cells, "view 1", folder / "check.jpg")
    doc = {**facts, "without": declined, "marks": marks, "words": said, "sizes": sizes, "own": own,
           "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}}
    contracts.put(folder / "draft.json", json.dumps(doc, sort_keys=True).encode())
    return doc, [check]


def same_look(drafts: Path, accept: str, sha: str, look: dict) -> None:
    """Another --frame or --ground is another creative with a draft folder of its own: the draft `accept` names is looked for among all
    of them, so that accepting it with other ones says what changed."""
    for path in drafts.glob("FIT-*/draft.json"):
        try:
            doc = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        if fingerprint(doc) == accept and doc.get("source") == sha and doc.get("look") != look:
            raise Refused("draft_changed", f"--frame or --ground is not what the draft {accept} was made with: give the same ones, or run "
                          "with --marks again and look at the new check.jpg", what="--frame or --ground")


def drafted(folder: Path, accept: str, **now) -> dict:
    """The draft `accept` names, when nothing has changed since it was written."""
    def changed(what: str) -> Refused:
        return Refused("draft_changed", f"{what} changed since the draft {accept}: run with --marks again and look at the new check.jpg",
                       what=what)
    try:
        doc = json.loads((folder / "draft.json").read_text("utf-8"))
    except (OSError, ValueError):
        raise Refused("draft_missing", "there is no draft of this picture as it is now (with these --without, --frame and --ground): "
                      "run with --marks, look at check.jpg, then accept") from None
    if fingerprint(doc) != accept:
        raise changed("the draft")
    for key, value in now.items():
        if doc.get(key) != value:
            raise changed({"source": "the picture", "without": "--without"}.get(key, f"the {key}"))
    for name, sha in doc["files"].items():
        if not (folder / name).is_file() or hashlib.sha256((folder / name).read_bytes()).hexdigest() != sha:
            raise changed(name)
    return doc


def place(folder: Path, files: list, note: bytes) -> None:
    """The sizes of an earlier run go first, its note before them: what lies there with a note is always what the note says."""
    try:
        for old in (folder / shelf.NOTE, *folder.glob("*x*.*")):
            old.unlink(missing_ok=True)
        for name, body in [*files, (shelf.NOTE, note)]:
            contracts.put(folder / name, body)
    except OSError as e:
        raise Refused("out_unwritable", f"{folder} cannot be written: {e.__class__.__name__}", file=str(folder)) from None


def deliver(picture: Path, data: bytes, doc: dict, refused: list[str], drafts: Path, folder: Path, by: str | None, again: list[str]) -> dict:
    made = [s["size"] for s in doc["sizes"] if s["how"] in MADE]
    if wrong := [s for s in refused if s not in made]:
        raise Refused("refuse_invalid", f"--refuse {wrong[0]}: the draft made no such size (it made: {', '.join(made) or 'none'})",
                      size=wrong[0])
    changed = len(refused) < len(made) or bool(doc["look"])          # a size made here, or the picture itself framed or given a ground
    if changed and not by:
        raise Refused("approval_missing", "what was made here is delivered only when the client has looked at it and said yes: --approved-by "
                      "says who did", [shlex.join(again) + " --approved-by <WHO>"])
    approved = {"by": by, "on": dt.date.today().isoformat()} if changed else None
    own = doc["own"]
    own_body = (drafts / own["file"]).read_bytes() if own["file"] else data
    own_ext = ".jpg" if own["file"] else picture.suffix.lower()
    sizes, files = [], []

    def add(name: str, body: bytes) -> str:
        files.append((name, body))
        return name

    for row in doc["sizes"]:
        size = row["size"]
        if size in refused:
            sizes.append({"size": size, "how": "none", "reason": "refused_at_check"})
        elif row["how"] == "none":
            sizes.append({"size": size, "how": "none", "reason": row["reason"]})
        elif row["how"] == "whole":
            sizes.append({"size": size, "how": "whole", "file": add(size + own_ext, own_body), "px": own["px"],
                          **({"marks": row["marks"]} if "marks" in row else {})})
        else:
            sizes.append({"size": size, "how": row["how"], "file": add(row["file"], (drafts / row["file"]).read_bytes()),
                          "px": row["px"], **({"marks": row["marks"]} if "marks" in row else {})})
    if not files:                                   # both are none: the client's own picture is still delivered
        add(shelf.size_of(own["px"]["width"], own["px"]["height"]) + own_ext, own_body)
    note = {"creative": folder.name, "maker": MAKER, "product": doc["product"], "sources": [doc["source"]],
            "made_at": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds"),
            "variant": {"recipe": MAKER, **doc["look"], **{s["size"]: {k: s[k] for k in ("how", "reason") if k in s} for s in sizes},
                        "marks": doc["marks"], "words": doc["words"],
                        **({"approved": approved} if approved else {})},
            "files": [{"file": name, "sha256": hashlib.sha256(body).hexdigest(), "kind": "image"} for name, body in files]}
    if doc["replaces"]:
        note["replaces"] = doc["replaces"]
    place(folder, files, contracts.render(shelf.CONTRACT, note))
    path = folder / shelf.NOTE
    return {"files": [{"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size,
                       "written": True}], "creative": folder.name, "folder": str(folder), "sizes": sizes, "warnings": [],
            **({"replaces": doc["replaces"]} if doc["replaces"] else {}), **({"approved": approved} if approved else {})}


def export(picture: Path, *, marks: Path | None, without: list[str], accept: str | None, refuse: list[str], product: str, out: Path,
           frame: str | None = None, ground: str | None = None, approved_by: str | None = None) -> dict:
    if not marks and (accept or without):
        raise Refused("bad_arguments", "--without and --accept go with --marks", [f"{CLI} export --help"])
    if refuse and not accept:
        raise Refused("bad_arguments", "--refuse goes with --accept", [f"{CLI} export --help"])
    if approved_by is not None and not accept:
        raise Refused("bad_arguments", "--approved-by goes with --accept", [f"{CLI} export --help"])
    approved_by = (approved_by or "").strip() or None
    for size in (*without, *refuse):
        if size not in SIZES:
            raise Refused("size_invalid", f"{size!r} is not a size this makes: {', '.join(SIZES)}", value=size)
    if not shelf.CLEAN_ID.fullmatch(product):
        raise Refused("product_invalid", f"{product!r} is not a product id: letters, digits, . _ - and at most 60", value=product)
    part = [0, 0, 1, 1] if frame is None else box(frame, "frame", "the only part of the picture that may be used")
    colour = None if ground is None else behind.colour(ground)
    work.require()
    model = behind.require() if colour else None
    picture = picture.expanduser().resolve()
    try:
        data = picture.read_bytes()
    except OSError as e:
        raise Refused("file_unreadable", f"{picture} cannot be read: {e.__class__.__name__}", file=str(picture)) from None
    dims = worked(picture, Path(os.devnull), {"op": "size"})["size"]     # "size" writes nothing
    left, top, right, bottom = fit_worker.part_of(*dims, part)
    w, h = right - left, bottom - top
    least = limits()["fit_min_width"]
    if frame is not None and min(w, h) < least:
        raise Refused("frame_too_small", f"the frame holds {max(0, w)} x {max(0, h)} pixels, too few for an ad: take a wider frame or "
                      "ask for a larger photo", width=max(0, w), height=max(0, h))
    lacks = [s for s, ratio in SIZES.items() if fit_worker.shape(w, h, ratio, [0, 0, 1, 1])[0] != "whole"]
    declined = sorted(set(without) & set(lacks))
    # another frame or ground is another creative, with a result of its own; other marks are the same one done again
    look = {**({"frame": ",".join(f"{x:g}" for x in part)} if frame is not None else {}), **({"ground": ground} if colour else {})}
    sha = hashlib.sha256(data).hexdigest()
    code = hashlib.sha256(f"{sha} {json.dumps(look, sort_keys=True)}".encode()).hexdigest() if look else sha
    base = f"FIT-{code[:8]}"
    creative = f"FIT-{hashlib.sha256(' '.join([code, *declined]).encode()).hexdigest()[:8]}" if declined else base
    out = out.expanduser().resolve()
    folder = out / creative
    if picture.parent == folder:
        raise Refused("source_in_out", f"{picture} lies in the folder this writes: give the client's own file", file=str(picture))
    drafts = folders.data_dir() / "fit"
    warnings = [{"code": "without_ignored", "params": {"size": s}} for s in sorted(set(without) - set(lacks))]
    again = [CLI, "export", shelf.CONTRACT, "--fit", str(picture), "--product", product, "--out", str(out),
             *(x for k, v in (("--frame", frame), ("--ground", ground)) if v is not None for x in (k, v))]
    facts = {"source": sha, "creative": creative, "product": product, "look": look}
    if not marks:
        seen = drafts / f"look-{sha[:8]}"
        seen.mkdir(parents=True, exist_ok=True)
        path = sheet([{"path": str(picture), "label": "original", "boxes": framed(None if frame is None else part)}], "view 1",
                     seen / "view-01.jpg", grid=True)
        return {"files": [], "creative": creative, "views": [{"view": 1, "look": path}], "warnings": warnings,
                "next": [shlex.join([*again, "--marks"]) + " <MARKS.json>"]}
    if accept:
        same_look(drafts, accept, sha, look)
        doc = drafted(drafts / creative, accept, source=sha, product=product, without=declined, marks=read_marks(marks, part))
        retry = [*again, "--marks", str(marks.resolve()), *[x for s in declined for x in ("--without", s)], "--accept", accept,
                 *[x for s in refuse for x in ("--refuse", s)]]
        return {**deliver(picture, data, doc, sorted(set(refuse)), drafts / creative, folder, approved_by, retry), "warnings": warnings}
    replaces = replaced_by(out, creative, sha, look, base) if declined else None
    doc, checks = draft(picture, dims, part, colour, read_marks(marks, part), declined, model, drafts / creative,
                        {**facts, "replaces": replaces})
    accepting = [*again, "--marks", str(marks.resolve()), *[x for s in declined for x in ("--without", s)], "--accept", fingerprint(doc)]
    whole = str(drafts / creative / doc["own"]["file"]) if doc["own"]["file"] else str(picture)
    return {"files": [], "creative": creative, "draft": str(drafts / creative), "fingerprint": fingerprint(doc), "check": checks,
            "sizes": [{**s, **({"file": str(drafts / creative / s["file"])} if "file" in s else {"file": whole} if s["how"] == "whole" else {})} for s in doc["sizes"]],
            "warnings": warnings, "next": [shlex.join(accepting) + (" --approved-by <WHO>" if look or any(s["how"] in MADE for s in doc["sizes"]) else "")], **({"replaces": replaces} if replaces else {})}
