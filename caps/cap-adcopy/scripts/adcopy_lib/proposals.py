"""The adcopy.proposals/1 document: the standing offer for every product and ready creative family, and the answers to
the newest adcopy.request/1 of each role.

Where a text comes from, and the words this pack puts down itself: none.
    shop_description   the shop's own title, or its description cut at a sentence end to the field's limit
    agent_written      a text the Agent wrote (`--candidates`) by a formula and its facts (formulas.py); always to_decide, a person
                       approves it. `angle` is the formula
    rewritten          the shop's own words with a never-wording or an unproven claim cut out (answers only)
A blocked text is not proposed; it is listed in `refused`. A field no text answers is listed in `unanswered`: what happens
then is the role's process. `item_not_in_last_pull` (with `last_pull`, the day of the newest
pull or null) means the product is in neither the shop's last pull nor the written texts: pull the shop again, do not offer text.

Families (handoff.batch/1): a ready, not yet live creative of a product gets that product's texts, `ad` = the family and
id = <family>:<base id>. One with a row in ads.results/2 has run: no new text. With no batch read, texts stay untied.

From adcopy-skill-pack@239cf9fe:scripts/_lib/shop_baseline.py, written_proposals.py, hub_proposals.py, hub_results.py
and ask_answer.py. The request is read as adcopy.request/1; nothing reads a role's private output.
"""

from __future__ import annotations

import hashlib
import json

from .errors import Refused
from . import ROOT, check, contracts, formulas, rules, verticals, wording

SHOP, WRITTEN, REWRITTEN = "shop_description", "agent_written", "rewritten"
PREFIX = {SHOP: "shop", WRITTEN: "written", REWRITTEN: "rewritten", "client_written": "client"}
SHOP_FIELD = {"primary_text": "description", "headline": "title"}


def default_cta() -> str:
    params = json.loads((ROOT / "params" / "adcopy.params-1.schema.json").read_text(encoding="utf-8"))
    return params["properties"]["default_cta"]["default"]


def base_id(direction: str, item: str, placement: str, field: str, text: str) -> str:
    h = hashlib.sha256("\x1f".join((item, placement, field, " ".join(text.split()))).encode("utf-8")).hexdigest()[:12]
    return f"{PREFIX[direction]}:{h}"


class Texts:
    """Every text this pack can offer for a (product, placement, field), each checked."""

    def __init__(self, channels: check.Channels, pages: dict[str, dict], candidates: list[dict], *, category: str, day: str,
                 vertical: str | None = None):
        self.channels, self.pages, self.candidates, self.category, self.day = channels, pages, candidates, category, day
        self.given = vertical

    def vertical(self, item: str) -> str | None:
        """The product's category: what the shop's own data names, else what the person gave."""
        return verticals.resolve((self.pages.get(item) or {}).get("category")) or self.given

    def _row(self, direction, item, placement, field, text, source, *, market, within, written=None, category=None) -> dict:
        vertical = self.vertical(item)
        # the banned-word category: the ask's own (adcopy.request/1 asks[].category), else --category, else the product's
        law = category or (verticals.law_category(vertical) if self.category == rules.ANY else self.category)
        got = check.check(text, self.channels.limits.get((placement, field)), category=law, market=market, within=within)
        findings, angle = got["findings"], None
        if direction == WRITTEN:
            angle = formulas.current(written["formula"], written["facts"])[0]
            findings = formulas.hold(findings, written, self.pages.get(item), self.day, vertical) + [{"check": "propose_approval", "severity": "warn",
                                    "message": "a text the Agent wrote; a person approves the wording before it is used"}]
        else:                                                       # the shop's own words back themselves: only never stops them
            findings = findings + [f for f in verticals.claims(text, vertical, [text]) if f["severity"] == "block"]
        return {"id": base_id(direction, item, placement, field, text), "ad": f"shop:{item}", "item": item, "placement": placement,
                "field": field, "text": text, "length": got["length"], "status": check.status(findings), "direction": direction,
                **({"angle": angle} if angle else {}), "source": source, "findings": findings}

    def written(self, item, placement, field, *, avoid=frozenset(), **how) -> list[dict]:
        return [self._row(WRITTEN, item, placement, field, c["text"],
                          {k: v for k, v in (("by", c["author"]), ("note", c["note"]), ("facts", formulas.current(c["formula"], c["facts"])[1]),
                                             ("until", formulas.until(c))) if v},
                          written=c, **how)
                for c in self.candidates
                if c["item"] == item and c["field"] == field and c["placement"] in ("", placement) and c["text"].strip() not in avoid]

    def _source(self, item: str, field: str) -> tuple[str, dict] | None:
        page, key = self.pages.get(item), SHOP_FIELD.get(field)
        if page is None or key is None:
            return None
        text = wording.unmarked(page[key]) if key == "description" else page[key].strip()
        return (text, {"field": key, "url": page["url"], "read_on": page["read_on"]}) if text else None

    def _best(self, direction, item, placement, field, text, source, *, avoid=frozenset(), **how) -> dict | None:
        """The longest cut of `text` that fits and is clean, else the longest that is not blocked, else the longest (blocked);
        never one of the texts in `avoid`."""
        if field == "headline":                                   # a title is not cut: as written, or nothing
            tried = [text]
        else:
            most = (self.channels.limits.get((placement, field)) or {}).get("max_chars")
            rule = (self.channels.limits.get((placement, field)) or {}).get("count_rule")
            cuts = wording.prefixes(text)
            tried = [c for c in reversed(cuts) if most is None or check.length(c, rule) <= most] or cuts[:1]
        rows = [self._row(direction, item, placement, field, c, source, **how) for c in tried if c.strip() not in avoid]
        for wanted in ("clean", "to_decide"):
            for row in rows:
                if row["status"] == wanted:
                    return row
        return rows[0] if rows else None

    def shop(self, item, placement, field, **how) -> list[dict]:
        found = self._source(item, field)
        row = found and self._best(SHOP, item, placement, field, found[0], found[1], **how)
        return [row] if row else []

    def rewritten(self, item, placement, field, **how) -> list[dict]:
        found = self._source(item, field)
        if not found:
            return []
        text, cut = wording.rewrite(found[0], title=field == "headline")
        if not text or not cut:
            return []
        row = self._best(REWRITTEN, item, placement, field, text, {**found[1], "cut": cut}, **how)
        return [row] if row else []


