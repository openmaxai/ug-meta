"""offering/1, handed out: what the client sells.

A line or an exclusion a person confirmed (client.facts/1) carries `confirmed`. One the agent only read in the knowledge base (`record`)
has none: it is a finding. A confirmed answer stays in force over a newer draft. Codes and words the agent read, kept beside a confirmed
line whose answer gave none, carry `derived: true` and their source. A design reason has no such mark, so one found after the line was
confirmed stays out until the line is confirmed again. What the brand stands for has no key in client.facts/1: it leaves as a finding. The document is checked whole, by the schema and by `rule_problems`,
before a byte is written.

From asset-skill-pack@3c0559c2:scripts/_lib/offering_core.py, asset-skill-pack@3c0559c2:scripts/export_offering.py and
asset-skill-pack@3c0559c2:scripts/kit/offering.py (the codes of a system and the rules across fields).
"""

from __future__ import annotations

import json
import re
from datetime import date

from kblib import exchange, facts, store
from kblib.core import PACK, Refusal, stamp

CONTRACT = "offering/1"
LINE_KEYS = ("names", "parent", "category", "category_label", "status", "terms", "applications", "buyers", "specs", "proofs", "design_reasons")
EXCLUSION_KEYS = ("name", "terms", "reason")
KINDS = ("line", "exclusion", "brand")
WHOLE_COMPANY = "company"
SLUG = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")
CODE_LENGTHS = {"hs": (2, 4, 6, 8, 10), "unspsc": (2, 4, 6, 8), "naics": (2, 3, 4, 5, 6), "google_product_taxonomy": None}
ADDRESS = re.compile(r"[^\s@/<]+@[^\s@/]+\.[^\s@/]+")
PEER = re.compile(r"peer|competitor|rival", re.I)


# ---- the rules across fields (x-rules of the schema) --------------------------------------------------------------------------------

def is_code(system: str, code: str) -> bool:
    digits = re.sub(r"\D", "", str(code))
    return bool(digits) and system in CODE_LENGTHS and (CODE_LENGTHS[system] is None or len(digits) in CODE_LENGTHS[system])


def _derived_problems(who: str, value: dict) -> list[str]:
    out = []
    if value.get("derived") is True:
        if not value.get("source"):
            out.append(f"{who} is derived and has no source")
        if "confirmed" in value:
            out.append(f"{who} is derived and carries a confirmation: a derived value is never shown as confirmed")
    return out


def _twice(values: list) -> list:
    return sorted({v for v in values if values.count(v) > 1})


def rule_problems(body: dict) -> list[str]:
    """What the schema cannot say: [] when the rules across fields hold."""
    out: list[str] = []
    lines = body.get("lines") or []
    up = {x["id"]: x.get("parent") for x in lines}
    out += [f"line id {i} is used twice" for i in _twice([x["id"] for x in lines])]
    for line in lines:
        ident = line["id"]
        if line.get("parent") is not None and line["parent"] not in up:
            out.append(f"{ident}: parent {line['parent']} is not a line of the document")
        seen, node = set(), ident
        while up.get(node) is not None and node not in seen:
            seen.add(node)
            node = up[node]
        if node == ident and ident in seen:
            out.append(f"{ident}: the parent chain loops")
        for kind, value in [("code", c) for c in line.get("category") or []] + [("term", t) for t in line.get("terms") or []]:
            who = f"{ident}: a {kind} ({value.get('text') or value.get('code')})"
            out += _derived_problems(who, value)
            if kind == "code" and not is_code(value.get("system", ""), value.get("code", "")):
                out.append(f"{who} is not a code of {value.get('system')}")
            if kind == "term" and PEER.search(str(value.get("kind", ""))):
                out.append(f"{who} is of kind {value['kind']}: another maker's brand is not in this contract")
        out += [f"{ident}: proof id {p} is used twice" for p in _twice([p.get("id") for p in line.get("proofs") or []])]
        out += [f"{ident}: buyer {b} is listed twice" for b in _twice(line.get("buyers") or [])]
    for n, excluded in enumerate(body.get("excluded") or []):
        for term in excluded.get("terms") or []:
            out += _derived_problems(f"excluded[{n}]: a term ({term.get('text')})", term)
            if PEER.search(str(term.get("kind", ""))):
                out.append(f"excluded[{n}]: a term of kind {term['kind']}: another maker's brand is not in this contract")
    return out


def _found(lines: list[dict], excluded: list[dict]) -> list[str]:
    body = {"producer": PACK, "produced_at": "2000-01-01T00:00:00Z", "lines": lines, "excluded": excluded}
    return exchange.problems(CONTRACT, body) or rule_problems(body)


# ---- one answer, as the contract holds it -------------------------------------------------------------------------------------------

def _objects(items, keys: tuple, need: str) -> list[dict]:
    """The codes or terms of an answer with only the keys a person says (never `derived` or a confirmation of their own)."""
    if not isinstance(items or [], list):
        raise ValueError(f"{need}: a list is expected")
    out = []
    for x in items or []:
        if not isinstance(x, dict) or not isinstance(x.get(need), str) or not x[need].strip() or set(x) - set(keys):
            raise ValueError(f"each entry is {{{', '.join(keys)}}} with a {need}")
        out.append({k: v for k, v in x.items() if v not in (None, "")})
    return out


