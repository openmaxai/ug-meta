"""The ad asset shelf: where a file stands says what it is. Two layouts are read, side by side:

    originals/<product>/...                 the client's raw photos and footage of one product
    originals/<product>/creators/<who>/...  what one creator handed in
    finished/<product>/<creative>/...       what a maker delivered, with its sources.json (shelf.delivery shape)
    client/<product>/<creative>/...         ads the client made itself: no declaration asked

the client's knowledge base as kb files it (meta R459):

    products/<product>/photos|videos/...    raw material
    products/<product>/raw/...              raw material, at any depth (raw/image/<file>, raw/video/<folder>/<file>)
    products/<product>/creators/<who>/...   what one creator handed in
    products/<product>/ads/<creative>/...   a finished creative: a maker's when it has a sources.json, else the client's own
    products/<product>/finished/image|video/<creative>/...   the same, one folder more: how client libraries are filed today
    products/<product>/finished/image|video/<file>   laid there by a person, with no folder: the creative is the file's name without
                                            its sizes, wherever they stand (a-1_4x5.jpg and a-1_9x16.jpg are `a-1`); a name that is only
                                            sizes is unclear. A creative of 9:16 files alone joins the one whose name differs only by
                                            feed / story / reels or pixels (a_feed_4x5 and a_story_9x16 are `a_feed`)
    products/_shared/..., inbox/...         the product is not told yet
    点子/ ideas/                                      the client's own ideas: read by assetlib/ideas.py, no product and no creative
    archive/ brand/ campaigns/ competitors/ data/    never read

and utm.json (the client's own table of URL tags) and items.json at the root.

`<product>` is the item's id; `<creative>` is the creative's folder, and its number is `family_id` of that folder's name.
Two creatives are never merged by accident: the same name in finished/image and finished/video is two creatives (and said to be two
with one number), and so is the same name under ads/ and finished/. The creatives layers are told apart by where they stand.
A picture or video anywhere else is unclear: it is reported with why, never guessed into a product or a creative.
A creative that a newer delivery note `replaces` stays on the shelf and is no longer handed on.

From asset-skill-pack@3c0559c2:scripts/_lib/shelf_core.py (the declaration), scripts/_lib/client_made.py.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import PurePosixPath

from assetlib.media import VIDEO_EXTENSIONS

SOURCE = "shelf"
IDEAS = ("点子", "ideas")
ASIDE = ("archive", "brand", "campaigns", "competitors", "data", *IDEAS)
SHARED = "_shared"
CREATORS = "creators"
# Pictures and videos in a form this pack cannot measure: said, never dropped in silence.
UNREAD_MEDIA = (".heic", ".heif", ".webp", ".gif", ".avif", ".tif", ".tiff", ".bmp", ".webm", ".avi", ".mkv", ".mpg", ".mpeg")
SOURCES_FILE = "sources.json"
MARK = "# shelf.delivery/1"
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png")
SHA = re.compile(r"[0-9a-f]{64}")
POINT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
LANGUAGE = re.compile(r"[a-z]{2,3}(-[A-Za-z0-9]+)*")
PRODUCT = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")          # a product folder's name as makers take it
CLEAN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,59}")
CLAIM_KINDS = ("promotion", "date", "price")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
# A maker's `variant` may say a size is not made: {"9x16": {"how": "none", "reason": ...}}. Only these sizes and reasons are a verdict.
UNMADE_SIZES = ("4x5", "9x16")
UNMADE_REASONS = ("client_declined", "source_too_small", "share_too_small", "refused_at_check")
SIZE = r"\d+(?:\.\d+)?x\d+(?:\.\d+)?"
TRAILING_SIZE = re.compile(rf"(.*?)[ _-]+{SIZE}", re.IGNORECASE)
ONLY_SIZE = re.compile(rf"[ _-]*{SIZE}", re.IGNORECASE)
RATIO = re.compile(r"(?:^|[ _-])(?:1\.91x1|16x9|9x16|4x5|1x1)(?=$|[ _-])", re.IGNORECASE)          # a size we name, anywhere in a name
TALL = re.compile(r"(?:^|[ _-])9x16(?=$|[ _-])", re.IGNORECASE)
# What may differ between the names of a lone 9:16 and the picture it belongs to.
BESIDE = re.compile(r"[ _-](?:\d{3,4}x\d{3,4}|feed|stor(?:y|ies)|reels?)(?=$|[ _-])", re.IGNORECASE)


def kind_of(path: str) -> str | None:
    suffix = PurePosixPath(path).suffix.lower()
    return "image" if suffix in IMAGE_EXTENSIONS else "video" if suffix in VIDEO_EXTENSIONS else None


def family_id(name: str) -> str:
    """The creative's number of a folder name (handoff.batch/1 x-rules). A clean name is its own number. Any other becomes what is
    left of it in ASCII plus a digest of the whole name, so it never depends on what else is on the shelf, and two names never share one."""
    name = unicodedata.normalize("NFC", name)          # one name, whichever way the disk spells its accents
    if CLEAN_ID.fullmatch(name):
        return name
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", ascii_name).strip("._-")[:51].rstrip("._-")
    return f"{stem or 'c'}-{hashlib.sha256(name.encode()).hexdigest()[:8]}"


def flat_creative(stem: str) -> str | None:
    """The creative of a flat finished file's name: the name without the pixels at its end and without the sizes we name, wherever
    they stand (`a_4x5_1080x1350` is `a`), or None when nothing but sizes is left (a name of no creative: never guessed)."""
    name = stem
    while named := TRAILING_SIZE.fullmatch(name):
        name = named.group(1)
    if ONLY_SIZE.fullmatch(name):
        return None
    bare = RATIO.sub("", name)
    if bare != name and RATIO.match(name):
        bare = bare.lstrip(" _-")
    return bare if bare.strip(" _-") else None


def _join_tall(creatives: dict[tuple, list[dict]]) -> None:
    """A flat creative whose files are all named 9:16 goes into the first flat one of the same product and medium that has none and
    whose name is the same but for BESIDE."""
    tall = lambda r: bool(TALL.search(PurePosixPath(r["path"]).stem))
    flat = sorted(k for k in creatives if k[0] == "kb_flat")
    for key in [k for k in flat if all(tall(r) for r in creatives[k])]:
        home = next((k for k in flat if k != key and k in creatives and (k[1], k[3]) == (key[1], key[3])
                     and not any(tall(r) for r in creatives[k]) and BESIDE.sub("", k[2]) == BESIDE.sub("", key[2])), None)
        if home:
            creatives[home] += creatives.pop(key)


def person_ref(creator: str) -> str:
    """A creator's stable id (handoff.originals/1 person_ref): from the folder's name, which itself never travels."""
    return f"cr-{hashlib.sha256(unicodedata.normalize('NFC', creator).encode()).hexdigest()[:8]}"


def public_path(path: str, sha256: str) -> str:
    """The path as a contract may say it: under creators/, the person's folder is their id and the file its digest."""
    parts = path.split("/")
    if CREATORS in parts[:-2]:
        at = parts.index(CREATORS) + 1
        return "/".join([*parts[:at], person_ref(parts[at]), f"{sha256[:16]}{PurePosixPath(path).suffix.lower()}"])
    return path


