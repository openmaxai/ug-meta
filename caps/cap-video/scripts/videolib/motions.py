"""`motions`: the small movements a person makes to show one thing about a product, read from motions.json and checked against its
definition. What the shot has to show is the caller's to say; a card says the movement, and whether anyone has seen it work."""

from __future__ import annotations

import functools
import json
from pathlib import Path

from videolib import contracts
from videolib.errors import warning

CONTRACT = "motion.cards/1"
FILE = Path(__file__).resolve().parent / "motions.json"
DEFINITION = contracts.PACK_ROOT / "schemas" / "motions-1.schema.json"
FORMS = ("worn", "held", "placed")
ORDER = ("tested", "tested_limited", "untested", "failed")
USABLE = ORDER[:2]


@functools.lru_cache(maxsize=None)
def book() -> dict:
    doc = json.loads(FILE.read_text("utf-8"))
    schema = json.loads(DEFINITION.read_text("utf-8"))
    found = contracts.contract_check.validate(doc, schema, schema)
    found += [f"{c['id']} proves {p!r}, which is not in the list" for c in doc["cards"] for p in c["proves"] if p not in doc["proves"]]
    if found:
        raise ValueError(f"{FILE.name}: {'; '.join(found[:5])}")
    return doc


def find(form: str, proves: str | None = None) -> dict:
    """The cards for a product shown this way, those seen to work first. A card tried on a worn product only is untested on the others."""
    cards = [{**{k: v for k, v in c.items() if k != "forms"}, "status": c["forms"][form], "usable": c["forms"][form] in USABLE}
             for c in book()["cards"] if form in c["forms"] and proves in (None, *c["proves"])]
    cards.sort(key=lambda c: ORDER.index(c["status"]))
    asked = [proves] if proves else list(book()["proves"])
    worked = {p for c in cards if c["usable"] for p in c["proves"]}
    warnings = [warning("no_motion_tested", proves=p, form=form) for p in asked if p not in worked]
    new = [c["id"] for c in cards if c["usable"] and not c["tried_with_generate"]]
    if new:
        warnings.append(warning("not_tried_with_generate", cards=" ".join(new)))
    return {"form": form, "proves": {p: book()["proves"][p] for p in asked}, "cards": cards, "rules": book()["rules"], "warnings": warnings}


def export(form: str, *, out: Path | None, hub: Path | None) -> dict:
    """Every card of one form as a file (`motion.cards/1`); the answer has the cards too."""
    found = find(form)
    doc = {"producer": contracts.PACK, "produced_at": contracts.midnight(), **found}
    return {"files": contracts.deliver(CONTRACT, doc, out=out, hub=hub, key=form), **found}
