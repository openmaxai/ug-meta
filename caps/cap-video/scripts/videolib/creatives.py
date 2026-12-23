"""`export ads.creatives/1` and `export adcut.delivery/1`: what was put on the shelf, from the code ledger.

ads.creatives/1 is every video given a code (a snapshot), one row each. adcut.delivery/1 is the videos of one delivery day, with the
files beside the manifest (and the ads.creatives/1 rows of those files in creatives.tsv). A file's name is `<size>__<CODE>.<ext>`,
so the code travels with the file (`code_slot` file_tail). The bytes are read from the shelf; a file that is gone or changed is a
refusal, never a row.

A video on the shelf has no storyboard of this pack's: `storyboard.id` is the creative's own code, `qc.status` is `missing` (nobody
checked it here), the rights tier is null until the client names it.

From video-creatives-skill-pack@ee2bb571:vidc/deliver.py (the item, the rows), vidc/contracts.py (the manifest rules).
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from videolib import channels, contracts, db
from videolib.errors import CLI, Refused, warning

CREATIVES = "ads.creatives/1"
DELIVERY = "adcut.delivery/1"
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def ledger(day: str | None = None) -> list[dict]:
    with db.session() as con:
        sql = f"SELECT * FROM creatives WHERE delivered_on {'= ?' if day else 'IS NOT NULL'} ORDER BY serial"
        return [dict(r) for r in con.execute(sql, (day,) if day else ())]


def file_name(row: dict) -> str:
    return f"{row['size']}__{row['code']}{row['ext']}"


def creative_rows(rows: list[dict]) -> list[dict]:
    return [{"code": r["code"], "md5": r["md5"], "file": file_name(r), "platform": r["platform"], "exported_at": r["given_at"],
             "product": r["product"]} for r in rows]


def standing(rows: list[dict]) -> None:
    """Every row's file is still on the shelf with the bytes it was given its code for."""
    for r in rows:
        path = Path(r["path"])
        if not path.is_file() or contracts.file_sha(path) != r["sha256"]:
            raise Refused("shelf_file_changed", f"{r['code']}: {path} is gone or is not the bytes that were delivered",
                          ["put the file back, then run the export again"], creative=r["code"], file=str(path))


def export_creatives(*, out: Path | None, hub: Path | None) -> dict:
    rows = ledger()
    if not rows:
        raise Refused("nothing_delivered", "no video has been put on the shelf yet",
                      [f"{CLI} export shelf.delivery/1 --help"])
    return {"files": contracts.deliver(CREATIVES, creative_rows(rows), out=out, hub=hub), "creatives": len(rows)}


def item(row: dict, placements: list[dict]) -> dict:
    g = math.gcd(row["width"], row["height"])
    facts = {"width": row["width"], "height": row["height"], "duration_s": row["duration_s"], "size_bytes": row["bytes"],
             "has_audio": bool(row["has_audio"])}
    return {"file": file_name(row), "sha256": row["sha256"], "bytes": row["bytes"], "duration_s": row["duration_s"],
            "width": row["width"], "height": row["height"], "aspect": f"{row['width'] // g}:{row['height'] // g}",
            "storyboard": {"id": row["code"]}, "serial": {"n": row["serial"]}, "qc": {"status": "missing"}, "rights": None,
            "code": row["code"], "code_given_at": row["given_at"], "code_slot": "file_tail", "md5": row["md5"],
            "platform": row["platform"], "product": row["product"],
            "warnings": [{"code": w["code"], **({"params": w["params"]} if "params" in w else {})}
                         for w in channels.judge(facts, row["ext"], placements)]}


def export_delivery(*, day: str | None, out: Path | None, hub: Path | None) -> dict:
    day = day or contracts.today()
    if not DAY.fullmatch(day):
        raise Refused("day_invalid", f"{day!r} is not a day YYYY-MM-DD", value=day)
    rows = ledger(day)
    if not rows:
        raise Refused("nothing_delivered", f"no video was put on the shelf on {day}", day=day)
    standing(rows)
    with db.session() as con:
        items = [item(r, channels.rows(con, r["platform"])) for r in rows]
    doc = {"schema": DELIVERY, "date": day, "items": items}
    beside = [(file_name(r), r["path"], r["sha256"]) for r in rows]
    files = contracts.deliver(DELIVERY, doc, out=out, hub=hub, key=contracts.partition(day), day=day, beside=tuple(beside),
                              notes={"creatives.tsv": contracts.render(CREATIVES, creative_rows(rows))})
    warned = sorted({w["code"] for it in items for w in it["warnings"]})
    return {"files": files, "videos": len(items), "warnings": [warning(c) for c in warned]}
