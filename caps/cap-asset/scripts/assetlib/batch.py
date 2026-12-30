"""`export handoff.batch/1`: the creatives on the shelf with their final names, whether each may be uploaded, and for which destinations.

  * Ids: `family` is shelf.family_id of the creative's folder name; the original names stay in `files[].path`.
  * Names: `<family>_<size><ext>`; the size is the one the file name says, else the shape it measures. Two pictures (or two videos)
    of one size are never taken for one creative's files: it is blocked.
  * Rights: a maker declares what a creative was made from; no declaration is unknown, never "made from nothing". An original nobody
    spoke about is a reminder (params rights_unconfirmed_originals), a stop a person gave blocks at once. An ad the client made is the client's own.
  * Sizes: a maker's picture needs every size of params required_sizes; the client's own picture needs one of them.
    A size the maker's note says it did not make, with a known reason (shelf.declared), is not missing.
  * A maker's note with `placeholders` is an internal sample: blocked.
  * A picture or video whose product or kind the shelf cannot tell is a finding of the batch (shelf.place), in no creative.
  * Destinations: the placements of the imported channels/1. A destination with no row is unknown, neither ready nor blocked.

From asset-skill-pack@3c0559c2:scripts/export_batch.py, scripts/_lib/batch_doc.py, handoff_core.py (names, pixels, tags),
shelf_rights.py and destinations.py.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import PurePosixPath
from urllib.parse import quote

from assetlib import channels, exchange, folder, shelf, store
from assetlib.core import PACK, Refusal, contract_rules, stamp

CONTRACT = "handoff.batch/1"
SIZES = {"1x1": 1.0, "4x5": 0.8, "9x16": 9 / 16, "16x9": 16 / 9}
RATIO_TOLERANCE = 0.02
MEGABYTE = 1 << 20
MACRO = re.compile(r"\{\{[a-z_.]+\}\}")        # a platform fills it at serve time: sent as it stands


def finding(severity: str, check: str, message: str, subject: str | None = None) -> dict:
    return {"check": check, "severity": severity, "message": message, **({"subject": subject} if subject else {})}


def size_ratios(rows: list[dict]) -> dict[str, tuple[float, float]]:
    """{size: (width / height, tolerance)} of the usual sizes and the imported placements."""
    out = {k: (v, RATIO_TOLERANCE) for k, v in SIZES.items()}
    for row in rows:
        value = channels.ratio(row["ratio"])
        if value:
            out[row["size"].removesuffix("v")] = (value, row.get("ratio_tol", RATIO_TOLERANCE))
    return out


def named_sizes(path: str, sizes: dict) -> list[str]:
    stem = PurePosixPath(path).stem
    found = []
    for size in sizes:
        words = {size, size.replace("x", "_"), size.replace("x", "-")}
        if any(re.search(rf"(?<![A-Za-z0-9]){re.escape(w)}(?![A-Za-z0-9])", stem, re.IGNORECASE) for w in words):
            found.append(size)
    return found


def _shaped(f: dict, ratio: float, tolerance: float) -> bool:
    return bool(f["width"] and f["height"]) and abs((f["width"] / f["height"]) / ratio - 1) <= tolerance


def name_files(c: dict, sizes: dict) -> tuple[list[dict], list[dict]]:
    """([{size, name, row}], findings): a file with no one size is not listed, and its finding says why."""
    out, found, taken = [], [], {}
    for row in c["files"]:
        path = row["path"]
        said = named_sizes(path, sizes)
        if len(said) > 1:
            found.append(finding("block", "name_size_ambiguous", f"{path} mentions more than one size: {', '.join(said)}", path))
            continue
        size = said[0] if said else next((s for s, (r, t) in sizes.items() if _shaped(row, r, t)), None)
        if size is None:
            found.append(finding("block", "name_size_unknown", f"{path} names no size and its shape is none", path))
            continue
        if said and row["width"] and not _shaped(row, *sizes[size]):
            found.append(finding("block", "image_ratio_off", f"{path} is {row['width']}x{row['height']}, not the shape of {size}", path))
        name = f"{shelf.family_id(c['creative'])}_{size}{PurePosixPath(path).suffix.lower()}"
        other = taken.setdefault((size, shelf.kind_of(path)), row)
        if other is not row:
            differ = "different" if other["sha256"] != row["sha256"] else "the same"
            found.append(finding("block", "name_collision", f"{other['path']} and {path} are both {size}, with {differ} content", path))
        out.append({"size": size, "name": name, "row": row})
    return out, found


def judge_rights(c: dict, originals: dict, said: dict, unconfirmed: str) -> tuple[str, list[dict]]:
    """(ok | pending | blocked, findings). `said`: {sha256: [records]}; a stop counts the moment it is written."""
    family = shelf.family_id(c["creative"])
    decl = c["declared"]
    if not c["client"] and decl is None:
        return "pending", [finding("block", "rights_sources_undeclared", f"{family} has no usable sources.json, so what it was made from is unknown")]
    shas = sorted({f["sha256"] for f in c["files"]}) if c["client"] else decl["sources"]

    def verdict(sha: str) -> str | None:
        history = said.get(sha, [])
        if history and history[-1]["value"] == "not_cleared":
            return "not_cleared"
        return next((r["value"] for r in reversed(history) if r["confirmed_by"]), None)

    stopped = [s for s in shas if verdict(s) == "not_cleared"]
    if stopped:
        return "blocked", [finding("block", "rights_not_cleared", f"{family}: a person judged not cleared: {', '.join(stopped)}")]
    if c["client"]:
        return "ok", [finding("warn", "client_made_rights_presumed", f"{family} is the client's own ad: cleared for ads until the client says stop")]
    lost = [s for s in shas if c["product"] not in originals.get(s, ())]
    if lost:
        return "pending", [finding("block", "source_not_on_shelf", f"{family}: a source is not an original of {c['product']} on the shelf: {', '.join(lost)}")]
    waiting = [s for s in shas if verdict(s) not in ("owned", "licensed")]
    if waiting and unconfirmed == "block":
        return "pending", [finding("block", "rights_pending", f"{family}: no one has said these originals may be used in ads: {', '.join(waiting)}")]
    if waiting:
        return "ok", [finding("warn", "rights_pending", f"{family}: nobody confirmed these originals, so they are taken as cleared until the client "
                                                       f"says stop: {', '.join(waiting)}")]
    return "ok", []


def judge_destination(rows: list[dict], files: list[dict], required: list[str], rights: str) -> dict:
    """One destination's placements of one medium against the files."""
    shaped, good = {}, set()
    for p in rows:
        value = channels.ratio(p["ratio"])
        if not value:
            continue
        size = p["size"].removesuffix("v")
        for f in files:
            row = f["row"]
            if not _shaped(row, value, p.get("ratio_tol", RATIO_TOLERANCE)):
                continue
            shaped.setdefault(size, []).append(row["path"])
            length = row["duration_s"]
            if row["width"] >= p.get("min_w", 0) and row["height"] >= p.get("min_h", 0) \
                    and row["bytes"] <= p.get("max_mb", float("inf")) * MEGABYTE \
                    and (p["medium"] != "video" or (length is not None and p.get("min_s", 0) <= length <= p.get("max_s", float("inf")))):
                good.add(size)
    takes = sorted({p["size"].removesuffix("v") for p in rows})
    if rights != "ok":
        return {"status": "rights_blocked", "reason": "a source of this creative is not cleared"}
    if not shaped:
        return {"status": "missing_sizes", "missing_sizes": takes, "reason": f"needs {' or '.join(takes)}"}
    if not good:
        return {"status": "over_limit", "over_limit": sorted({x for v in shaped.values() for x in v}),
                "reason": "under the minimum, over the biggest file or outside the length range"}
    missing = [s for s in required if s in takes and s not in good]
    if missing:
        return {"status": "missing_sizes", "missing_sizes": missing, "reason": f"needs {', '.join(missing)}"}
    return {"status": "ready"}


