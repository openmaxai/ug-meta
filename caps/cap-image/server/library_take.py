"""Tool `library_take` (tools.json): which of the client's verdicts on an advertiser's ad let it be taken apart.
Protocol 12.22: reached only through protocol/tools/server_call.py."""

from __future__ import annotations

from ._lib import params, take


def run(args: dict) -> dict:
    rule = params.merged(args.get("overrides"))["references_taken"]
    return {"taken": take.taken(rule, args["references"]), "references_taken": rule}
