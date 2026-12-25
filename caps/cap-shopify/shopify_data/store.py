"""The pack's own data folder (`SHOPIFY_DATA_DIR`): the readings as they were taken (raw/, write once, no person in them), the
cache rebuilt from them (shopify.db) and this installation's customer-key secret. No other pack reads any of it.

Ported from shopify-skill-pack@5924212:scripts/_lib/customer_key.py (the secret and the key).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import stat
from datetime import datetime, timezone
from pathlib import Path

from .errors import Refusal

DATA_ENV = "SHOPIFY_DATA_DIR"
REPO = Path(__file__).resolve().parent.parent
SECRET_FILE = "customer_key.secret"
NOW_FILE = "now.json"          # the newest catalogue-only reading, replaced by the next one: hourly readings never pile up in raw/
SECRET = re.compile(r"[0-9a-f]{64}")


def data_dir() -> Path:
    text = (os.environ.get(DATA_ENV) or "").strip()
    if not text:
        raise Refusal("data_dir_unset", f"{DATA_ENV} does not say where this pack keeps its data", [f"export {DATA_ENV}=<a folder outside the code checkout>"])
    path = Path(text).expanduser().resolve()
    if path == REPO or REPO in path.parents:
        raise Refusal("data_dir_in_checkout", f"{DATA_ENV} points inside the code checkout: data never belongs there", [f"export {DATA_ENV}=<a folder outside the code checkout>"])
    return path


def db_path() -> Path:
    return data_dir() / "shopify.db"


def stamp(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def save_raw(name: str, document: dict) -> dict:
    """One reading, written once: {path, sha256, bytes, written} as `pull` reports it."""
    folder = data_dir() / "raw"
    folder.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(document, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    path = folder / name
    tmp = folder / f".{name}.{os.getpid()}.tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp, path)          # never over a reading already there
    finally:
        tmp.unlink(missing_ok=True)
    return {"path": str(path), "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "written": True}


def save_now(documents: list[tuple[str, dict]]) -> dict:
    """A whole catalogue-only reading, put over the one before only when every part of it was read."""
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(documents, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    path = folder / NOW_FILE
    tmp = folder / f".{NOW_FILE}.{os.getpid()}.tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return {"path": str(path), "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "written": True}


def has_readings() -> bool:
    return (data_dir() / "raw").is_dir() or (data_dir() / NOW_FILE).is_file()


def has_read(kind: str) -> bool:
    """Whether raw/ holds a reading of this kind."""
    return any((data_dir() / "raw").glob(f"*-{kind}.json"))


def raw_documents() -> dict[str, list[tuple[str, dict]]]:
    """{kind: [(file name, document)]}, oldest first (the names start with the run's UTC stamp): raw/ and the reading in now.json."""
    found: list[tuple[str, dict]] = []
    for p in (data_dir() / "raw").glob("*.json"):
        try:
            found.append((p.name, json.loads(p.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            raise Refusal("raw_unreadable", f"raw/{p.name} is not a JSON document: raw is never edited, so the file is damaged; move it aside by hand") from None
    now = data_dir() / NOW_FILE
    if now.is_file():
        try:
            taken = {name for name, _ in found}          # a reading of the same second is already in raw/: count it once
            found += [(name, doc) for name, doc in json.loads(now.read_text(encoding="utf-8")) if name not in taken]
        except (OSError, ValueError):
            raise Refusal("raw_unreadable", f"{NOW_FILE} is damaged: remove it, the next catalogue reading writes it again") from None
    out: dict[str, list[tuple[str, dict]]] = {}
    for name, doc in sorted(found, key=lambda x: x[0]):
        out.setdefault(str(doc.get("kind")), []).append((name, doc))
    return out


def customer_secret() -> bytes:
    """32 random bytes made on first use, mode 0600. A damaged file is refused, never replaced: replacing it changes every key."""
    path = data_dir() / SECRET_FILE
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "w") as f:
                f.write(secrets.token_hex(32) + "\n")
    try:
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            path.chmod(0o600)
        text = path.read_text("utf-8").strip()
    except OSError as e:
        raise Refusal("customer_secret_unusable", f"{SECRET_FILE} cannot be read ({e.strerror or 'unreadable'})") from None
    if not SECRET.fullmatch(text):
        raise Refusal("customer_secret_unusable", f"{SECRET_FILE} is not 64 hex characters: it is left as it is; restore the file or remove it on purpose")
    return bytes.fromhex(text)


def customer_key(secret: bytes, customer_id: str) -> str:
    """32 hex characters: the same customer, the same key within one installation; the id cannot be got back without the secret."""
    return hmac.new(secret, str(customer_id).encode("utf-8"), hashlib.sha256).hexdigest()[:32]
