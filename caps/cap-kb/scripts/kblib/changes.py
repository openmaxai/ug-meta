"""kb.changes/1, handed out: what changed in the client's folder since the document before. Several looks between two hand-overs are
one document. A folder's first document waits for a complete first look (scan.py) and is written even with nothing in it, so an empty
folder can be told from one not looked through yet; after it, nothing changed, no document.

Checked against the protocol's schema before it is written."""

from __future__ import annotations

import json
from contextlib import closing

from kblib import exchange, roots, store
from kblib.core import PACK, Refusal, stamp

CONTRACT = "kb.changes/1"


def _net(rows: list[dict]) -> list[dict]:
    """One entry per node: new stays new, what came and went in between is left out, a change of bytes outweighs a move."""
    first, last, changed = {}, {}, set()
    for c in rows:
        first.setdefault(c["node_id"], c["change"])
        last[c["node_id"]] = c
        if c["change"] == "changed":
            changed.add(c["node_id"])
    out = []
    for node_id, c in last.items():
        kind = c["change"]
        if first[node_id] == "new":
            if kind == "gone":
                continue
            kind = "new"
        elif kind != "gone" and node_id in changed:
            kind = "changed"
        out.append({**c, "change": kind})
    return sorted(out, key=lambda c: (c["path"], c["change"] != "gone", c["node_id"]))      # a name used again: gone, then new


def _entry(c: dict) -> dict:
    page = c["type"] == "page"
    keys = ("change", "node_id", "path", "page_id") if page else ("change", "node_id", "path", "ours")
    out = {k: c[k] for k in keys}
    if c["change"] != "gone":
        out.update({"revision_id": c["revision"]} if page else {k: c[k] for k in ("token", "sha256", "size")})
    return out


def export(out: str | None = None) -> tuple[list[dict], dict]:
    """(files written, report)."""
    written, counts, waiting = [], {}, {}
    with closing(store.open_db()) as con:
        for alias, root in roots.all_roots().items():
            if root["source_only"]:
                continue
            look = store.first_look(con, alias, root["node_id"])
            if not (look or {}).get("complete"):            # half of what is there is never handed out as what is there
                waiting[alias] = {k: look[k] for k in ("done", "total", "unread")} if look else {}
                continue
            seq, upto = con.execute("SELECT COALESCE(MAX(seq), 0), COALESCE(MAX(upto), 0) FROM handed WHERE root = ?", (alias,)).fetchone()
            cut = con.execute("SELECT seq, upto, doc FROM outbox WHERE root = ? AND seq > ? ORDER BY rowid DESC LIMIT 1", (alias, seq)).fetchone()
            if cut:                 # it was cut off between writing a document and noting it: that document, under its number, first
                seq, upto = cut[:2]
                written.append(exchange.write(CONTRACT, json.loads(cut[2]), out, alias))
                with con:
                    store.add(con, "handed", (alias, seq, upto))
                if out:
                    continue
            rows = con.execute("SELECT rowid, value FROM change WHERE root = ? AND rowid > ? ORDER BY rowid", (alias, upto)).fetchall()
            if not rows and seq:
                continue
            net = _net([json.loads(v) for _, v in rows])
            if net or not seq:                              # the first is written even when the folder is empty
                seq += 1
                doc = {"contract": CONTRACT, "producer": PACK, "produced_at": stamp(), "root": alias, "seq": seq,
                       "files": [_entry(c) for c in net if c["type"] == "file"], "pages": [_entry(c) for c in net if c["type"] == "page"]}
                if out and written:
                    raise Refusal("usage", "--out holds one document and there are several folders", ["openmax-kb export kb.changes/1"])
                if found := exchange.problems(CONTRACT, doc):
                    raise Refusal("contract_invalid", f"the changes of {alias} are not {CONTRACT}: {found[0]}", contract=CONTRACT,
                                  problems=found[:10])
                with con:           # kept before it is written, so its number is never given twice
                    store.add(con, "outbox", (alias, seq, rows[-1][0] if rows else upto, json.dumps(doc, ensure_ascii=False)))
                written.append(exchange.write(CONTRACT, doc, out, alias))
                counts[alias] = len(net)
            with con:
                store.add(con, "handed", (alias, seq, rows[-1][0] if rows else upto))
    return written, {"changes": counts, **({"waiting_for_first_scan": waiting} if waiting else {})}