def entry_of(table: dict, key: str, family: str, folder_name: str):
    """One creative's cell of the client's table, which may know it by its id or by its folder's name."""
    cells = table.get(key, {})
    return cells.get(family) or cells.get(folder_name)


def utm(table: dict, family: str, folder_name: str) -> dict | None:
    """The tags of one creative from the client's own table, or None when the table gives it no campaign or page."""
    campaign, url = entry_of(table, "campaigns", family, folder_name), entry_of(table, "url", family, folder_name)
    if not campaign or not url:
        return None
    content = entry_of(table, "content", family, folder_name) or family
    fixed = {k: str(v) for k, v in table.get("fixed", {}).items()}
    values = {**fixed, "utm_campaign": str(campaign), "utm_content": str(content)}
    order = table.get("order") or list(values)
    tags = "&".join(f"{k}={values[k] if MACRO.fullmatch(fixed.get(k, '')) else quote(values[k], safe='-_.~')}" for k in order if k in values)
    return {"tags": tags, "url": f"{url}{'&' if '?' in url else '?'}{tags}", "content": str(content)}


def twice_of(creatives: list[dict]) -> dict[str, list[dict]]:
    """{family: its folders} of the ids more than one folder carries."""
    out: dict[str, list[dict]] = {}
    for c in creatives:
        out.setdefault(shelf.family_id(c["creative"]), []).append(c)
    return {k: v for k, v in out.items() if len(v) > 1}


