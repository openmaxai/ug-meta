"""One text against everything this pack can hold it to: the limits the channel role declared (channels/1), the banned
terms, never-wording, claims a person must judge, an offer nobody confirmed, the requester's blocked phrases.

blocked = a finding of severity block; to_decide = only warnings; clean = nothing found. A check is never lowered to
make a text pass. A field nobody sourced a limit for is a warning, never "clear".

From adcopy-skill-pack@239cf9fe:scripts/_lib/adcopy_core.py (`length`, `check`); the placement table it kept is now the
channel role's channels/1.
"""

from __future__ import annotations

import unicodedata

from . import copylint, wording
from .errors import Refused


class Channels:
    """The newest channels/1 of each channel role: channel -> copy placement, (placement, field) -> the limit row."""

    def __init__(self, docs: list[dict]):
        self.placement: dict[str, str] = {}
        self.limits: dict[tuple[str, str], dict] = {}
        for doc in docs:
            for row in doc.get("channels") or []:
                if row.get("copy_placement"):
                    self.placement[row["channel"].replace("-", "_")] = row["copy_placement"]
            for row in doc.get("copy") or []:
                self.limits[(row["placement"], row["field"])] = row

    def placements(self, channels: list[str] | None = None) -> list[str]:
        if not channels:
            return sorted(set(self.placement.values()))
        unknown = [c for c in channels if c not in self.placement]
        if unknown:
            raise Refused("channel_unknown", f"no channels/1 read names a copy placement for {', '.join(unknown)}",
                          ["import channels/1 <file>"], channels=unknown)
        return sorted({self.placement[c] for c in channels})


def length(text: str, rule: str | None) -> int:
    if rule in ("google_cjk2", "width2"):
        return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)
    if rule == "utf8_bytes":
        return len(text.encode("utf-8"))
    return len(text)


def _finding(severity: str, check: str, message: str) -> dict:
    return {"check": check, "severity": severity, "message": message}


def _limits(text: str, row: dict | None) -> tuple[int, list[dict]]:
    rule = (row or {}).get("count_rule")
    n = length(text, rule)
    row = row or {}
    out = []
    most, least = row.get("max_chars"), row.get("min_chars")
    if most is None and least is None:
        out.append(_finding("warn", "check_limit_unsourced", "no character limit is declared for this field, so length is not checked"))
    elif rule is None:
        out.append(_finding("warn", "check_count_rule_unsourced", "how double-width characters count is not declared; counted as plain characters"))
    if most is not None and n > most:
        kind = row.get("limit_kind")
        out.append(_finding("block" if kind == "hard" else "warn", "check_over_limit", f"{n} characters, the {kind or 'declared'} limit is {most}"))
    if least is not None:
        m = length(text, row.get("min_count_rule") or rule)
        if m < least:
            out.append(_finding("warn", "check_under_min", f"{m} characters, at least {least} are advised"))
    return n, out


def check(text: str, row: dict | None, *, category: str, market: str | None, within: tuple[str, ...] = ()) -> dict:
    """{length, status, findings}."""
    n, findings = _limits(text, row)
    findings += copylint.banned(text, category=category, market=market)
    findings += [_finding("block", "check_never_wording", f'"{said}" ({kind}) is never written') for said, kind in wording.never(text)]
    findings += [_finding("warn", "propose_claim_unproven", f'"{said}" ({kind}): no confirmed claim holds it, so a person judges it')
                 for said, kind in wording.unproven(text)]
    findings += [_finding("block", "check_promo_unbacked", f'"{said}" ({kind}): no confirmed offer fact is held')
                 for said, kind in wording.offers(text)]
    findings += [_finding("block", "check_phrase_blocked", f'"{p}" is a phrase the requester blocked')
                 for p in within if wording.carries(text, p)]
    if wording.has_markup(text):
        findings.append(_finding("block", "check_markup", "markup, an entity or a hidden character is in the text"))
    return {"length": n, "status": status(findings), "findings": findings}


def status(findings: list[dict]) -> str:
    if any(f["severity"] == "block" for f in findings):
        return "blocked"
    return "to_decide" if findings else "clean"