def families(batches: list[dict]) -> dict[str, list[str]]:
    """{family: products} of every ready creative that is not already running somewhere."""
    out: dict[str, set[str]] = {}
    for doc in batches:
        for c in doc.get("creatives") or []:
            items = [c["product"]] if c.get("product") else (c.get("item") or [])
            if c.get("status") == "ready" and not c.get("live") and items:
                out.setdefault(c["family"], set()).update(items)
    return {f: sorted(v) for f, v in sorted(out.items())}


def ran(results: list[dict]) -> set[str]:
    return {row["creative_code"] for doc in results for row in doc["rows"]}


def tied(row: dict, family: str) -> dict:
    return {**row, "id": f"{family}:{row['id']}", "ad": family, "base_id": row["id"]}


def build(store, *, category: str, market_word: str | None, channels: list[str] | None, produced_at: str, day: str, cta: str | None,
          vertical: str | None = None) -> dict:
    """{document, answers, unanswered, refused, warnings, categories}."""
    declared = check.Channels(store.newest(contracts.CHANNELS))
    placements = declared.placements(channels)
    pages, candidates = store.pages(), store.candidates()
    texts = Texts(declared, pages, candidates, category=category, day=day, vertical=vertical)
    requests = store.newest(contracts.REQUEST)
    batches = store.newest(contracts.BATCH)
    shown = families(batches)
    already = ran(store.newest(contracts.RESULTS))
    if market_word is None:
        named = {r["market"] for r in requests if r.get("market")}
        market_word = named.pop() if len(named) == 1 else None
    market = rules.market_of(market_word)

    out: dict[str, dict] = {}
    answers, unanswered, refused = [], [], []
    last_pull = max((p["read_on"] for p in pages.values()), default=None)     # the day of the newest pull; None: never pulled
    written_for = {c["item"] for c in candidates}
    asked_categories: set[str] = set()                       # the categories the asks named themselves
    held: dict[tuple[str, str], tuple[set, tuple]] = {}      # (ad, placement) -> (texts to avoid, phrases blocked)

    def refuse(row):
        entry = {"ad": row["ad"], "item": row["item"], "placement": row["placement"], "field": row["field"], "id": row["id"],
                 "checks": sorted({f["check"] for f in row["findings"] if f["severity"] == "block"}),
                 "why": [f["message"] for f in row["findings"] if f["severity"] == "block"]}
        if entry not in refused:
            refused.append(entry)

    for request in requests:
        accept = request.get("accept") or ["clean"]
        for ask in request["asks"]:
            ad, placement = ask["ad"], declared.placement.get(ask["channel"])
            items = ask["item"] or shown.get(ad, [])
            lang = ask.get("lang") or request.get("lang")
            avoid = {a["text"].strip() for a in ask.get("avoid") or []}
            within = tuple(ask.get("within") or [])
            how = {"market": rules.market_of(request.get("market")) or market, "within": within, "avoid": frozenset(avoid)}
            gap = "channel_unknown" if placement is None else "ad_unknown" if not items else None
            if ask.get("category"):                           # the ask's own category; one this pack does not know fails that ask only
                try:
                    how["category"] = rules.category_of(ask["category"])
                    asked_categories.add(how["category"])
                except Refused:
                    gap = gap or "category_unknown"
            if gap:
                unanswered += [{"ad": ad, "field": f, "reason": gap} for f in ask["fields"]]
                continue
            old = held.get((ad, placement), (set(), ()))
            held[(ad, placement)] = (old[0] | avoid, tuple(dict.fromkeys(old[1] + within)))
            for item in items:
                for field in ask["fields"]:
                    got = None
                    for source in (texts.written, texts.shop, texts.rewritten):
                        for row in source(item, placement, field, **how):
                            row = tied(row, ad)
                            if row["status"] == "blocked":
                                refuse(row)
                            elif (row["status"] in accept
                                  and (not lang or (wording.lang_of(row["text"]) == "zh") == lang.lower().startswith("zh"))):
                                got = row
                                break
                        if got:
                            break
                    if got:
                        out.setdefault(got["id"], got)
                        answers.append({"ad": ad, "item": item, "field": field, "id": got["id"], "direction": got["direction"]})
                    else:
                        if item in pages or item in written_for:
                            unanswered.append({"ad": ad, "item": item, "field": field, "reason": "no_accepted_text"})
                        else:                                 # the shop text has not seen this product: pull again, do not write
                            unanswered.append({"ad": ad, "item": item, "field": field, "reason": "item_not_in_last_pull",
                                               "last_pull": last_pull})

    by_item: dict[str, list[str]] = {}
    for family, items in shown.items():
        if family not in already:
            for item in items:
                by_item.setdefault(item, []).append(family)
    unplaced = []                                             # products no ready family shows: no text tied to them
    for item in sorted(set(pages) | {c["item"] for c in candidates}):
        ads = by_item.get(item, []) if batches else [None]
        if not ads:
            unplaced.append(item)
            continue
        for placement in placements:
            fields = [*SHOP_FIELD, *sorted({c["field"] for c in candidates if c["item"] == item} - set(SHOP_FIELD))]
            for field in fields:
                if field in SHOP_FIELD and (placement, field) not in declared.limits:
                    continue
                for family in ads:
                    avoid, within = held.get((family, placement), (set(), ()))
                    how = {"market": market, "within": within, "avoid": frozenset(avoid)}
                    for row in texts.written(item, placement, field, **how) + texts.shop(item, placement, field, **how):
                        row = tied(row, family) if family else row
                        if row["status"] == "blocked":
                            refuse(row)
                        else:
                            out.setdefault(row["id"], row)

    warnings = []
    if market and not any(market in r["market"] for r in rules.banned_terms()):
        warnings.append({"code": "no_banned_rows_for_market", "params": {"market": market}})
    categories = {item: texts.vertical(item) for item in sorted(set(pages) | {c["item"] for c in candidates})}
    unknown = [item for item, found in categories.items() if found is None]
    if unknown:                                               # only the angles common to every category were opened for these
        warnings.append({"code": "category_profile_not_given", "params": {"items": unknown}})
    if category == rules.ANY and not any(categories.values()) and not asked_categories:
        warnings.append({"code": "category_not_given", "params": {}})
    if not pages:
        warnings.append({"code": "no_shop_text", "params": {}})
    if not batches:
        warnings.append({"code": "no_handoff_batch", "params": {}})
    if unplaced:
        warnings.append({"code": "items_without_family", "params": {"items": unplaced}})
    document = {"producer": contracts.PACK, "produced_at": produced_at, "proposals": [out[k] for k in sorted(out)],
                "defaults": {"cta": {"value": cta or default_cta(), "kind": "cta", "basis": "the default until the role names its own"}}}
    if market_word:
        document["market"] = market_word
    return {"document": document, "answers": answers, "unanswered": unanswered, "refused": refused, "warnings": warnings,
            "categories": categories}
