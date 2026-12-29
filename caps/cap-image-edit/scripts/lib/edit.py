"""Does the editing jobs of one image.edit_order/1 on this host: no paid call, no drawing, and the source is only read. Which job is
done and whether its result may be used are the core's (module `image`: image_plan_edit_jobs, image_judge_cutout); the pixel work is
fit_worker.py's `mask` and `page`.

A source is named by sha256 (a file that lay beside the order, held at import) or by its path under the hub, and never outside it."""

from __future__ import annotations

import hashlib
import re
import tempfile
from pathlib import Path

from lib import core, data, reader, work
from lib.errors import Refused

SHA = re.compile(r"[0-9a-f]{64}")
NEED = ("pypdf",)                                # beside the picture work's own


def keep(blob: bytes) -> str:
    """Holds a file by its sha256, written once."""
    sha = hashlib.sha256(blob).hexdigest()
    path = data.data_dir() / "held" / sha
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f".{sha}.part")
        part.write_bytes(blob)
        part.replace(path)
    return sha


def kept(sha: str) -> Path | None:
    path = data.data_dir() / "held" / sha
    return path if SHA.fullmatch(sha) and path.is_file() else None


def require() -> None:
    gone = reader.missing(tuple(dict.fromkeys(work.NEED + NEED)))
    if gone:
        raise Refused("editor_missing", f"the libraries the editing jobs need are not installed: {', '.join(gone)}",
                      [reader.install()], missing=gone)


def _no(state: str, code: str, why: str) -> dict:
    return {"state": state, "code": code, "why": why}


def _source(name: str, hub: Path) -> tuple[str | None, dict | None]:
    """(the sha256 of the held source, None) or (None, why there is none)."""
    if SHA.fullmatch(name):
        if kept(name):
            return name, None
        return None, _no("refused", "source_missing", "no file of that sha256 lay beside the order when it was imported")
    try:
        root = hub.resolve()
        path = (root / name).resolve()                      # follows links, so a link that leads out is outside
        if Path(name).is_absolute() or not path.is_relative_to(root):
            return None, _no("refused", "source_outside_hub", "the source's path is not a path under the hub")
        if path.is_file():
            return keep(path.read_bytes()), None
    except (OSError, ValueError):
        pass
    return None, _no("refused", "source_missing", "there is no readable file at the source's path under the hub")


def _made(out: Path, size: list[int]) -> dict:
    # `ai_generated` is left out: whether the source was drawn is not known here (absent is "not declared", never false)
    return {"file": keep(out.read_bytes()), "px": {"width": size[0], "height": size[1]}}


def _cropped(got: dict, out: Path, page: int | None) -> dict:
    if got["kind"] == "picture":
        return _no("refused", "crop_box_missing", "the source is a picture and there is nothing to cut it by")
    if page is None:
        return _no("refused", "page_unstated", "the order does not say which page of the file")
    error = got.get("error")
    if error == "page_missing":
        return _no("refused", "page_missing", f"the file has {got['pages']} page(s), there is no page {page}")
    if error == "encrypted":
        return _no("needs_better_source", "source_encrypted", "the file is locked with a password")
    if error == "inline_image":
        return _no("needs_better_source", "no_bitmap", f"page {page} holds only a small picture written into the page itself")
    if got["images"] == 0:
        return _no("needs_better_source", "no_bitmap", f"page {page} holds no embedded picture (it may be drawn with lines and type)")
    if got["images"] > 1:
        return _no("needs_better_source", "several_bitmaps", f"page {page} holds {got['images']} embedded pictures and the order does "
                   "not say which one is wanted")
    return {"state": "done", **_made(out, got["size"])}


def _do(item: dict, row: dict, hub: Path, tmp: Path) -> dict:
    job, page = item["job"], item["source"].get("page")
    if job == "crop_from_page" and "box" in item["source"]:
        return _no("refused", "crop_box_unsupported", "this capability cuts only a page that holds one picture, not a part of a page")
    source, no = _source(item["source"]["file"], hub)
    if no:
        return no
    out = tmp / "out.png"
    if job == "print_resolution_check":
        cfg = {"op": "size"}
    elif job == "crop_from_page":
        cfg = {"op": "page", "page": page or 1}              # without a page nothing is given, whatever is on page 1
    else:
        n = row["settings"]
        cfg = {"op": "mask", "mode": job, "ring_share": n["ringShare"], "tolerance": n["tolerance"], "alpha_clear": n["alphaClear"]}
    out.unlink(missing_ok=True)
    got = work.run(kept(source), out, cfg)
    if got is None:
        return _no("failed", "edit_failed", "the picture work did not finish on this host")
    if got["kind"] == "unreadable":
        return _no("needs_better_source", "source_unreadable", "the source cannot be read as a picture or a PDF")
    if job == "crop_from_page":
        return _cropped(got, out, page)
    if got["kind"] == "pdf":
        return _no("refused", "source_not_picture", "the source is a PDF; order crop_from_page for the page first")
    if job == "print_resolution_check":
        return {"state": "done", "file": source, "px": {"width": got["size"][0], "height": got["size"][1]}}
    seen = core.call("image_judge_cutout", {"plainShare": got["plain"], "subjectShare": got["subject"]})
    made = _made(out, got["size"])
    if seen["verdict"] == "done":
        return {"state": "done", **made}
    code, why = seen["reason"]["code"].lower(), seen["reason"]["message"]
    if seen["verdict"] == "needs_better_source":
        return _no("needs_better_source", code, why)
    return {"state": "check_failed", "code": code, "why": why, **made, "check": {"verdict": "failed", "failed": seen["failedChecks"]}}


def run(items: list[dict], hub: Path) -> list[dict]:
    """The results[] of the jobs, one per item and in their order. What is not done here (a paid model, a drawing) is refused item by
    item and needs no library."""
    plan = core.call("image_plan_edit_jobs", {"items": [
        {"itemId": i["item"], "job": i["job"], **({"clientConsent": i["client_consent"]} if "client_consent" in i else {})}
        for i in items]})["items"]
    if any(row["action"] == "edit" for row in plan):
        require()
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for item, row in zip(items, plan):
            got = (_no("refused", row["reason"]["code"].lower(), row["reason"]["message"]) if row["action"] == "refuse"
                   else _do(item, row, hub, Path(tmp)))
            results.append({"item": item["item"], **got})
    return results
