"""`export shelf.delivery/1`: a finished video a person made goes onto the asset shelf, with the code it keeps for life.

    <shelf>/finished/<product>/<code>/<size>.<ext>      the video, its bytes unchanged
    <shelf>/finished/<product>/<code>/<size>.<jpg|png>  its cover, when one was given
    <shelf>/finished/<product>/<code>/sources.json      the delivery note, written last: a folder without one is unknown to the shelf

The code is `<PREFIX>-<NNNN>-<check digit>` (Damm). The same bytes always carry the same code: it is the creative's id on the shelf,
in ads.creatives/1 and in adcut.delivery/1. Taking a video somebody finished, `maker` is `person`
and nothing is said about what it was made from or claims; a video made for an order (orders.py) says its maker, sources and request.

From video-creatives-skill-pack@ee2bb571:vidc/deliver.py (the code ledger, the copy), tools/video_orders.py (the note, the folder
that appears whole), vidc/dimensions.py (the check digit).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from pathlib import Path

from videolib import channels, contracts, db, dissect, media
from videolib.errors import Refused, warning
from videolib.limits import limit

CONTRACT = "shelf.delivery/1"
NOTE = "sources.json"
MAKER = "person"
EXTENSIONS = (".mp4", ".mov")
COVERS = (".jpg", ".jpeg", ".png")
SIZES = ("9x16", "4x5", "1x1", "16x9")
CLEAN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,59}")
PLATFORM = re.compile(r"[a-z][a-z0-9_]*")                  # a platform, or one of its channels `<platform>_<placement>`
PREFIX = re.compile(r"[A-Z][A-Z0-9]{1,5}")
DEFAULT_PREFIX = "VID"
_DAMM = ("0317598642", "7092154863", "4206871359", "1750983426", "6123045978",
         "3674209581", "5869720134", "8945362017", "9438617205", "2581436790")


def damm(digits: str) -> int:
    interim = 0
    for ch in digits:
        interim = int(_DAMM[interim][int(ch)])
    return interim


def code_of(prefix: str, serial: int) -> str:
    number = f"{serial:04d}"
    return f"{prefix}-{number}-{damm(number)}"


def size_of(width: int, height: int) -> str:
    """The size a file is named by: a usual ratio it is within 2 percent of, else its own reduced ratio."""
    for size in SIZES:
        a, b = (int(x) for x in size.split("x"))
        if channels.fits_ratio(width, height, a / b):
            return size
    g = math.gcd(width, height)
    return f"{width // g}x{height // g}"


def md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _register(con, sha: str, row: dict, prefix: str, root: Path) -> dict:
    """The ledger row of these bytes: the one already given (it must be for the same product and platform), else a new serial that
    no folder of this shelf carries (a ledger that was lost does not give a code out again)."""
    held = con.execute("SELECT * FROM creatives WHERE sha256 = ?", (sha,)).fetchone()
    if held:
        for key in ("product", "platform"):
            if held[key] != row[key]:
                raise Refused("video_registered", f"these bytes are {held['code']}, for {key} {held[key]}: a code's file never moves",
                              code_given=held["code"], **{key: held[key]})
        return dict(held)
    serial = 1 + con.execute("SELECT COALESCE(MAX(serial), 0) FROM creatives").fetchone()[0]
    while any((root / "finished").glob(f"*/{code_of(prefix, serial)}")):
        serial += 1
    full = {**row, "serial": serial, "code": code_of(prefix, serial), "sha256": sha, "given_at": contracts.stamp()}
    con.execute(f"INSERT INTO creatives ({', '.join(full)}) VALUES ({', '.join('?' * len(full))})", list(full.values()))
    return full


def _note(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text("utf-8").partition("\n")[2])
    except (OSError, ValueError):
        return None


def sound(video: Path, facts: dict) -> dict:
    """The check `no_sound`. Measured, not read off the streams: a film made here always has a sound track, silent or not."""
    if not facts["has_audio"]:
        return {"check": "no_sound", "result": "failed", "detail": "no sound track"}
    try:
        lufs, why = dissect.loudness(video)
    except (Refused, OSError, subprocess.TimeoutExpired) as e:
        lufs, why = None, warning("loudness_failed", detail=str(e))
    if why:
        return {"check": "no_sound", "result": "not_checked", "detail": why["params"]["detail"]}
    if lufs is None or lufs < limit("silence_lufs"):
        return {"check": "no_sound", "result": "failed", "detail": "silent" if lufs is None else f"{lufs:g} LUFS"}
    return {"check": "no_sound", "result": "passed"}


def export(video: Path, *, product: str, platform: str, shelf_dir: Path, cover: Path | None = None,
           prefix: str = DEFAULT_PREFIX, maker: str = MAKER, extra: dict | None = None) -> dict:
    """`extra` is what the maker says of the creative beyond its files (sources, recipe, request); `made_at`, `order_batch` and
    `spend` in it, which are of the run, do not make a note that is already there say something else: the same film made for a second batch
    of a request keeps its first note."""
    video = media.video_file(video)
    ext = video.suffix.lower()
    if ext not in EXTENSIONS:
        raise Refused("container_unknown", f"{media.shown(video.name)} is not one of {', '.join(EXTENSIONS)}", file=str(video))
    if not CLEAN_ID.fullmatch(product):
        raise Refused("product_invalid", f"{product!r} is not a product id: letters, digits, . _ - and at most 60", value=product)
    if not PLATFORM.fullmatch(platform):
        raise Refused("platform_invalid", f"{platform!r} is not a platform or channel id (lower-case letters, digits, _)", value=platform)
    if not PREFIX.fullmatch(prefix):
        raise Refused("prefix_invalid", f"{prefix!r} is not a code prefix: 2 to 6 capitals or digits, a capital first", value=prefix)
    if cover is not None and (not cover.is_file() or cover.suffix.lower() not in COVERS):
        raise Refused("cover_invalid", f"{cover} is not a jpg or png file", file=str(cover))
    root = shelf_dir.expanduser().resolve()
    if not root.is_dir():
        raise Refused("shelf_missing", f"{root} is not a folder", dir=str(root))
    facts = media.probe(video)
    sha = contracts.file_sha(video)
    heard = sound(video, facts)
    facts["has_audio"] = heard["result"] != "failed"
    size = size_of(facts["width"], facts["height"])
    cover_sha = contracts.file_sha(cover) if cover is not None else None
    with db.session() as con:                           # kept before anything is copied: a run that stops leaves its code its own
        con.execute("BEGIN IMMEDIATE")                  # one code is never given twice, even to two runs at once
        row = _register(con, sha, {
            "md5": md5(video), "product": product, "platform": platform, "size": size, "ext": ext, "bytes": facts["size_bytes"],
            "duration_s": facts["duration_s"], "width": facts["width"], "height": facts["height"],
            "has_audio": int(facts["has_audio"])}, prefix, root)
        placements = channels.rows(con, platform)
    found = channels.judge(facts, ext, placements)
    checks = [channels.spec(facts, ext, placements), heard]
    if heard["result"] == "not_checked":
        found.append(warning("loudness_failed", name=media.shown(video.name), detail=heard["detail"]))
    folder = root / "finished" / product / row["code"]
    name = f"{row['size']}{row['ext']}"
    files = [{"file": name, "sha256": sha, "kind": "video", "duration_s": max(0.1, row["duration_s"])}]
    copies = [(video, name, sha)]
    if cover is not None:
        cover_name = f"{row['size']}{cover.suffix.lower()}"
        files[0]["cover_sha256"] = cover_sha
        files.append({"file": cover_name, "sha256": cover_sha, "kind": "image"})
        copies.append((cover, cover_name, cover_sha))
    doc = {"creative": row["code"], "maker": maker, "product": product, "files": files, **(extra or {})}
    note = folder / NOTE
    held = _note(note)
    of_run = dict.fromkeys(("made_at", "order_batch", "spend"))
    if held is not None and {**held, **of_run} != {**doc, **of_run}:
        raise Refused("note_exists", f"{note} says something else: a delivery note is written once", file=str(note))
    for source, file_name, file_sha_ in copies:
        contracts.copy(source, folder / file_name, file_sha_)
    if held is None:
        contracts.put(note, contracts.render(CONTRACT, doc))
    with db.session() as con:                           # on the shelf now: from here the lists name it
        con.execute("UPDATE creatives SET delivered_on = COALESCE(delivered_on, ?), path = ? WHERE sha256 = ?",
                    (contracts.today(), str(folder / name), sha))
    if row["size"] not in SIZES:
        found.append(warning("size_unusual", size=row["size"]))
    return {"files": [{"path": str(note), "sha256": contracts.file_sha(note), "bytes": note.stat().st_size, "written": held is None}],
            "creative": row["code"], "folder": str(folder), "video": name, "film_checks": checks, "warnings": found}
