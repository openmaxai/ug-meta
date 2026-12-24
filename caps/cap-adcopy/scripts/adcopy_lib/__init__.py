"""adcopy: ad text candidates, each checked, handed to the role as adcopy.proposals/1."""

from pathlib import Path

import ug_protocol  # the protocol package: in a release at scripts/ug_protocol/, in a checkout from .venv (uv sync)

ROOT = Path(__file__).resolve().parents[2]
ug_protocol.tools_on_path()   # its validators as top-level modules: contract_check, pattern_check, contract_rules
