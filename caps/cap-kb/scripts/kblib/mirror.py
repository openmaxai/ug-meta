"""The local copy of the client's folder (ASSET_SHELF_DIR), laid out as the knowledge base is, for what reads files from a folder.

It only follows: nothing local is ever deleted or written over. A file that moved in the knowledge base moves here; one that is gone
there goes to archive/gone/<day>/; a file somebody put here by hand where a file of the knowledge base belongs goes to
archive/local/<day>/. A picture or video this pack placed in a creative's folder is copied only together with its sources.json."""

from __future__ import annotations

import os
import shutil
import unicodedata
from pathlib import Path

from kblib import layout, openmax, store, tree
from kblib.core import now


def _safe(path: str) -> bool:
    return all(p not in ("", ".", "..") and not p.startswith(".") and "\\" not in p and "\0" not in p for p in path.split("/"))


PART = ".kb-part"
NAME_BYTES = 255                  # one name on disk, in bytes: the knowledge base counts characters


def _fits(path: str) -> bool:
    parts = path.split("/")
    return all(len(p.encode()) <= NAME_BYTES for p in parts)


def _fold(path: str) -> str:
    """The name as a disk that ignores case and Unicode form sees it."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", path).casefold())


def _sha(path: Path) -> str | None:
    return tree.sha256(path.read_bytes()) if path.is_file() and not path.is_symlink() else None


class Folder:
    def __init__(self, shelf: str):
        self.top = Path(shelf).expanduser().resolve()
        self.top.mkdir(parents=True, exist_ok=True)

    def at(self, path: str) -> Path | None:
        """The local place of `path`, or None when a link on the way would lead out of the folder."""
        target = self.top / path
        parent = target.parent.resolve()
        return target if (parent == self.top or self.top in parent.parents) and not target.is_symlink() else None

    def free(self, path: str) -> Path:
        """A name not yet taken at `path`; OSError when a link on the way would lead out of the folder."""
        if self.at(path) is None and not (self.top / path).is_symlink():
            raise OSError(f"{path} leads out of the folder")
        target, n = self.top / path, 1
        while target.exists():
            n += 1
            target = self.top / path
            target = target.with_name(f"{target.stem}-{n}{target.suffix}")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def aside(self, file: Path, why: str, path: str) -> None:
        shutil.move(file, self.free(f"{layout.ARCHIVE}/{why}/{now().date().isoformat()}/{path}"))


def sync(con, alias: str, shelf: str, seen: dict[str, dict], ours: dict, fetch, cache: Path) -> dict:
    """Bring the folder to what was seen. `seen` {node_id: ...} of this look, `fetch` downloads a node, `cache` holds this look's
    downloads by digest."""
    folder, held = Folder(shelf), []
    files = {n: s for n, s in seen.items() if s["type"] == "file"}
    alike: dict[str, list] = {}                                   # what some disk takes for one name: [(node, path)], the newer last
    for node_id, s in sorted(files.items(), key=lambda x: (x[1].get("at", ""), x[0])):
        if not _safe(s["path"]):
            held.append({"path": s["path"], "why": "unsafe_name"})
        elif not _fits(s["path"]):
            held.append({"path": s["path"], "why": "name_too_long"})
        else:
            alike.setdefault(_fold(s["path"]), []).append((node_id, s["path"]))
    wanted: dict[str, str] = {}                                   # path -> node
    for found in alike.values():
        # of two files spelled the same, the newer; of two spellings (case, Unicode form), always the same one, on every system
        node_id, path = found[-1] if len({p for _, p in found}) == 1 else min(found)
        wanted[path] = node_id
        held += [{"path": p, "why": "name_collision"} for n, p in found if n != node_id]
    folders = {_fold("/".join(p.split("/")[:n])) for p in wanted for n in range(1, p.count("/") + 1)}
    for path in [p for p in wanted if _fold(p) in folders]:       # a file and a folder of one name: the folder stands
        held.append({"path": path, "why": "name_collision"})
        del wanted[path]
    place = {node_id: path for path, node_id in wanted.items()}
    for path, node_id in list(wanted.items()):
        where = path.rpartition("/")[0]
        if node_id in ours and layout.creative_folder(where) and path.lower().endswith(layout.MEDIA) \
                and f"{where}/{layout.SOURCES_FILE}" not in wanted:
            held.append({"path": path, "why": "sources_missing"})
            del place[node_id]

    mirrored = {r[0]: (r[1], r[2]) for r in con.execute("SELECT node_id, path, sha256 FROM mirror WHERE root = ? ORDER BY rowid", (alias,))}
    staged, used, moved, copied = {}, set(), 0, 0

    def keep(node_id, path, sha):
        with con:
            store.add(con, "mirror", (alias, node_id, path, sha, files.get(node_id, {}).get("token")))

    stage = folder.top / ".kb-moving"
    for node_id, (path, sha) in mirrored.items():                 # first move out of the way what is no longer where it was
        if path is None or (place.get(node_id) == path and files[node_id]["sha256"] == sha):
            continue
        try:
            local = folder.at(path)
            if local and _sha(local) == sha:
                if node_id in place:
                    if stage.is_symlink():
                        raise OSError("the staging folder is a link")
                    stage.mkdir(exist_ok=True)
                    shutil.move(local, stage / node_id)
                    staged[node_id] = stage / node_id
                else:
                    folder.aside(local, "gone", path)
                moved += 1
        except OSError as e:
            held.append({"path": path, "why": "local_error", "error": type(e).__name__})
            place.pop(node_id, None)                              # left as it is, and looked at again next time
            continue
        keep(node_id, None, None)

    notes_first = sorted(place.items(), key=lambda x: (not x[1].endswith(layout.SOURCES_FILE), x[1]))
    failed_notes = set()
    for node_id, path in notes_first:
        try:
            sha, local = files[node_id]["sha256"], folder.at(path)
            where, _, name = path.rpartition("/")
            if local is None:
                held.append({"path": path, "why": "outside_folder"})
                continue
            if where in failed_notes and name.lower().endswith(layout.MEDIA):
                held.append({"path": path, "why": "sources_missing"})
                continue
            if _sha(local) == sha:
                if mirrored.get(node_id) != (path, sha):
                    keep(node_id, path, sha)
                continue
            source = staged.pop(node_id, None)
            if source is None or _sha(source) != sha:
                source = cache / sha
            try:
                data = source.read_bytes() if source.is_file() else fetch(node_id)
            except (openmax.KbError, OSError):
                data = None
            if data is None or tree.sha256(data) != sha:
                held.append({"path": path, "why": "unread"})
                if name == layout.SOURCES_FILE:
                    failed_notes.add(where)
                continue
            if local.exists():
                folder.aside(local, "local", path)
            local.parent.mkdir(parents=True, exist_ok=True)
            temp = local.with_name(f".{node_id}{PART}")       # not from the name: a name as long as a disk takes has no room
            if temp.is_symlink():
                raise OSError("the temporary name is a link")
            temp.write_bytes(data)
            os.replace(temp, local)
            used.add(source)
            keep(node_id, path, sha)
            copied += 1
        except OSError as e:                                      # this file's trouble: the rest goes on
            held.append({"path": path, "why": "local_error", "error": type(e).__name__})
    if stage.is_dir() and not stage.is_symlink():
        for left in sorted(stage.iterdir()):
            try:
                if left in used:
                    left.unlink()                                  # its bytes now stand at the new place
                else:                                              # nowhere to go, or left by a copy that was interrupted
                    folder.aside(left, "gone", (mirrored.get(left.name) or (None,))[0] or left.name)
            except OSError as e:
                held.append({"path": left.name, "why": "local_error", "error": type(e).__name__})
        if not any(stage.iterdir()):
            stage.rmdir()
    return {"folder": str(folder.top), "copied": copied, "moved": moved, "held": held}
