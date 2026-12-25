"""`export shelf.delivery/1`: finished pictures of one creative go onto the asset shelf, with the code it keeps for life.

    <shelf>/finished/<product>/<code>/<size>.<jpg|png>   the pictures, their bytes unchanged, one per size
    <shelf>/finished/<product>/<code>/sources.json       the delivery note, written last: a folder without one is unknown to the shelf

The code is `<PREFIX>-<NNNN>-<check digit>` (Damm); the same pictures always carry the same code. This pack makes no picture yet,
it takes finished ones. The words on a picture travel with it in `files[].text_on_image` (protocol v0.5.39): as `--words` states
them, else as the reader read every one of them, else left out. A language is written only when `--words` states it.

From ug/shared/image-creatives-skill-pack@6a40c8b7:scripts/_lib/imgc_core.py and :scripts/ingest_stills.py; the code and the folder
as ug/capabilities/video delivers a video.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
from pathlib import Path

from lib import contracts, db, demand, feedback, pictures, reader
from lib.errors import Refused

CONTRACT = "shelf.delivery/1"
NOTE = feedback.NOTE
EXTENSIONS = (".jpg", ".jpeg", ".png")
SIZES = {"4x5": 0.8, "9x16": 9 / 16, "1x1": 1.0, "16x9": 16 / 9, "1.91x1": 1.91}
CLEAN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,59}")
PREFIX = re.compile(r"[A-Z][A-Z0-9]{1,5}")
DEFAULT_PREFIX = "IMG"
_DAMM = ("0317598642", "7092154863", "4206871359", "1750983426", "6123045978",
         "3674209581", "5869720134", "8945362017", "9438617205", "2581436790")


def code_of(prefix: str, serial: int) -> str:
    number, check = f"{serial:04d}", 0
    for ch in number:
        check = int(_DAMM[check][int(ch)])
    return f"{prefix}-{number}-{check}"


def size_of(width: int, height: int) -> str:
    """The size a file is named by: a usual ratio it is within 2 percent of, else its own reduced ratio."""
    for name, ratio in SIZES.items():
        if abs(width / height - ratio) / ratio <= 0.02:
            return name
    g = math.gcd(width, height)
    return f"{width // g}x{height // g}"


def _listed(path: Path | None, kind: type, code: str):
    if path is None:
        return None
    try:
        doc = json.loads(path.read_text("utf-8-sig"))
    except (OSError, ValueError) as e:
        raise Refused(code, f"{path}: {e}", file=str(path)) from None
    if not isinstance(doc, kind):
        raise Refused(code, f"{path} is not a JSON {'object' if kind is dict else 'list'}", file=str(path))
    return doc


def _held(path: Path) -> dict | None:
    return feedback._note(path) if path.is_file() else None


def _register(con, shas: list[str], product: str, request_id: str | None, prefix: str, root: Path) -> dict:
    """The ledger row of these pictures: the one already given to exactly them (same product and request), else a new serial no
    folder of this shelf carries (a lost ledger does not give a code out again)."""
    marks = ",".join("?" * len(shas))
    codes = {r[0] for r in con.execute(f"SELECT code FROM creative_files WHERE sha256 IN ({marks})", shas)}
    if codes:
        code = sorted(codes)[0]
        files = {r[0] for r in con.execute("SELECT sha256 FROM creative_files WHERE code = ?", (code,))}
        row = con.execute("SELECT * FROM creatives WHERE code = ?", (code,)).fetchone()
        if len(codes) > 1 or files != set(shas) or (row["product"], row["request_id"]) != (product, request_id):
            raise Refused("picture_registered", f"a picture given here is already part of {code}: a code's files never change",
                          code_given=code, product=row["product"], request_id=row["request_id"])
        return dict(row)
    serial = 1 + con.execute("SELECT COALESCE(MAX(serial), 0) FROM creatives").fetchone()[0]
    while any((root / "finished").glob(f"*/{code_of(prefix, serial)}")):
        serial += 1
    row = {"serial": serial, "code": code_of(prefix, serial), "product": product, "request_id": request_id,
           "given_at": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds"), "delivered_on": None}
    con.execute(f"INSERT INTO creatives ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
    con.executemany("INSERT INTO creative_files VALUES (?,?)", [(s, row["code"]) for s in shas])
    return row


def _words(files: list[dict], paths: dict, given: dict, held: dict | None) -> list[dict]:
    """Puts text_on_image on each file entry; returns the warnings. What a note on the shelf already says is not read again."""
    unknown = sorted(set(given) - {p.name for p in paths.values()})
    if unknown:
        raise Refused("words_invalid", f"--words names no picture given here: {', '.join(unknown)}", names=unknown)
    before = {f["file"]: f for f in (held or {}).get("files", [])}
    warnings = []
    for entry in files:
        path = paths[entry["file"]]
        if path.name in given:
            entry["text_on_image"] = given[path.name]
            continue
        if entry["file"] in before:
            if "text_on_image" in before[entry["file"]]:
                entry["text_on_image"] = before[entry["file"]]["text_on_image"]
            continue
        why = "reader_missing" if reader.missing() else None
        if why is None:
            try:
                found = reader.words(path)
            except ValueError:
                why = "reader_failed"
            else:
                if found is None:
                    why = "text_not_all_read"
                else:
                    entry["text_on_image"] = [{"text": t} for t in found]
        if why:
            warnings.append({"code": "text_unread", "params": {"file": path.name, "why": why}})
    return warnings


def export(paths_given: list[Path], *, shelf_dir: Path, product: str | None = None, request_id: str | None = None,
           words: Path | None = None, claims: Path | None = None, form: str | None = None, maker: str = "person",
           sources: list[Path] | None = None, prefix: str = DEFAULT_PREFIX) -> dict:
    given_words = _listed(words, dict, "words_invalid") or {}
    given_claims = _listed(claims, list, "claims_invalid")
    if not PREFIX.fullmatch(prefix):
        raise Refused("prefix_invalid", f"{prefix!r} is not a code prefix: 2 to 6 capitals or digits, a capital first", value=prefix)
    if form is not None and not feedback.FORM.match(form):
        raise Refused("form_invalid", f"{form!r} is not a form id of image.recipe/1", value=form)
    if not maker.strip() or (maker != "person" and not sources):
        raise Refused("sources_missing", "a maker other than `person` names the pictures it worked from: --source FILE")
    root = shelf_dir.expanduser().resolve()
    if not root.is_dir():
        raise Refused("shelf_missing", f"{root} is not a folder", dir=str(root))
    try:
        source_shas = sorted({hashlib.sha256(p.read_bytes()).hexdigest() for p in sources or []})
    except OSError as e:
        raise Refused("file_unreadable", f"a --source cannot be read: {e}") from None

    copies, files, paths = [], [], {}
    for path in paths_given:
        ext = path.suffix.lower()
        if ext not in EXTENSIONS:
            raise Refused("picture_type", f"{path.name} is not one of {', '.join(EXTENSIONS)}", file=str(path))
        size = size_of(*pictures.size(path))
        if any(f["file"].rsplit(".", 1)[0] == size for f in files):
            raise Refused("size_twice", f"two pictures of size {size}: one creative holds one file per size", size=size)
        data = path.read_bytes()
        sha, name = hashlib.sha256(data).hexdigest(), f"{size}{ext}"
        copies.append((name, data))
        files.append({"file": name, "sha256": sha, "kind": "image"})
        paths[name] = path
    if len({f["sha256"] for f in files}) != len(files):
        raise Refused("size_twice", "the same picture is given twice")

    with db.session() as con:                           # kept before anything is copied: a run that stops leaves its code its own
        con.execute("BEGIN IMMEDIATE")                  # one code is never given twice, even to two runs at once
        if request_id is not None:
            held_request = con.execute("SELECT doc FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            if held_request is None:
                raise Refused("request_unknown", f"no imported ads.demand/1 holds request {request_id}",
                              ["python3 scripts/image.py import ads.demand/1 FILE"], request_id=request_id)
            asked = json.loads(held_request["doc"])
            if demand.is_video(asked):
                raise Refused("request_not_image", f"request {request_id} asks for {asked['format']}", format=asked["format"])
            if product and asked.get("product") and product != asked["product"]:
                raise Refused("product_differs", f"request {request_id} is for product {asked['product']}", value=product)
            product = product or asked.get("product")
        if product is None or not CLEAN_ID.fullmatch(product):
            raise Refused("product_invalid", f"{product!r} is not a product id: letters, digits, . _ - and at most 60", value=product)
        row = _register(con, [f["sha256"] for f in files], product, request_id, prefix, root)

    folder = root / "finished" / product / row["code"]
    note = folder / NOTE
    held = _held(note)
    if note.exists() and held is None:
        raise Refused("note_exists", f"{note} is not a delivery note", file=str(note))
    warnings = _words(files, paths, given_words, held)
    doc = {"creative": row["code"], "maker": maker, "made_at": row["given_at"], "product": product, "files": files}
    optional = {"sources": source_shas or None, "request_id": request_id, "recipe": {"form": form} if form else None,
                "claims": given_claims}
    doc.update({k: v for k, v in optional.items() if v is not None})
    found = contracts.problems(CONTRACT, doc)
    if found:                                           # only what the caller stated (words, claims) can be wrong here
        raise Refused("invalid_document", f"the note would not be a {CONTRACT}: {'; '.join(found[:5])}", contract=CONTRACT)
    if held is not None and held != doc:
        raise Refused("note_exists", f"{note} says something else: a delivery note is written once", file=str(note))
    for name, data in copies:
        contracts.put(folder / name, data)
    if held is None:
        contracts.put(note, contracts.render(CONTRACT, doc))
    with db.session() as con:
        con.execute("UPDATE creatives SET delivered_on = COALESCE(delivered_on, ?) WHERE code = ?",
                    (dt.date.today().isoformat(), row["code"]))
    for name, _ in copies:
        if name.rsplit(".", 1)[0] not in SIZES:
            warnings.append({"code": "size_unusual", "params": {"size": name.rsplit(".", 1)[0]}})
    return {"files": [{"path": str(note), "sha256": hashlib.sha256(note.read_bytes()).hexdigest(), "bytes": note.stat().st_size,
                       "written": held is None}], "creative": row["code"], "folder": str(folder), "warnings": warnings}
