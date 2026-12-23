"""`pull folder`: read a local folder of the client's files (a synced drive or shelf) and keep what each file measures. Read only."""

from __future__ import annotations

import hashlib
from pathlib import Path

from assetlib import media, store
from assetlib.core import Refusal, now


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def files(root: Path) -> list[Path]:
    """Every ordinary file under the folder; hidden names and links are left out."""
    return sorted(p for p in root.rglob("*")
                  if p.is_file() and not p.is_symlink() and not any(part.startswith(".") for part in p.relative_to(root).parts))


NOTES = ("sources.json", "utm.json", "items.json")


def pull(directory: str, source: str = "intake") -> list[dict]:
    root = Path(directory).expanduser().resolve()
    if not root.is_dir():
        raise Refusal("folder_missing", f"{directory} is not a folder", dir=directory)
    day = now().date().isoformat()
    rows, out, notes = [], [], []
    for p in files(root):
        rel = p.relative_to(root).as_posix()
        digest, size = sha256_of(p), p.stat().st_size
        if p.name in NOTES:
            notes.append((source, rel, p.read_text("utf-8-sig", errors="replace")))
        m = media.measure(p)
        rows.append((source, rel, digest, size, None, m["width"], m["height"], m["duration_s"],
                     None if m["audio"] is None else int(m["audio"]), day))
        out.append({"path": rel, "sha256": digest, "bytes": size})
    con = store.open_db()
    with con:
        con.execute("DELETE FROM file WHERE source = ?", (source,))
        con.executemany("INSERT INTO file VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        con.execute("DELETE FROM note WHERE source = ?", (source,))
        con.executemany("INSERT INTO note VALUES (?, ?, ?)", [*notes, (source, "root", str(root))])
    con.close()
    return out


def rows(con, source: str = "intake") -> list[dict]:
    return [dict(r) for r in con.execute("SELECT * FROM file WHERE source = ? ORDER BY path", (source,))]


def notes(con, source: str) -> dict[str, str]:
    """{path: content} of the folder's declaration files."""
    return {r["path"]: r["content"] for r in con.execute("SELECT * FROM note WHERE source = ?", (source,))}
