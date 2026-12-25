"""`export handoff.coverage/1`: what the client's material can prove, for one reader and one campaign. A role cites a file by what is here
and never reads the client's folders itself. A document that does not stand is listed as unusable with the reason, never left out.

From asset-skill-pack@3c0559c2:scripts/export_coverage.py and scripts/_lib/b2b_export.py (coverage).
"""

from __future__ import annotations

import json

from assetlib import exchange, ledger, needs
from assetlib.core import PACK, PROTOCOL, Refusal, now, stamp

CONTRACT = "handoff.coverage/1"
READERS = ("seo", "website", "outbound", "catalog", "ads")
ROLE_OF_READER = {"ads": "meta"}
# A role that reads back what it asked for itself: it names its campaign, and the vocabulary's readers (which name no such role) do not filter.
OWN_CAMPAIGN = ("catalog",)


def classes() -> dict[str, dict]:
    """{class: {readers, publish}} of the shared vocabulary."""
    doc = json.loads((PROTOCOL / "vocab" / "need-classes.jsonld").read_text("utf-8"))
    return {c["notation"]: c for c in doc["hasTopConcept"]}


def build(reader: str, state: dict, vocab: dict) -> dict:
    today = now().date()
    out = []
    for r in state["needs"]:
        concept = vocab.get(r["class"], {})
        if reader not in OWN_CAMPAIGN and concept.get("readers") and ROLE_OF_READER.get(reader, reader) not in concept["readers"]:
            continue
        publish = concept.get("publish", "internal")
        files = []
        for c in r["candidates"]:
            if publish == "never" and reader != "outbound":
                continue                                    # not even its hash: nothing to cite by mistake
            here = c["where"] != "drive"
            left = needs.days_left(c["proof"], today)
            f = {"node_id": c["node_id"], "path": c["path"], "sha256": c["ref"] if here else None, "bytes": c["bytes"], "where": c["where"],
                 "usable": c["why"] is None, "why_not": needs.said(c["why"]) if c["why"] else None, "why_not_code": c["why"],
                 "expires": (c["proof"] or {}).get("expires"), "expires_in_days": left, "publish": publish}
            if c["proof"]:
                f["proof"] = c["proof"]
            files.append(f)
        need = {"id": r["id"], "class": r["class"], "subject": r["subject"], "label": r["label"], "state": r["state"],
                "required": r["required"], "blocks": r["blocks"], "publish": publish,
                "files": sorted(files, key=lambda f: (not f["usable"], f["path"]))}
        if r["standard"]:
            need["standard"] = r["standard"]
        out.append(need)
    blocking = [n["id"] for n in out if n["blocks"]]
    return {"contract": CONTRACT, "producer": PACK, "produced_at": stamp(), "pulled_on": state["pulled_on"], "for": reader,
            "campaign": state["campaign"], "as_of": today.isoformat(), "ready": not blocking, "blocking": blocking, "needs": out}


def export(reader: str, campaign: str | None, params: dict, out: str | None = None) -> dict:
    if reader in OWN_CAMPAIGN and not campaign:
        raise Refusal("campaign_required", f"--for {reader} reads the needs it asked for: name them with --campaign",
                      [f"asset export {CONTRACT} --for {reader} --campaign <name>"])
    doc = build(reader, ledger.evaluate(campaign, params), classes())
    return exchange.write(CONTRACT, doc, out, exchange.partition(reader, doc["campaign"]))
