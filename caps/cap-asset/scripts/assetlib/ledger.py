"""`import handoff.needs/1`, `import offering/1` and the ledger as the database holds it: the needs per campaign, the agent's looks and what was recorded."""

from __future__ import annotations

import json

from assetlib import exchange, folder, inputs, needs, originals, store
from assetlib.core import Refusal, now, stamp

NEEDS = "handoff.needs/1"
OFFERING = "offering/1"
KEYS = ("ask", "waiver", "renewal", "answer", "holder", "proof", "rights", "ad_use", "input")
RIGHTS = ("owned", "licensed", "not_cleared")


def import_needs(path: str) -> dict:
    """A newer import of a campaign replaces its needs; what it drops or relaxes against the one before is kept and said."""
    doc, file = exchange.read(path, NEEDS, bare_ok=True)
    problem = needs.needs_problem(doc)
    if problem:
        raise Refusal("needs_invalid", f"{path}: {problem}", file=path)
    campaign = doc["campaign"]
    con = store.open_db()
    with con:
        before = {(r["class"], r["subject"]): json.loads(r["doc"])
                  for r in con.execute("SELECT * FROM need WHERE campaign = ? AND status = 'current'", (campaign,))}
        seq = con.execute("SELECT coalesce(max(seq), 0) + 1 FROM need").fetchone()[0]
        con.execute("DELETE FROM need WHERE campaign = ?", (campaign,))
        for n in doc["needs"]:
            old = before.pop((n["class"], n["subject"]), None)
            relaxed = bool(old and old.get("required", True) and not n.get("required", True))
            con.execute("INSERT INTO need VALUES (?, ?, ?, ?, 'current', ?, ?)",
                        (campaign, n["class"], n["subject"], json.dumps(n, ensure_ascii=False), int(relaxed), seq))
        for (cls, subject), old in before.items():
            con.execute("INSERT INTO need VALUES (?, ?, ?, ?, 'dropped', 0, ?)", (campaign, cls, subject, json.dumps(old, ensure_ascii=False), seq))
        store.keep_import(con, NEEDS, file["sha256"], doc)
    con.close()
    return file


def import_offering(path: str) -> dict:
    """kb's offering/1, checked and kept: asset is a named reader of it (seo p3_C2). No export reads it yet."""
    doc, file = exchange.read(path, OFFERING)
    con = store.open_db()
    with con:
        store.keep_import(con, OFFERING, file["sha256"], doc)
    con.close()
    return file


def add_looks(looks: list) -> int:
    """The agent's looks; a file has one look, the newest."""
    if not isinstance(looks, list) or not looks:
        raise Refusal("looks_invalid", "a list with at least one look")
    for i, look in enumerate(looks, 1):
        problem = needs.look_problem(look)
        if problem:
            raise Refusal("looks_invalid", f"look {i}: {problem}", look=i)
    con = store.open_db()
    with con:
        con.executemany("INSERT OR REPLACE INTO look VALUES (?, ?, ?)",
                        [(k["ref"], json.dumps(k, ensure_ascii=False), stamp()) for k in looks])
    con.close()
    return len(looks)


def add_record(key: str, entity: str, value: str, confirmed_by: str | None = None, words: str | None = None) -> None:
    if key not in KEYS:
        raise Refusal("record_unknown", f"a record is one of {', '.join(KEYS)}", key=key)
    if key == "renewal" and value != "none":
        try:
            needs.renewal_day(value)
        except ValueError as e:
            raise Refusal("record_invalid", "renewal is YYYY-MM, YYYY-MM-DD, pending or none") from e
    if key == "proof" and (value not in ("accepted", "rejected") or not needs.SHA.fullmatch(entity)):
        raise Refusal("record_invalid", "proof is about a file's sha256: accepted or rejected")
    if key == "rights" and (value not in RIGHTS or not needs.SHA.fullmatch(entity)):
        raise Refusal("record_invalid", f"rights is about a file's sha256: {', '.join(RIGHTS)}")
    if key == "ad_use" and (entity not in originals.ORIGINS or value not in ("cleared", "withdrawn")):
        raise Refusal("record_invalid", f"ad_use is about {' or '.join(originals.ORIGINS)}: cleared or withdrawn")
    if key == "input":
        inputs.check(entity, value, confirmed_by)
    if key == "holder" and not confirmed_by:
        raise Refusal("record_unconfirmed", "a company name that stands on documents is a person's word: --confirmed-by")
    con = store.open_db()
    with con:
        store.record(con, entity, key, value, confirmed_by, words)
    con.close()


def photo_counts(con, params: dict) -> dict[str, tuple[int, int]]:
    """{item: (usable photos, photos needed)}, for the needs of a class answered from the originals."""
    try:
        items = originals.collect(con, params)["items"]
    except Refusal:
        return {}
    needed = params["photo_min_images"]
    out = {}
    for one in items:
        count = (max(len(one["entry"]["shelf"]), len(one["entry"]["shop"])), needed)
        out[one["doc"]["item"]] = out[one["doc"].get("item_id", one["doc"]["item"])] = count
    return out


def evaluate(campaign: str | None, params: dict) -> dict:
    con = store.open_db()
    try:
        if campaign is None:
            row = con.execute("SELECT campaign FROM need ORDER BY seq DESC LIMIT 1").fetchone()
            campaign = row["campaign"] if row else None
        held = [{"doc": json.loads(r["doc"]), "status": r["status"], "relaxed": r["relaxed"]}
                for r in con.execute("SELECT * FROM need WHERE campaign = ? ORDER BY rowid", (campaign,))]
        if not held:
            raise Refusal("needs_none", f"no needs of the campaign {campaign!r} have been imported", ["asset import handoff.needs/1 <file>"])
        looks = [json.loads(r["doc"]) for r in con.execute("SELECT doc FROM look ORDER BY rowid")]
        files = folder.rows(con)
        photos = photo_counts(con, params)
        records = {key: store.records(con, key) for key in KEYS}
    finally:
        con.close()
    doc = needs.evaluate(campaign, held, looks, files, records, params, now().date(), photos)
    doc["pulled_on"] = max((f["pulled_on"] for f in files), default=None)
    return doc
