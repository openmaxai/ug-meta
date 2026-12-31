"""measurement: what a new customer is worth and where they pay back, handed to the role as customer.value/1."""

from pathlib import Path

import ug_protocol  # the protocol package: scripts/ug_protocol in a release, .venv (uv.lock) in a checkout

ROOT = Path(__file__).resolve().parents[1]
ug_protocol.tools_on_path()   # contract_check, the validator this pack's modules import
