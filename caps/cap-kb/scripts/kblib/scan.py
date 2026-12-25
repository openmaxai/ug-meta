"""`scan`: look through the client's folder, keep what is there and what changed since the last look. Read only.

Until one look through a folder is complete, nothing of that folder is handed out (changes.py): the first kb.changes/1 is what was
there, and a role asks the client about old files by it. Complete means every file and page was read, except what never could be
(too big) and what has not been readable for a day: those are named and do not hold the rest back.

A file is downloaded when its node's mark changed, and counts as changed only when its bytes did; a page by its revision. What could not
be read this time keeps what was known and is tried again. Temporary names of an upload are not the client's files and are left out."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timedelta
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from kblib import layout, mirror, openmax, roots, store, tree
from kblib.core import Refusal, data_dir, now, stamp

MAX_NODES = 50_000
BATCH = 20                  # kept after every so many files and pages, so a scan the host kills goes on where it was
CACHE = "scan-cache-"
LOCK = ("scan.lock", "a scan is running")        # the local copy's staging folder and the document numbers are one at a time
TOO_BIG = {"skip": "too_big"}
TOLD_AFTER = timedelta(hours=24)   # not read for this long: the operator is told, and again no sooner than this after


def day_old(at: str) -> bool:
    return now() - datetime.fromisoformat(at.replace("Z", "+00:00")) >= TOLD_AFTER


def overdue(failing: dict[str, dict]) -> list[str]:
    """The paths that have not been readable for a day. A file too big to be read ever is listed by doctor, not chased."""
    return sorted(f["path"] for f in failing.values() if f["why"] == "unread" and day_old(f["since"]))


def _due(con, alias: str) -> list[str]:
    """What the operator is to be told of now, noted as told; [] when it is not time. Nothing failing any more starts over."""
    failing = store.failing(con, alias)
    row = con.execute("SELECT told FROM reminded WHERE root = ? ORDER BY rowid DESC LIMIT 1", (alias,)).fetchone()
    told = row[0] if row else None
    paths = overdue(failing)
    if told and not any(f["why"] == "unread" for f in failing.values()):
        with con:
            store.add(con, "reminded", (alias, None))
        return []
    if not paths or (told and not day_old(told)):
        return []
    with con:
        store.add(con, "reminded", (alias, stamp()))
    return paths


def walk(client: openmax.Client, kb: str, top: str) -> list[tuple[dict, str]]:
    """(node, path below the root) of everything under `top`. A list that cannot be read whole stops the walk: a part of a tree is
    never taken for the tree."""
    out, seen, stack = [], set(), [(top, "")]
    while stack:
        parent, prefix = stack.pop()
        for n in tree.children(client, kb, parent):
            if n.get("id") in seen or len(seen) >= MAX_NODES:
                raise openmax.KbError("kb.node_children", None, "the tree repeats a node or is too big")
            seen.add(n["id"])
            path = f"{prefix}{n.get('name', '')}"
            out.append((n, path))
            if n.get("node_type") == "folder":
                stack.append((n["id"], f"{path}/"))
    return out


def known(con, alias: str) -> dict[str, dict]:
    """{node_id: what was last seen of it}; a node that was gone is not there."""
    last = {r[0]: r[1] for r in con.execute("SELECT node_id, value FROM seen WHERE root = ? ORDER BY rowid", (alias,))}
    return {node: json.loads(value) for node, value in last.items() if value}


def _listed(node: dict) -> bool:
    """A file or a page of the client's: not a folder, not a file without its bytes yet, not an upload under its temporary name."""
    kind = node.get("node_type")
    if kind == "file":
        return bool(node.get("artifact_id")) and not layout.temporary(node.get("name", ""))
    return kind == "page" and bool(node.get("page_id"))


