"""Why a verb or a write-safety check of the engine says no (agent-flow/engine#2): a stable code, its params, the English.

The engine registers no message codes of its own in the kit (that would be a kit change, and the words are the pack's to
render): a refusal is this one exception, raised by a verb (`chain_cli.done`, `triggers_cli.done`) or returned by a check
(`site.refusal`, `upgrade_hold.refusal`). `code` is a lower-case word starting with `flow_` that never changes meaning;
`params` fills it; `text` is the English the engine would print. A pack's verb turns it into its own coded message (its
registry row for the code) and adds its own next steps, which name the pack's CLI.

Test: tests/test_flow_done.py, tests/test_flow_write_safety.py.
"""

from __future__ import annotations

import re
from typing import Iterable, Mapping

CODE = re.compile(r"^flow_[a-z0-9_]+$")


class Refused(ValueError):
    """The engine refused: `code` (stable), `params` (what fills it), the English text, and next steps when the engine has
    any of its own (most come from the pack, which knows its CLI)."""

    def __init__(self, code: str, text: str, params: Mapping[str, object] | None = None, next: Iterable[str] = ()):
        if not isinstance(code, str) or not CODE.match(code):
            raise ValueError(f"a refusal's code is a lower-case word starting with flow_, not {code!r}")
        super().__init__(text)
        self.code, self.text, self.params, self.next = code, text, dict(params or {}), list(next)

    def doc(self) -> dict:
        """{code, params, text}: the refusal as JSON for a pack's document."""
        return {"code": self.code, "params": dict(self.params), "text": self.text}
