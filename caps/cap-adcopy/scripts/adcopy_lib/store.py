"""This pack's own database, <data dir>/adcopy.db: only this pack writes it and no other pack reads it. Rows are only
added; a schema change only adds, and the file is backed up before it is applied.

It keeps (protocol 12.1) what can be read again (imported contract files, the shop's pages) and the texts the Agent wrote.
"""

from __future__ import annotations

import datetime
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from .errors import Refused

DB_NAME = "adcopy.db"
MIGRATIONS = (
    """
    CREATE TABLE document (sha256 TEXT PRIMARY KEY, contract TEXT NOT NULL, producer TEXT NOT NULL, produced_at TEXT NOT NULL,
                           body TEXT NOT NULL, imported_at TEXT NOT NULL);
    CREATE TABLE page (pull TEXT NOT NULL, shop TEXT NOT NULL, item TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL,
                       description TEXT NOT NULL, read_on TEXT NOT NULL, PRIMARY KEY (pull, url));
    CREATE TABLE candidate (item TEXT NOT NULL, field TEXT NOT NULL, placement TEXT NOT NULL, text TEXT NOT NULL,
                            note TEXT NOT NULL, author TEXT NOT NULL, added_at TEXT NOT NULL,
                            PRIMARY KEY (added_at, item, field, placement, text));
    """,
    """
    ALTER TABLE candidate ADD COLUMN formula TEXT NOT NULL DEFAULT '';
    ALTER TABLE candidate ADD COLUMN facts TEXT NOT NULL DEFAULT '{}';
    """,
    """
    ALTER TABLE page ADD COLUMN category TEXT NOT NULL DEFAULT '';
    """,
)


def data_dir() -> Path:
    return Path(os.environ.get("ADCOPY_DATA_DIR") or Path.home() / ".ug" / "adcopy").expanduser()


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="microseconds")


def moment(stamp: str) -> datetime.datetime:
    """An ISO 8601 time; one that names no zone is read as UTC."""
    at = datetime.datetime.fromisoformat(stamp)
    return at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)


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


class Store:
    def __init__(self, root: Path | None = None):
        self.root = root or data_dir()
        migrate(self.root)
        self.con = sqlite3.connect(self.root / DB_NAME)
        self.con.row_factory = sqlite3.Row

    def close(self) -> None:
        self.con.close()

    def keep_document(self, sha: str, contract: str, producer: str, produced_at: str, body: dict) -> None:
        with self.con:
            self.con.execute("INSERT OR IGNORE INTO document VALUES (?,?,?,?,?,?)",
                             (sha, contract, producer, produced_at, json.dumps(body, ensure_ascii=False), now()))

    def newest(self, contract: str) -> list[dict]:
        """The newest document of each producer of a contract, by producer name."""
        best: dict[str, tuple] = {}
        for r in self.con.execute("SELECT producer, produced_at, imported_at, body FROM document WHERE contract = ?", (contract,)):
            at = (moment(r["produced_at"]), r["imported_at"])
            if r["producer"] not in best or at > best[r["producer"]][0]:
                best[r["producer"]] = (at, json.loads(r["body"]))
        return [best[k][1] for k in sorted(best)]

    def newest_check(self, draft: str) -> dict | None:
        """The newest adcopy.check/1 of one draft, from whoever sent it."""
        found = []
        for r in self.con.execute("SELECT produced_at, imported_at, body FROM document WHERE contract = 'adcopy.check/1'"):
            body = json.loads(r["body"])
            if body["draft"] == draft:
                found.append(((moment(r["produced_at"]), r["imported_at"]), body))
        return max(found, key=lambda x: x[0])[1] if found else None

    def keep_pages(self, shop: str, pages: list[dict], read_on: str) -> None:
        pull = now()
        with self.con:
            self.con.executemany("INSERT INTO page VALUES (?,?,?,?,?,?,?,?)",
                                 [(pull, shop, p["item"], p["url"], p["title"], p.get("description", ""), read_on,
                                   p.get("category", "")) for p in pages])

    def pages(self) -> dict[str, dict]:
        """{item: page} of the newest pull of each shop; a product the shop dropped is gone with the older pull."""
        rows = self.con.execute("SELECT p.* FROM page p JOIN (SELECT shop, MAX(pull) AS pull FROM page GROUP BY shop) n "
                                "ON p.shop = n.shop AND p.pull = n.pull ORDER BY p.url")
        return {r["item"]: dict(r) for r in rows}

    def keep_candidates(self, doc: dict) -> None:
        at = now()
        with self.con:
            self.con.executemany("INSERT OR IGNORE INTO candidate VALUES (?,?,?,?,?,?,?,?,?)",
                                 [(c["item"], c["field"], c.get("placement", ""), c["text"], c.get("note", ""), doc["by"], at,
                                   c["formula"], json.dumps(c["facts"], ensure_ascii=False))
                                  for c in doc["candidates"]])

    def candidates(self) -> list[dict]:
        """The texts in force: for each (product, field), those of the newest file that named it. Older rows are kept."""
        return [{**dict(r), "facts": json.loads(r["facts"])} for r in self.con.execute(
            "SELECT c.* FROM candidate c JOIN (SELECT item, field, MAX(added_at) AS added_at FROM candidate GROUP BY item, field) n "
            "ON c.item = n.item AND c.field = n.field AND c.added_at = n.added_at ORDER BY c.item, c.field, c.text")]
