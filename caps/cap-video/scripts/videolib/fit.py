"""`export shelf.delivery/1 --fit`: the sizes a client's finished video lacks, 4:5 and 9:16, made from it and accepted before they are
delivered. Three runs of one command:

    (no --marks)        the film is cut into its shots; one picture per shot shows its frames, for the Agent to mark
    --marks FILE        the tool picks how each size is made, writes a draft and check.jpg into its own data folder
    --accept PRINT      the draft the Agent looked at is delivered: <out>/FIT-<8 hex>/ with the size files, then sources.json

Each size is `whole` (the film has it), `crop` (one window holds everything marked, and every word the text reader finds, in every
shot), `blur` (the whole picture on its own blur) or `none` with a reason. The picture is never enlarged, the length and the sound
stay. The id comes from the video's own bytes (and the sizes the client does not want), so doing one again is no second creative.
The image capability has the same commands, files, reasons and note fields, with one view per picture.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

from videolib import contracts, db, dissect, elements_run, media, readers, shelf
from videolib.errors import CLI, Refused, warning
from videolib.limits import limit

MAKER = "placement-fit"                         # who places the ads knows by it that a person looks before it runs
SIZES = {"4x5": (4, 5), "9x16": (9, 16)}
WIDEST = 1080                                   # both sizes are shown at 1080 across at the most
LATE = 0.3                                      # seconds the made one may differ in length: a frame or two, and the sound's last block
WORKER = Path(__file__).resolve().parent / "workers" / "sheet_worker.py"
COLOURS = {"mark": "#00e000", "words": "#ffd000", "4x5": "#ff2020", "9x16": "#20b0ff", "covered": "#ff00ff"}
LOOK_HEIGHT, CHECK_HEIGHT = 960, 360
# What Stories and Reels cover of a 9:16 that fills the screen: the app's own buttons and texts take this share of the top and of the
# bottom. The figures are the ones several ad tools list for Reels; Meta's own help says only to keep top, bottom and sides free.
COVERED_9X16 = {"top": 0.14, "bottom": 0.35}
INSIDE = 0.07                                   # seconds a looked-at frame keeps from the cuts round its shot
SAMPLES_A_ROW = 3                               # frames of a shot side by side in check.jpg


def even(x: float) -> int:
    return int(x / 2) * 2


def frame_of(w: int, h: int, ratio: tuple[int, int]) -> tuple[int, int]:
    """The smallest frame of that ratio the whole picture lies in. Even numbers: the codec's."""
    a, b = ratio
    fw, fh = (w, w * b / a) if w * b > h * a else (h * a / b, h)
    return even(fw + 1), even(fh + 1)


def shape(w: int, h: int, ratio: tuple[int, int], keep: list[float]) -> tuple[str, tuple | None]:
    """What a w x h picture can become in another ratio: ("whole", None), ("crop", (width, height, x, y)) holding `keep`, or
    ("blur", frame) where no cut holds it."""
    a, b = ratio
    if abs(w * b / (h * a) - 1) <= 0.02:
        return "whole", None
    wide = w * b > h * a
    cw, ch = (even(h * a / b), even(h)) if wide else (even(w), even(w * b / a))
    left, top, right, bottom = keep[0] * w, keep[1] * h, keep[2] * w, keep[3] * h
    if right - left <= cw + 1 and bottom - top <= ch + 1:
        return "crop", (cw, ch, even(min(max((left + right - cw) / 2, 0), w - cw)), even(min(max((top + bottom - ch) / 2, 0), h - ch)))
    return "blur", frame_of(w, h, ratio)


def covered(to: tuple, h: int, boxes: list[list[float]]) -> bool:
    """Whether any word box (shares of the film) lies even partly in the covered top or bottom of the crop window `to`."""
    top = to[3] / h
    return any((b[1] - top) * h / to[1] < COVERED_9X16["top"] or (b[3] - top) * h / to[1] > 1 - COVERED_9X16["bottom"] for b in boxes)


