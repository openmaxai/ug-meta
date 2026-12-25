"""Contract files: the first line `# <name>/<major>`, then the body, checked against the protocol's schema (protocol 3.5, 12.2).

The checker is the installed protocol's own (`ug_protocol`: `contract_check` for the schema, `contract_rules` for the rules that are code), so a file
this pack writes or takes is judged the way the base judges it.
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

import ug_protocol

from videolib.errors import Refused

PACK = "video"
PACK_ROOT = Path(__file__).resolve().parents[2]         # the pack's own files (schemas/)
PROTOCOL = ug_protocol.ROOT
ug_protocol.tools_on_path()
import contract_check  # noqa: E402
import contract_rules  # noqa: E402


@functools.lru_cache(maxsize=None)
def schema(cid: str) -> dict:
    return json.loads((PROTOCOL / "contracts" / f"{cid.replace('/', '-')}.schema.json").read_text("utf-8"))


def render(cid: str, body) -> bytes:
    """The bytes of a contract file: a JSON document, or the rows of a TSV contract. One that does not fit never becomes a file."""
    s = schema(cid)
    if s.get("x-format") == "tsv":
        cols = list(s["x-columns"])
        cells = [[str(row[c]) for c in cols] for row in body]
        if any("\t" in v or "\n" in v or "\r" in v for line in cells for v in line):
            raise ValueError(f"{cid}: a cell holds a tab or a line break")
        text = f"# {cid}\n" + "".join("\t".join(line) + "\n" for line in [cols, *cells])
    else:
        text = f"# {cid}\n{json.dumps(body, ensure_ascii=False, indent=1)}\n"
    found = contract_check.check_document(text, cid, s) + ([] if s.get("x-format") == "tsv" else contract_rules.problems(cid, body))
    if found:
        raise ValueError(f"not a {cid}: {'; '.join(found[:5])}")
    return text.encode("utf-8")


def read(path: Path, cid: str) -> tuple[dict, str]:
    """(the body, the file's sha256) of a JSON contract file. Refused when the first line is not this contract's mark or it does not fit."""
    try:
        data = path.read_bytes()
        text = data.decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise Refused("file_unreadable", f"{path} cannot be read: {e.__class__.__name__}", file=str(path)) from None
    if text.partition("\n")[0].rstrip() != f"# {cid}":
        raise Refused("wrong_contract", f"{path} does not start with `# {cid}`", file=str(path), contract=cid)
    found = contract_check.check_document(text, cid, schema(cid))
    if found:
        raise Refused("invalid_document", f"{path} is not a {cid}: {'; '.join(found[:5])}", file=str(path), contract=cid)
    return json.loads(text.partition("\n")[2]), hashlib.sha256(data).hexdigest()


def put(path: Path, data: bytes) -> None:
    """Write whole: a temporary name, then into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy(src: Path, dest: Path, sha: str) -> bool:
    """A plain copy (never a link) through a temporary name, checked by sha256. False when `dest` already holds these bytes."""
    if dest.is_file() and file_sha(dest) == sha:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".tmp-")
    try:
        h = hashlib.sha256()
        with open(src, "rb") as read_, os.fdopen(fd, "wb") as write_:
            for chunk in iter(lambda: read_.read(1 << 20), b""):
                h.update(chunk)
                write_.write(chunk)
        if h.hexdigest() != sha:
            raise Refused("file_changed", f"{src} is not the bytes it was when it was read: nothing was written", file=str(src))
        os.replace(tmp, dest)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return True


def today() -> str:
    return dt.date.today().isoformat()


def midnight() -> str:
    """The time a document says that is the same file all day while what it says is the same."""
    return dt.datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()


def stamp() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def deliver(cid: str, body, *, out: Path | None, hub: Path | None, key: str | None = None, day: str | None = None,
            beside: tuple = (), notes: dict | None = None) -> list[dict]:
    """Write the contract file to `out`, or into the hub's exchange folder (protocol 3.5). `beside` are (name, source path, sha256)
    of files the document names and `notes` {name: bytes} files that go with them: both are there before the document is, so a
    reader never sees a document without them. Everything is written once: what is already there with the same bytes is not
    written again; a folder holding other bytes under any of these names goes unused (hub: the next `-rNN`) or is refused (`out`)."""
    data = render(cid, body)
    side = {name: (sha, Path(source)) for name, source, sha in beside}
    side |= {name: (hashlib.sha256(content).hexdigest(), content) for name, content in (notes or {}).items()}

    def clash(folder: Path) -> Path | None:
        return next((folder / n for n, (sha, _) in side.items() if (folder / n).exists() and file_sha(folder / n) != sha), None)

    if out:
        path = out.resolve()
        other = path if path.exists() and path.read_bytes() != data else clash(path.parent)
        if other:
            raise Refused("file_exists", f"{other} holds something else: a contract file and what goes with it are written once",
                          ["use an --out in another folder"], file=str(other))
        written = not path.exists()
    else:
        root = hub or (Path(os.environ["UG_HUB_DIR"]).expanduser() if os.environ.get("UG_HUB_DIR") else None)
        if not root:
            raise Refused("hub_unset", "neither --out, --hub nor UG_HUB_DIR says where the file goes", ["pass --out <file>"])
        kind, major = cid.split("/")
        base = root.resolve() / "exchange" / kind / major
        name = PACK + (f".{key}" if key else "")
        suffix = "tsv" if schema(cid).get("x-format") == "tsv" else "json"
        day = day or today()
        held = [base / r / f"{day}.{suffix}" for r in (name, *(f"{name}-r{n:02d}" for n in range(2, 100)))]
        latest = next((p for p in reversed(held) if p.is_file()), None)
        if latest and latest.read_bytes() == data and not clash(latest.parent):
            path, written = latest, False
        else:
            after = held.index(latest) + 1 if latest else 0          # a later revision sorts after every earlier one
            path = next((p for p in held[after:] if not p.exists() and not clash(p.parent)), None)
            written = True
            if path is None:
                raise Refused("exchange_full", f"99 files of {cid} were written for {day} under {base}", contract=cid)
    for file_name, (sha, source) in side.items():
        target = path.parent / file_name
        if isinstance(source, bytes):
            if not target.exists():
                put(target, source)
        else:
            copy(source, target, sha)
    if written:
        put(path, data)
    return [{"path": str(path), "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "written": written}]


def partition(value: str) -> str:
    """A partition key as protocol 3.5 spells it: a-z, 0-9 and _ only."""
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