def _codes(value) -> list[dict]:
    return _objects(value, ("system", "code", "path"), "code")


def _terms(value) -> list[dict]:
    return _objects(value, ("text", "lang", "market", "kind"), "text")


def _proofs(value) -> list[dict]:
    out = _objects(value, ("id", "kind", "statement", "evidence", "valid_until"), "statement")
    for p in out:
        try:
            date.fromisoformat(str(p.get("valid_until", "")))
        except ValueError:
            raise ValueError(f"proof {p.get('id')}: valid_until is the last day it may be used, YYYY-MM-DD") from None
    return out


def build_line(line_id: str, answer: dict, source: str, guess: dict | None = None) -> dict:
    """The line as offering/1 holds it, or ValueError saying why the answer cannot be written. `guess` is the agent's draft beside a
    confirmed answer: its codes stand in when the answer gave none, and its words are added, both marked derived."""
    if not SLUG.fullmatch(line_id):
        raise ValueError("a line's id is lower-case words joined by hyphens")
    if not isinstance(answer, dict) or not answer or set(answer) - set(LINE_KEYS):
        raise ValueError(f"an answer is an object with some of {', '.join(LINE_KEYS)}")
    if not answer.get("names") or not answer.get("status"):
        raise ValueError("names (one per language) and a status are needed")
    category, terms = _codes(answer.get("category")), _terms(answer.get("terms"))
    if guess:
        mark = {"derived": True, "source": guess["source"]}
        if not category:
            category = [{**c, **mark} for c in _codes(guess["value"].get("category"))]
        said = {t["text"].lower() for t in terms}
        terms += [{**t, **mark} for t in _terms(guess["value"].get("terms")) if t["text"].lower() not in said]
    if not category:
        raise ValueError("no category code: a line needs at least one of a public taxonomy")
    line = {"id": line_id, "source": source, "category": category}
    for key in ("names", "status", "parent", "category_label", "applications", "buyers", "specs", "design_reasons"):
        if answer.get(key):
            line[key] = answer[key]
    if terms:
        line["terms"] = terms
    if proofs := _proofs(answer.get("proofs")):
        line["proofs"] = proofs
    found = _found([{k: v for k, v in line.items() if k != "parent"}], [])        # the parent is checked against the whole list
    if found:
        raise ValueError(found[0])
    return line


def build_exclusion(answer: dict) -> dict:
    if not isinstance(answer, dict) or set(answer) - set(EXCLUSION_KEYS) or not str(answer.get("name", "")).strip():
        raise ValueError(f"an exclusion is an object with a name and some of {', '.join(EXCLUSION_KEYS)}")
    out = {"name": answer["name"].strip()}
    terms = _terms(answer.get("terms"))
    if terms:
        out["terms"] = terms
    if str(answer.get("reason", "")).strip():
        out["reason"] = answer["reason"].strip()
    found = _found([], [out])
    if found:
        raise ValueError(found[0])
    return out


def build_brand(answer: dict, source: str) -> dict:
    if not isinstance(answer, dict) or set(answer) != {"purpose"} or not isinstance(answer["purpose"], str) or not answer["purpose"].strip():
        raise ValueError("what the brand stands for is an object with a purpose")
    if ADDRESS.search(source):
        raise ValueError("the source is a file, a page, or the role or handle of who said it, never an address")
    return {"purpose": answer["purpose"].strip(), "source": source}


def _confirmed(entry: dict) -> dict:
    """{by, at, via}: who confirmed (never an address), when, and which role handed it back."""
    return {"by": entry["confirmed_by"]["name"].split("@")[0] or "a person", "at": entry["confirmed_at"],
            "via": f"{facts.CONTRACT} from {entry['producer']}"}


# ---- record: what the agent read --------------------------------------------------------------------------------------------------

def record(kind: str, entity: str, text: str, source: str) -> None:
    """Keep what the agent read in the knowledge base about one line, one thing not sold or the brand. It leaves as a finding; `null` takes it back."""
    if not source or not source.strip():
        raise Refusal("record_invalid", "a draft needs --source: the file of the knowledge base or the page it was read from")
    try:
        value = json.loads(text)
        if value is None:
            pass
        elif kind == "line":
            if not isinstance(value, dict) or set(value) - set(LINE_KEYS):
                raise ValueError(f"an answer is an object with some of {', '.join(LINE_KEYS)}")
            build_line(entity, value, source.strip())
        elif kind == "brand":
            if entity != WHOLE_COMPANY:
                raise ValueError(f"a client has one brand entry: its id is {WHOLE_COMPANY}")
            build_brand(value, source.strip())
        else:
            if not SLUG.fullmatch(entity):
                raise ValueError("an exclusion's id is lower-case words joined by hyphens")
            build_exclusion(value)
    except ValueError as e:
        raise Refusal("record_invalid", f"{kind} {entity}: {e}", entity=entity) from e
    con = store.open_db()
    try:
        with con:
            store.add_draft(con, kind, entity, value, source.strip())
    finally:
        con.close()


