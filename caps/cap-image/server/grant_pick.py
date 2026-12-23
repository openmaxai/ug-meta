"""Tool `grant_pick` (tools.json): the spend.grant/1 grant one paid call is made under, or why none covers it."""

from __future__ import annotations

from ._lib import draw


def run(args: dict) -> dict:
    return draw.pick_grant(args["grants"], request_id=args["request_id"], amount=args["amount"], currency=args["currency"],
                           spent=args["spent"], now=args["now"])
