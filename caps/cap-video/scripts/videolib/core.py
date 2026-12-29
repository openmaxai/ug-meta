"""The core's one door: mcp-server's module `video`, through its entry (`ug_mcp_server.call`).

Where it runs is skill-pack.toml's [core] (remote on a host); the host's key is its own environment variable, UG_MCP_KEY_VIDEO, which
the entry reads; this pack only looks whether it is kept in its own settings (`key_not_kept`). The tests set UG_MCP_MODE=local and run the module installed in the dev group.
"""

from __future__ import annotations

import json
import os

from ug_mcp_server import call as server_call

from videolib import contracts, db

CoreError = server_call.CoreError
KEY = "UG_MCP_KEY_VIDEO"
KEPT = "connections.json"      # in the data folder: what the host keeps for this install and gives to every call of it (host.json `connections`)


def connect():
    return server_call.connect(contracts.PACK_ROOT)


def key_not_kept() -> bool:
    """The key is in this call's environment and not in the install's own settings: whoever starts a verb from another environment,
    such as the background runner, has none. No key at all is not this: `connect` says so itself."""
    if os.environ.get("UG_MCP_MODE") == "local" or not os.environ.get(KEY):
        return False
    try:
        return not json.loads((db.data_dir() / KEPT).read_text(encoding="utf-8")).get(KEY)
    except (OSError, ValueError, AttributeError):
        return True
