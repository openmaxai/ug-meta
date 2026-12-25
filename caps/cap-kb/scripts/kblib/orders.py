"""kb.writes/1, received: one order of writes from a role. Checked whole before anything is done: the protocol's schema and rules, what
this pack adds to them (the layout, ids), and every file laid beside the document (named by its sha256), or the order is refused. A key
nobody here knows is ignored (protocol 12.2) and never reaches a step."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from kblib import exchange, layout, openmax, tree
from kblib.core import Refusal

CONTRACT = "kb.writes/1"
FIELDS = {  # kind: the keys of a step this pack reads, besides op and kind
    "folder": ("path",),
    "file": ("path", "name", "sha256", "size", "on_same_name"),
    "refile": ("node_id", "token", "to_path", "name", "from_root"),
    "page": ("path", "key", "title", "format", "body_sha256", "on_conflict", "base_revision_id", "page_id"),
}
FORMATS = {"markdown": "md", "plain_text": "txt"}


def beside(op: dict) -> tuple[str, str] | None:
    """(file name, sha256) of what lies beside the document for this step; None for a step with nothing."""
    if op["kind"] == "file":
        return f"{op['sha256']}.{op['name'].rsplit('.', 1)[-1]}", op["sha256"]
    if op["kind"] == "page":
        return f"{op['body_sha256']}.{FORMATS[op['format']]}", op["body_sha256"]
    return None


def _is_text(data: bytes) -> bool:
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _op_problem(op: dict) -> str | None:
    """What the schema cannot say of one step it has passed."""
    for key in ("path", "to_path"):
        if key in op and layout.path_problem(op[key]):
            return f"{key}: {layout.path_problem(op[key])}"
    if op["kind"] in ("file", "refile") and layout.name_problem(op["name"]):
        return layout.name_problem(op["name"])
    if op["kind"] == "refile" and not openmax.plain_id(op["node_id"]):
        return "node_id is an id: letters, digits, '-' and '_'"
    if "page_id" in op and not openmax.plain_id(op["page_id"]):
        return "page_id is an id: letters, digits, '-' and '_'"
    return None


def _known(doc: dict) -> dict:
    """The order with only the keys this pack reads."""
    top = {k: doc[k] for k in ("contract", "producer", "produced_at", "request", "root")}
    return {**top, "ops": [{k: op[k] for k in ("op", "kind", *FIELDS[op["kind"]]) if k in op} for op in doc["ops"]]}


def key(producer: str, request: str) -> str:
    """An order is one role's request: two roles may name theirs alike."""
    return f"{producer}/{request}"


def made(produced_at: str) -> datetime:
    """When a document was made, as a moment: two offsets do not sort as text."""
    at = datetime.fromisoformat(produced_at.replace("Z", "+00:00"))
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def read(path: str | Path) -> tuple[dict, Path]:
    """(the document, its folder), checked but for the files beside it (check_beside)."""
    path = Path(path).expanduser().resolve()
    try:
        text = path.read_text("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise Refusal("file_unreadable", f"{path}: {e}", file=str(path)) from e
    found = exchange.contract_check.check_document(text, CONTRACT, exchange.schema(CONTRACT))
    doc = None
    if not found:
        doc = json.loads(text.partition("\n")[2])
        found = exchange.contract_rules.problems(CONTRACT, doc)
    if not found:
        doc = _known(doc)
        found = [f"ops[{n}] ({op['op']}): {why}" for n, op in enumerate(doc["ops"]) if (why := _op_problem(op))]
    _refuse(path, found)
    return doc, path.parent


def _refuse(path, found: list[str]) -> None:
    if found:
        raise Refusal("order_invalid", f"{path} is not taken: {found[0]}", file=str(path), problems=found[:10])


def check_beside(path, folder: Path, ops: list[dict]) -> None:
    """Every file these steps name lies beside the document, as named; a step that is not going to run needs none."""
    found = []
    for op in ops:
        lies = beside(op)
        if not lies:
            continue
        file = folder / lies[0]
        if not file.is_file() or file.is_symlink():
            found.append(f"{op['op']}: {lies[0]} is not beside the document")
            continue
        data = file.read_bytes()
        if tree.sha256(data) != lies[1] or ("size" in op and len(data) != op["size"]):
            found.append(f"{op['op']}: {lies[0]} is not the file the step names")
        elif op["kind"] == "page" and not _is_text(data):
            found.append(f"{op['op']}: {lies[0]} is not UTF-8 text")
    _refuse(path, found)


def newest() -> dict[tuple[str, str], Path]:
    """{(producer, request): its newest document} of the hub's exchange folder; {} without a hub."""
    hub = os.environ.get("UG_HUB_DIR")
    if not hub:
        return {}
    held: dict = {}
    for p in (Path(hub).expanduser() / "exchange" / "kb.writes" / "1").glob("*/*.json"):
        try:
            doc = json.loads(p.read_text("utf-8-sig").partition("\n")[2])
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if not isinstance(doc, dict) or not isinstance(doc.get("request"), str):
            continue
        of = (str(doc.get("producer")), doc["request"])
        held[of] = max(held.get(of, ("", "", p)), (p.stem, p.parent.name, p))
    return {of: found[2] for of, found in held.items()}


def first_made(key: str, step: dict) -> str | None:
    """produced_at of the earliest document of this order in the hub that holds this very step: for a result kept before results said
    it. None when no such document can be read."""
    hub = os.environ.get("UG_HUB_DIR")
    if not hub:
        return None
    producer, _, request = key.partition("/")
    found = []
    for p in (Path(hub).expanduser() / "exchange" / "kb.writes" / "1").glob("*/*.json"):
        try:
            doc = json.loads(p.read_text("utf-8-sig").partition("\n")[2])
            if (doc["producer"], doc["request"]) == (producer, request) and step in _known(doc)["ops"]:
                found.append((made(doc["produced_at"]), doc["produced_at"]))
        except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return min(found)[1] if found else None


def one_of(found: dict, request: str, producer: str | None):
    """The entry of `found` ({(producer, request): ...}) for this request; refused when two roles have one and none was named."""
    of = [k for k in found if k[1] == request and producer in (None, k[0])]
    if len(of) > 1:
        raise Refusal("order_ambiguous", f"{', '.join(sorted(p for p, _ in of))} each have a request {request}: say which with --producer",
                      request=request)
    return of[0] if of else None


def find(request: str, producer: str | None = None) -> Path:
    """The newest document of the request in the hub's exchange folder."""
    if not os.environ.get("UG_HUB_DIR"):
        raise Refusal("hub_unset", "UG_HUB_DIR is not set: pass --file", ["openmax-kb apply kb.writes/1 --file <file>"])
    found = newest()
    of = one_of(found, request, producer)
    if not of:
        raise Refusal("order_unknown", f"no {CONTRACT} of the request {request} is in the exchange folder", request=request)
    return found[of]
