"""This capability's own database. Only this pack reads or writes it; a migration only adds, and the file is backed up first."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from assetlib.core import Refusal, data_dir, stamp

DB = "asset.sqlite3"

MIGRATIONS = (
    """
    CREATE TABLE file (source TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, node_id TEXT,
                       width INTEGER, height INTEGER, duration_s REAL, audio INTEGER, pulled_on TEXT NOT NULL, PRIMARY KEY (source, path));
    CREATE TABLE need (campaign TEXT NOT NULL, class TEXT NOT NULL, subject TEXT NOT NULL, doc TEXT NOT NULL, status TEXT NOT NULL,
                       relaxed INTEGER NOT NULL, seq INTEGER NOT NULL, PRIMARY KEY (campaign, class, subject));
    CREATE TABLE look (ref TEXT PRIMARY KEY, doc TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE record (entity TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, confirmed_by TEXT, words TEXT, at TEXT NOT NULL);
    CREATE TABLE imported (contract TEXT NOT NULL, sha256 TEXT NOT NULL, doc TEXT NOT NULL, at TEXT NOT NULL);
    """,
    """
    CREATE TABLE note (source TEXT NOT NULL, path TEXT NOT NULL, content TEXT NOT NULL, PRIMARY KEY (source, path));
    """,
    """
    CREATE TABLE shop_product (handle TEXT PRIMARY KEY, doc TEXT NOT NULL);
    """,
    """
    CREATE TABLE idea (idea TEXT PRIMARY KEY, received TEXT NOT NULL, status TEXT NOT NULL, doc TEXT NOT NULL);
    """,
)


def path() -> Path:
    return data_dir() / DB


def version(con: sqlite3.Connection) -> int:
    return con.execute("PRAGMA user_version").fetchone()[0]


def migrate() -> dict:
    """Bring the database to this code's version, all or nothing. A file with content is copied whole to backups/ first;
    one already at the version is left alone; a newer one is refused."""
    target = path()
    latest = len(MIGRATIONS)
    existed = target.exists() and target.stat().st_size > 0
    con = sqlite3.connect(target)
    try:
        before = version(con)
        if before > latest:
            raise Refusal("schema_too_new", f"the database is at version {before}, this code reads {latest}: install the newer release",
                          have=before, reads=latest)
        backup = None
        if before < latest:
            if existed:
                backup = target.parent / "backups" / f"{target.name}.v{before}.{stamp().replace(':', '')}.bak"
                backup.parent.mkdir(exist_ok=True)
                with closing(sqlite3.connect(backup)) as copy:
                    con.backup(copy)
            con.executescript(f"BEGIN; {''.join(MIGRATIONS[before:])} PRAGMA user_version = {latest}; COMMIT;")
        return {"from": before, "to": latest, "backup": str(backup) if backup else None}
    except sqlite3.Error as e:
        raise Refusal("migration_failed", f"{target}: {e}; the database is as it was", ["asset db migrate"]) from e
    finally:
        con.close()


def open_db() -> sqlite3.Connection:
    """The one way a verb opens the database: an older one is migrated first, a newer one is refused."""
    migrate()
    con = sqlite3.connect(path())
    con.row_factory = sqlite3.Row
    return con


def record(con: sqlite3.Connection, entity: str, key: str, value: str, confirmed_by: str | None = None, words: str | None = None) -> None:
    con.execute("INSERT INTO record VALUES (?, ?, ?, ?, ?, ?)", (entity, key, value, confirmed_by, words, stamp()))


def records(con: sqlite3.Connection, key: str) -> dict[str, list[dict]]:
    """{entity: [its records of one key, oldest first]}."""
    out: dict[str, list[dict]] = {}
    for r in con.execute("SELECT * FROM record WHERE key = ? ORDER BY rowid", (key,)):
        out.setdefault(r["entity"], []).append(dict(r))
    return out


def keep_import(con: sqlite3.Connection, contract: str, sha256: str, doc: dict) -> None:
    con.execute("INSERT INTO imported VALUES (?, ?, ?, ?)", (contract, sha256, json.dumps(doc, ensure_ascii=False), stamp()))


def latest_imports(con: sqlite3.Connection, contract: str) -> list[dict]:
    """The newest imported document of each producer, oldest first."""
    out: dict[str, dict] = {}
    for r in con.execute("SELECT doc FROM imported WHERE contract = ? ORDER BY rowid", (contract,)):
        doc = json.loads(r["doc"])
        out.pop(doc.get("producer", ""), None)
        out[doc.get("producer", "")] = doc
    return list(out.values())
