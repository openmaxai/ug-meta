"""Paying the video gateway (spend.grant/1): no grant, no payment. What is spent under a grant is this pack's own `spend` rows, one per
request, written before the request leaves: the seconds the gateway sets aside for it, then the seconds it bills.

A row whose answer was lost keeps counting at what was set aside for it. Asked again under the same key it is the same request and
the same row, and it is looked at again first: a grant that ended or was withdrawn meanwhile pays for nothing more.

From ug/capabilities/aigc/voice@619c3af:scripts/lib/money.py (take_grant), :server/_lib/grant.py (pick_grant) and
ug/capabilities/aigc/image@64ebe0b:scripts/lib/draw.py (_reserve, spend_of).
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from videolib import contracts, db
from videolib.errors import Refused

GRANT = "spend.grant/1"
CURRENCY = "CNY"                                    # the gateway's only one
SAME = ("scope", "cap", "validity", "granted_by", "step")       # what one grant id always says the same of


class Unpaid(Refused):
    """The request was not made: no grant covers it. `code` says which check it failed."""


def _when(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def take_grant(path: Path, producer: str | None = None) -> dict:
    """Keeps a role's newest grants. The document does not name its writer: it is the exchange folder's, or --from. An id whose
    content is not what it was before pays nothing from then on."""
    body, sha = contracts.read(path, GRANT)
    folder = path.resolve().parent
    if producer is None and folder.parent.parent.name == GRANT.split("/")[0]:
        producer = re.sub(r"-r\d\d$", "", folder.name).split(".")[0]
    if not producer:
        raise Refused("producer_unknown", "name the role that wrote the grants: --from ROLE", ["--from video-creative"])
    with db.session() as con:
        con.execute("BEGIN IMMEDIATE")
        held = con.execute("SELECT issued_at FROM grant_documents WHERE producer = ?", (producer,)).fetchone()
        stale = held is not None and _when(held["issued_at"]) > _when(body["issued_at"])
        if not stale:
            con.execute("INSERT OR REPLACE INTO grant_documents VALUES (?,?,?)", (producer, body["issued_at"], json.dumps(body)))
        for grant in body["grants"]:
            says = json.dumps({k: grant.get(k) for k in SAME}, sort_keys=True)
            con.execute("INSERT OR IGNORE INTO grants VALUES (?,?,?,0)", (producer, grant["id"], says))
            con.execute("UPDATE grants SET changed = 1 WHERE producer = ? AND id = ? AND says != ?", (producer, grant["id"], says))
    return {"file": {"path": str(path), "sha256": sha}, "from": producer, "grants": len(body["grants"]), "stale": stale}


def _pick(con, producer: str, request_id: str, amount: float, key: str, held_by: str | None = None) -> str:
    """The first grant of that role that covers `amount` now, `held_by` before the others, or Unpaid with why the last one for this
    request does not."""
    held = con.execute("SELECT doc FROM grant_documents WHERE producer = ?", (producer,)).fetchone()
    now, why = dt.datetime.now(dt.timezone.utc), ("grant_missing", f"no grant of {producer} covers request {request_id}")
    for g in sorted(json.loads(held["doc"])["grants"] if held else [], key=lambda g: g["id"] != held_by):
        if g["scope"]["request_id"] != request_id:
            continue
        cap, valid = g["cap"], g["validity"]
        used = con.execute("SELECT COALESCE(SUM(amount), 0) FROM spend WHERE producer = ? AND grant_id = ? AND key != ?",
                           (producer, g["id"], key)).fetchone()[0]
        if con.execute("SELECT changed FROM grants WHERE producer = ? AND id = ?", (producer, g["id"])).fetchone()[0]:
            why = ("grant_changed", f"grant {g['id']} says something else than when it was first seen")
        elif not _when(valid["start"]) <= now < _when(valid["end"]):
            why = ("grant_out_of_time", f"grant {g['id']} is not valid now")
        elif cap["currency"] != CURRENCY:
            why = ("grant_currency", f"grant {g['id']} is in {cap['currency']}, the price in {CURRENCY}")
        elif "unit_amount" in cap and amount > cap["unit_amount"] + 1e-9:
            why = ("grant_unit_price", f"one take costs {amount:g} {CURRENCY}, over grant {g['id']}'s {cap['unit_amount']:g}")
        elif used + amount > cap["amount"] + 1e-9:
            why = ("grant_over_cap", f"grant {g['id']} has {used:g} of {cap['amount']:g} {CURRENCY} used, one more take is {amount:g}")
        else:
            return g["id"]
    raise Unpaid(*why)


def reserve(key: str, *, batch: str, request: dict, seconds: float, unit_amount: float) -> None:
    """Sets aside what the request `key` is expected to cost, in the transaction that checks the grant's cap. Raises Unpaid, and
    changes nothing, when no grant covers it. One set aside before stays under its grant while that pays."""
    amount = round(seconds * unit_amount, 6)
    with db.session() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT grant_id FROM spend WHERE key = ?", (key,)).fetchone()
        grant = _pick(con, request["producer"], request["request_id"], amount, key, row["grant_id"] if row else None)
        con.execute("INSERT OR REPLACE INTO spend VALUES (?,?,?,?,?,?,?,?)",
                    (key, batch, request["producer"], grant, seconds, unit_amount, amount, contracts.stamp()))


def seconds(key: str) -> float | None:
    """The seconds counted for a request: billed, or set aside while that is not known. None when nothing is."""
    with db.session() as con:
        row = con.execute("SELECT seconds FROM spend WHERE key = ?", (key,)).fetchone()
    return row["seconds"] if row else None


def uncovered(key: str, request: dict) -> Unpaid | None:
    """Why no grant pays any more for a request already counted: it ended, or the role took it back. None while one does: the one it is
    counted under, else another of the same request, which it is counted under from then on."""
    with db.session() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT amount, grant_id FROM spend WHERE key = ?", (key,)).fetchone()
        try:
            grant = _pick(con, request["producer"], request["request_id"], row["amount"] if row else 0, key, row["grant_id"] if row else None)
        except Unpaid as e:
            return e
        con.execute("UPDATE spend SET grant_id = ? WHERE key = ?", (grant, key))
    return None


def settle(key: str, billed: float, amount: float | None = None) -> None:
    """Counts a request at the seconds the gateway bills for it, and at the amount it settled; while it names none, at its price a second."""
    with db.session() as con:
        con.execute("UPDATE spend SET seconds = ?, amount = COALESCE(?, ROUND(? * unit_amount, 6)) WHERE key = ?", (billed, amount, billed, key))


def release(key: str) -> None:
    """The gateway surely did not take the request: nothing is counted for it."""
    with db.session() as con:
        con.execute("DELETE FROM spend WHERE key = ?", (key,))


def spend_of(batch: str) -> list[dict]:
    """What this pack's record says one order cost, by grant; a request that cost nothing is not a paid call."""
    with db.session() as con:
        rows = con.execute("SELECT grant_id, SUM(amount) AS amount, COUNT(*) AS calls FROM spend WHERE batch = ? AND amount > 0 "
                           "GROUP BY producer, grant_id ORDER BY producer, grant_id", (batch,)).fetchall()
    return [{"grant": r["grant_id"], "amount": round(r["amount"], 6), "currency": CURRENCY, "calls": r["calls"]} for r in rows]
