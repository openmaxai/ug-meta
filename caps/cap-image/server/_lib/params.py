"""The business parameters a tool uses: the defaults (server/data/params.defaults.json, protocol 12.5 as of v0.5.58: not public),
overridden by what the role gave. The role's values were checked against params/image.params-1.schema.json outside, where the role's
file is read; they arrive here as they were given."""

from __future__ import annotations

import json
from pathlib import Path

DEFAULTS = Path(__file__).resolve().parents[1] / "data" / "params.defaults.json"


def merged(overrides: dict | None) -> dict:
    return {**json.loads(DEFAULTS.read_text("utf-8")), **(overrides or {})}
