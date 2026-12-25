"""A long draft held to the red lines (ssot/draft_rules.patterns.json): what adcopy.findings/1 lists.

Only a market and language with rows is checked. A draft with none gets the one finding `not_checked`, so an empty list
always means "checked, nothing found". A finding blocks only when a person confirmed its row as an error; nothing here
writes a row's status or rewrites the draft.

From geo-skill-pack@066d886f:scripts/compute_verify.py (line by line, the `unless` of a line, the question form).
"""

from __future__ import annotations

import re

from . import rules

NOT_CHECKED = "not_checked"
ASCII_WIDTH = {c: c - 0xFEE0 for lo, hi in ((0xFF10, 0xFF19), (0xFF21, 0xFF3A), (0xFF41, 0xFF5A)) for c in range(lo, hi + 1)}
# the "?" of an address (?id=1) ends no sentence
_SENTENCE = re.compile(r"(?:[^。！？!?；;]|\?(?=[A-Za-z0-9_=&%]))*[。！？!?；;]?")


def rows_for(market: str | None, language: str, category: str | None = None) -> list[dict]:
    """The rows of a market and a language. A row with `category` is read only for those categories; a text with no category is
    read by every row (the stricter way)."""
    code, tongue = (market or "").lower(), language.split("-")[0].lower()
    known = category not in (None, rules.ANY)
    return [r for r in rules.draft_rules() if r["status"] != "retired" and code in r["market"] and tongue == r["language"]
            and (not known or not r.get("category") or category in r["category"])]


def checked(items: list[dict]) -> bool:
    return not any(f["rule"] == NOT_CHECKED for f in items)


def findings(text: str, *, market: str | None, language: str, category: str | None = None) -> list[dict]:
    """The findings {quote, rule, why, severity (blocking | advice)} of one draft, by line and then by rule."""
    rows = rows_for(market, language, category)
    if not rows:
        return [_not_checked(market, language)]
    out, seen = [], set()
    for n, line in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        plain = line.translate(ASCII_WIDTH)          # one character for one: an offset is the same in `line`
        for row in rows:
            if row["unless_rx"] is not None and row["unless_rx"].search(plain):
                continue
            for m in row["rx"].finditer(plain):
                start, end = _span(m)
                asked = _asked(plain, start) and row.get("question") != "counts"
                blocks = row["status"] == "confirmed" and row["severity"] == "error" and not asked
                item = {"quote": line[start:end].strip(), "rule": row["id"], "why": _why(row, n, asked),
                        "severity": "blocking" if blocks else "advice"}
                key = (n, row["id"], item["quote"], item["severity"])
                if item["quote"] and key not in seen:
                    seen.add(key)
                    out.append(item)
    return out


def _span(m: re.Match) -> tuple[int, int]:
    """A named group is the words at fault (a pattern that must see what comes before them); else the whole match."""
    for name, value in m.groupdict().items():
        if value is not None:
            return m.span(name)
    return m.span()


def _asked(line: str, at: int) -> bool:
    for s in _SENTENCE.finditer(line):
        if s.start() <= at < s.end():
            texts = {"sentence": s.group(0), "before": line[s.start():at]}
            return any(r["rx"].search(texts[r["where"]]) for r in rules.patterns("draft_question.patterns.json"))
    return False


def _why(row: dict, line: int, asked: bool) -> str:
    state = (f"已由人确认（{row['confirmed_by']}，{row['confirmed_on']}）" if row["status"] == "confirmed"
             else "待律师确认，只提示不拦，不是法律意见")
    question = "这一处在问句里，通常可以保留，由人定。" if asked else ""
    return (f"第 {line} 行：{row['note']}。{question}要做的：{row['todo']}。依据：{row['law_ref']}；"
            f"出处：{' '.join(row['url'])}。规则状态：{state}。")


def _not_checked(market: str | None, language: str) -> dict:
    asked = f"市场 {market or '没写'}、语言 {language}"
    return {"quote": market if market and market != "CN" else language, "rule": NOT_CHECKED, "severity": "advice",
            "why": f"没查：这份稿（{asked}）没有规则，现在只有中国（CN）中文稿、英国（GB）英文稿、德国（DE）德文稿、法国（FR）法文稿和意大利（IT）意大利文稿有。不能当作通过，要人自己看。"}
