"""What other capabilities made for an order, read from the exchange folder: a voiceover (voice.result/1) and drawn pictures
(image.edit_result/1). creative.order/1: the maker uses exactly those, and refuses the order when one cannot be read or its bytes
differ.

New code, from protocol/contracts/creative.order-1.schema.json (v0.5.71).
"""

from __future__ import annotations

import os
from pathlib import Path

from videolib import contracts
from videolib.errors import Refused

VOICE = "voice.result/1"
PICTURE = "image.edit_result/1"


def _answers(hub: Path, cid: str, order: str):
    """(the document, its folder) of every readable `cid` document that answers `order`, oldest first."""
    kind, major = cid.split("/")
    for path in sorted((hub / "exchange" / kind / major).glob("*/*.json")):
        try:
            body, _ = contracts.read(path, cid)
        except Refused:
            continue
        if body["order"] == order:
            yield body, path.parent


def _file(folder: Path, name: str, sha: str) -> Path | None:
    path = folder / name
    return path if path.parent == folder and path.is_file() and contracts.file_sha(path) == sha else None


def _root(hub: Path | None) -> Path:
    root = hub or (Path(os.environ["UG_HUB_DIR"]).expanduser() if os.environ.get("UG_HUB_DIR") else None)
    if not root:
        raise Refused("hub_unset", "the order names files in the exchange folder and neither --hub nor UG_HUB_DIR says where",
                      ["pass --hub <dir>"])
    return root


def find(order: dict, hub: Path | None) -> tuple[dict[str, dict], int]:
    """({sha256: {path, kind, ai_generated, seconds?}} of the order's voiceovers and portraits, how many of them cannot be read)."""
    wanted = order.get("voiceovers", []) + order.get("portraits", [])
    if not wanted:
        return {}, 0
    root, found, lost = _root(hub), {}, 0
    for want in order.get("voiceovers", []):
        got = None
        for doc, folder in _answers(root, VOICE, want["order"]):
            audio = doc.get("audio")
            if doc["state"] == "done" and audio and audio["sha256"] == want["sha256"]:
                path = _file(folder, audio["file"], want["sha256"])
                got = {"path": path, "kind": "voice", "seconds": audio["duration_ms"] / 1000,
                       "ai_generated": doc.get("ai_generated") is True} if path else got
        found.update({want["sha256"]: got} if got else {})
        lost += got is None
    for want in order.get("portraits", []):
        got = None
        for doc, folder in _answers(root, PICTURE, want["order"]):
            for r in doc["results"]:
                if r["item"] == want["item"] and r["state"] == "done" and r.get("file") == want["sha256"] and r.get("name"):
                    path = _file(folder, r["name"], want["sha256"])
                    got = {"path": path, "kind": "picture", "ai_generated": r.get("ai_generated") is True} if path else got
        found.update({want["sha256"]: got} if got else {})
        lost += got is None
    return found, lost
