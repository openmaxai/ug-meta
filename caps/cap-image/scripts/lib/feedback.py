"""What the account's own ads said, taken as the operator said it: `import ads.results/2` (the operator's score of a creative),
`import creative.learnings/1` (won or lost, the operator's word) and `pull shelf` (which creative was made from which form, read
from the delivery notes `shelf.delivery/1` of the client's finished folder). Nothing here judges an ad.

From ug/shared/image-creatives-skill-pack@6a40c8b7:scripts/_lib/loop_io.py
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from lib import contracts, db
from lib.errors import Refused

RESULTS = "ads.results/2"
LEARNINGS = "creative.learnings/1"
DELIVERY = "shelf.delivery/1"
FORM = re.compile(r"^f-[0-9a-f]{10}$")
NOTE = "sources.json"


def take_results(path: Path) -> dict:
    rows, sha = contracts.read(path, RESULTS)
    with db.session() as con:
        for r in rows:
            # a restated day replaces its older reading: the newest export of one natural key wins
            con.execute("INSERT INTO results VALUES (?,?,?,?,?,?,?) ON CONFLICT(nk) DO UPDATE SET creative_code=excluded.creative_code, "
                        "settled=excluded.settled, fission=excluded.fission, scored_at=excluded.scored_at, date_to=excluded.date_to, "
                        "exported_at=excluded.exported_at WHERE excluded.exported_at >= results.exported_at",
                        (r["nk"], r["creative_code"], r["settled"] == "1", r.get("fission"), r.get("scored_at"), r["date_to"],
                         r["exported_at"]))
    return {"file": {"path": str(path), "sha256": sha}, "rows": len(rows)}


def take_learnings(path: Path) -> dict:
    body, sha = contracts.read(path, LEARNINGS)
    kept = 0
    with db.session() as con:
        for c in body["creatives"]:
            if "outcome" not in c or c.get("tags", {}).get("format", "image") != "image":
                continue
            con.execute("INSERT INTO outcomes VALUES (?,?,?) ON CONFLICT(creative_code) DO UPDATE SET outcome=excluded.outcome, "
                        "as_of=excluded.as_of WHERE excluded.as_of >= outcomes.as_of", (c["creative_code"], c["outcome"], body["as_of"]))
            kept += 1
    return {"file": {"path": str(path), "sha256": sha}, "creatives": len(body["creatives"]), "kept": kept}


def _note(path: Path) -> dict | None:
    """One delivery note, with or without its mark line (a reader takes either, the contract's own rule); None when it is not one."""
    try:
        text = path.read_text("utf-8-sig")
        first, _, rest = text.partition("\n")
        if first.startswith("#"):
            if first.lstrip("# ").strip() != DELIVERY:
                return None
            text = rest
        doc = json.loads(text)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and not contracts.problems(DELIVERY, doc) else None


def pull_shelf(folder: Path) -> dict:
    """{fetched, notes, uses, not_a_note, no_form}. A note in a folder that is not its creative's is no note."""
    if not folder.is_dir():
        raise Refused("shelf_missing", f"{folder} is not a folder", dir=str(folder))
    uses: dict[str, set[str]] = {}
    fetched, seen, bad, no_form = [], 0, 0, 0
    for here, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        if NOTE not in files:
            continue
        seen += 1
        path = Path(here) / NOTE
        doc = _note(path)
        if doc is None or doc["creative"] != Path(here).name:
            bad += 1
            continue
        recipe = doc.get("recipe")
        form = recipe.get("form") if isinstance(recipe, dict) else None
        if not isinstance(form, str) or not FORM.match(form):
            no_form += 1
            continue
        uses.setdefault(doc["creative"], set()).add(form)
        fetched.append(path)
    with db.session() as con:
        for creative, forms in uses.items():
            if len(forms) == 1:          # two forms claim one creative: it is nobody's
                con.execute("INSERT OR REPLACE INTO uses VALUES (?,?)", (creative, next(iter(forms))))
            else:
                con.execute("DELETE FROM uses WHERE creative = ?", (creative,))
    return {"fetched": fetched, "notes": seen, "uses": sum(len(f) == 1 for f in uses.values()), "not_a_note": bad, "no_form": no_form}
