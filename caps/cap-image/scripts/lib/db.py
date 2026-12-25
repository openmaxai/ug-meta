"""The pack's own database, `$IMAGE_DATA_DIR/image.db`. Only this pack reads or writes it (protocol 12.7). Migrations only add;
`db migrate` copies the file before it changes it."""

from __future__ import annotations

import contextlib
import os
import shutil
import sqlite3
import time
from pathlib import Path

from lib.errors import Refused

NAME = "image.db"
MIGRATIONS = (
    """
    CREATE TABLE library_ads (source TEXT, ad_id TEXT, market TEXT, advertiser TEXT NOT NULL, medium TEXT NOT NULL,
        first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, link TEXT, reference TEXT, sha256 TEXT NOT NULL,
        PRIMARY KEY (source, ad_id, market));
    CREATE TABLE analyses (sha256 TEXT PRIMARY KEY, reader TEXT NOT NULL, doc TEXT);
    CREATE TABLE channel_zones (size TEXT PRIMARY KEY, side REAL NOT NULL, top REAL NOT NULL, bottom REAL NOT NULL,
        produced_at TEXT NOT NULL);
    CREATE TABLE results (nk TEXT PRIMARY KEY, creative_code TEXT NOT NULL, settled INTEGER NOT NULL, fission REAL,
        scored_at TEXT, date_to TEXT, exported_at TEXT NOT NULL);
    CREATE TABLE outcomes (creative_code TEXT PRIMARY KEY, outcome TEXT NOT NULL, as_of TEXT NOT NULL);
    CREATE TABLE uses (creative TEXT PRIMARY KEY, form TEXT NOT NULL);
    """,
    """
    CREATE TABLE requests (request_id TEXT PRIMARY KEY, producer TEXT NOT NULL, produced_at TEXT NOT NULL, open INTEGER NOT NULL,
        doc TEXT NOT NULL);
    CREATE TABLE creatives (serial INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, product TEXT NOT NULL, request_id TEXT,
        given_at TEXT NOT NULL, delivered_on TEXT);
    CREATE TABLE creative_files (sha256 TEXT PRIMARY KEY, code TEXT NOT NULL);
    """,
    """
    CREATE TABLE grants (producer TEXT, id TEXT, doc TEXT NOT NULL, blocked INTEGER NOT NULL, PRIMARY KEY (producer, id));
    CREATE TABLE draws (key TEXT PRIMARY KEY, producer TEXT NOT NULL, grant_id TEXT NOT NULL, amount REAL NOT NULL,
        currency TEXT NOT NULL, state TEXT NOT NULL, sha256 TEXT, at TEXT NOT NULL);
    """,
    """
    ALTER TABLE draws ADD COLUMN order_producer TEXT;
    ALTER TABLE draws ADD COLUMN order_id TEXT;
    CREATE TABLE orders (producer TEXT, order_id TEXT, produced_at TEXT NOT NULL, doc TEXT NOT NULL,
        PRIMARY KEY (producer, order_id));
    CREATE TABLE grant_documents (producer TEXT PRIMARY KEY, issued_at TEXT NOT NULL, doc TEXT NOT NULL);
    """,
)


def data_dir() -> Path:
    raw = os.environ.get("IMAGE_DATA_DIR", "").strip()
    if not raw or not Path(raw).expanduser().is_absolute():
        raise Refused("data_dir_missing", "IMAGE_DATA_DIR is not set to an absolute path", ["export IMAGE_DATA_DIR=/absolute/path"])
    return Path(raw).expanduser()


def version(con: sqlite3.Connection) -> int:
    return con.execute("PRAGMA user_version").fetchone()[0]


def connect() -> sqlite3.Connection:
    """The database at this code's version: made when it is not there, migrated (after a backup) when it is older."""
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(root / NAME)
    con.row_factory = sqlite3.Row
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
    """{from, to, backup}. A database newer than the code is refused, never changed."""
    have, want = version(con), len(MIGRATIONS)
    if have > want:
        raise Refused("db_newer", f"{NAME} is version {have}, this code knows {want}: upgrade the pack")
    backup = None
    if 0 < have < want:
        backup = data_dir() / f"{NAME}.v{have}.{time.strftime('%Y%m%dT%H%M%S')}.bak"
        shutil.copy2(data_dir() / NAME, backup)
    for n in range(have, want):
        con.executescript(f"BEGIN; {MIGRATIONS[n]} PRAGMA user_version = {n + 1}; COMMIT;")
    return {"from": have, "to": want, "backup": str(backup) if backup else None}
