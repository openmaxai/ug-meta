"""ug_protocol — the ug contract protocol (ug/base/protocol) as an installed package, so a pack stops committing a copy (v0.6.0).

The package folder has the layout of a vendored copy (`<pack>/protocol/`): ROOT/VERSION, ROOT/contracts/, ROOT/vocab/, ROOT/ssot/,
ROOT/schemas/, ROOT/invocation/, ROOT/templates/ and ROOT/tools/. The tools find their data next to themselves as they do in a copy,
so a pack's code changes one line: where the protocol is.

    import ug_protocol
    PROTOCOL = ug_protocol.ROOT            # was: Path(__file__).resolve().parents[N] / "protocol"
    ug_protocol.tools_on_path()            # was: sys.path.insert(0, str(PROTOCOL / "tools"))
    import contract_check, contract_rules  # unchanged: the same module names, the same functions

or, without touching sys.path yourself, `from ug_protocol import contract_check` (the same module object as `import contract_check`).
The version is ug_protocol.__version__, the release tag without its `v`. How a pack takes it: README "包怎么用"; CHANGELOG 0.6.0.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
CONTRACTS = ROOT / "contracts"
__version__ = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

# The tools a pack's code imports at run time (12.2 contract_rules, 12.8 pattern_check, 12.22 server_call, contract_check's validator)
# and the checks its CI runs. Each is a top-level module of TOOLS, as in a copy.
MODULES = ("contract_check", "contract_rules", "pattern_check", "server_call", "vendor_check", "correspondence_check")


def tools_on_path() -> Path:
    """Put TOOLS first on sys.path (once), so `import contract_check` finds the installed one; returns TOOLS."""
    if str(TOOLS) not in sys.path:
        sys.path.insert(0, str(TOOLS))
    return TOOLS


def __getattr__(name: str):
    if name in MODULES:
        tools_on_path()
        return importlib.import_module(name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