def choose(w: int, h: int, size: str, keep: list[float], declined: list[str], said: list[list[float]] = ()) -> tuple[str, tuple | None, str | None]:
    """(how, where, why none) of one size. A 9:16 crop that would put a word under what the app covers is a blur instead."""
    how, to = shape(w, h, SIZES[size], keep)
    if how == "whole":
        return how, None, None
    if size in declined:
        return "none", None, "client_declined"
    if min(w, h) < limit("fit_min_width"):
        return "none", None, "source_too_small"
    if how == "crop" and to[0] >= limit("fit_min_width") and not (size == "9x16" and covered(to, h, said)):
        return how, to, None
    fw, fh = frame_of(w, h, SIZES[size])
    if w * h / (fw * fh) < limit("fit_min_share"):
        return "none", None, "share_too_small"
    return "blur", (fw, fh), None


def out_size(how: str, to: tuple, ratio: tuple[int, int]) -> tuple[int, int]:
    return (WIDEST, even(WIDEST * ratio[1] / ratio[0])) if to[0] > WIDEST else (to[0], to[1])


def graph(how: str, to: tuple, ratio: tuple[int, int], matrix: str | None = None) -> str:
    """The filters from the film's picture to [v]. `matrix` is said in the new one: where nothing says it, players go by the size."""
    end = "setsar=1" + (f",setparams=colorspace={matrix}" if matrix in ("bt709", "smpte170m") else "") + "[v]"
    small = "scale={}:{},".format(*out_size(how, to, ratio)) if to[0] > WIDEST else ""
    if how == "crop":
        return f"[0:v:0]crop={':'.join(map(str, to))},{small}{end}"
    w, h = to
    tiny = f"{max(2, w // 8 * 2)}:{max(2, h // 8 * 2)}"
    return (f"[0:v:0]split[b][f];[b]scale={tiny}:force_original_aspect_ratio=increase,crop={tiny},boxblur=12:2,scale={w}:{h},"
            f"eq=brightness=-0.08,setsar=1[g];[f]setsar=1[o];[g][o]overlay=(W-w)/2:(H-h)/2,{small}{end}")


def make(video: Path, facts: dict, how: str, to: tuple, ratio: tuple[int, int], out: Path) -> dict:
    """Writes the film in the new ratio and returns what it is; refused when it is not as long as the one it was made from."""
    sound = ["-c:a", "copy"] if facts["audio_codec"] == "aac" else ["-c:a", "aac", "-b:a", "192k"]
    cmd = [media.need_tool("ffmpeg"), "-v", "error", "-y", "-i", str(video), "-filter_complex", graph(how, to, ratio, facts["matrix"]), "-map", "[v]",
           "-map", "0:a:0?", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", *sound, "-map_metadata", "-1", "-movflags",
           "+faststart", str(out)]
    try:
        r = media.run(cmd, 1800)
    except subprocess.TimeoutExpired:
        raise Refused("render_failed", "making the new size ran too long", file=media.shown(video.name)) from None
    if r.returncode != 0 or not out.is_file():
        raise Refused("render_failed", f"ffmpeg could not make the new size: {media.tail(r.stderr)}", file=media.shown(video.name))
    made = media.probe(out)
    if abs(made["raw_duration"] - facts["raw_duration"]) > LATE or made["has_audio"] != facts["has_audio"]:
        raise Refused("render_failed", f"the new size lasts {made['duration_s']} s and the film {facts['duration_s']} s, or its sound is gone",
                      file=media.shown(video.name))
    return made


# the shots, their frames, the words on them