def place(path: str) -> dict | None:
    """What a file is by where it stands: {what: original | creative | unclear, ...}, or None for a file that is not read
    (a note, the archive, an idea, a document). An original has `product` and `creator` (None: the client's own); a creative has `layer`,
    `product` and `creative` (and a `group` when one layer holds two media, so two names never meet); unclear has `why` (product_unclear | kind_unclear | format_unknown) and the `product` if told."""
    parts = path.split("/")
    top, n, kind = parts[0], len(parts), kind_of(path)
    suffix = PurePosixPath(path).suffix.lower()
    if suffix == ".json" or (n > 1 and top in ASIDE):
        return None
    delivery = top in ("finished", "client")
    if not kind and not (suffix in UNREAD_MEDIA or delivery):
        return None
    product, spot = None, None
    if top in ("originals", "finished", "client") and n >= 3:
        product, spot = parts[1], parts[2:]
    elif top == "products" and n >= 3 and parts[1] != SHARED:
        product, spot = parts[1], parts[2:]
    if not kind:
        return {"what": "unclear", "why": "format_unknown", "product": product}
    if product is None:
        return {"what": "unclear", "why": "product_unclear", "product": None}
    handed = {"what": "original", "product": product, "creator": spot[1] if spot[0] == CREATORS and len(spot) >= 3 else None}
    if top == "originals":
        return handed
    if delivery and len(spot) == 2:
        return {"what": "creative", "layer": top, "product": product, "creative": spot[0]}
    if top == "products":
        if (spot[0] in ("photos", "videos", "raw") and len(spot) >= 2) or handed["creator"]:
            return handed
        if spot[0] == "finished" and len(spot) == 3 and spot[1] in ("image", "video"):
            name = flat_creative(PurePosixPath(spot[2]).stem) if kind == spot[1] else None
            if name:
                return {"what": "creative", "layer": "kb_flat", "product": product, "creative": name, "group": spot[1]}
        if spot[0] == "finished" and len(spot) == 4 and spot[1] in ("image", "video"):
            return {"what": "creative", "layer": "kb_finished", "product": product, "creative": spot[2], "group": spot[1]}
        if spot[0] == "ads" and len(spot) == 3:
            return {"what": "creative", "layer": "ads", "product": product, "creative": spot[1]}
    return {"what": "unclear", "why": "kind_unclear", "product": product}


def _claims(value) -> list[dict] | None:
    """A list with one malformed claim is unknown: half of what a picture says is never taken for all of it. [] is kept (looked, none)."""
    if not isinstance(value, list):
        return None
    out = []
    for c in value:
        if not isinstance(c, dict) or c.get("kind") not in CLAIM_KINDS or not str(c.get("text") or "").strip():
            return None
        claim = {"kind": c["kind"], "text": str(c["text"]).strip()}
        if "on" in c:
            if not isinstance(c["on"], str) or not DAY.fullmatch(c["on"]):
                return None
            claim["on"] = c["on"]
        out.append(claim)
    return out