def _look(client, kb: str, node: dict, path: str, old: dict | None, cache: Path) -> dict | None:
    """What is seen of one file or page now; None when it could not be read."""
    try:
        if node["node_type"] == "page":
            found = client.read("kb.page_get", pageId=node["page_id"])
            revision = found.get("current_revision_id", found.get("revision_id"))
            return None if revision is None else {"type": "page", "path": path, "page_id": node["page_id"], "revision": revision}
        mark = tree.token(node)
        seen = {"type": "file", "path": path, "token": mark, "at": node.get("updated_at") or ""}
        if old and old.get("token") == mark:
            return {**seen, "sha256": old["sha256"], "size": old["size"]}
        data = tree.download(client, kb, node["id"])
    except tree.TooBig:
        return TOO_BIG
    except openmax.KbError:
        return None
    sha = tree.sha256(data)
    (cache / sha).write_bytes(data)
    return {**seen, "sha256": sha, "size": len(data)}


def _kind(old: dict | None, new: dict) -> str | None:
    if old is None:
        return "new"
    if (new.get("sha256"), new.get("revision")) != (old.get("sha256"), old.get("revision")):
        return "changed"
    return "moved" if new["path"] != old["path"] else None


def _doubt(old: dict, walked: list, now_seen: dict) -> None:
    """A folder all of whose files and pages are missing at once may be one that could not be seen, answered as empty: they are kept as
    they were and called gone only when the next look misses them too. A folder that lists anything now was seen."""
    listed = {node["id"] for node, _ in walked}
    shown = {path.rpartition("/")[0] for _, path in walked}
    folders: dict[str, list[str]] = {}
    for node_id, was in old.items():
        folders.setdefault(was["path"].rpartition("/")[0], []).append(node_id)
    for folder, ids in folders.items():
        if folder not in shown and not listed.intersection(ids):
            now_seen.update({node_id: {**old[node_id], "missing": True} for node_id in ids if not old[node_id].get("missing")})