def shots(video: Path, seconds: float) -> list[dict]:
    """The film's shots, numbered from 1: the cuts of both cut readers (as vrec.dissect/1 has them)."""
    first = dissect.ffmpeg_cuts(video)
    second, failed = dissect.scene_cuts(video)
    if failed:
        raise Refused(failed["code"], "the second cut reader did not answer, and a missed cut hides a shot from being marked",
                      [readers.install()], **failed.get("params", {}))
    cuts = [c["t"] for c in dissect.merge_cuts({"ffmpeg": first, "scenedetect": second}, seconds, limit("cut_merge_s"))]
    edges = [0.0, *cuts, round(seconds, 3)]
    return [{"view": n, "from_s": a, "to_s": b} for n, (a, b) in enumerate(zip(edges, edges[1:]), 1)]


def times(view: dict) -> list[float]:
    """The moments of a shot that are looked at: its start, its end and between."""
    a, b = view["from_s"], view["to_s"]
    count = min(max(math.ceil((b - a) / limit("fit_frame_every_s")) + 1, limit("fit_frames_min")), limit("fit_frames_max"))
    edge = min(INSIDE, (b - a) / 4)
    return [round(a + edge + (b - a - 2 * edge) * i / (count - 1), 3) for i in range(count)]


def grab(video: Path, at: float, out: Path) -> Path:
    r = media.run([media.need_tool("ffmpeg"), "-v", "error", "-y", "-ss", str(at), "-i", str(video), "-frames:v", "1", str(out)], 120)
    if r.returncode != 0 or not out.is_file():
        raise Refused("render_failed", f"no frame at {at} s: {media.tail(r.stderr)}", file=media.shown(video.name))
    return out


def sheet(rows: list[dict], out: Path, *, height: int, grid: bool = False) -> None:
    """Rows of labelled pictures with boxes on them, as one JPEG (workers/sheet_worker.py: this process imports no Pillow)."""
    job = json.dumps({"rows": rows, "height": height, "grid": grid, "out": str(out)})
    try:
        r = readers.run([WORKER], limit("reader_timeout_s"), input=job)
    except subprocess.TimeoutExpired:
        raise Refused("render_failed", "drawing the sheet ran too long") from None
    if r.returncode != 0 or not out.is_file():
        raise Refused("drawing_failed", f"the sheet could not be drawn: {media.tail(r.stderr)}", [readers.install()])


def joined(boxes: list[list[float]]) -> list[list[float]]:
    """Boxes that overlap, as one: a word read on many frames is one box."""
    out: list[list[float]] = []
    for box in boxes:
        while other := next((o for o in out if o[0] < box[2] and box[0] < o[2] and o[1] < box[3] and box[1] < o[3]), None):
            out.remove(other)
            box = union([other, box])
        out.append(box)
    return out


def union(boxes: list[list[float]]) -> list[float]:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def is_word(text: str) -> bool:
    """A lone Latin letter or digit is what the reader makes of a ring, a button or a lens; one Chinese character is a word."""
    said = [c for c in text if c.isalnum()]
    return len(said) > 1 or any(ord(c) >= 0x2E80 for c in said)


def words(video: Path, views: list[dict], film_fps: float) -> dict:
    """{view: boxes} of the words the text reader finds on screen; tiny ones (a label far behind) are left out. A reader that cannot
    run is a refusal."""
    found: dict[str, list] = {}
    fps = limit("fit_ocr_fps")
    late = 0.5 / fps - 1 / film_fps              # ffmpeg's `fps` filter gives a slot the last frame nearest to it
    for read in elements_run.ocr_frames(video, fps, views[-1]["to_s"]):
        view = next((v for v in views if read["t"] + late < v["to_s"]), views[-1])
        for line in read["lines"]:
            x, y, w, h = line["box"]
            if is_word(line["text"]) and (line["conf"] is None or line["conf"] >= limit("elements_min_conf")) and h >= limit("fit_text_min_h"):
                found.setdefault(str(view["view"]), []).append([round(min(max(n, 0.0), 1.0), 4) for n in (x, y, x + w, y + h)])
    return {view: joined(boxes) for view, boxes in found.items()}


# the marks

