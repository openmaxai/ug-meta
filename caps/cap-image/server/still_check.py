"""Tool `still_check` (tools.json): whether a still may be used, from what was measured of it."""

from __future__ import annotations

import json
from pathlib import Path

from ._lib import still

NUMBERS = Path(__file__).resolve().parent / "data" / "draw.json"


def run(args: dict) -> dict:
    return still.check(args["measures"], json.loads(NUMBERS.read_text("utf-8")), person=args["person"], want=args["want"],
                       zone=args.get("text_zone"))