# ---- the document -----------------------------------------------------------------------------------------------------------------

def _gap(code: str, message: str, **params) -> dict:
    return {"code": code, "message": message, **params}


def _choose(ident: str, entry: dict | None, draft: dict | None, build, gaps: list) -> tuple[dict | None, dict | None]:
    """(the object, the confirmation or None): the confirmed answer when it can be written, else the draft as a finding."""
    for source, answer, sure in (("confirmed", entry, True), ("draft", draft, False)):
        if answer is None:
            continue
        try:
            return build(answer, sure), (_confirmed(answer) if sure else None)
        except ValueError as e:
            gaps.append(_gap("answer_unusable", f"the {source} answer about {ident} is not used: {e}", entity=ident))
    return None, None


def body() -> tuple[dict, dict]:
    """(the offering/1 document, the report: what is in it and what is not)."""
    docs, unread = facts.documents()
    held, by_market = facts.in_force(docs)
    con = store.open_db()
    try:
        drafts = {kind: store.drafts(con, kind) for kind in KINDS}
    finally:
        con.close()
    gaps: list[dict] = list(unread)
    if by_market:
        gaps.append(_gap("entries_by_market", f"{by_market} confirmed entries name one market and are not read: offering/1 has no market"))

    def confirmed_of(key: str) -> dict:
        return {entity: entry for (k, entity), entry in held.items() if k == key}

    sure = confirmed_of(facts.LINE)
    lines: dict[str, dict] = {}
    for ident in sorted(set(sure) | set(drafts["line"])):
        draft = drafts["line"].get(ident)

        def build(answer, confirmed, ident=ident, draft=draft):
            if confirmed:
                source = draft["source"] if draft else facts.CONTRACT
                return build_line(ident, answer["value"], source, draft)
            return build_line(ident, answer["value"], answer["source"])

        line, confirmed = _choose(ident, sure.get(ident), draft, build, gaps)
        if line is None:
            continue
        if confirmed:
            line["confirmed"] = confirmed
            if draft and set(draft["value"].get("design_reasons") or []) - set(line.get("design_reasons") or []):
                gaps.append(_gap("design_reasons_unconfirmed", f"a design reason read for the line {ident} waits: the person who confirmed the line has not seen it",
                                 entity=ident))
        else:
            gaps.append(_gap("line_unconfirmed", f"the line {ident} is a finding: no person has confirmed it", entity=ident))
        lines[ident] = line
    while True:                                                 # a line whose parent is not here, or loops, is not written
        broken = [i for i, x in lines.items() if x.get("parent") and (x["parent"] not in lines or _loops(i, lines))]
        if not broken:
            break
        gaps.append(_gap("parent_unusable", f"the line {broken[0]} is not written: its parent {lines[broken[0]]['parent']} is no usable line", entity=broken[0]))
        del lines[broken[0]]

    excluded, sure = [], confirmed_of(facts.EXCLUSION)
    for ident in sorted(set(sure) | set(drafts["exclusion"])):
        entry, confirmed = _choose(ident, sure.get(ident), drafts["exclusion"].get(ident),
                                   lambda answer, _: build_exclusion(answer["value"]), gaps)
        if entry is None:
            continue
        if confirmed:
            entry["confirmed"] = confirmed
        excluded.append(entry)

    whole = confirmed_of(facts.WHOLE).get(WHOLE_COMPANY)
    if whole is None or set(lines) - set(whole["value"]["lines"]):
        gaps.append(_gap("lines_not_whole", "no person has said the list of lines is whole"))
    if not any(x.get("confirmed") for x in excluded) and WHOLE_COMPANY not in confirmed_of(facts.NONE_LEFT_OUT):
        gaps.append(_gap("excluded_unasked", "no person has said what the client does not sell, or that there is nothing"))

    doc = {"producer": PACK, "produced_at": stamp(), "lines": list(lines.values())}
    if excluded:
        doc["excluded"] = excluded
    if brand := drafts["brand"].get(WHOLE_COMPANY):
        doc["brand"] = build_brand(brand["value"], brand["source"])
    confirmed = sum("confirmed" in x for x in doc["lines"])
    return doc, {"lines": len(lines), "confirmed": confirmed, "findings": len(lines) - confirmed, "excluded": len(excluded), "gaps": gaps}


def _loops(ident: str, lines: dict) -> bool:
    seen, node = set(), ident
    while node in lines and lines[node].get("parent") and node not in seen:
        seen.add(node)
        node = lines[node]["parent"]
    return node in seen


def export(out: str | None = None) -> tuple[dict, dict]:
    """(file facts, report). Nothing unchecked reaches the disk."""
    doc, report = body()
    found = exchange.problems(CONTRACT, doc) or rule_problems(doc)
    if found:
        raise Refusal("offering_rules_broken", f"the offering breaks the rules of {CONTRACT}: {'; '.join(found[:8])}", problems=found[:8])
    return exchange.write(CONTRACT, doc, out), report
