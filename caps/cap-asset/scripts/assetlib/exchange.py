"""Contract files: read one against its schema, write one once (protocol 12.2 and 3.5)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from assetlib.core import PACK, PROTOCOL, Refusal, contract_check, contract_rules, now

VOLATILE = ("produced_at", "pulled_on")


def schema(cid: str) -> dict:
    return json.loads((PROTOCOL / "contracts" / f"{cid.replace('/', '-')}.schema.json").read_text("utf-8"))


def describe(path: Path, data: bytes) -> dict:
    return {"path": str(path), "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def read(path: str, cid: str, bare_ok: bool = False) -> tuple[dict, dict]:
    """(document, file facts) of a contract file. `bare_ok`: a JSON file with no first line is read too, when its own `contract` key names it."""
    try:
        data = Path(path).read_bytes()
        text = data.decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise Refusal("file_unreadable", f"{path}: {e}", file=path) from e
    if bare_ok and text.lstrip().startswith("{"):
        text = f"# {cid}\n{text}"
    errors = contract_check.check_document(text, cid, schema(cid))
    if not errors:
        doc = json.loads(text.partition("\n")[2])
        if not (bare_ok and doc.get("contract", cid) != cid):
            return doc, describe(Path(path).resolve(), data)
        errors = [f"the contract key is {doc.get('contract')!r}, not {cid!r}"]
    raise Refusal("contract_invalid", f"{path} is not {cid}: {errors[0]}", file=path, contract=cid, problems=errors[:10])


def render(cid: str, doc: dict) -> bytes:
    text = f"# {cid}\n{json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True)}\n"
    errors = contract_check.check_document(text, cid, schema(cid)) + contract_rules.problems(cid, doc)
    if errors:
        raise ValueError(f"{cid} as built does not meet its schema: {errors[:5]}")
    return text.encode("utf-8")


def same_state(path: Path, doc: dict) -> bool:
    try:
        held = json.loads(path.read_text("utf-8").partition("\n")[2])
    except (OSError, ValueError):
        return False
    return {k: v for k, v in held.items() if k not in VOLATILE} == {k: v for k, v in doc.items() if k not in VOLATILE}


def partition(*values: str) -> str:
    """A partition key as protocol 3.5 spells it: a-z, 0-9 and _ only."""
    return "_".join(re.sub(r"[^a-z0-9]+", "_", v.lower()).strip("_") or hashlib.sha256(v.encode()).hexdigest()[:8] for v in values)


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.link(tmp, path)          # never replaces: a contract file is written once
    finally:
        os.unlink(tmp)


def write(cid: str, doc: dict, out: str | None = None, key: str | None = None) -> dict:
    """Write the contract file to `out`, or to the hub's exchange folder; the same state is not written again."""
    data = render(cid, doc)
    if out:
        path = Path(out).resolve()
        if path.exists():
            if same_state(path, doc):
                return {**describe(path, path.read_bytes()), "written": False}
            raise Refusal("file_exists", f"{path} holds another document: a contract file is written once", ["use another --out"], file=str(path))
        _write(path, data)
        return {**describe(path, data), "written": True}
    hub = os.environ.get("UG_HUB_DIR")
    if not hub:
        raise Refusal("hub_unset", "neither --out nor UG_HUB_DIR says where the file goes", ["pass --out <file>"])
    kind, major = cid.split("/")
    root = Path(hub).expanduser().resolve() / "exchange" / kind / major
    name = PACK + (f".{key}" if key else "")
    day = now().date().isoformat()
    held = sorted((p.stem, p.parent.name, p) for p in root.glob("*/*.json")
                  if p.parent.name == name or re.fullmatch(re.escape(name) + r"-r\d\d", p.parent.name))
    if held and same_state(held[-1][2], doc):
        path = held[-1][2]
        return {**describe(path, path.read_bytes()), "written": False}
    for n in range(1, 100):
        path = root / (name if n == 1 else f"{name}-r{n:02d}") / f"{day}.json"
        if not path.exists():
            _write(path, data)
            return {**describe(path, data), "written": True}
    raise Refusal("exchange_full", f"99 files of {cid} were written today under {root}")
