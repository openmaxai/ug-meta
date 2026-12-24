"""Which of the advertisers' ads may be taken apart, by the client's verdict on each (ads.library/1 `reference`; none when nobody
confirmed one), as the parameter `references_taken` says: `picked` takes only `learn_from`, `all_not_declined` every ad but
`not_for_us` (an ad with no verdict too).

Core (protocol 12.22): reached only through the tool `library_take` (server/library_take.py); the rows stay in the pack's database.

From scripts/lib/library.py@c05ccdc rows(): the same rule as its SQL (`reference = 'learn_from'` / `reference IS NOT 'not_for_us'`).
"""

from __future__ import annotations

RULES = ("picked", "all_not_declined")


def taken(rule: str, references: list) -> list:
    if rule not in RULES:
        raise ValueError(f"references_taken {rule!r} is not one of {', '.join(RULES)}")
    return [r for r in references if (r == "learn_from" if rule == "picked" else r != "not_for_us")]