def _folders(held: list[dict]) -> tuple[list[str], bool]:
    """(the folders' paths, whether their files differ)."""
    paths = [c["files"][0]["path"].rpartition("/")[0] for c in held]
    return paths, len({tuple(sorted(f["sha256"] for f in c["files"])) for c in held}) > 1


def creative(c: dict, data: dict, rows: list[dict], params: dict, table: dict, twice: dict) -> dict:
    files, found = name_files(c, size_ratios(rows))
    family = shelf.family_id(c["creative"])
    if family != c["creative"]:
        found.append(finding("warn", "name_cleaned", f"the folder {c['creative']!r} is no clean token: its creative number is {family}"))
    if family in twice:
        paths, differ = _folders(twice[family])
        found.append(finding("block", "name_collision", f"{', '.join(paths)} carry the creative number {family}, with "
                                                        f"{'different' if differ else 'the same'} content: rename or remove one"))
    rights, said = judge_rights(c, data["originals"], data["rights"], params["rights_unconfirmed_originals"])
    found += said
    if (c["declared"] or {}).get("placeholders"):
        found.append(finding("block", "placeholder_sample", f"{family} is an internal sample that still shows stand-ins: it is never uploaded"))
    video = any(shelf.kind_of(f["row"]["path"]) == "video" for f in files)
    have = {f["size"] for f in files}
    unmade = (c["declared"] or {}).get("unmade", [])
    required = [] if video else [s for s in params["required_sizes"] if s not in unmade]
    wanted = required
    if c["client"] and wanted:
        wanted = [] if have & set(wanted) else wanted
    missing = [s for s in wanted if s not in have]
    if missing:
        found.append(finding("block", "name_size_missing", f"{family} lacks {', '.join(missing)}"))
    decl = c["declared"] or {}
    out = {"family": family, "rights": rights, "product": c["product"], "source": "client_made" if c["client"] else "maker",
           "item": decl.get("item") or [c["product"]], "files": []}
    maker = "client" if c["client"] else decl.get("maker")
    if maker:
        out["maker"] = maker
    if decl.get("sources"):
        out["sources"] = decl["sources"]
    for key in ("claims", "class", "rights_code", "rights_params", "request_id", "brief_id", "selling_point", "verbatim_of"):
        if decl.get(key) is not None:
            out[key] = decl[key]
    if decl.get("attrs"):
        probe = {"family": family, "attrs": decl["attrs"], **({"verbatim_of": decl["verbatim_of"]} if "verbatim_of" in decl else {})}
        problems = contract_rules.problems(CONTRACT, {"creatives": [probe]})
        if problems:
            found.append(finding("block", "attrs_invalid", problems[0]))
        else:
            out["attrs"] = decl["attrs"]
    images = {f["row"]["sha256"] for f in files if shelf.kind_of(f["row"]["path"]) == "image"}
    for f in files:
        row, kind = f["row"], shelf.kind_of(f["row"]["path"])
        entry = {"path": row["path"], "size": f["size"], "name": f["name"], "sha256": row["sha256"], "bytes": row["bytes"], "kind": kind}
        for key in ("width", "height", "duration_s"):
            if row[key] is not None:
                entry[key] = row[key]
        if kind == "image" and row["sha256"] in decl.get("words", {}):
            entry["text_on_image"] = decl["words"][row["sha256"]]
        cover = decl.get("covers", {}).get(row["sha256"])
        if kind == "video" and cover in images:
            entry["cover_sha256"] = cover
        out["files"].append(entry)
    ready_for = []
    for name in sorted({channels.destination(p["channel"]) for p in rows}):
        placements = [p for p in rows if channels.destination(p["channel"]) == name and p["medium"] == ("video" if video else "picture")]
        if placements:
            need = [] if c["client"] else required
            ready_for.append({"destination": name, **judge_destination(placements, [f for f in files if (shelf.kind_of(f["row"]["path"]) == "video") == video], need, rights)})
    if ready_for:
        out["ready_for"] = ready_for
    out["status"] = "blocked" if any(f["severity"] == "block" for f in found) or not files else "ready"
    if missing:
        out["missing_sizes"] = missing
    campaign = entry_of(table, "campaigns", family, c["creative"])
    if campaign:
        out["campaign"] = str(campaign)
    if out["status"] == "ready" and table:
        tags = utm(table, family, c["creative"])
        if tags:
            out["utm"] = tags
        else:
            found.append(finding("warn", "utm_incomplete", f"{family}: the client's table gives it no campaign or no page, so it carries no URL tags"))
    if found:
        out["findings"] = [{**f, "subject": f.get("subject", family)} for f in found]
    return out


