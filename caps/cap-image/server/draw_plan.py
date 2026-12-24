"""Tool `draw_plan` (tools.json): of each ordered picture, whether it is refused, taken from a real person's own photo, or
generated, and with which words. Protocol 12.22: reached only through protocol/tools/server_call.py."""

from __future__ import annotations

from ._lib import draw


def run(args: dict) -> dict:
    return {"items": draw.plan(args["items"], args["now"])}
