"""Writing a contract file (protocol 3.5, 12.9): the document is checked against the vendored schema, then written once, with the
mark line, into the hub's exchange folder or to `--out`.

The exchange holds only the standing document of a day, and a new revision of it only when its content changed: the instants it
was read and written at are not content. A request that narrows it (a date range, one country, one destination)
goes to `--out`, so it never hides the standing one from a reader that takes the newest.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import date
from pathlib import Path

import ug_protocol  # the protocol package: scripts/ug_protocol in a release, .venv (uv.lock) in a checkout

from .errors import Refusal

PACK = "shopify"          # the short name of contracts/packs.yaml: the producer of every file
CONTRACTS = ug_protocol.CONTRACTS
HUB_ENV = "UG_HUB_DIR"
TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool, "null": type(None)}


def schema(cid: str) -> dict:
    kind, version = cid.rsplit("/", 1)
    return json.loads((CONTRACTS / f"{kind}-{version}.schema.json").read_text(encoding="utf-8"))


def problems(value, node: dict, root: dict, at: str = "$") -> list[str]:
    """What of `value` does not fit `node`, for the keywords the contracts use (protocol 12.2)."""
    if "$ref" in node:
        target = root
        for part in node["$ref"].lstrip("#/").split("/"):
            target = target[part]
        return problems(value, target, root, at)
    types = node.get("type")
    if types:
        types = types if isinstance(types, list) else [types]
        if not any(isinstance(value, TYPES[t]) and not (isinstance(value, bool) and t in ("integer", "number")) for t in types):
            return [f"{at}: not {'/'.join(types)}"]
    out = []
    if "const" in node and value != node["const"]:
        out.append(f"{at}: not {node['const']!r}")
    if "enum" in node and value not in node["enum"]:
        out.append(f"{at}: {value!r} is not one of {node['enum']}")
    if isinstance(value, str):
        if "pattern" in node and not re.search(node["pattern"], value):
            out.append(f"{at}: {value!r} does not match {node['pattern']}")
        if len(value) < node.get("minLength", 0) or len(value) > node.get("maxLength", len(value)):
            out.append(f"{at}: length {len(value)}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < node.get("minimum", value) or value > node.get("maximum", value):
            out.append(f"{at}: {value} is out of range")
    if isinstance(value, list):
        if len(value) < node.get("minItems", 0) or len(value) > node.get("maxItems", len(value)):
            out.append(f"{at}: {len(value)} items")
        for i, item in enumerate(value):
            out += problems(item, node.get("items") or {}, root, f"{at}[{i}]")
    if isinstance(value, dict):
        out += [f"{at}: no {k}" for k in node.get("required", []) if k not in value]
        props, other = node.get("properties") or {}, node.get("additionalProperties")
        for k, v in value.items():
            if k in props:
                out += problems(v, props[k], root, f"{at}.{k}")
            elif isinstance(other, dict):
                out += problems(v, other, root, f"{at}.{k}")
    if "if" in node:
        out += problems(value, node.get("else" if problems(value, node["if"], root, at) else "then") or {}, root, at)
    return out


def render(cid: str, body: dict) -> bytes:
    root = schema(cid)
    found = problems(body, root, root)
    if found:
        raise ValueError(f"{cid}: the document does not fit its own schema: {'; '.join(found[:5])}")     # a bug of the pack: exit 1
    return f"# {cid}\n{json.dumps(body, ensure_ascii=False, sort_keys=True, indent=1)}\n".encode("utf-8")


def _put(path: Path, data: bytes) -> dict:
    """The file written once: the same bytes already there are a no-op, other bytes are refused."""
    sha = hashlib.sha256(data).hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    try:
        os.link(tmp, path)
        written = True
    except FileExistsError:
        if path.read_bytes() != data:
            raise Refusal("file_exists", f"{path} holds another document: a contract file is written once", path=str(path)) from None
        written = False
    finally:
        tmp.unlink()
    return {"path": str(path), "sha256": sha, "bytes": len(data), "written": written}


def _content(body: dict) -> dict:
    out = {k: v for k, v in body.items() if k != "produced_at"}
    out = {k: {i: x for i, x in v.items() if i != "read_at"} if isinstance(v, dict) else v for k, v in out.items()}
    if isinstance(out.get("read"), dict):
        out["read"] = {k: v for k, v in out["read"].items() if k != "stock_taken_at"}
    return out


def _same(path: Path, data: bytes) -> bool:
    """Whether the file there says what `data` says."""
    try:
        old, new = (json.loads(x.split(b"\n", 1)[1]) for x in (path.read_bytes(), data))
    except (OSError, ValueError, IndexError):
        return False
    return _content(old) == _content(new)


def deliver(cid: str, body: dict, *, day: date, out: str | None, narrowed: bool) -> dict:
    data = render(cid, body)
    if out:
        return _put(Path(out).expanduser().resolve(), data)
    if narrowed:
        raise Refusal("out_required", "This request narrows the standing document: name where it goes", [f"openmax-shopify export {cid} ... --out FILE"])
    hub = (os.environ.get(HUB_ENV) or "").strip()
    if not hub:
        raise Refusal("no_destination", f"Neither --out nor {HUB_ENV} says where the file goes", [f"export {HUB_ENV}=<the client hub>", "... --out FILE"])
    kind, version = cid.rsplit("/", 1)
    folder = Path(hub).expanduser().resolve() / "exchange" / kind / version
    name = f"{day.isoformat()}.json"
    have = [folder / d / name for d in [PACK, *[f"{PACK}-r{n:02d}" for n in range(2, 100)]] if (folder / d / name).is_file()]
    if have and _same(have[-1], data):
        kept = have[-1].read_bytes()
        return {"path": str(have[-1]), "sha256": hashlib.sha256(kept).hexdigest(), "bytes": len(kept), "written": False}
    revision = 1 + (0 if not have else 1 if have[-1].parent.name == PACK else int(have[-1].parent.name.rsplit("-r", 1)[1]))
    if revision > 99:
        raise Refusal("revisions_used_up", f"{name} already has 99 revisions of {cid}")
    return _put(folder / (PACK if revision == 1 else f"{PACK}-r{revision:02d}") / name, data)