def pull_shelf(directory: str) -> tuple[list[dict], list[dict]]:
    """(fetched, warnings): read the shelf and say at once what the batch would hold back or rename."""
    con = store.open_db()
    before = {r["path"]: r["sha256"] for r in folder.rows(con, shelf.SOURCE)}
    con.close()
    fetched = folder.pull(directory, shelf.SOURCE)
    con = store.open_db()
    try:
        rows = folder.rows(con, shelf.SOURCE)
        creatives = shelf.read(rows, folder.notes(con, shelf.SOURCE))["creatives"]
        sizes = size_ratios(channels.rows(con))
    finally:
        con.close()
    out = [{"code": "shelf_file_changed", "params": {"path": r["path"], "was": before[r["path"]], "now": r["sha256"]}}
           for r in rows if before.get(r["path"], r["sha256"]) != r["sha256"] and (shelf.place(r["path"]) or {}).get("what") == "creative"]
    out += [{"code": "shelf_file_skipped", "params": {"path": r["path"], "why": where["why"]}}
            for r in rows if (where := shelf.place(r["path"])) and where["what"] == "unclear"]
    products = sorted({"/".join(r["path"].split("/")[:2]) for r in rows
                       if (w := shelf.place(r["path"])) and w["what"] == "original" and not shelf.PRODUCT.fullmatch(w["product"])})
    out += [{"code": "shelf_product_name", "params": {"folder": p, "message": "a maker takes no photos from this folder: rename it to lower-case letters, digits "
             "and single hyphens (robot-t7), and write the product's own name as `title` in items.json"}} for p in products]
    for family, held in twice_of(creatives).items():
        paths, differ = _folders(held)
        out.append({"code": "shelf_creative_twice", "params": {"family": family, "folders": paths, "content_differs": differ}})
    for c in creatives:
        family = shelf.family_id(c["creative"])
        if family != c["creative"]:
            out.append({"code": "shelf_name_cleaned", "params": {"folder": c["files"][0]["path"].rpartition("/")[0], "family": family}})
        out += [{"code": f"shelf_{f['check']}", "params": {"path": f.get("subject", family), "message": f["message"]}}
                for f in name_files(c, sizes)[1]]
    return fetched, out


UNCLEAR = {"product_unclear": "which product it shows is not told: it is handed to nobody until it is filed under one",
           "kind_unclear": "its folder does not say whether it is a finished creative or raw material",
           "format_unknown": "not a picture or a video this shelf can read (JPEG, PNG, MP4, MOV)"}


def build(params: dict) -> dict:
    con = store.open_db()
    try:
        rows = folder.rows(con, shelf.SOURCE)
        notes = folder.notes(con, shelf.SOURCE)
        placements = channels.rows(con)
        rights = store.records(con, "rights")
    finally:
        con.close()
    if not rows:
        raise Refusal("shelf_not_read", "the shelf has not been read", ["asset pull shelf --dir <folder>"])
    try:
        table = json.loads(notes.get("utm.json") or "{}")
    except ValueError as e:
        raise Refusal("utm_invalid", f"utm.json is not JSON: {e}") from e
    data = {**shelf.read(rows, notes), "rights": rights}
    twice = twice_of(data["creatives"])
    creatives = {}
    for c in data["creatives"]:
        family = shelf.family_id(c["creative"])
        if family not in creatives:
            creatives[family] = creative(c, data, placements, params, table, twice)
    listed = list(creatives.values())
    batch = hashlib.sha256(json.dumps(listed, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    doc = {"producer": PACK, "produced_at": stamp(), "batch": batch, "creatives": listed}
    found = [] if placements else [finding("warn", "channels_none", "no channels/1 has been imported: no destination is judged")]
    for f in data["unclear"]:
        subject = shelf.public_path(f["path"], f["sha256"])
        found.append(finding("warn", f["why"], f"{subject}: {UNCLEAR[f['why']]}", subject))
    if found:
        doc["findings"] = found
    return doc


def export(params: dict, out: str | None = None) -> dict:
    return exchange.write(CONTRACT, build(params), out)
