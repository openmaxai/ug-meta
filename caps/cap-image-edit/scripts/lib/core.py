"""The core's one door: mcp-server's module `image`, through its entry (`ug_mcp_server.call`).

Where it runs is skill-pack.toml's [core] (remote on a host); the host's key is this installation's own environment variable, UG_MCP_KEY_IMAGE_EDIT,
which the entry reads. Only the jobs of an editing order ask the core: `--fit`, `place`, `headline` and `pull` never do, so a host with no key still
installs and runs them. The tests set UG_MCP_MODE=local and run the module installed in the dev group."""

from __future__ import annotations

import functools
import json
import os

from lib import data
from lib.errors import Refused

KEY = "UG_MCP_KEY_IMAGE_EDIT"
KEPT = "connections.json"          # in the data folder: what the host keeps for this install and gives to every call of it (host.json `connections`)
NEEDED_BY = ["export image.edit_result/1"]
NOT_NEEDED_BY = ["export shelf.delivery/1 --fit", "place", "headline", "pull"]
SET = f"in this pack's folder: python3 scripts/host.py connections set {KEY} --stdin (the key on standard input)"


def local() -> bool:
    return os.environ.get("UG_MCP_MODE") == "local"


def key_missing() -> bool:
    """On a host (not local) with nothing in the key's variable: the core cannot be asked."""
    return not local() and not os.environ.get(KEY)


def key_not_kept() -> bool:
    """The key is in this call's environment and not in the install's own settings: whoever starts a verb from another environment,
    such as the background runner, has none."""
    if local() or not os.environ.get(KEY):
        return False
    try:
        return not json.loads((data.data_dir() / KEPT).read_text(encoding="utf-8")).get(KEY)
    except Refused:
        return False                                        # the data folder is already said to be wrong
    except (OSError, ValueError, AttributeError):
        return True


@functools.cache
def _connect():
    from ug_mcp_server import call              # here, so that a broken install costs the answer and not the import
    return call.connect(data.PACK)


def call(tool: str | None, args: dict | None = None) -> dict | None:
    """The core's answer, or a named refusal; before anything is asked, a missing key is refused. With no `tool` it is only looked at
    whether the core could be asked (the key and the settings read), and nothing is sent."""
    if key_missing():
        raise Refused("core_key_missing", f"this job needs the core's key, and {KEY} is not set on this host", [SET],
                      needed_by=NEEDED_BY)
    from ug_mcp_server import call as entry
    try:
        door = _connect()
        return door.call(tool, args) if tool else None
    except entry.CoreError as e:
        raise Refused("core_failed", _said(e), _next(e), core_code=e.code, detail=e.detail) from None


def _said(e) -> str:
    """What the person is told, by what they do next: replace a key the server refuses, write a key that is not one again, and try
    again later only where the network is the trouble. The remote code (`HTTP_401`) is always in it."""
    if e.detail in ("HTTP_401", "HTTP_403"):
        return f"{e.detail}: the server does not accept this key; replace it with a new one"
    if e.code == "config":
        return f"the key or the core's settings are not written right, so nothing was sent: {e.message}"
    if e.code == "transport":
        return f"the core could not be reached (check the network, then try again){f': {e.detail}' if e.detail else ''}"
    return f"the core did not answer: {e.code}{f' ({e.detail})' if e.detail else ''}"


def _next(e) -> list[str]:
    if e.detail in ("HTTP_401", "HTTP_403") or e.code == "config":
        return [SET]
    return ["openmax-image-edit doctor --live --json"]
