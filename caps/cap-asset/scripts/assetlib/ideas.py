"""`export handoff.ideas/1`: the client's own ideas, read from the shelf by `pull shelf`.

    点子/<idea>/...  (or ideas/<idea>/...)   one idea: its text files are the client's words, its pictures are what the client means
    点子/<idea>.md|.txt                      an idea of words only
    .pages/点子/...                          the same two places for pages the client wrote in the knowledge base (kb copies them there)

  * The words travel unchanged. A line `items: a, b` names the items the idea is for (item of handoff.originals/1) and is no part of them.
  * A page is taken only when its body is the one kb's index names; until then its idea stays as it was read before.
  * An idea is `received` the day it was first read, and `withdrawn` once nothing of it is there any more; put back, it is `new` again.
  * A shelf without any file says nothing about ideas with files, a missing or broken index nothing about ideas with pages: they stay as they were.
  * An idea needs words or a picture. Anything else in its folder (a video, a document) is said in the warnings, never dropped in silence.

From asset-skill-pack@3c0559c2:scripts/_lib/idea_core.py (the folder, `items:`, received and withdrawn).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path, PurePosixPath

from assetlib import exchange, folder, shelf, store
from assetlib.core import PACK, Refusal, now, stamp

CONTRACT = "handoff.ideas/1"
PAGES, INDEX = ".pages", ".index.json"
TEXT = (".md", ".txt")
ABOUT = ("readme", "说明")          # a page or file that explains the folder is nobody's idea
ITEMS = re.compile(r"\s*items\s*[:：]\s*(.*?)\s*", re.IGNORECASE)


def decode(data: bytes) -> str | None:
    """A client's text file as text: UTF-8 or UTF-16 with its mark, else the Chinese Windows encoding; None when it is none of them."""
    for encoding in ("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def split_words(text: str) -> tuple[str, list[str]]:
    """(the client's words, the items the first `items:` line names)."""
    words, items = [], []
    for line in text.splitlines(keepends=True):
        named = ITEMS.fullmatch(line)
        if named and not items:
            items = [i.strip() for i in re.split(r"[,，、]", named.group(1)) if i.strip()]
        else:
            words.append(line)
    return "".join(words), items


def _spot(path: str) -> tuple[str, str] | None:
    """(the idea's name, the path below the ideas folder) of a file's path; None for what explains the folder."""
    below = unicodedata.normalize("NFC", path.partition("/")[2])
    parts = below.split("/")
    if len(parts) > 1:
        return parts[0], below
    file = PurePosixPath(below)
    name = file.stem if file.suffix.lower() in TEXT else ""
    return None if name.lower() in ABOUT else (name, below)


def _pages(root: Path) -> tuple[dict[str, str], set[str], bool]:
    """({path: body} of the pages kb's index confirms, the ideas with a page it does not, whether there is an index to go by)."""
    top = root / PAGES
    there = {p.relative_to(top).as_posix(): p for name in shelf.IDEAS if not top.is_symlink() for p in folder.files(top / name)}
    known = not top.is_symlink()
    try:
        index = {path: entry["sha256"] for path, entry in json.loads((top / INDEX).read_text("utf-8"))["pages"].items()} if known else {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        index, known = {}, False
    good, unsure = {}, set()
    for path in sorted({*there, *(p for p in index if p.split("/")[0] in shelf.IDEAS and "/" in p)}):
        spot = _spot(path)
        if spot is None:
            continue
        data = there[path].read_bytes() if path in there else None
        text = decode(data) if data is not None and hashlib.sha256(data).hexdigest() == index.get(path) else None
        if text is None:
            unsure.add(spot[0])
        else:
            good[path] = text
    return good, unsure, known


def read(root: Path, rows: list[dict], held: dict[str, dict]) -> tuple[dict[str, dict], set[str], list[dict]]:
    """({idea: {words, items, refs, filed, paged}}, the ideas that cannot be read whole right now, warnings) of the shelf's folder, its pulled
    rows and the ideas `held` from before."""
    pages, unsure, known = _pages(root)
    warnings = []
    filed = set()          # the ideas with a file in the folder itself, not only pages
    texts: dict[str, list[str]] = {}
    refs: dict[str, dict[str, dict]] = {}

    def unread(path: str, why: str) -> None:
        warnings.append({"code": "idea_file_skipped", "params": {"path": path, "why": why}})

    for r in rows:
        if r["path"].split("/")[0] not in shelf.IDEAS or "/" not in r["path"] or (spot := _spot(r["path"])) is None:
            continue
        name, below = spot
        if not name:
            unread(r["path"], "no_idea_folder")
        elif PurePosixPath(below).suffix.lower() in TEXT:
            try:
                text = decode((root / r["path"]).read_bytes())
            except OSError:          # moved since the shelf was read a moment ago: as it was, until the next read
                unsure.add(name)
                continue
            if text is None:
                unread(r["path"], "text_unreadable")
            else:
                filed.add(name)
                texts.setdefault(name, []).append(text)
        elif shelf.kind_of(below) == "image":
            size = {"width": r["width"], "height": r["height"]} if r["width"] and r["height"] else {}
            filed.add(name)
            refs.setdefault(name, {}).setdefault(r["sha256"], {"sha256": r["sha256"], "origin_ref": below, **size})
        else:
            unread(r["path"], "not_text_or_picture")
    paged = {_spot(path)[0] for path in pages}
    for path, text in pages.items():
        texts.setdefault(_spot(path)[0], []).append(text)
    out = {}
    for name in sorted({*texts, *refs}):
        said = [split_words(t) for t in texts.get(name, [])]
        words = [w for w, _ in said if w.strip()]
        if words or name in refs:
            out[name] = {"words": words[0] if len(words) == 1 else "\n\n".join(w.strip("\n") for w in words),
                         "items": list(dict.fromkeys(i for _, items in said for i in items)), "refs": list(refs.get(name, {}).values()),
                         "filed": name in filed, "paged": name in paged}
    unsure |= {name for name, doc in held.items() if (doc["filed"] and not rows) or (doc["paged"] and not known)}
    warnings += [{"code": "idea_not_ready", "params": {"idea": name}} for name in sorted(unsure)]
    return out, unsure, warnings


def keep(directory: str) -> list[dict]:
    """After the shelf was read: note each idea, and which ones are gone. Returns the warnings."""
    root = Path(directory).expanduser().resolve()
    con = store.open_db()
    try:
        rows = folder.rows(con, shelf.SOURCE)
        found, unsure, warnings = read(root, rows, {r["idea"]: json.loads(r["doc"]) for r in con.execute("SELECT * FROM idea WHERE status = 'new'")})
        day = now().date().isoformat()
        with con:
            for name, doc in found.items():
                if name not in unsure:
                    con.execute("INSERT INTO idea VALUES (?, ?, 'new', ?) ON CONFLICT (idea) DO UPDATE SET status = 'new', doc = excluded.doc",
                                (name, day, json.dumps(doc, ensure_ascii=False)))
            con.executemany("UPDATE idea SET status = 'withdrawn' WHERE idea = ?",
                            [(r["idea"],) for r in con.execute("SELECT idea FROM idea").fetchall() if r["idea"] not in {*found, *unsure}])
    finally:
        con.close()
    return warnings


def export(out: str | None = None) -> dict:
    con = store.open_db()
    try:
        if "root" not in folder.notes(con, shelf.SOURCE):
            raise Refusal("shelf_not_read", "the shelf has not been read", ["asset pull shelf --dir <folder>"])
        held = con.execute("SELECT * FROM idea ORDER BY idea").fetchall()
    finally:
        con.close()
    ideas = []
    for r in held:
        doc = json.loads(r["doc"])
        ideas.append({"idea": r["idea"], "received": r["received"], "status": r["status"], "words": doc["words"], "refs": doc["refs"],
                      **({"items": doc["items"]} if doc["items"] else {})})
    return exchange.write(CONTRACT, {"contract": CONTRACT, "producer": PACK, "produced_at": stamp(), "ideas": ideas}, out)
