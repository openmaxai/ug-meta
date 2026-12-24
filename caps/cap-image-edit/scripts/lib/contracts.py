"""Contract files: the first line `# <name>/<major>`, then the body, checked against the protocol's schema (protocol 3.5, 12.2).

The checker is the installed protocol's own (`ug_protocol`: `contract_check.validate` for the schema, `contract_rules` for the rules
that are code), so a file this pack writes or takes is judged the way the base judges it.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
from pathlib import Path

import ug_protocol

from lib.errors import Refused

PROTOCOL = ug_protocol.ROOT
ug_protocol.tools_on_path()
import contract_check  # noqa: E402
import contract_rules  # noqa: E402

MARK = re.compile(r"^#\s*([a-z][a-z0-9_.-]*/[0-9]+)\s*$")


@functools.lru_cache(maxsize=None)
def schema(cid: str) -> dict:
    return json.loads((PROTOCOL / "contracts" / f"{cid.replace('/', '-')}.schema.json").read_text("utf-8"))


def problems(cid: str, body) -> list[str]:
    """Why a document is not a `cid`; [] when it is."""
    s = schema(cid)
    found = contract_check.validate(body, s, s)
    if not found and cid in contract_rules.RULES:
        found = contract_rules.problems(cid, body, read=True)
    return found


def read(path: Path, cid: str) -> tuple[object, str]:
    """(the body, the file's sha256) of a contract file. Refused when the first line is not this contract's mark or the body does not
    fit."""
    try:
        data = path.read_bytes()
        text = data.decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise Refused("file_unreadable", f"{path} cannot be read: {e.__class__.__name__}", file=str(path)) from None
    first, _, rest = text.partition("\n")
    m = MARK.match(first.strip())
    if not m or m.group(1) != cid:
        raise Refused("wrong_contract", f"{path} does not start with `# {cid}`", file=str(path), contract=cid)
    try:
        body = json.loads(rest)
    except ValueError as e:
        raise Refused("invalid_document", f"{path}: {e}", file=str(path), contract=cid) from None
    found = problems(cid, body)
    if found:
        raise Refused("invalid_document", f"{path} is not a {cid}: {'; '.join(found[:5])}", file=str(path), contract=cid)
    return body, hashlib.sha256(data).hexdigest()


def render(cid: str, body: dict) -> bytes:
    """The bytes of a contract file; a document that does not fit its contract never becomes one."""
    found = problems(cid, body)
    if found:
        raise ValueError(f"not a {cid}: {'; '.join(found[:5])}")
    return f"# {cid}\n{json.dumps(body, ensure_ascii=False, indent=1)}\n".encode("utf-8")


def put(path: Path, data: bytes) -> None:
    """Writes a file so that it appears whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.part")
    part.write_bytes(data)
    part.replace(path)
