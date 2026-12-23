"""The pack's own database, `$VIDEO_DATA_DIR/video.db`. Only this pack reads or writes it (protocol 12.7). Migrations only add;
`db migrate` copies the file before it changes it."""

from __future__ import annotations

import contextlib
import os
import sqlite3
import time
from pathlib import Path

from videolib.errors import CLI, Refused

NAME = "video.db"
MIGRATIONS = (
    """
    CREATE TABLE creatives (serial INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, sha256 TEXT NOT NULL UNIQUE, md5 TEXT NOT NULL,
        product TEXT NOT NULL, platform TEXT NOT NULL, size TEXT NOT NULL, ext TEXT NOT NULL, bytes INTEGER NOT NULL,
        duration_s REAL NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL, has_audio INTEGER NOT NULL,
        given_at TEXT NOT NULL, delivered_on TEXT, path TEXT);          -- both empty until the files are on the shelf
    CREATE TABLE channel_rows (producer TEXT, channel TEXT, size TEXT, doc TEXT NOT NULL, produced_at TEXT NOT NULL,
        PRIMARY KEY (producer, channel, size));
    """,
    """
    CREATE TABLE results (nk TEXT PRIMARY KEY, creative_code TEXT NOT NULL, settled TEXT NOT NULL, fission TEXT NOT NULL,
        scored_at TEXT NOT NULL, exported_at TEXT NOT NULL);           -- ads.results/2, one row per natural key
    CREATE TABLE learnings (sha256 TEXT PRIMARY KEY, producer TEXT NOT NULL, as_of TEXT NOT NULL,
        doc TEXT NOT NULL);                                           -- creative.learnings/1, each file taken, whole
    """,
    """
    CREATE TABLE zone_rows (producer TEXT NOT NULL, channel TEXT NOT NULL, size TEXT NOT NULL,
        doc TEXT NOT NULL);                                           -- channels/1 zones: what the interface covers
    """,
    """
    CREATE TABLE grant_documents (producer TEXT PRIMARY KEY, issued_at TEXT NOT NULL, doc TEXT NOT NULL);     -- spend.grant/1, the newest
    CREATE TABLE grants (producer TEXT NOT NULL, id TEXT NOT NULL, says TEXT NOT NULL, changed INTEGER NOT NULL,
        PRIMARY KEY (producer, id));                                  -- every grant id ever seen, as it was first seen
    CREATE TABLE spend (key TEXT PRIMARY KEY, batch TEXT NOT NULL, producer TEXT NOT NULL, grant_id TEXT NOT NULL, seconds REAL NOT NULL,
        unit_amount REAL NOT NULL, amount REAL NOT NULL, at TEXT NOT NULL);   -- one row per request sent to the video gateway
    """,
)


def data_dir() -> Path:
    raw = os.environ.get("VIDEO_DATA_DIR", "").strip()
    if not raw or not Path(raw).expanduser().is_absolute():
        raise Refused("data_dir_missing", "VIDEO_DATA_DIR is not set to an absolute path", ["export VIDEO_DATA_DIR=/absolute/path"])
    return Path(raw).expanduser()


def version(con: sqlite3.Connection) -> int:
    return con.execute("PRAGMA user_version").fetchone()[0]


def open_file() -> sqlite3.Connection:
    """The database file as it is, made empty when it is not there."""
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(root / NAME, timeout=60)
    con.row_factory = sqlite3.Row
    return con


def connect() -> sqlite3.Connection:
    """The database at this code's version: made when it is not there, migrated (after a backup) when it is older."""
    con = open_file()
    if version(con) != len(MIGRATIONS):
        migrate(con)
    return con


@contextlib.contextmanager
def session():
    """The database for one piece of work: committed when it ends well, rolled back when it does not, closed either way."""
    con = connect()
    try:
        with con:
            yield con
    finally:
        con.close()


def migrate(con: sqlite3.Connection) -> dict:
    """{from, to, backup}. A database that holds anything is copied whole before it changes; one newer than the code is refused."""
    have, want = version(con), len(MIGRATIONS)
    if have > want:
        raise Refused("db_newer", f"{NAME} is version {have}, this code knows {want}: upgrade the pack")
    backup = None
    if have < want and con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
        backup = data_dir() / f"{NAME}.v{have}.{time.strftime('%Y%m%dT%H%M%S')}.bak"
        with contextlib.closing(sqlite3.connect(backup)) as copy:
            con.backup(copy)
    try:
        for n in range(have, want):
            con.executescript(f"BEGIN; {MIGRATIONS[n]} PRAGMA user_version = {n + 1}; COMMIT;")
    except sqlite3.Error as e:
        con.rollback()
        raise Refused("migration_failed", f"{NAME} was not migrated from version {have}: {e}", [f"{CLI} db migrate"],
                      backup=str(backup) if backup else None)
    return {"from": have, "to": want, "backup": str(backup) if backup else None}
