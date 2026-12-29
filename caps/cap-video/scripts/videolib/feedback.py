"""What the account's own ads said, kept as the operator said it: `import ads.results/2` (the numbers and the score of a creative)
and `import creative.learnings/1` (won or lost, the operator's reasons and word). Nothing here judges an ad.

`export recipe/2` reads the kept results. No verb reads the kept learnings yet: making variants after them is not here (video#30).

A restated row (same `nk`) replaces the older one; an older file taken late changes nothing. What a later file leaves out stays:
a creative missing from a file is unknown, not 0. Learnings are kept as the files they came in.

The upsert follows ug/capabilities/aigc/image@main:scripts/lib/feedback.py.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
from pathlib import Path

from videolib import contracts, db
from videolib.errors import Refused

import contract_rules  # the protocol's tools, on the path since videolib.contracts

RESULTS = "ads.results/2"
LEARNINGS = "creative.learnings/1"
KEPT = ("creative_code", "settled", "fission", "scored_at")          # what a ranking reads of a row


def parse_results(path: Path) -> tuple[list[dict], str]:
    """(the rows, the file's sha256) of an ads.results/2 file; refused when it is not one."""
    try:
        data = path.read_bytes()
        text = data.decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise Refused("file_unreadable", f"{path} cannot be read: {e.__class__.__name__}", file=str(path)) from None
    found = contracts.contract_check.check_document(text, RESULTS, contracts.schema(RESULTS))
    rows = []
    if not found:
        table = csv.DictReader(io.StringIO(text.partition("\n")[2]), delimiter="\t", quoting=csv.QUOTE_NONE)
        rows = [{k: v or "" for k, v in r.items() if k is not None} for r in table]
        found = contract_rules.problems(RESULTS, {"rows": rows})
    if found:
        raise Refused("invalid_document", f"{path} is not a {RESULTS}: {'; '.join(found[:5])}", file=str(path), contract=RESULTS)
    return rows, hashlib.sha256(data).hexdigest()


def moment(stamp: str) -> dt.datetime:
    """The time an `exported_at` names (the contract makes it carry its zone), to compare across zones."""
    return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def take_results(path: Path) -> dict:
    rows, sha = parse_results(path)
    try:
        times = [moment(r["exported_at"]) for r in rows]
    except ValueError as e:
        raise Refused("invalid_document", f"{path}: an exported_at is not a time ({e})", file=str(path), contract=RESULTS) from None
    kept = 0
    with db.session() as con:
        for r, at in zip(rows, times):
            held = con.execute("SELECT exported_at FROM results WHERE nk = ?", (r["nk"],)).fetchone()
            if held and moment(held["exported_at"]) > at:
                continue
            con.execute("INSERT OR REPLACE INTO results VALUES (?,?,?,?,?,?)",
                        (r["nk"], *(r.get(k, "") for k in KEPT), r["exported_at"]))
            kept += 1
    return {"file": {"path": str(path), "sha256": sha}, "rows": len(rows), "kept": kept}


def results() -> list[dict] | None:
    """The kept rows; None when no row was ever taken."""
    with db.session() as con:
        rows = con.execute(f"SELECT {', '.join(KEPT)} FROM results ORDER BY nk").fetchall()
    return [dict(r) for r in rows] or None


def take_learnings(path: Path) -> dict:
    body, sha = contracts.read(path, LEARNINGS)
    found = contract_rules.problems(LEARNINGS, body, read=True)
    if found:
        raise Refused("invalid_document", f"{path} is not a {LEARNINGS}: {'; '.join(found[:5])}", file=str(path), contract=LEARNINGS)
    with db.session() as con:
        con.execute("INSERT OR IGNORE INTO learnings VALUES (?,?,?,?)",
                    (sha, body["producer"], body["as_of"], json.dumps(body, ensure_ascii=False)))
    return {"file": {"path": str(path), "sha256": sha}, "creatives": len(body["creatives"])}
