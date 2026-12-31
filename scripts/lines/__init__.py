"""Keep campaign ownership next to the state, under the same lock."""

import json
import os
import re
import time

PRIMARY = "lines.json"
COPY = "lines.copy.json"
MARK = "lines.kept"
DAMAGED = object()
MISSING = object()


def _read(path):
    try:
        return json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return MISSING
    except ValueError:
        return DAMAGED


def _id(value):
    return isinstance(value, str) and value.isascii() and value.isdigit()


def _entry(record):
    if not isinstance(record, dict):
        return False
    who = record.get("who")
    return (
        isinstance(who, str)
        and (who in ("us", "client") or re.fullmatch(r"L[0-9]+", who))
        and type(record.get("runs")) is bool
        and isinstance(record.get("country"), str)
        and isinstance(record.get("by"), str)
    )


def _valid(doc):
    return (
        isinstance(doc, dict)
        and type(doc.get("v")) is int
        and isinstance(doc.get("account"), str)
        and isinstance(doc.get("campaigns"), dict)
        and all(_id(key) and _entry(value) for key, value in doc["campaigns"].items())
        and isinstance(doc.get("ask"), list)
        and all(isinstance(country, str) for country in doc["ask"])
    )


def _incompatible(doc, account):
    return isinstance(doc, dict) and (
        (type(doc.get("v")) is int and doc["v"] != 1)
        or (isinstance(doc.get("account"), str) and doc["account"] != account)
    )


def _marked(root):
    try:
        (root / MARK).stat()
    except FileNotFoundError:
        return False
    return True


def load(store, dry=False):
    """Read ownership and remember the repairs to make after the state is saved."""
    try:
        settings = _read(store.root / "settings.json")
        if not isinstance(settings, dict):
            return None
        account, countries = settings.get("account"), settings.get("countries")
        if not isinstance(account, str) or not isinstance(countries, dict):
            return None

        primary, backup = (_read(store.root / name) for name in (PRIMARY, COPY))
        if any(_incompatible(doc, account) for doc in (primary, backup)):
            return None
        marked = _marked(store.root)
        good_primary, good_backup = _valid(primary), _valid(backup)
        damaged = [
            name for name, doc, good in ((PRIMARY, primary, good_primary), (COPY, backup, good_backup))
            if doc is not MISSING and not good
        ]
        if good_primary:
            doc = primary
            damaged = []  # The primary is authoritative, so replace its stale or broken copy.
        elif good_backup:
            doc = backup
        else:
            ask = sorted(countries) if damaged or marked else []
            doc = {"v": 1, "account": account, "campaigns": {}, "ask": ask}
        store._lines_files = (good_primary, good_backup and backup == doc, marked, damaged, dry)
        return doc
    except OSError:
        return None


def settle(store):
    """Record the IDs the old state already manages and drop retired IDs we ran."""
    doc = getattr(store, "lines", None)
    if doc is None:
        return
    campaigns = doc["campaigns"]
    good_primary, good_backup, marked, damaged, dry = store._lines_files
    changed = False
    referenced = set()
    for country, rec in sorted(store.state["campaigns"].items()):
        campaign = rec.get("id") if isinstance(rec, dict) else None
        if not _id(campaign):
            continue
        referenced.add(campaign)
        if campaign not in campaigns and country not in doc["ask"]:
            campaigns[campaign] = {"who": "us", "runs": True, "country": country, "by": "kept"}
            changed = True
    for campaign in store.state["past"].keys() - referenced:
        rec = campaigns.get(campaign)
        if rec and rec["who"] == "us" and rec["runs"]:
            del campaigns[campaign]
            changed = True
    if dry:
        return

    try:
        for name in damaged:
            # Keep the damaged original reachable until its replacement is ready.
            os.link(store.root / name, store.root / f"lines.damaged-{time.time_ns()}.json")
        if changed or not (good_primary and good_backup):
            text = json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
            if changed or not good_primary:
                store.put(PRIMARY, text)
            if changed or not good_backup:
                store.put(COPY, text)
        if not marked:
            store.put(MARK, "")
        store._lines_files = (True, True, True, [], False)
    except OSError:
        store.lines = None
