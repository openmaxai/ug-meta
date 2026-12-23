"""Banned wording in one ad text, by product category and market (ssot/banned_terms.patterns.json).

A row that no person has confirmed only warns and says it is a draft, never legal advice; a confirmed row blocks when its
severity is error; a retired row never fires. No code here writes a row's status.

From engine@607b0638:kit/copylint.py (`banned`) and engine@607b0638:kit/categories.py (`banned_rows`: the market scope).
The draft-warns rule is the old pack's own stated one: adcopy-skill-pack@239cf9fe:scripts/compute_check.py.
"""

from __future__ import annotations

from . import rules


def _applies(row: dict, category: str, market: str | None) -> bool:
    if row["status"] == "retired":
        return False
    if row["category"] != rules.ANY and row["category"] != category:
        return False
    # an unknown market is read the stricter way: every market's rows
    return not row["market"] or market is None or market in row["market"]


def in_scope(category: str, market: str | None) -> list[dict]:
    return [r for r in rules.banned_terms() if _applies(r, category, market)]


def _hits(row: dict, text: str) -> list[str]:
    out: list[str] = []
    excepted = row.get("except_after") or {}
    for m in row["rx"].finditer(text):
        said = m.group(0)
        if not said or said in out:
            continue
        before = excepted.get(said)
        if before and text[:m.start()].endswith(before):
            continue
        out.append(said)
    return out


def banned(text: str, *, category: str = rules.ANY, market: str | None = None) -> list[dict]:
    """The findings {check, severity (block | warn), message} of one text."""
    out = []
    for row in in_scope(category, market):
        for said in _hits(row, text):
            law = f"; {row['law_ref']}" if row.get("law_ref") else ""
            if row["status"] == "confirmed":
                out.append({"check": "copylint_banned_term", "severity": "block" if row["severity"] == "error" else "warn",
                            "message": f'"{said}" is banned by rule {row["id"]}: {row.get("note", "")}{law}'})
            else:
                out.append({"check": "copylint_banned_term_draft", "severity": "warn",
                            "message": f'"{said}" matches draft rule {row["id"]} (no person has confirmed it; not legal advice): '
                                       f'{row.get("note", "")}{law}'})
    return out