def _one(alias: str, root: dict, con, dry_run: bool, cache: Path, shelf: str | None) -> tuple[dict, dict | None]:
    client = openmax.Client(root["org"])
    client.ensure_not_stopped()
    old = known(con, alias)
    ours = {r[0]: r[1] for r in con.execute("SELECT node_id, artifact_id FROM placed WHERE root = ? ORDER BY rowid", (alias,))}
    now_seen, changes, unread, too_big = {}, [], [], []
    first = not (store.first_look(con, alias, root["node_id"]) or {}).get("complete")
    looked = 0
    failed, noted, read = store.failing(con, alias), {}, set()    # what failed before; what failed or was read in this look

    def note_failures() -> None:
        """Each file's trouble from the first look it failed in until one reads it."""
        for node_id, (path, why) in noted.items():
            was = failed.get(node_id)
            if not was or (was["path"], was["why"]) != (path, why):
                since = was["since"] if was and was["why"] == why else stamp()
                store.add(con, "failing", (alias, node_id, path, why, since))
                failed[node_id] = {"path": path, "why": why, "since": since}
        for node_id in read & set(failed):
            store.add(con, "failing", (alias, node_id, None, None, None))
            del failed[node_id]
    kept_seen, kept_changes = set(), 0

    def keep(complete: bool = False) -> None:
        """What was seen since the last time and what changed in it, together or not at all."""
        nonlocal kept_changes
        if dry_run:
            return
        with con:
            note_failures()
            for node_id, seen in now_seen.items():
                if node_id not in kept_seen and seen != old.get(node_id):
                    store.add(con, "seen", (alias, node_id, json.dumps(seen, ensure_ascii=False)))
            for c in changes[kept_changes:]:
                store.add(con, "change", (alias, json.dumps(c, ensure_ascii=False)))
            if first:
                store.add(con, "look", (alias, root["node_id"], len(nodes), looked, len(unread), int(complete)))
        kept_seen.update(now_seen)
        kept_changes = len(changes)

    walked = walk(client, root["kb"], root["node_id"])
    nodes = [(n, path) for n, path in walked if _listed(n)]
    keep()
    for node, path in nodes:
        node_id, before = node["id"], old.get(node["id"])
        seen = _look(client, root["kb"], node, path, before, cache)
        if seen is None or seen is TOO_BIG:
            (unread if seen is None else too_big).append(path)
            noted[node_id] = (path, "unread" if seen is None else "too_big")
            looked += seen is TOO_BIG
            if before:
                now_seen[node_id] = {k: v for k, v in before.items() if k != "missing"}
            continue
        looked += 1
        read.add(node_id)
        now_seen[node_id] = seen
        change = _kind(before, seen)
        if change:
            mine = seen["type"] == "file" and node_id in ours and ours[node_id] == node.get("artifact_id")
            changes.append({"change": change, "node_id": node_id, "ours": mine, **seen})
        if looked % BATCH == 0:
            keep()
    _doubt(old, walked, now_seen)
    changes += [{"change": "gone", "node_id": node_id, "ours": False, **old[node_id]} for node_id in old if node_id not in now_seen]
    counts = {k: sum(c["change"] == k for c in changes) for k in ("new", "changed", "moved", "gone")}
    report = {**counts, "unread": len(unread), **({"too_big": too_big[:20]} if too_big else {})}
    if dry_run:
        return report, None
    with con:                       # gone is only known once everything was looked at
        listed = {node["id"] for node, _ in nodes}
        for node_id in set(failed) - listed:
            store.add(con, "failing", (alias, node_id, None, None, None))
            del failed[node_id]
        for node_id in old:
            if node_id not in now_seen:
                store.add(con, "seen", (alias, node_id, None))
    young = [path for node_id, (path, why) in noted.items()         # read them first: they have not had their day
             if why == "unread" and not (failed.get(node_id, {}).get("why") == "unread" and day_old(failed[node_id]["since"]))]
    keep(complete=not young)
    if first and young:
        report["first_scan"] = {"done": looked, "total": len(nodes), "unread": unread[:20]}
    elif first and unread:
        report["left_out"] = unread[:20]
    copied = None
    if shelf:
        try:
            copied = mirror.sync(con, alias, shelf, now_seen, ours, lambda node_id: tree.download(client, root["kb"], node_id), cache)
        except OSError as e:        # the folder itself: what changed is kept and handed out all the same
            copied = {"folder": shelf, "copied": 0, "moved": 0, "held": [{"path": "", "why": "local_error", "error": type(e).__name__}]}
        try:
            copied["pages"] = mirror.pages(shelf, now_seen, lambda page_id: tree.page(client, page_id))
        except OSError as e:
            copied["pages"] = {"folder": shelf, "copied": 0, "held": [{"path": "", "why": "local_error", "error": type(e).__name__}]}
    return report, copied


def scan(dry_run: bool = False, remind: bool = False) -> dict:
    """The one layout root (old folders files are moved out of are not looked through). `remind` is the hourly task's: it also says
    what has not been readable for a day, once a day."""
    out, copied = {}, None
    shelf = os.environ.get("ASSET_SHELF_DIR") or None
    for left in data_dir().glob(f"{CACHE}*"):                # of a scan that was killed; the caller holds the scan lock
        shutil.rmtree(left, ignore_errors=True)
    with closing(store.open_db()) as con, TemporaryDirectory(dir=data_dir(), prefix=CACHE) as cache:
        for alias, root in roots.all_roots().items():
            if root["source_only"]:
                continue
            try:
                out[alias], copied = _one(alias, root, con, dry_run, Path(cache), shelf)
                if remind and not dry_run and (due := _due(con, alias)):
                    out[alias]["remind"] = due
            except openmax.KbError as e:
                raise Refusal("kb_error", str(e), ["openmax-kb doctor"], status=e.status) from None
    return {"roots": out, "mirror": copied}
