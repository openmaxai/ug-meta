"""This capability's own database. Only this pack reads or writes it; a migration only adds, and the file is backed up first.

Two kinds of rows (protocol 12.1): `imported` is a cache of the client.facts/1 files a role handed back (import them again to rebuild it);
`draft` is what the agent read (from the client's knowledge base, or, as kind `reads`, from the files of one request), with its source,
appended and never changed. A person's confirmation is never written here by the agent.

From ug/capabilities/asset@3556ccd:scripts/assetlib/store.py (migrate and open_db: asset v0.1.2).
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from kblib.core import Refusal, data_dir, stamp

DB = "kb.sqlite3"

MIGRATIONS = (
    """
    CREATE TABLE imported (contract TEXT NOT NULL, producer TEXT NOT NULL, produced_at TEXT NOT NULL, sha256 TEXT NOT NULL,
                           doc TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (contract, sha256));
    CREATE TABLE draft (kind TEXT NOT NULL, entity TEXT NOT NULL, value TEXT NOT NULL, source TEXT NOT NULL, at TEXT NOT NULL);
    """,
    # v2, the writes into the client's knowledge base. Every table is appended to; the last row of a key stands.
    """
    CREATE TABLE root (alias TEXT NOT NULL, kb_id TEXT NOT NULL, node_id TEXT NOT NULL, org TEXT, source_only INTEGER NOT NULL,
                       confirmed_by TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE folder (root TEXT NOT NULL, path TEXT NOT NULL, node_id TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE placed (root TEXT NOT NULL, node_id TEXT NOT NULL, artifact_id TEXT, name TEXT NOT NULL, sha256 TEXT NOT NULL,
                         size INTEGER NOT NULL, state TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE intent (request TEXT NOT NULL, op TEXT NOT NULL, detail TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE page (root TEXT NOT NULL, key TEXT NOT NULL, page_id TEXT NOT NULL, node_id TEXT NOT NULL, revision TEXT NOT NULL,
                       sha256 TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE run (request TEXT NOT NULL, writer TEXT NOT NULL, root TEXT NOT NULL, run INTEGER NOT NULL, at TEXT NOT NULL);
    CREATE TABLE result (request TEXT NOT NULL, run INTEGER NOT NULL, op TEXT NOT NULL, value TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE audit (request TEXT NOT NULL, run INTEGER NOT NULL, op TEXT NOT NULL, command TEXT NOT NULL, node_id TEXT,
                        outcome TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE seen (root TEXT NOT NULL, node_id TEXT NOT NULL, value TEXT, at TEXT NOT NULL);
    CREATE TABLE change (root TEXT NOT NULL, value TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE handed (root TEXT NOT NULL, seq INTEGER NOT NULL, upto INTEGER NOT NULL, at TEXT NOT NULL);
    CREATE TABLE mirror (root TEXT NOT NULL, node_id TEXT NOT NULL, path TEXT, sha256 TEXT, token TEXT, at TEXT NOT NULL);
    """,
    # v3, how far the first look through a registered folder has come: nothing is handed out before one was complete.
    """
    CREATE TABLE look (root TEXT NOT NULL, node_id TEXT NOT NULL, total INTEGER NOT NULL, done INTEGER NOT NULL, unread INTEGER NOT NULL,
                       complete INTEGER NOT NULL, at TEXT NOT NULL);
    CREATE TABLE failing (root TEXT NOT NULL, node_id TEXT NOT NULL, path TEXT, why TEXT, since TEXT, at TEXT NOT NULL);
    CREATE TABLE reminded (root TEXT NOT NULL, told TEXT, at TEXT NOT NULL);
    """,
    # v4, what has gone out and which runs came to their end. A request is now kept as <role>/<request> and a result says into which
    # root it wrote; runs from before count as finished. When the document behind an older result was made is not known here: it stays
    # empty and is read from the order itself (orders.first_made). Safe over rows already so kept.
    """
    CREATE TABLE IF NOT EXISTS handout (request TEXT NOT NULL, run INTEGER NOT NULL, at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS outbox (root TEXT NOT NULL, seq INTEGER NOT NULL, upto INTEGER NOT NULL, doc TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE finished (request TEXT NOT NULL, run INTEGER NOT NULL, at TEXT NOT NULL);
    UPDATE result SET value = json_set(value, '$.root',
        COALESCE((SELECT r.root FROM run r WHERE r.request = result.request AND r.run = result.run), 'main'))
        WHERE json_extract(value, '$.root') IS NULL;
    UPDATE result SET request = COALESCE((SELECT r.writer || '/' || result.request FROM run r
        WHERE r.request = result.request AND r.run = result.run AND result.request NOT LIKE r.writer || '/%'), request);
    UPDATE audit SET request = COALESCE((SELECT r.writer || '/' || audit.request FROM run r
        WHERE r.request = audit.request AND r.run = audit.run AND audit.request NOT LIKE r.writer || '/%'), request);
    UPDATE intent SET request = COALESCE((SELECT r.writer || '/' || intent.request FROM run r
        WHERE r.request = intent.request AND intent.request NOT LIKE r.writer || '/%' ORDER BY r.rowid DESC LIMIT 1), request)
        WHERE request != 'page';
    UPDATE run SET request = writer || '/' || request WHERE request NOT LIKE writer || '/%';
    INSERT INTO finished SELECT request, run, at FROM run;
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
        raise Refusal("migration_failed", f"{target}: {e}; the database is as it was", ["kb db migrate"]) from e
    finally:
        con.close()


def open_db() -> sqlite3.Connection:
    """The one way a verb opens the database: an older one is migrated first, a newer one is refused."""
    migrate()
    return sqlite3.connect(path())


def first_look(con: sqlite3.Connection, alias: str, node_id: str) -> dict | None:
    """How far the first look through this folder has come ({total, done, unread, complete, began}); None before it began."""
    row = con.execute("SELECT total, done, unread, complete FROM look WHERE root = ? AND node_id = ? ORDER BY rowid DESC LIMIT 1",
                      (alias, node_id)).fetchone()
    if not row:
        return None
    began = con.execute("SELECT MIN(at) FROM look WHERE root = ? AND node_id = ?", (alias, node_id)).fetchone()[0]
    return {**dict(zip(("total", "done", "unread", "complete"), row)), "began": began}


def failing(con: sqlite3.Connection, alias: str) -> dict[str, dict]:
    """{node_id: {path, why, since}} of the files and pages the last look could not read; why is unread or too_big."""
    rows = con.execute("SELECT node_id, path, why, since FROM failing WHERE root = ? ORDER BY rowid", (alias,))
    last = {r[0]: {"path": r[1], "why": r[2], "since": r[3]} for r in rows}
    return {node_id: row for node_id, row in last.items() if row["why"]}


def add(con: sqlite3.Connection, table: str, values: tuple) -> None:
    """One appended row of a v2 table; its `at` is the last column."""
    con.execute(f"INSERT INTO {table} VALUES ({', '.join('?' * (len(values) + 1))})", (*values, stamp()))


def keep_import(con: sqlite3.Connection, contract: str, sha256: str, doc: dict) -> None:
    con.execute("INSERT OR IGNORE INTO imported VALUES (?, ?, ?, ?, ?, ?)",
                (contract, doc["producer"], doc["produced_at"], sha256, json.dumps(doc, ensure_ascii=False), stamp()))


def imports(con: sqlite3.Connection, contract: str) -> list[dict]:
    """Every kept document of one contract, in the order they were imported."""
    return [json.loads(r[0]) for r in con.execute("SELECT doc FROM imported WHERE contract = ? ORDER BY rowid", (contract,))]


def add_draft(con: sqlite3.Connection, kind: str, entity: str, value: dict | None, source: str) -> None:
    con.execute("INSERT INTO draft VALUES (?, ?, ?, ?, ?)", (kind, entity, json.dumps(value, ensure_ascii=False), source, stamp()))


def drafts(con: sqlite3.Connection, kind: str) -> dict[str, dict]:
    """{entity: the draft written last, as {value, source}}; an entity whose last draft is null is gone."""
    last = {r[0]: {"value": json.loads(r[1]), "source": r[2]}
            for r in con.execute("SELECT entity, value, source FROM draft WHERE kind = ? ORDER BY rowid", (kind,))}
    return {entity: draft for entity, draft in last.items() if draft["value"] is not None}
