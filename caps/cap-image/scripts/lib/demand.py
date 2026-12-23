"""`import ads.demand/1`: what an operator needs from the makers, kept so a delivered picture can name the request it answers.

The newest document of one producer is what that producer wants now: a request it no longer lists is closed, an older document
changes nothing. The count is the operator's; this pack never raises or pads it.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from lib import contracts, db

CONTRACT = "ads.demand/1"
SHOWN = ("request_id", "platform", "product", "format", "slot", "count", "needed_by", "note", "basis")


def when(stamp: str) -> dt.datetime:
    return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def is_video(request: dict) -> bool:
    return request["format"].lower().startswith("video")


def open_requests(con) -> list[dict]:
    """The open requests a picture can answer, soonest first, each with how many creatives were delivered for it."""
    done = dict(con.execute("SELECT request_id, COUNT(*) FROM creatives WHERE delivered_on IS NOT NULL GROUP BY request_id"))
    out = []
    for r in con.execute("SELECT doc FROM requests WHERE open = 1"):
        req = json.loads(r["doc"])
        if not is_video(req):
            out.append({**{k: req[k] for k in SHOWN if k in req}, "delivered": done.get(req["request_id"], 0)})
    return sorted(out, key=lambda q: (q["needed_by"], q["request_id"]))


def take(path: Path) -> dict:
    body, sha = contracts.read(path, CONTRACT)
    producer, produced = body["producer"], body["produced_at"]
    with db.session() as con:
        held = [r[0] for r in con.execute("SELECT produced_at FROM requests WHERE producer = ?", (producer,))]
        stale = any(when(h) > when(produced) for h in held)
        if not stale:
            con.execute("UPDATE requests SET open = 0, produced_at = ? WHERE producer = ?", (produced, producer))
            for req in body["requests"]:
                con.execute("INSERT OR REPLACE INTO requests VALUES (?,?,?,1,?)",
                            (req["request_id"], producer, produced, json.dumps(req, ensure_ascii=False)))
        waiting = open_requests(con)
    return {"file": {"path": str(path), "sha256": sha}, "requests": len(body["requests"]),
            "video": sum(is_video(q) for q in body["requests"]), "stale": stale, "open": waiting}
