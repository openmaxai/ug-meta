"""The angles a text is written from (ssot/formulas.json, the same for every category) and the facts each needs: a text without them
is not proposed. What a category adds (verticals.py): angles it does not take, words it never takes and words that need evidence.

A fact of the shop is the shop's own words, found on the product's page; a fact of the client or of the picture is taken as given and
shown to the person who approves the text. What a program can hold a text to is held here: every input is there and from a source the
formula takes, nothing is past its day, and an offer, a service, a number or a speaker in the text is in the facts.
"""

from __future__ import annotations

import datetime
import re
from functools import lru_cache

from . import rules, verticals, wording

LEAST = 3                            # the fewest characters that say a fact or a quotation
ONGOING, SPEAKERS = "ongoing", ("customer", "creator")
OFFER, REVIEW = "offer", "review"
WORDS = "backed_words.patterns.json"
_QUOTED = re.compile(r"“([^”]+)”|\"([^\"]+)\"|「([^」]+)」")
_NUMBER = re.compile(r"[0-9]+(?:[.,][0-9]+)*")


@lru_cache(maxsize=None)
def registry() -> dict[str, dict]:
    return {f["id"]: f for f in rules.table("formulas.json", "adcopy.formulas-1.schema.json")["formulas"]}


def current(formula: str, facts: dict) -> tuple[str, dict]:
    """(the id and the facts as they are called today) of what may name an angle by an old id."""
    for f in registry().values():
        for old in f.get("formerly") or []:
            if old["id"] == formula:
                return f["id"], {old["keys"].get(k, k): v for k, v in facts.items()}
    return formula, facts


def _plain(text: str) -> str:
    return " ".join(text.replace("’", "'").replace("‘", "'").casefold().split())


def _holds(whole: str, part: str) -> bool:
    """Whether `whole` has `part` in it as whole words."""
    return wording.carries(_plain(whole), _plain(part).strip(" .,!?"))


def _block(check: str, message: str) -> dict:
    return {"check": check, "severity": "block", "message": message}


def _input(need: dict, fact: dict | None, page: dict | None, day: str) -> dict | None:
    """What is wrong with one input, or None."""
    key = need["key"]
    if not fact or not fact["text"].strip():
        return _block("check_input_missing", f"{key} is missing ({need['means_zh']}); it may come from: {', '.join(need['from'])}")
    text, source = fact["text"].strip(), fact["source"]
    if source not in need["from"]:
        return _block("check_input_source", f"{key} may come from {', '.join(need['from'])}, not from {source}")
    if source == "shop":
        if page is None:
            return _block("check_input_not_on_page", f"{key}: no shop page of this product was read")
        if len(text) < LEAST or not any(_holds(words, text) for words in (page["title"], wording.unmarked(page["description"]))):
            return _block("check_input_not_on_page", f'{key}: "{text}" is not on the product\'s page in these words')
    if source != "shop" and need["kind"] == "text" and not (fact.get("where") or "").strip():
        return _block("check_input_where", f"{key}: say where: which picture, or where and on which day the client said it")
    if need["kind"] == "speaker" and text not in SPEAKERS:
        return _block("check_input_invalid", f"{key} is one of {', '.join(SPEAKERS)}")
    if need["kind"] == "until" and text != ONGOING:
        try:
            last = datetime.datetime.strptime(text, "%Y-%m-%d").date()
            if last.isoformat() != text:
                raise ValueError(text)
        except ValueError:
            return _block("check_input_invalid", f"{key} is a day (YYYY-MM-DD) or {ONGOING}")
        if last < datetime.date.fromisoformat(day):
            return _block("check_past_its_day", f"it was good until {text}")
    return None


def until(candidate: dict) -> str | None:
    """The last day the text holds, when its facts name one."""
    day = (candidate["facts"].get("until") or {}).get("text", ONGOING).strip()
    return None if day == ONGOING else day


def hold(findings: list[dict], candidate: dict, page: dict | None, day: str, vertical: str | None = None) -> list[dict]:
    """`findings` of check.check for a written text, with what its formula and its facts say."""
    name, facts = current(candidate["formula"], candidate["facts"])
    formula, text = registry().get(name), candidate["text"]
    if formula is None:
        return [*findings, _block("check_formula_unknown", f"{candidate['formula'] or 'no formula (an older text)'}: hand the text in again by one of {', '.join(registry())}")]
    out = [p for need in formula["needs"] if (p := _input(need, facts.get(need["key"]), page, day))]
    why = verticals.excluded(vertical, formula["id"])
    if why:
        out.append(_block("check_angle_not_for_category", f"{formula['id']} is not an angle for {verticals.name(vertical)}: {why}"))
    extra = sorted(set(facts) - {n["key"] for n in formula["needs"]})
    if extra:
        out.append(_block("check_input_unknown", f"{formula['id']} takes no {', '.join(extra)}"))
    given = "\n".join(f["text"] for key, f in facts.items() if key not in ("until", "speaker", "consent"))
    promo = [said for said, _kind in wording.offers(text)]
    if formula["id"] == OFFER and promo and all(_holds(given, said) for said in promo):
        findings = [{**f, "severity": "warn", "message": "an offer in the client's words; a person checks it still holds"}
                    if f["check"] == "check_promo_unbacked" else f for f in findings]
    speaker = (facts.get("speaker") or {}).get("text", "").strip()
    for said, kind in wording.backed(text):
        if kind == "insider":
            out.append(_block("check_insider_word", f'"{said}" is a word of the trade, never shown to a buyer'))
        elif kind == "identity" and not (formula["id"] == REVIEW and speaker == "customer"):
            out.append(_block("check_identity_unbacked", f'"{said}" says who is speaking or pictured: only a review of a customer may'))
        elif kind == "service" and (formula["id"] == REVIEW or not _holds(given, said)):
            out.append(_block("check_service_unbacked", f'"{said}" is in none of the facts given'))
    loose = [n for n in dict.fromkeys(_NUMBER.findall(text)) if n not in _NUMBER.findall(given)]
    if loose:
        out.append(_block("check_number_unbacked", f"{', '.join(loose)}: in none of the facts given"))
    if formula["id"] == REVIEW and facts.get("quote"):
        said = [next(filter(None, m)) for m in _QUOTED.findall(text)]
        if not said or any(len(q) < LEAST or not _holds(facts["quote"]["text"], q) for q in said):
            out.append(_block("check_quote_changed", "a review is quoted word for word, between quotation marks"))
    backing = [f["text"] for f in facts.values() if f["source"] in ("shop", "client")]
    return findings + out + verticals.claims(text, vertical, backing)
