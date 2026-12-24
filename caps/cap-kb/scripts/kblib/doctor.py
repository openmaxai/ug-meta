"""`doctor`: the protocol package holds this pack's contracts, the data folder and database work, the hub is named.

From ug/capabilities/asset@3556ccd:scripts/assetlib/doctor.py.
"""

from __future__ import annotations

import os
from contextlib import closing

import ug_protocol

from kblib import changes, exchange, facts, offering, openmax, orders, reads, receipts, roots, scan, store, tree
from kblib.core import Refusal, data_dir


def checks() -> list[dict]:
    out = []

    def check(cid: str, ok: bool, detail: str):
        out.append({"id": cid, "ok": ok, "detail": detail})

    unread = []
    for cid in (offering.CONTRACT, reads.CONTRACT, facts.CONTRACT, orders.CONTRACT, receipts.CONTRACT, changes.CONTRACT):
        try:
            exchange.schema(cid)
        except (OSError, ValueError):
            unread.append(cid)
    check("protocol", not unread, f"ug-protocol {ug_protocol.__version__}" + (f", unreadable: {', '.join(unread)}" if unread else ""))
    try:
        folder = data_dir()
        check("data_dir", os.access(folder, os.W_OK), str(folder))
        store.open_db().close()
        check("database", True, str(store.path()))
    except Refusal as r:
        check("database" if out[-1]["id"] == "data_dir" else "data_dir", False, r.error)
    if all(c["ok"] for c in out):
        _knowledge_base(check)
    hub = os.environ.get("UG_HUB_DIR")
    check("hub_dir", not hub or not os.path.isfile(hub), hub or "UG_HUB_DIR is not set: export needs --out")
    return out


def _knowledge_base(check) -> None:
    """The switches, and each registered folder as this agent sees it now (read only; no folder registered, no call)."""
    code, words = openmax.switches()
    stopped = code in openmax.STOPPED
    check("writes", True, "on (KB_ALLOW_WRITES=1); nothing this pack may call deletes" if code is None
          else f"stopped: {words}" if stopped else f"off: {words}")
    registered = roots.all_roots()
    for alias, root in registered.items():
        if stopped:
            break
        try:
            client = openmax.Client(root["org"])
            if root["node_id"] == tree.WHOLE:
                tree.children(client, root["kb"], tree.WHOLE)
                found = next(({**k, "node_type": "folder"} for k in roots.bases(client) if k.get("id") == root["kb"]), None)
            else:
                found = tree.node(client, root["kb"], root["node_id"])
            ok = bool(found) and found.get("node_type") == "folder"
            detail = "the folder is gone or cannot be seen" if not ok else (
                f"{found.get('name')}" + (" (move source only)" if root["source_only"] else "")
                + (", default knowledge base" if roots.is_default_kb(client, root["kb"]) else
                   ", not the default knowledge base: the client's administrator has to give this agent write access"))
        except (openmax.KbError, Refusal) as e:
            ok, detail = False, str(e)
        check(f"root.{alias}", ok, detail)
        if not root["source_only"]:
            check(f"first_scan.{alias}", *_first_scan(alias, root["node_id"]))
            check(f"unreadable.{alias}", *_unreadable(alias))


def _first_scan(alias: str, node_id: str) -> tuple[bool, str]:
    with closing(store.open_db()) as con:
        look = store.first_look(con, alias, node_id)
    if not look:
        return True, "not scanned yet: no kb.changes/1 until the first scan is complete"
    if look["complete"]:
        return True, "complete"
    late = scan.day_old(look["began"])
    return not late, (f"{'not complete after a day' if late else 'in progress'}, {look['done']} of {look['total']} files and pages read, "
                      f"{look['unread']} not readable at the last try; no kb.changes/1 until it is complete")


def _unreadable(alias: str) -> tuple[bool, str]:
    with closing(store.open_db()) as con:
        failing = store.failing(con, alias)
    unread = sorted(f["path"] for f in failing.values() if f["why"] == "unread")
    big = sorted(f["path"] for f in failing.values() if f["why"] == "too_big")
    words = [f"{len(unread)} not read: {', '.join(unread[:20])}"] if unread else []
    words += [f"{len(big)} over 200 MB: {', '.join(big[:20])}"] if big else []
    return not scan.overdue(failing), "; ".join(words) or "none"
