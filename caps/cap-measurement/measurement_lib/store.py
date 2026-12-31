"""This pack's own database, <data dir>/measurement.db: only this pack writes it and no other pack reads it. Rows are only
added; a schema change only adds, and the file is backed up before it is applied.

It keeps the imported contract files as they were; the figures are worked out from them at each export.
"""

from __future__ import annotations

import datetime
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from .errors import Refused

DB_NAME = "measurement.db"
DATA_ENV = "MEASUREMENT_DATA_DIR"
MIGRATIONS = (
    """
    CREATE TABLE document (sha256 TEXT PRIMARY KEY, contract TEXT NOT NULL, data_to TEXT NOT NULL, produced_at TEXT NOT NULL,
                           body TEXT NOT NULL, imported_at TEXT NOT NULL);
    """,
)


def data_dir() -> Path:
    return Path(os.environ.get(DATA_ENV) or Path.home() / ".ug" / "measurement").expanduser()


def migrate(root: Path | None = None) -> dict:
    """Bring the database to this code's schema; {"from", "to", "backup"}."""
    root = root or data_dir()
    root.mkdir(parents=True, exist_ok=True)
    path, backup = root / DB_NAME, None
    with closing(sqlite3.connect(path)) as con:
        have = con.execute("PRAGMA user_version").fetchone()[0]
        if have > len(MIGRATIONS):
            raise Refused("db_newer", f"{path} is of schema {have}, this code knows {len(MIGRATIONS)}", ["upgrade the pack"])
        if 0 < have < len(MIGRATIONS):
            backup = root / f"{DB_NAME}.v{have}.{datetime.datetime.now():%Y%m%d%H%M%S}.bak"
            with closing(sqlite3.connect(backup)) as copy:
                con.backup(copy)
        for n in range(have, len(MIGRATIONS)):
            con.executescript(f"BEGIN;{MIGRATIONS[n]}PRAGMA user_version = {n + 1};COMMIT;")
    return {"from": have, "to": len(MIGRATIONS), "backup": str(backup) if backup else None}


def keep(sha: str, contract: str, data_to: str, produced_at: str, body: dict) -> None:
    migrate()
    with closing(sqlite3.connect(data_dir() / DB_NAME)) as con, con:
        con.execute("INSERT OR IGNORE INTO document VALUES (?,?,?,?,?,?)",
                    (sha, contract, data_to, produced_at, json.dumps(body, ensure_ascii=False),
                     datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="microseconds")))


def newest(contract: str) -> dict | None:
    """The document that reaches furthest; of two to the same day, the one produced later."""
    migrate()
    with closing(sqlite3.connect(data_dir() / DB_NAME)) as con:
        row = con.execute("SELECT body FROM document WHERE contract = ? ORDER BY data_to DESC, produced_at DESC, imported_at DESC",
                          (contract,)).fetchone()
    return json.loads(row[0]) if row else None
