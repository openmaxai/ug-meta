"""`export handoff.inputs/1`: per product what a maker may say of it, and once per client the words never to use and the brand's tone.
Every value says whose words it is and whether a person confirmed it. The agent's draft is used at once; the client's "there is nothing"
is never asked again.

From asset-skill-pack@3c0559c2:scripts/_lib/input_core.py and scripts/export_inputs.py.
"""

from __future__ import annotations

import json
import unicodedata

from assetlib import exchange, originals, store
from assetlib.core import Refusal, now
from assetlib.needs import CLASSES, ask_state

CONTRACT = "handoff.inputs/1"
CLIENT = "_client"
PER_CLIENT = tuple(k for k, v in CLASSES.items() if v["check"] == "client_input")
PER_ITEM = tuple(k for k, v in CLASSES.items() if v["check"] == "input")
SOURCES = ("client", "shop", "reviews", "agent")
PLACE = "inputs"


def check(entity: str, value: str, confirmed_by: str | None) -> None:
    """A record `input <item_id|_client>:<input>`: {"values": [..], "source": .., "evidence": ".."} or {"none": true, "source": "client"}."""
    owner, _, name = entity.rpartition(":")
    if name not in PER_CLIENT + PER_ITEM or (owner == CLIENT) != (name in PER_CLIENT) or not owner:
        raise Refusal("record_invalid", f"an input is <item_id>:{'|'.join(PER_ITEM)} or {CLIENT}:{'|'.join(PER_CLIENT)}")
    try:
        doc = json.loads(value)
        source = doc["source"]
        values = [] if doc.get("none") is True else doc["values"]
        evidence = doc.get("evidence")
    except (ValueError, KeyError, TypeError) as e:
        raise Refusal("record_invalid", 'the value is {"values": [..], "source": .., "evidence": ".."} or {"none": true, "source": "client"}') from e
    line = lambda v: isinstance(v, str) and v.strip() == v != "" and len(v) <= 200 and not any(unicodedata.category(c) == "Cc" for c in v)
    if source not in SOURCES or (doc.get("none") and source != "client"):
        raise Refusal("record_invalid", f"source is one of {', '.join(SOURCES)}; only the client says there is none")
    if not isinstance(values, list) or len(values) > 20 or not all(line(v) for v in values) or (not values and not doc.get("none")):
        raise Refusal("record_invalid", "values: one to twenty lines of at most 200 characters")
    if source != "client" and not evidence:
        raise Refusal("record_invalid", "a draft carries its evidence: what it was drawn from")
    if source != "client" and confirmed_by:
        raise Refusal("record_invalid", "a person confirms the client's answer, not a draft")


def resolve(history: list[dict], asked: list[dict]) -> dict:
    """One input as it stands: {status, pending, values, asked_on}."""
    docs = [(r, json.loads(r["value"])) for r in history]
    answers = [(r, d) for r, d in docs if d["source"] == "client"]
    confirmed = next(((r, d) for r, d in reversed(answers) if r["confirmed_by"]), None)
    latest = answers[-1] if answers else None
    asked_on = asked[-1]["at"][:10] if asked else None

    def out(status: str, values: list, pending: bool = False) -> dict:
        return {"status": status, "pending": pending, "values": values, "asked_on": asked_on}

    def said(pair) -> list[dict]:
        r, d = pair
        return [{"value": v, "source": "client", "evidence": d.get("evidence") or r["words"]} for v in d.get("values", [])]

    if latest and latest[1].get("none"):
        return out("client_says_none", [], pending=not latest[0]["confirmed_by"])
    if confirmed:
        return out("confirmed", said(confirmed), pending=confirmed != latest)
    if latest:
        return out("agent_assumed", said(latest), pending=True)
    if docs:
        d = docs[-1][1]
        return out("agent_assumed", [{"value": v, "source": d["source"], "evidence": d["evidence"]} for v in d["values"]])
    return out("missing", [])


def record_of(items: list[dict], history: dict, asked: dict) -> tuple[dict, list[dict]]:
    """(the contract document, [what nothing is recorded for])."""
    client, listed, rows, missing = {}, [], [], []
    owners = [(None, None, PER_CLIENT)] + [(i["item_id"], i["name"], PER_ITEM) for i in items]
    for item_id, name, inputs in owners:
        entries = {}
        for key in inputs:
            eid = f"{item_id or CLIENT}:{key}"
            entry = resolve(history.get(eid, []), asked.get(f"{PLACE}/{eid}", []))
            if entry["status"] == "missing":
                missing.append({"item_id": item_id, "input": key, "id": eid})
                if key == "certification":
                    continue
            entries[key] = entry
            base = {"item_id": item_id, "input": key, "status": entry["status"], "asked_on": entry["asked_on"], "pending": entry["pending"]}
            if entry["status"] == "client_says_none":
                rows.append({**base, "value": None, "source": "client", "evidence": None})
            rows += [{**base, **v} for v in entry["values"]]
        if item_id is None:
            client = entries
        else:
            listed.append({"item_id": item_id, "name": name, "inputs": entries})
    return {"contract": CONTRACT, "client": client, "items": listed, "rows": rows}, missing


def read(params: dict) -> tuple[dict, list[dict], dict]:
    con = store.open_db()
    try:
        items = [{"item_id": o["doc"].get("item_id", o["doc"]["item"]), "name": o["doc"].get("title", o["doc"]["item"])}
                 for o in originals.collect(con, params)["items"]]
        history = store.records(con, "input")
        asked = store.records(con, "ask")
    finally:
        con.close()
    doc, missing = record_of(items, history, asked)
    return doc, missing, asked


def export(params: dict, out: str | None = None) -> dict:
    return exchange.write(CONTRACT, read(params)[0], out)


def show(params: dict) -> dict:
    """What is still to draft, and one batch per cycle of the agent's own drafts the client has not answered."""
    doc, missing, asked = read(params)
    open_ = [r for r in doc["rows"] if r["source"] == "agent" and not r["pending"]]
    sent = sorted((r for e, h in asked.items() if e.startswith(f"{PLACE}/") for r in h), key=lambda r: r["at"])
    state, _ = ask_state(sent[-1:], params["input_ask_cycle_days"], now().date())
    send = open_ if open_ and state != "waiting" else []
    names = {i["item_id"]: i["name"] for i in doc["items"]}

    def text(lang: str, head: str, everyone: str) -> str:
        lines = [f"- {names.get(r['item_id'], everyone)} · {CLASSES[r['input']]['ask'][lang]}: {r['value']}" for r in send]
        return "\n".join([head, *lines]) if send else ""

    return {"to_draft": missing, "send": sorted({f"{PLACE}/{r['item_id'] or CLIENT}:{r['input']}" for r in send}),
            "text_zh": text("zh", "下面几项是我们先按自己的理解写的，做素材时已经在用。对的回「确认」，不对的直接改，没有的回「没有」。", "全部商品"),
            "text_en": text("en", "We wrote these ourselves and already use them. Reply confirm, correct them, or say none.", "All products")}
