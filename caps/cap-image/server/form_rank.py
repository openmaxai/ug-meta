"""Tool `form_rank` (tools.json): how the forms did in the account's own ads, and the recipe's forms in that order.
Protocol 12.22: reached only through protocol/tools/server_call.py."""

from __future__ import annotations

from ._lib import params, rank


def run(args: dict) -> dict:
    p = params.merged(args.get("overrides"))
    scores = rank.rank(args["uses"], args["results"], args["outcomes"], p["rank_shrink_k"], p["rank_min_creatives"])
    return {"scores": scores, "order": rank.order(args.get("forms", []), scores)}
