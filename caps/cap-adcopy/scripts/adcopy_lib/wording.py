"""What is read out of a text, and what may be cut from the shop's own words without writing any: never-wording, claims a
person must judge, offer claims, sentence ends, list markers, markup, and the rewrite that takes a claim out.

From adcopy-skill-pack@239cf9fe:scripts/_lib/shop_baseline.py (sentence cuts, list markers, markup),
scripts/_lib/matrix_proposals.py (never-wording) and scripts/_lib/ask_answer.py (the rewrite).
"""

from __future__ import annotations

import re

from . import rules

MIN_CHARS = 8           # the fewest characters (spaces left out) a sentence keeps after a claim is cut out of it
CLOSERS = "」』”’)）]】\"'"
_END_MARKS = " \t.!?,;:。！？，；：、"
_LEAD_MARKS = " \t,;:-–—、，；："
_CJK = re.compile(r"[㐀-鿿豈-﫿]")
_MARK_GLYPH = ("–—−•·∙●○◦▪▫■□▶►▸‣"
               "⁃✓✔✦◆◇➤➢")
_LEAD = re.compile(rf"^\s*(?:[{_MARK_GLYPH}]+\s*|[-*+]+\s+|\d{{1,2}}[.)、．]\s+|[(（]\d{{1,2}}[)）]\s*|[①-⑳]\s*)+")
_INLINE = re.compile(rf"(?<=[.!?。！？])[ \t]+(?:[{_MARK_GLYPH}]+|[-*+])[ \t]+")
_MARKUP = re.compile("<[A-Za-z/!][^>]*>|&(?:#[0-9]+|#[xX][0-9a-fA-F]+|[A-Za-z]{2,8});|[\x00-\x08\x0b-\x1f\x7f​-‍⁠﻿]")


def lang_of(text: str) -> str:
    return "zh" if _CJK.search(text or "") else "other"


def has_markup(text: str) -> bool:
    return bool(_MARKUP.search(text))


def _found(name: str, text: str) -> list[tuple[str, str]]:
    """[(phrase, kind)] for the first hit of each row of a pattern list."""
    out = []
    for row in rules.patterns(name):
        m = row["rx"].search(text)
        if m:
            out.append((m.group(0).strip(), row["kind"]))
    return list(dict.fromkeys(out))


def never(text: str) -> list[tuple[str, str]]:
    return _found("never.patterns.json", text)


def unproven(text: str) -> list[tuple[str, str]]:
    return _found("superlatives.patterns.json", text)


def offers(text: str) -> list[tuple[str, str]]:
    return _found("promo.patterns.json", text)


def backed(text: str) -> list[tuple[str, str]]:
    return _found("backed_words.patterns.json", text)


def carries(text: str, phrase: str) -> bool:
    """Whether `text` holds `phrase` as words (a Chinese phrase: as characters), ignoring case."""
    p = phrase.strip().casefold()
    if not p:
        return False
    if _CJK.search(p):
        return p in text.casefold()
    return bool(re.search(rf"(?<![0-9A-Za-z_]){re.escape(p)}(?![0-9A-Za-z_])", text.casefold()))


def cut_points(text: str) -> list[int]:
    """Every offset a prefix may end at: after a sentence-final mark (and what closes it), before a line break, the end. A
    full stop ends a sentence only before a space, a line break or the end, so 3.5 and v1.2 stay whole."""
    out, n, i = set(), len(text), 0
    while i < n:
        c = text[i]
        end = None
        if c in "。！？":
            end = i + 1
        elif c in ".!?" and (i + 1 == n or text[i + 1].isspace() or text[i + 1] in CLOSERS):
            end = i + 1
        elif c == "\n":
            out.add(i)
        if end is not None:
            while end < n and text[end] in CLOSERS:
                end += 1
            if end == n or text[end].isspace() or c in "。！？":
                out.add(end)
        i += 1
    out.add(n)
    return sorted(out)


def unmarked(text: str) -> str:
    """`text` without its list markers; every word stays, in its order."""
    lines = []
    for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        for part in _INLINE.sub("\n", ln).split("\n"):
            part = _LEAD.sub("", part).strip()
            if part:
                lines.append(part)
    return "\n".join(lines)


def prefixes(text: str) -> list[str]:
    """The cuts of `text` at a sentence end, shortest first."""
    out: list[str] = []
    for e in cut_points(text):
        p = text[:e].rstrip()
        if p and p not in out:
            out.append(p)
    return out


def _flagged(text: str) -> list[str]:
    return [p for p in dict.fromkeys(w for w, _kind in never(text) + unproven(text)) if p]


def _sentences(line: str) -> list[str]:
    out, prev = [], 0
    for c in cut_points(line):
        seg = line[prev:c].strip()
        prev = c
        if seg:
            out.append(seg)
    return out


def _fragment(text: str) -> bool:
    body = text.strip(_END_MARKS)
    if len(re.sub(r"\s", "", body)) < MIN_CHARS:
        return True
    return any(r["rx"].search(body if r["where"] == "end" else text.lstrip()) for r in rules.patterns("rewrite_ends.patterns.json"))


def _cut(sentence: str) -> str | None:
    s = sentence
    for _ in range(6):
        hits = _flagged(s)
        if not hits:
            break
        for h in hits:
            s = re.sub(re.escape(h), "", s, count=1, flags=re.IGNORECASE)
    if _flagged(s):
        return None
    s = re.sub(r"\s+([,.;:!?。，；：！？])", r"\1", re.sub(r"[ \t]{2,}", " ", s)).strip().lstrip(_LEAD_MARKS)
    if s and sentence[:1].isupper() and s[0].islower():
        s = s[0].upper() + s[1:]
    return None if (not s or _fragment(s)) else s


def rewrite(text: str, *, title: bool) -> tuple[str | None, list[str]]:
    """(the text without its flagged wording, what was cut). A description loses the sentences that hold one, and only
    when nothing is left has the wording cut out of them; a title has it cut out. (None, cut) when nothing usable is left;
    (text, []) when there was nothing to cut."""
    cut = _flagged(text)
    if not cut:
        return text, []
    if title:
        return _cut(text), cut
    kept, fixed = [], []
    for line in text.split("\n"):
        keep = [s for s in _sentences(line) if not _flagged(s)]
        if keep:
            kept.append(" ".join(keep))
        fixed += [c for s in _sentences(line) if _flagged(s) if (c := _cut(s))]
    if kept:
        return "\n".join(kept), cut
    return ("\n".join(fixed) or None), cut
