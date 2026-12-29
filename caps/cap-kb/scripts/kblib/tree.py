"""The knowledge base read as nodes: one folder's children, where a node stands, and a file's bytes. Only what a reply holds is used;
a list that says there is more is refused, never cut short."""

from __future__ import annotations

import hashlib
import urllib.request

from kblib.openmax import Client, KbError

WHOLE = ""          # the root that is a whole knowledge base: it has no node, and what stands at its top has no parent

MAX_BYTES = 200 * 1024 * 1024


class TooBig(KbError):
    """A file over what this pack reads: no later try would read it either."""


def _rows(doc, command: str) -> list[dict]:
    if isinstance(doc, dict):
        page = doc.get("pagination") or {}
        if page.get("next_cursor") or doc.get("next_cursor"):
            raise KbError(command, None, "the list has another page, which the client program cannot ask for")
        doc = next((doc[k] for k in ("data", "items", "nodes", "breadcrumb") if isinstance(doc.get(k), list)), None)
    if not isinstance(doc, list) or not all(isinstance(n, dict) for n in doc):
        raise KbError(command, None, "the reply is not a list")
    return doc


def node(client: Client, kb: str, node_id: str) -> dict | None:
    """The node, or None when the knowledge base says there is none."""
    try:
        return client.read("kb.node_get", kbId=kb, nodeId=node_id)
    except KbError as e:
        if e.status == 404:
            return None
        raise


def children(client: Client, kb: str, parent: str) -> list[dict]:
    if parent == WHOLE:
        return _rows(client.read("kb.tree_roots", kbId=kb), "kb.tree_roots")
    return _rows(client.read("kb.node_children", kbId=kb, parentId=parent), "kb.node_children")


def chain(client: Client, kb: str, node_id: str) -> list[str]:
    """The ids from the top of the knowledge base down to the node itself."""
    ids = [n.get("id") or n.get("node_id") for n in _rows(client.read("kb.node_breadcrumb", kbId=kb, nodeId=node_id), "kb.node_breadcrumb")]
    if not ids or ids[-1] != node_id:
        ids.append(node_id)
    return ids


def under(client: Client, kb: str, root: str, node_id: str) -> bool:
    """True when the node is the root or stands below it; below a whole knowledge base stands everything that is in it."""
    try:
        if root == WHOLE:
            chain(client, kb, node_id)              # the server knows it in this knowledge base, or answers 404
            return True
        return node_id == root or root in chain(client, kb, node_id)
    except KbError as e:
        if e.status == 404:
            return False
        raise


def token(n: dict) -> str | None:
    """`artifact_id@updated_at`: what a file node shows of a change (only the sha256 of a download says the bytes are the same)."""
    return f"{n['artifact_id']}@{n.get('updated_at') or ''}" if n.get("node_type") == "file" and n.get("artifact_id") else None


def download(client: Client, kb: str, node_id: str) -> bytes:
    """A file's bytes. The address in the reply is a credential for one file: it is fetched with no identity and appears in no message."""
    doc = client.read("kb.file_download", kbId=kb, nodeId=node_id)
    url = doc.get("download_url")
    if not isinstance(url, str) or not url.startswith(("https://", "data:")):
        raise KbError("kb.file_download", None, "no https download address")
    length = doc.get("content_length")
    if str(length).isdigit() and int(length) > MAX_BYTES:
        raise TooBig("kb.file_download", None, f"{length} bytes is over the {MAX_BYTES} limit")
    try:
        with urllib.request.urlopen(url, timeout=600) as got:
            data = got.read(MAX_BYTES + 1)
    except (OSError, ValueError) as e:
        raise KbError("kb.file_download", None, f"the file store did not answer ({type(e).__name__})") from None
    if len(data) > MAX_BYTES:
        raise TooBig("kb.file_download", None, f"over the {MAX_BYTES} limit")
    if str(length).isdigit() and int(length) != len(data):
        raise KbError("kb.file_download", None, "the file that came is not the size the reply said")
    return data


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def page_there(client: Client, page_id: str) -> bool:
    """False when the knowledge base says there is no such page, or that it lies in the bin."""
    try:
        return client.read("kb.page_get", pageId=page_id).get("status") != "trashed"
    except KbError as e:
        if e.status == 404:
            return False
        raise


def revision(client: Client, page_id: str):
    found = client.read("kb.page_get", pageId=page_id)
    return found.get("current_revision_id", found.get("revision_id"))


def page(client: Client, page_id: str) -> tuple[object, bytes | None]:
    """(revision, the body it holds) as one; (None, None) when the two cannot be had together: the body could not be read, or the
    page changed while it was."""
    before = revision(client, page_id)
    found = client.read("kb.page_content", pageId=page_id)
    body = found.get("body", found.get("content"))
    given = found.get("current_revision_id", found.get("revision_id"))
    if given is None:                               # the body comes without it: read before and after
        given = before if revision(client, page_id) == before else None
    if given is None or not isinstance(body, str):
        return None, None
    return given, body.encode("utf-8")
