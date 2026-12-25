"""`export image.recipe/1`: take apart the library pictures not read yet, group them into forms, put the forms the account's own
ads did best with first, check the document and write it.

The judgements are the core's (protocol 12.22, tools.json): `library_take` (which ads are taken apart), `reader_classify` (each
picture's classes), `image_recipe` (the forms and the contract's cross-field problems), `form_rank` (the forms' standing and
order). This module reads the database, runs the reader, hands the role's parameters to the core as given and writes the file."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

from lib import channels, contracts, core, db, library, rank, reader
from lib.errors import Refused

CONTRACT = "image.recipe/1"
LIBRARY_KEYS = ("link", "advertiser", "medium", "first_seen", "last_seen")


def analyses(con, wanted: list[str]) -> tuple[dict[str, dict], int, list[str]]:
    """({sha256: analysis}, how many could not be read, why). A picture is read once per reader; the database keeps what the
    reader measured, and the core classes it on every export (`reader_classify`)."""
    stamp = reader.stamp()
    have = {r["sha256"]: r["doc"] for r in con.execute("SELECT * FROM analyses WHERE reader = ?", (stamp,))}
    todo = [s for s in wanted if s not in have]
    if todo:
        reader.require()
    why = []
    for sha in todo:
        try:
            have[sha] = json.dumps(reader.read(library.picture_path(sha)))
        except (ValueError, OSError) as e:
            have[sha] = None
            why.append(f"{sha[:12]}: {e}")
        with con:
            con.execute("INSERT OR REPLACE INTO analyses VALUES (?,?,?)", (sha, stamp, have[sha]))
    done = {s: json.loads(have[s]) for s in wanted if have[s] is not None}
    classes = core.call("reader_classify", {"pictures": done})["classes"]
    read = {s: {**classes[s], "colours": m["colours"], "text": m["text"]} for s, m in done.items()}
    return read, len(wanted) - len(done), why


def exchange_path(hub: Path, day: str) -> Path:
    return hub / "exchange" / "image.recipe" / "1" / "image" / f"{day}.json"


def export(*, niche: str, params: dict, out: Path | None = None, hub: Path | None = None) -> dict:
    if out is None and hub is None:
        raise Refused("no_destination", "name where the file goes: --out FILE or --hub DIR")
    with db.session() as con:
        take = core.call("library_take", {"references": library.references(con), "overrides": params})
        lib = library.rows(con, take["taken"])
        if not lib:
            raise Refused("nothing_to_write", "no library picture may be taken apart: import ads.library/1 first (references_taken "
                          f"= {take['references_taken']})", ["python3 scripts/image.py import ads.library/1 FILE"])
        zones = channels.safe_zones(con)
        read, unread, why = analyses(con, sorted(lib))
        now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
        made = core.call("image_recipe", {"analyses": read, "library": {s: {k: lib[s][k] for k in LIBRARY_KEYS} for s in read},
                                          "niche": niche, "zones": zones, "unread": unread, "produced_at": now.isoformat(),
                                          "overrides": params})
        doc = made["recipe"]
        ranked = core.call("form_rank", {**rank.inputs(con), "overrides": params,
                                         "forms": [{"id": f["id"], "images": f["evidence"]["images"]} for f in doc["forms"]]})
    scored = ranked["scores"]
    # the forms the account's own ads did best with come first (the core's order)
    by_id = {f["id"]: f for f in doc["forms"]}
    doc["forms"] = [by_id[i] for i in ranked["order"]]
    if made["problems"]:
        raise ValueError("; ".join(made["problems"][:5]))
    body = contracts.render(CONTRACT, doc)
    path = out or exchange_path(hub, now.date().isoformat())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(body)
    tmp.replace(path)
    return {"files": [{"path": str(path), "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}],
            "forms": len(doc["forms"]), "coverage": doc["coverage"], "scores": scored, "unread": why}
