"""kb.receipts/1, handed out: what became of each step of an order in its last run, and every write it made.

Checked against the protocol's schema before it is written."""

from __future__ import annotations

import json
from contextlib import closing

from kblib import exchange, orders, reads, store
from kblib.core import PACK, Refusal, alone, stamp

CONTRACT = "kb.receipts/1"


def waiting() -> list[tuple[str, str]]:
    """(producer, request) of the orders whose last finished run has no receipt in the exchange folder."""
    with closing(store.open_db()) as con:
        rows = con.execute("SELECT r.request FROM (SELECT request, MAX(run) AS run FROM finished GROUP BY request) r "
                           "WHERE NOT EXISTS (SELECT 1 FROM handout h WHERE h.request = r.request AND h.run = r.run) ORDER BY r.request")
        return [tuple(key.split("/", 1)) for (key,) in rows]


def export(request: str, out: str | None = None, producer: str | None = None) -> tuple[dict, dict]:
    with closing(store.open_db()) as con, alone("apply.lock", "an order is being applied"):        # never the receipt of half a run
        found = {tuple(key.split("/", 1)): key for (key,) in con.execute("SELECT DISTINCT request FROM finished")}
        of = orders.one_of(found, request, producer)
        if not of:
            raise Refusal("writes_none", f"nothing was applied for the request {request}", [f"openmax-kb apply kb.writes/1 --request {request}"],
                          request=request)
        key = found[of]
        run, writer, root = con.execute("SELECT r.run, r.writer, r.root FROM run r JOIN finished f ON f.request = r.request AND f.run = r.run "
                                        "WHERE r.request = ? ORDER BY r.run DESC LIMIT 1", (key,)).fetchone()
        results = [json.loads(v)["result"] for (v,) in
                   con.execute("SELECT value FROM result WHERE request = ? AND run = ? ORDER BY rowid", (key, run))]
        calls = [{"at": at, "op": op, "command": command, "node_id": node_id, "outcome": outcome} for at, op, command, node_id, outcome in
                 con.execute("SELECT at, op, command, node_id, outcome FROM audit WHERE request = ? AND run = ? ORDER BY rowid", (key, run))]
    doc = {"contract": CONTRACT, "producer": PACK, "produced_at": stamp(), "request": request, "writer": writer, "root": root,
           "results": results, "calls": calls}
    if found := exchange.problems(CONTRACT, doc):
        raise Refusal("contract_invalid", f"the receipt of {request} is not {CONTRACT}: {found[0]}", contract=CONTRACT, problems=found[:10])
    written = exchange.write(CONTRACT, doc, out, reads.partition(request))
    if not out:
        with closing(store.open_db()) as con, con:
            store.add(con, "handout", (key, run))
    return written, {"request": request, "results": len(results)}
