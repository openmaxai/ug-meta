"""What the core's `form_rank` needs from the pack's own database: which form each creative was made from, the operator's score
rows and its won / lost. The ranking itself is the core's (tools.json `form_rank`, protocol 12.22).

From ug/shared/image-creatives-skill-pack@6a40c8b7:scripts/_lib/form_rank.py (the reads; the ranking moved to the core)
"""

from __future__ import annotations

RESULT_KEYS = ("creative_code", "settled", "fission", "scored_at", "date_to")


def inputs(con) -> dict:
    return {"uses": {r["creative"]: r["form"] for r in con.execute("SELECT * FROM uses")},
            "results": [{k: r[k] for k in RESULT_KEYS} for r in con.execute("SELECT * FROM results")],
            "outcomes": {r["creative_code"]: r["outcome"] for r in con.execute("SELECT * FROM outcomes")}}
