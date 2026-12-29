"""The pack's rule tables in ssot/: each is checked as it is read, and a broken one refuses the whole check
(a rule is never skipped silently).

From engine@607b0638:kit/categories.py (the table reader; the home / overlay split is gone, this pack is the only home).
"""

from __future__ import annotations

import datetime
import json
import re
from functools import lru_cache
from pathlib import Path

import contract_check
import pattern_check

from . import ROOT
from .errors import Refused

SSOT = ROOT / "ssot"
SCHEMAS = ROOT / "schemas"
SEVERITIES = ("error", "warn")
STATUSES = ("pending", "confirmed", "retired")
ANY = "all"


def _broken(file: str, why: str) -> Refused:
    return Refused("rules_broken", f"{file}: {why}; nothing was checked", ["fix the table through a merge request"], file=file)


def table(name: str, schema_name: str) -> dict:
    """A JSON table of ssot/ held to its schema of schemas/."""
    try:
        doc = json.loads((SSOT / name).read_text(encoding="utf-8"))
        schema = json.loads((SCHEMAS / schema_name).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise _broken(name, str(e)) from None
    problems = contract_check.validate(doc, schema, schema)
    if problems:
        raise _broken(name, problems[0])
    return doc


@lru_cache(maxsize=None)
def patterns(name: str) -> tuple[dict, ...]:
    """A pattern list (protocol 12.8), each row with its compiled expression under `rx`."""
    try:
        return tuple(pattern_check.load(SSOT / name))
    except (OSError, ValueError) as e:
        raise _broken(name, str(e)) from None


@lru_cache(maxsize=None)
def categories() -> dict[str, dict]:
    return {r["id"]: r for r in table("categories.json", "adcopy.categories-1.schema.json")["categories"]}


@lru_cache(maxsize=None)
def market_words() -> dict[str, str]:
    return {r["word"].lower(): r["market"] for r in table("market_words.json", "adcopy.market_words-1.schema.json")["words"]}


def check_banned_row(row: dict) -> None:
    """The keys a banned-term row carries beyond the pattern list's: all present, all from their sets."""
    rid = row.get("id", "(no id)")
    name = "banned_terms.patterns.json"
    if row.get("category") != ANY and row.get("category") not in categories():
        raise _broken(name, f"{rid}: category {row.get('category')!r} is not in categories.json")
    market = row.get("market")
    if not isinstance(market, list) or any(m not in set(market_words().values()) for m in market):
        raise _broken(name, f"{rid}: market {market!r} is not a list of market ids of market_words.json")
    _check_status(name, row)


def check_draft_row(row: dict) -> None:
    """The keys a long-draft row carries beyond the pattern list's."""
    rid, name = row.get("id", "(no id)"), "draft_rules.patterns.json"
    if rid == "not_checked":
        raise _broken(name, "not_checked is what a draft without rules is told, not a rule id")
    market = row.get("market")
    if not isinstance(market, list) or not market or any(m not in set(market_words().values()) for m in market):
        raise _broken(name, f"{rid}: market {market!r} is not a list of market ids of market_words.json")
    if not str(row.get("language") or "").isalpha():
        raise _broken(name, f"{rid}: language {row.get('language')!r} is not a primary BCP 47 language")
    cats = row.get("category")
    if cats is not None and (not isinstance(cats, list) or not cats or any(c not in categories() for c in cats)):
        raise _broken(name, f"{rid}: category {cats!r} is not a list of ids of categories.json")
    if row.get("question") not in (None, "counts"):
        raise _broken(name, f"{rid}: question {row.get('question')!r} is not `counts`")
    for key in ("law_ref", "note", "todo"):
        if not str(row.get(key) or "").strip():
            raise _broken(name, f"{rid}: {key} is blank")
    url = row.get("url")
    if not isinstance(url, list) or not url or not all(str(u).startswith("https://") for u in url):
        raise _broken(name, f"{rid}: url is not a list of https addresses")
    _check_status(name, row)


def _check_status(name: str, row: dict) -> None:
    rid = row.get("id", "(no id)")
    if row.get("severity") not in SEVERITIES:
        raise _broken(name, f"{rid}: severity {row.get('severity')!r} is not one of {SEVERITIES}")
    if row.get("status") not in STATUSES:
        raise _broken(name, f"{rid}: status {row.get('status')!r} is not one of {STATUSES}")
    if row["status"] == "confirmed":
        try:
            datetime.date.fromisoformat(str(row.get("confirmed_on")))
        except ValueError:
            raise _broken(name, f"{rid}: a confirmed row names the day it was confirmed (confirmed_on)") from None
        if not str(row.get("confirmed_by") or "").strip():
            raise _broken(name, f"{rid}: a confirmed row names who confirmed it (confirmed_by)")


@lru_cache(maxsize=None)
def draft_rules() -> tuple[dict, ...]:
    """The long-draft rows, each with its compiled `unless` under `unless_rx` (None when it has none)."""
    name, out = "draft_rules.patterns.json", []
    for row in patterns(name):
        check_draft_row(row)
        try:
            unless = pattern_check.compile_pattern(row["unless"]) if row.get("unless") else None
        except (ValueError, re.error) as e:
            raise _broken(name, f"{row['id']}: unless: {e}") from None
        out.append({**row, "unless_rx": unless})
    return tuple(out)


@lru_cache(maxsize=None)
def banned_terms() -> tuple[dict, ...]:
    rows = patterns("banned_terms.patterns.json")
    for row in rows:
        check_banned_row(row)
    return rows


def category_of(value: str | None, also: tuple[str, ...] = ()) -> str:
    """The category a check runs for: one of categories.json, or `all` (only the rows of every category)."""
    if not value or value == ANY:
        return ANY
    if value not in categories():
        known = ", ".join((ANY, *categories(), *also))
        raise Refused("category_unknown", f"{value} is not a product category ({known})", [f"--category {ANY}"],
                      category=value, known=known)
    return value


def market_of(word: str | None) -> str | None:
    """The market id of a hub market word (`US-en`, `TW`, `台灣`), or None when none is named."""
    if not word or not word.strip():
        return None
    w = word.strip().lower()
    if w in market_words():
        return market_words()[w]
    head = w.split("-")[0].split("_")[0]
    if len(head) == 2 and head.isascii() and head.isalpha():
        return head
    raise Refused("market_unknown", f"{word} names no market: give a country code (US-en, TW) or a word of market_words.json",
                  ["--market <CC>-<lang>"], market=word)


def reload() -> None:
    """Forget what was read (a test changes SSOT)."""
    for f in (patterns, categories, market_words, banned_terms, draft_rules):
        f.cache_clear()
