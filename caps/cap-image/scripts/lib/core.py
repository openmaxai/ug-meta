"""The pack's core algorithms (protocol 12.22): reached only through the protocol's adapter, `server_call.connect(<pack root>)`.
Whether the core runs in this process or on a hosted MCP server is said once, in skill-pack.toml [core] (default: here); nothing
in scripts/ imports or reads the core's files. The tools and what they take and give are in tools.json at the pack root."""

from __future__ import annotations

import functools
from pathlib import Path

from lib import contracts  # noqa: F401  (puts the protocol's tools on sys.path)

import server_call  # noqa: E402

PACK = Path(__file__).resolve().parents[2]


@functools.lru_cache(maxsize=None)
def _core() -> server_call.Core:
    return server_call.connect(PACK)


def call(tool: str, args: dict) -> dict:
    """The result of a core tool; server_call.CoreError when the call does not give one."""
    return _core().call(tool, args)