def read_marks(path: Path, views: list[dict]) -> dict:
    """{"marks": {"<view>": [[left, top, right, bottom], ...]}}, shares of the picture, every view with at least one box."""
    def invalid(why: str) -> Refused:
        return Refused("marks_invalid", f"{path}: {why}; it is {{\"marks\": {{\"1\": [[LEFT,TOP,RIGHT,BOTTOM], ...], ...}}}}, one entry per "
                       "view, shares of the picture 0 to 1 from its top left corner", file=str(path))
    try:
        marks = json.loads(path.read_text("utf-8-sig"))["marks"]
        if not isinstance(marks, dict):
            raise TypeError
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise invalid(f"cannot be read ({type(e).__name__})") from None
    numbers = [str(v["view"]) for v in views]
    if strange := sorted(set(marks) - set(numbers)):
        raise invalid(f"there is no view {', '.join(strange)}")
    for view, boxes in marks.items():
        if not isinstance(boxes, list):
            raise invalid(f"view {view} is not a list of boxes")
        for box in boxes:
            if not (isinstance(box, list) and len(box) == 4 and all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in box)
                    and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
                raise invalid(f"view {view}: {box} is not a box")
    if gone := [v for v in views if not marks.get(str(v["view"]))]:
        named = ", ".join(f"{v['view']} ({v['from_s']:g}-{v['to_s']:g} s)" for v in gone)
        raise Refused("marks_missing", f"{path} has no marks for view {named}: every view says what must not be cut",
                      views=[v["view"] for v in gone])
    return {n: marks[n] for n in numbers}


# the three runs

def look(video: Path, views: list[dict], folder: Path) -> list[dict]:
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for view in views:
            cells = [{"path": str(grab(video, at, Path(tmp) / f"{view['view']}-{i}.png")), "label": f"{at:g} s", "boxes": []}
                     for i, at in enumerate(times(view))]
            path = folder / f"view-{view['view']:02d}.jpg"
            sheet([{"label": f"view {view['view']}   {view['from_s']:g}-{view['to_s']:g} s", "cells": cells}], path,
                  height=LOOK_HEIGHT, grid=True)
            out.append({**view, "look": str(path)})
    return out


