"""What a product category adds to the angles (ssot/category_profiles.json and category_claims.patterns.json): data only, no code per
category. The categories are the top level of Shopify's Standard Product Taxonomy; a product's is read, never guessed: a word that is
not a category's id or official name (or a taxonomy path starting with one) names none.
"""

from __future__ import annotations

from functools import lru_cache

from . import rules, wording

PROFILES, CLAIMS = "category_profiles.json", "category_claims.patterns.json"


@lru_cache(maxsize=None)
def profiles() -> dict[str, dict]:
    return {p["id"]: p for p in rules.table(PROFILES, "adcopy.category_profiles-1.schema.json")["profiles"]}


@lru_cache(maxsize=None)
def claim_rows() -> tuple[dict, ...]:
    rows = rules.patterns(CLAIMS)
    for row in rows:
        if row.get("kind") not in ("never", "proof") or not row.get("why_zh") or any(c not in profiles() for c in row.get("category") or [None]):
            raise rules._broken(CLAIMS, f"{row.get('id')}: kind, why_zh or category is not right")
    return rows


def words() -> tuple[str, ...]:
    return tuple(profiles())


def resolve_name(word: str | None) -> str | None:
    """The category a shop's own word names: an official name, or a taxonomy path starting with one."""
    head = (word or "").split(">")[0].strip().casefold()
    return next((p["id"] for p in profiles().values() if head == p["name"].casefold()), None)


def resolve_gid(gid: str | None) -> str | None:
    """The category of a taxonomy id (gid://shopify/TaxonomyCategory/aa-1-13): its top level."""
    head = str(gid or "").rsplit("/", 1)[-1].split("-")[0]
    return head if head in profiles() else None


def resolve(word: str | None) -> str | None:
    """The category a person's word names: its id too."""
    head = (word or "").strip().casefold()
    return head if head in profiles() else resolve_name(word)


def name(vertical: str) -> str:
    return profiles()[vertical]["name"]


def excluded(vertical: str | None, angle: str) -> str | None:
    """Why the category does not take this angle, or None."""
    rows = profiles()[vertical]["excluded"] if vertical else []
    return next((r["why_zh"] for r in rows if r["angle"] == angle), None)


def law_category(vertical: str | None) -> str:
    """The banned-term category (categories.json) the category's texts are read as."""
    return (profiles()[vertical].get("law_category") if vertical else None) or rules.ANY


def claims(text: str, vertical: str | None, backing: list[str]) -> list[dict]:
    """The findings of the category's own words: never is blocked; proof is blocked unless the shop or the client said it."""
    out = []
    said_by = [b.replace("-", " ") for b in backing]
    for row in claim_rows():
        if vertical not in row["category"]:
            continue
        for said in dict.fromkeys(m.group(0).strip() for m in row["rx"].finditer(text)):
            if row["kind"] == "never":
                check, severity, message = "check_category_never", "block", f'"{said}" is never said of {name(vertical)}: {row["why_zh"]}'
            elif any(wording.carries(b, said.replace("-", " ")) for b in said_by):          # these very words, not any of the row's
                check, severity, message = "check_category_proof", "warn", f'"{said}" needs evidence, a person checks it: {row["why_zh"]}'
            else:
                check, severity, message = "check_category_proof_missing", "block", f'"{said}" is in none of the facts given: {row["why_zh"]}'
            out.append({"check": check, "severity": severity, "message": message})
    return out