def _read_words(value) -> bool:
    """Whether these are the words somebody read on a picture; [] is: read, and none there."""
    return isinstance(value, list) and all(isinstance(w, dict) and isinstance(w.get("text"), str) and w["text"].strip()
                                           and ("lang" not in w or isinstance(w["lang"], str) and LANGUAGE.fullmatch(w["lang"])) for w in value)


def _unmade(variant) -> list[str]:
    cells = variant if isinstance(variant, dict) else {}
    return [size for size in UNMADE_SIZES
            if isinstance(cell := cells.get(size), dict) and cell.get("how") == "none" and cell.get("reason") in UNMADE_REASONS]


def declared(text: str | None, creative: str) -> dict | None:
    """A maker's sources.json, or None when it does not declare at least one well-formed source. A creative a person made
    (`maker` person) may leave the sources out, and so may one that says `no_shelf_source`, never beside a source. A note that names another creative is no note. The contract's first line is
    dropped when it is there, bare JSON is still taken, and another contract's mark leaves no note."""
    text = text or ""
    first, _, rest = text.partition("\n")
    try:
        doc = json.loads(rest if first.rstrip() == MARK else text)
    except ValueError:
        return None
    if not isinstance(doc, dict) or doc.get("creative", creative) != creative:
        return None
    maker = str(doc.get("maker") or "").strip() or None
    sources = doc.get("sources")
    unsourced = doc.get("no_shelf_source") is True
    if unsourced and sources:
        return None
    if not ((maker == "person" or unsourced) and sources in (None, [])):
        if not isinstance(sources, list) or not sources:
            return None
    shas = [s.strip().lower() if isinstance(s, str) else "" for s in sources or []]
    if not all(SHA.fullmatch(s) for s in shas):
        return None
    out = {"maker": maker, "sources": sorted(set(shas))}
    if "placeholders" in doc:          # an internal sample (shelf.delivery/1 x-rules): a reader refuses to place it
        out["placeholders"] = True
    for key in ("class", "rights_code", "request_id", "brief_id"):
        if isinstance(doc.get(key), str) and doc[key].strip():
            out[key] = doc[key].strip()
    if "rights_code" in out and isinstance(doc.get("rights_params"), dict):
        out["rights_params"] = doc["rights_params"]
    if "request_id" in out and isinstance(doc.get("verbatim_of"), str) and doc["verbatim_of"].strip():
        out["verbatim_of"] = doc["verbatim_of"]          # a replica is the client's order: without its request_id it is none
    if isinstance(doc.get("replaces"), str) and doc["replaces"] != creative:
        out["replaces"] = doc["replaces"]
    item = doc.get("item")
    if isinstance(item, list) and item and all(isinstance(v, str) and v.strip() for v in item):
        out["item"] = list(dict.fromkeys(v.strip() for v in item))
    claims = _claims(doc.get("claims"))
    if claims is not None:
        out["claims"] = claims
    if isinstance(doc.get("attrs"), dict) and doc["attrs"]:
        out["attrs"] = doc["attrs"]
    point = doc.get("selling_point")
    if isinstance(point, str) and POINT.fullmatch(point):
        out["selling_point"] = point
    files = [f for f in doc["files"] if isinstance(f, dict) and isinstance(f.get("sha256"), str)] if isinstance(doc.get("files"), list) else []
    out["words"] = {f["sha256"].lower(): f["text_on_image"] for f in files if _read_words(f.get("text_on_image"))}
    out["unmade"] = _unmade(doc.get("variant"))
    out["covers"] = {f["sha256"]: f["cover_sha256"] for f in files if isinstance(f.get("cover_sha256"), str)}
    return out


def read(rows: list[dict], notes: dict[str, str]) -> dict:
    """{originals {sha256: products}, creatives [{product, creative, client, files, declared}], unclear [{path, sha256, why,
    product}]} of the pulled shelf rows."""
    originals: dict[str, set[str]] = {}
    creatives: dict[tuple[str, str, str, str], list[dict]] = {}
    unclear = []
    for r in rows:
        where = place(r["path"])
        if where is None:
            continue
        if where["what"] == "original":
            originals.setdefault(r["sha256"], set()).add(where["product"])
        elif where["what"] == "creative":
            creatives.setdefault((where["layer"], where["product"], where["creative"], where.get("group", "")), []).append(r)
        else:
            unclear.append({"path": r["path"], "sha256": r["sha256"], "why": where["why"], "product": where["product"]})
    _join_tall(creatives)
    out = []
    for (layer, product, creative, _), files in sorted(creatives.items()):
        note = notes.get(f"{files[0]['path'].rpartition('/')[0]}/{SOURCES_FILE}")
        client = layer in ("client", "kb_flat") or (layer in ("ads", "kb_finished") and note is None)
        out.append({"product": product, "creative": creative, "client": client, "files": files,
                    "declared": None if client else declared(note, creative)})
    # A sample is never handed on, so it takes no creative's place.
    old = {d["replaces"] for c in out if (d := c["declared"]) and "replaces" in d and not d.get("placeholders")}
    return {"originals": originals, "creatives": [c for c in out if c["creative"] not in old], "unclear": unclear}