def check(video: Path, facts: dict, views: list[dict], marks: dict, said: dict, sizes: list[dict], folder: Path) -> list[str]:
    """check.jpg (check-2.jpg ... for more shots than one holds): per shot the film with its marks and cut lines, beside the results."""
    w, h = facts["width"], facts["height"]
    lines, covers = [], [{"box": [0, at, 1, at], "colour": COLOURS["covered"]} for at in (COVERED_9X16["top"], 1 - COVERED_9X16["bottom"])]
    for s in sizes:
        if s["how"] == "crop":
            cw, ch, x, y = s["to"]
            lines.append({"box": [x / w, y / h, (x + cw) / w, (y + ch) / h], "colour": COLOURS[s["size"]]})
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for view in views:
            key = str(view["view"])
            boxes = [*({"box": b, "colour": COLOURS["mark"]} for b in marks[key]),
                     *({"box": b, "colour": COLOURS["words"]} for b in said.get(key, [])), *lines]
            cells = []
            for i, at in enumerate(times(view)):
                name = f"{view['view']}-{i}"
                cells.append({"path": str(grab(video, at, Path(tmp) / f"{name}.png")), "label": f"original {at:g} s", "boxes": boxes})
                for s in sizes:
                    if s["how"] in ("crop", "blur"):
                        cells.append({"path": str(grab(folder / s["file"], at, Path(tmp) / f"{name}-{s['size']}.png")),
                                      "label": f"{s['size']} {s['how']}", "boxes": covers if s["size"] == "9x16" else []})
            per = SAMPLES_A_ROW * (len(cells) // len(times(view)))
            rows += [{"label": f"view {view['view']}   {view['from_s']:g}-{view['to_s']:g} s", "cells": cells[i:i + per]}
                     for i in range(0, len(cells), per)]
        out, page = [], limit("fit_check_rows")
        for n, start in enumerate(range(0, len(rows), page), 1):
            path = folder / ("check.jpg" if n == 1 else f"check-{n}.jpg")
            sheet(rows[start:start + page], path, height=CHECK_HEIGHT)
            out.append(str(path))
    return out


def fingerprint(draft: dict) -> str:
    return hashlib.sha256(json.dumps(draft, sort_keys=True).encode()).hexdigest()[:16]


def replaced_by(out: Path, creative: str, sha: str) -> str:
    """The older delivery of this film the new one takes the place of: what this one already says, else the newest other one in
    `out`, else the one the film has with every size."""
    notes = []
    for path in out.glob(f"FIT-*/{shelf.NOTE}"):
        try:
            note = contracts.read(path, shelf.CONTRACT)[0]
        except Refused:
            continue
        if note.get("maker") == MAKER and note.get("sources") == [sha]:
            if note.get("creative") == creative and note.get("replaces"):
                return note["replaces"]
            if note.get("creative") != creative:
                notes.append((note.get("made_at", ""), note["creative"]))
    return max(notes)[1] if notes else f"FIT-{sha[:8]}"


def draft(video: Path, facts: dict, sha: str, creative: str, views: list[dict], marks: dict, declined: list[str], product: str,
          replaces: str | None, folder: Path) -> dict:
    said = words(video, views, facts["fps"] or 30)
    keep = union([b for n in marks for b in marks[n]] + [b for n in said for b in said[n]])
    w, h = facts["width"], facts["height"]
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    sizes = []
    for size, ratio in SIZES.items():
        how, to, why = choose(w, h, size, keep, declined, [b for n in said for b in said[n]])
        row = {"size": size, "how": how, **({"reason": why} if why else {})}
        if how in ("crop", "blur"):
            got = make(video, facts, how, to, ratio, folder / f"{size}.mp4")
            row |= {"file": f"{size}.mp4", "to": list(to), "px": {"width": got["width"], "height": got["height"]},
                    "duration_s": got["duration_s"]}
        sizes.append(row)
    # the film itself as it is delivered: its own bytes, unless the shelf takes no file of its kind
    own = None
    if video.suffix.lower() not in shelf.EXTENSIONS:
        got = make(video, facts, "crop", (even(w), even(h), 0, 0), (w, h), folder / "whole.mp4")
        own = {"file": "whole.mp4", "px": {"width": got["width"], "height": got["height"]}, "duration_s": got["duration_s"]}
    checks = check(video, facts, views, marks, said, sizes, folder)
    doc = {"source": sha, "creative": creative, "product": product, "without": declined, "marks": marks, "words": said, "sizes": sizes,
           "own": own, "replaces": replaces,
           "files": {p.name: contracts.file_sha(p) for p in sorted(folder.iterdir())}}
    contracts.put(folder / "draft.json", json.dumps(doc, sort_keys=True).encode())
    return {**doc, "check": checks}


def drafted(folder: Path, accept: str, **now) -> dict:
    """The draft `accept` names, when nothing has changed since it was written."""
    def changed(what: str) -> Refused:
        return Refused("draft_changed", f"{what} changed since the draft {accept}: run with --marks again and look at the new check.jpg",
                       what=what)
    try:
        doc = json.loads((folder / "draft.json").read_text("utf-8"))
    except (OSError, ValueError):
        raise Refused("draft_missing", "there is no draft of this film as it is now (with this --without): run with --marks, look at "
                      "check.jpg, then accept") from None
    if fingerprint(doc) != accept:
        raise changed("the draft")
    for key, value in now.items():
        if doc.get(key) != value:
            raise changed({"source": "the film", "without": "--without"}.get(key, f"the {key}"))
    for name, sha in doc["files"].items():
        if not (folder / name).is_file() or contracts.file_sha(folder / name) != sha:
            raise changed(name)
    return doc


def place(folder: Path, files: list) -> None:
    """The sizes of an earlier run go first, its note before them: what lies there with a note is always what the note says."""
    try:
        for old in (folder / shelf.NOTE, *folder.glob("*x*.*")):
            old.unlink(missing_ok=True)
        for name, source, sha in files:
            contracts.copy(source, folder / name, sha)
    except OSError as e:
        raise Refused("out_unwritable", f"{folder} cannot be written: {e.__class__.__name__}", file=str(folder)) from None


def deliver(video: Path, facts: dict, doc: dict, refused: list[str], data: Path, folder: Path, approved_by: str, command: list[str]) -> dict:
    made = [s["size"] for s in doc["sizes"] if s["how"] in ("crop", "blur")]
    if wrong := [s for s in refused if s not in made]:
        raise Refused("refuse_invalid", f"--refuse {wrong[0]}: the draft made no such size (it made: {', '.join(made) or 'none'})",
                      size=wrong[0])
    approval = None
    if [s for s in made if s not in refused]:               # a size the tool made is delivered only when somebody has said yes to it
        if not approved_by:
            raise Refused("approval_missing", "a size made here is delivered only after the client has seen it and said yes: "
                          "run again with --approved-by and who said it", [shlex.join(command) + " --approved-by <WHO>"])
        approval = {"by": approved_by, "on": datetime.date.today().isoformat()}
    own = doc["own"] or {"file": video.name, "px": {"width": facts["width"], "height": facts["height"]}, "duration_s": facts["duration_s"]}
    own_path = data / own["file"] if doc["own"] else video
    sizes, files = [], []

    def add(size: str, path: Path, got: dict) -> str:
        name = size + path.suffix.lower()
        sha = doc["files"].get(path.name) if path.parent == data else doc["source"]
        files.append((name, path, sha, got["duration_s"]))
        return name

    for row in doc["sizes"]:
        size = row["size"]
        if size in refused:
            sizes.append({"size": size, "how": "none", "reason": "refused_at_check"})
        elif row["how"] == "none":
            sizes.append({"size": size, "how": "none", "reason": row["reason"]})
        else:
            got = own if row["how"] == "whole" else row
            sizes.append({"size": size, "how": row["how"], "file": add(size, own_path if row["how"] == "whole" else data / row["file"], got),
                          "px": got["px"], "duration_s": got["duration_s"]})
    if not files:                                   # both are none: the client's own film is still delivered
        add(shelf.size_of(facts["width"], facts["height"]), own_path, own)
    place(folder, [f[:3] for f in files])
    note = folder / shelf.NOTE
    body = {"creative": folder.name, "maker": MAKER, "product": doc["product"], "sources": [doc["source"]], "made_at": contracts.stamp(),
            "variant": {"recipe": MAKER, **{s["size"]: {k: s[k] for k in ("how", "reason") if k in s} for s in sizes},
                        "marks": doc["marks"], "words": doc["words"], **({"approved": approval} if approval else {})},
            "files": [{"file": name, "sha256": sha, "kind": "video", "duration_s": max(0.1, seconds)} for name, _, sha, seconds in files]}
    if doc["replaces"]:
        body["replaces"] = doc["replaces"]
    try:
        contracts.put(note, contracts.render(shelf.CONTRACT, body))
    except OSError as e:
        raise Refused("out_unwritable", f"{folder} cannot be written: {e.__class__.__name__}", file=str(folder)) from None
    return {"files": [{"path": str(note), "sha256": contracts.file_sha(note), "bytes": note.stat().st_size, "written": True}],
            "creative": folder.name, "folder": str(folder), "sizes": sizes, "warnings": [],
            **({"approved": approval} if approval else {}), **({"replaces": doc["replaces"]} if doc["replaces"] else {})}


def export(video: Path, *, marks: Path | None, without: list[str], accept: str | None, refuse: list[str], approved_by: str | None = None,
           product: str, out: Path) -> dict:
    if not marks and (accept or without):
        raise Refused("bad_arguments", "--without and --accept go with --marks", [f"{CLI} export --help"])
    if refuse and not accept:
        raise Refused("bad_arguments", "--refuse goes with --accept", [f"{CLI} export --help"])
    if approved_by is not None and not accept:
        raise Refused("bad_arguments", "--approved-by goes with --accept", [f"{CLI} export --help"])
    for size in (*without, *refuse):
        if size not in SIZES:
            raise Refused("size_invalid", f"{size!r} is not a size this makes: {', '.join(SIZES)}", value=size)
    if not shelf.CLEAN_ID.fullmatch(product):
        raise Refused("product_invalid", f"{product!r} is not a product id: letters, digits, . _ - and at most 60", value=product)
    video = media.video_file(video)
    facts, sha = media.probe(video), contracts.file_sha(video)
    w, h = facts["width"], facts["height"]
    lacks = [s for s, ratio in SIZES.items() if shape(w, h, ratio, [0, 0, 1, 1])[0] != "whole"]
    if not facts["square"]:
        raise Refused("video_pixels", "the film's pixels are not square (an old camera or TV format): ask for it exported with square pixels",
                      file=media.shown(video.name))
    if facts["hdr"] and lacks:
        raise Refused("video_hdr", "the film is HDR (as iPhones record it); made into another size its colours would be wrong: ask for it "
                      "exported as SDR", file=media.shown(video.name))
    declined = sorted(set(without) & set(lacks))
    base = f"FIT-{sha[:8]}"
    creative = f"FIT-{hashlib.sha256(' '.join([sha, *declined]).encode()).hexdigest()[:8]}" if declined else base
    out = out.expanduser().resolve()
    folder = out / creative
    if video.expanduser().resolve().parent == folder:
        raise Refused("source_in_out", f"{video} lies in the folder this writes: give the client's own file", file=media.shown(video.name))
    data = db.data_dir() / "fit"
    warnings = [warning("without_ignored", size=s) for s in sorted(set(without) - set(lacks))]
    again = [CLI, "export", shelf.CONTRACT, "--fit", str(video), "--product", product, "--out", str(out)]
    if accept:
        views = shots(video, facts["raw_duration"])
        doc = drafted(data / creative, accept, source=sha, product=product, without=declined, marks=read_marks(marks, views))
        command = [*again, "--marks", str(marks.resolve()), *[x for s in declined for x in ("--without", s)], "--accept", accept,
                   *[x for s in refuse for x in ("--refuse", s)]]
        done = deliver(video, facts, doc, sorted(set(refuse)), data / creative, folder, (approved_by or "").strip(), command)
        return {**done, "warnings": warnings}
    views = shots(video, facts["raw_duration"])
    if not marks:
        seen = look(video, views, data / f"look-{sha[:8]}")
        return {"files": [], "creative": creative, "views": seen, "warnings": warnings,
                "next": [shlex.join([*again, "--marks"]) + " <MARKS.json>"]}
    replaces = replaced_by(out, creative, sha) if declined else None
    doc = draft(video, facts, sha, creative, views, read_marks(marks, views), declined, product, replaces, data / creative)
    checks = doc.pop("check")
    accepting = [*again, "--marks", str(marks.resolve()), *[x for s in declined for x in ("--without", s)], "--accept", fingerprint(doc)]
    return {"files": [], "creative": creative, "draft": str(data / creative), "fingerprint": fingerprint(doc), "check": checks,
            "sizes": [{k: v for k, v in s.items() if k not in ("to", "file")} | ({"file": str(data / creative / s["file"])} if "file" in s else {})
                      for s in doc["sizes"]],
            "warnings": warnings,
            "next": [shlex.join(accepting) + (" --approved-by <WHO>" if any(s["how"] in ("crop", "blur") for s in doc["sizes"]) else "")], **({"replaces": replaces} if replaces else {})}
