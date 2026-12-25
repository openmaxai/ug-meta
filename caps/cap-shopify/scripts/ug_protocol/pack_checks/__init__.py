"""The ug pack checks: one command per check, standard library plus what the pack already depends on.

    python -m ug_protocol.pack_checks <check>        (make <check> runs it; make ci runs them all)

Every check prints `FAIL <file>[:<line>] <message>` per finding and a last line `RESULT: ...`; exit 0 ok, 1 failed. A known
finding that cannot be fixed yet is registered in tools/allowlist.json; an entry that no longer matches fails too.
"""

from . import code, prod, repo

CHECKS = {
    "verify-deps": repo.deps,
    "verify-protocol": code.protocol,
    "verify-prod-ready": prod.prod_ready,
}
