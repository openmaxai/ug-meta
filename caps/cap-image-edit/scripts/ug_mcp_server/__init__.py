"""ug MCP server: the tool interface of ug's packs' cores (docs/design.md).

This package directory is shared by several distributions (9.1): ug-mcp-call ships this file, `call` (the entry a pack calls),
`schema` (the validator, JCS and the input hash), `money` (the decimal-text money conversion and the ISO 4217 table) and the
declaration meta schema; each ug-mcp-decl-<namespace> adds `decl/<namespace>/tools.json`; each ug-mcp-mod-<namespace> adds
`modules/<namespace>/`; ug-mcp-server adds `server/`. `decl/` and `modules/` are namespace packages (no __init__.py, PEP 420),
so the distributions install into one directory without sharing a file.

Standard library plus pinned pure-Python dependencies only (rfc8785 for JCS; AGENTS.md "Environment").
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent
META_SCHEMA = ROOT / "tools.schema.json"  # the meta schema of a module's tools.json (M3)
DECL = ROOT / "decl"  # decl/<namespace>/tools.json: the bundled declarations (generated, 4.5)
MODULES = ROOT / "modules"  # modules/<namespace>/: the algorithms
