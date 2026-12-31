#!/usr/bin/env python3
"""contract_rules.py — the x-rules of a contract that JSON Schema keywords cannot say, as code (protocol 12.2).

    python3 contract_rules.py <contract id> DOCUMENT [--read]     e.g. shelf.delivery/1 note.json

Exit 0: no problem; 1: problems, one a line. The document is checked against these rules only, not against its schema
(contract_check validates the shape). A writer's check by default: a retired word is a problem. `--read` takes a retired word
as the words that replaced it, which is what a reader does.

The words come from vocab/ beside this folder (scene-words, creative-attrs); nothing here keeps a second copy of them. The rules
are those of the contracts a role step uses: a contract with none is not listed. A pack
calls `problems(cid, document)` in its own tests on what it writes. Stdlib only.
"""

from __future__ import annotations

import argparse
import datetime
import functools
import hashlib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
VOCAB = ROOT / "vocab"
SCENE_ATTRS = ("person", "product_focus", "shot", "setting", "framing")   # creative attributes whose words are a scene field's
OWN_ATTRS = ("content_kind", "voice", "talent", "person_style", "motion", "head", "view", "ground", "packaging",
             "text_position", "text_backing", "text_tone")
REF_ATTRS = {"audience_lens": re.compile(r"^lens\.[a-z0-9_]+$"), "gaze": re.compile(r"^gaze\.[a-z0-9_]+$")}
MANY = {"gaze"}                                                 # a list of ids; [] says the check ran and found none
VERDICTS = ("a_ahead", "b_ahead", "level", "untested")


class Words:
    """One vocabulary as {collection: {notation: concept}}."""

    def __init__(self, name: str, vocab: pathlib.Path = VOCAB):
        doc = json.loads((vocab / f"{name}.jsonld").read_text(encoding="utf-8"))
        concepts = {c["id"]: c for c in doc["hasTopConcept"]}
        self.concepts = concepts
        self.fields = {col["id"].split("#")[1]: {concepts[m]["notation"]: concepts[m] for m in col["member"]}
                       for col in doc.get("included", [])}

    def replacement(self, concept: dict) -> dict[str, str]:
        """{attribute: word} that says what a retired word said."""
        return {to.split("#")[1].split(".")[0]: self.concepts[to]["notation"] for to in concept["isReplacedBy"]}


class Rules:
    def __init__(self, vocab: pathlib.Path = VOCAB, read: bool = False):
        self.vocab, self.read = vocab, read

    # loaded when first asked: a capability's copy holds only the vocabularies its own contracts point to
    @functools.cached_property
    def scene_words(self) -> Words:
        return Words("scene-words", self.vocab)

    @functools.cached_property
    def attr_words(self) -> Words:
        return Words("creative-attrs", self.vocab)

    # ---- scene

    def scene(self, scene: object, where: str) -> list[str]:
        if scene is None:
            return []
        if not isinstance(scene, dict):
            return [f"{where}: a scene is an object of field to word"]
        out = []
        for field, word in scene.items():
            table = self.scene_words.fields.get(field)
            if table is None:
                out.append(f"{where}.{field}: not a scene field")
            elif not isinstance(word, str) or word not in table:
                out.append(f"{where}.{field}: {word!r} is not a word of the scene field {field}")
        return out

    # ---- creative attributes

    def words_of(self, attr: str) -> dict | None:
        if attr in SCENE_ATTRS:
            return self.scene_words.fields[attr]
        if attr in OWN_ATTRS:
            return self.attr_words.fields[attr]
        return None

    def attrs(self, block: object, where: str, *, verbatim: bool = False) -> list[str]:
        """A writer's problems with one attrs block; with read=True a retired word is taken as what replaced it. verbatim: the
        block is of a replica the client ordered shot for shot, whose lines and sound are the source's own."""
        if block is None:
            return []
        if not isinstance(block, dict):
            return [f"{where}: attrs is an object of attribute to word"]
        out, said, upgraded = [], {}, {}
        for attr, value in block.items():
            at = f"{where}.{attr}"
            if attr in REF_ATTRS:
                values = value if attr in MANY else [value]
                if not isinstance(values, list):
                    out.append(f"{at}: a list of ids")
                    continue
                for v in values:
                    if not isinstance(v, str) or not (REF_ATTRS[attr].match(v) or (v == "none" and attr not in MANY)):
                        out.append(f"{at}: {v!r} is not {attr.split('_')[-1]}.<id>" + ("" if attr in MANY else " or none"))
                continue
            table = self.words_of(attr)
            if table is None:
                out.append(f"{at}: not a creative attribute")
                continue
            concept = table.get(value) if isinstance(value, str) else None
            if concept is None:
                out.append(f"{at}: {value!r} is not a word of {attr} (a value nobody set is left out, never null)")
            elif concept.get("deprecated"):
                to = self.attr_words.replacement(concept)
                if self.read:
                    upgraded.update(to)
                else:
                    out.append(f"{at}: {value} is retired: write " + ", ".join(f"{a}: {w}" for a, w in to.items()))
            else:
                said[attr] = value
        said = {**upgraded, **said}                              # what the document states itself wins over an upgraded word
        if said.get("talent") == "ai_person" and not verbatim:
            for attr in ("content_kind", "packaging"):
                word = self.attr_words.fields[attr].get(said.get(attr), {})
                if word.get("says") in ("opinion", "result"):
                    out.append(f"{where}: talent ai_person with {attr} {said[attr]}, which states "
                               f"{'an opinion' if word['says'] == 'opinion' else 'a result'}: a generated person gives none")
            if "voice" in said and said["voice"] != "brand":
                out.append(f"{where}: talent ai_person with voice {said['voice']}: a generated person is in the brand's own content")
        return out

    def comparison(self, entry: object, where: str) -> list[str]:
        """One per-attribute result of creative.learnings/1 (top-level attrs). A retired word is taken as written: a result from
        before it was retired still reads."""
        if not isinstance(entry, dict) or any(not isinstance(entry.get(k), str) for k in ("attr", "a", "b")):
            return [f"{where}: a comparison names attr, a and b, each a word"]
        attr, a, b = entry["attr"], entry["a"], entry["b"]
        table = self.words_of(attr)
        if table is None and attr not in REF_ATTRS:
            return [f"{where}: {attr!r} is not a creative attribute"]
        out = []
        for word in (a, b):
            ok = word in table if table is not None else (word == "none" or bool(REF_ATTRS[attr].match(word)))
            if not ok:
                out.append(f"{where}: {word!r} is not a word of {attr}")
        if attr == "content_kind" and "other" in (a, b):
            out.append(f"{where}: content_kind other holds unlike things and is never a side of a comparison")
        if a == b:
            out.append(f"{where}: a and b are both {a}")
        if "verdict" in entry and entry["verdict"] not in VERDICTS:
            out.append(f"{where}: verdict {entry['verdict']!r} is not one of {', '.join(VERDICTS)}")
        return out

    def conflicts(self, note: dict, where: str) -> list[str]:
        """Where a delivery note says one thing in lens_id or gaze_flags and another in attrs."""
        block = note.get("attrs")
        if not isinstance(block, dict):
            return []
        out = []
        if "lens_id" in note and "audience_lens" in block and note["lens_id"] != block["audience_lens"]:
            out.append(f"{where}: lens_id says {note['lens_id']} and attrs.audience_lens says {block['audience_lens']}")
        flags, gaze = note.get("gaze_flags"), block.get("gaze")
        if isinstance(flags, list) and isinstance(gaze, list) and sorted(map(str, flags)) != sorted(map(str, gaze)):
            out.append(f"{where}: gaze_flags and attrs.gaze name different cues")
        return out


# ---------------------------------------------------------------- per contract

def _list(node: object, key: str) -> list:
    value = node.get(key) if isinstance(node, dict) else None
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _originals(r: Rules, doc: dict) -> list[str]:
    out = []
    for i, item in enumerate(_list(doc, "items")):
        for key in ("originals", "clips", "audio"):
            for j, o in enumerate(_list(item, key)):
                at = f"items[{i}].{key}[{j}]"
                out += r.scene(o.get("scene"), f"{at}.scene")
                out += r.attrs({k: o[k] for k in ("voice", "content_kind") if k in o}, at)
    return out


def _scenes(r: Rules, doc: dict) -> list[str]:
    return [p for i, s in enumerate(_list(doc, "scenes")) for p in r.scene(s.get("scene"), f"scenes[{i}].scene")]


def _image_recipe(r: Rules, doc: dict) -> list[str]:
    out = []
    for i, form in enumerate(_list(doc, "forms")):
        out += r.scene(form.get("scene"), f"forms[{i}].scene") + r.attrs(form.get("attrs"), f"forms[{i}].attrs")
    return out


def _delivery(r: Rules, doc: dict) -> list[str]:
    return r.attrs(doc.get("attrs"), "attrs", verbatim=bool(doc.get("verbatim_of"))) + r.conflicts(doc, "attrs")


def _batch(r: Rules, doc: dict) -> list[str]:
    return [p for i, c in enumerate(_list(doc, "creatives"))
            for p in r.attrs(c.get("attrs"), f"creatives[{i}].attrs", verbatim=bool(c.get("verbatim_of")))]


def _learnings(r: Rules, doc: dict) -> list[str]:
    out = []
    for i, c in enumerate(_list(doc, "creatives")):
        tags = c.get("tags")
        out += r.attrs(tags.get("attrs") if isinstance(tags, dict) else None, f"creatives[{i}].tags.attrs",
                       verbatim=bool(c.get("verbatim_of")))
    for i, entry in enumerate(_list(doc, "attrs")):
        out += r.comparison(entry, f"attrs[{i}]")
    return out


# ---------------------------------------------------------------- the cross-field rules of the contracts a role step uses

CLEAN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,59}")       # handoff.batch/1 `family`: it travels as utm_content


def _twice(values: list) -> list:
    return sorted({v for v in values if v is not None and values.count(v) > 1}, key=str)


def _files(files: list, where: str) -> list[str]:
    """A video says its length; cover_sha256 is on a video only and names an image of the same creative."""
    images = {f.get("sha256") for f in files if f.get("kind") == "image"}
    out = []
    for i, f in enumerate(files):
        if f.get("kind") == "video" and "duration_s" not in f:
            out.append(f"{where}[{i}]: a video without its duration_s")
        if "cover_sha256" in f:
            if f.get("kind") != "video":
                out.append(f"{where}[{i}]: cover_sha256 on a file that is not a video")
            elif f["cover_sha256"] not in images:
                out.append(f"{where}[{i}]: cover_sha256 names no image of the same creative")
    return out


def _delivery_note(doc: dict) -> list[str]:
    out = _files(_list(doc, "files"), "files")
    if "creative" not in doc and (doc.get("not_made") or doc.get("stop")):
        if "files" in doc or "sources" in doc:
            out.append("creative: a note without one says only what will not come or what must stop: it names no files and no sources")
    elif doc.get("maker") != "person" and not doc.get("sources") and doc.get("no_shelf_source") is not True:
        out.append("sources: every maker but `person` declares at least one source, or says no_shelf_source")
    if doc.get("no_shelf_source") and doc.get("sources"):
        out.append("no_shelf_source: written instead of sources, not beside them")
    if doc.get("verbatim_of") and not doc.get("request_id"):
        out.append("verbatim_of: only with the request_id of the client's order")
    if "replaces" in doc and ("creative" not in doc or doc["replaces"] == doc.get("creative")):
        out.append("replaces: names another, older creative, on the note of a creative")
    if doc.get("not_made") and not (doc.get("request_id") or doc.get("batch_id")):
        out.append("not_made: only with the request_id or batch_id it speaks for")
    if "spend" in doc and not doc.get("order_batch"):
        out.append("spend: only with the order_batch it speaks for")
    out += [f"spend: grant {g} twice" for g in _twice([x.get("grant") for x in _words_of(doc, "spend", "grant")])]
    if doc.get("placeholders") and "creative" not in doc:
        out.append("placeholders: only on the note of a creative")
    if any(s.get("creative") == doc.get("creative") for s in _list(doc, "stop") if isinstance(s, dict)) and "creative" in doc:
        out.append("stop: names older creatives, never the one this note delivers")
    return out


def _posts_library(doc: dict) -> list[str]:
    """An account that posted nothing was read, so it is not among the unread ones, and the read says since when."""
    out = []
    for i, c in enumerate(_list(doc, "coverage")):
        silent = _strings(c, "accounts_without_posts")
        if silent and "posted_since" not in c:
            out.append(f"coverage[{i}]: accounts_without_posts comes with posted_since")
        unread = [x.get("account") for x in _list(c, "unread_accounts")]
        out += [f"coverage[{i}]: {a} is both read (accounts_without_posts) and unread" for a in silent if a in unread]
    return out


def _motion_cards(doc: dict) -> list[str]:
    """A card once; it proves what the list names; usable is what its status says."""
    cards, known = _words_of(doc, "cards", "id", "status"), _dict(doc, "proves")
    out = [f"cards: {i} twice" for i in _twice([c.get("id") for c in cards])]
    for c in cards:
        out += [f"card {c.get('id')}: proves {p!r}, which is not in proves" for p in _strings(c, "proves") if p not in known]
        if c.get("usable") is not (c.get("status") in ("tested", "tested_limited")):
            out.append(f"card {c.get('id')}: usable is true for tested and tested_limited, and only for them")
    return out


def _batch_families(doc: dict) -> list[str]:
    out = []
    creatives = _list(doc, "creatives")
    for i, c in enumerate(creatives):
        family = c.get("family")
        if not isinstance(family, str) or not CLEAN_ID.fullmatch(family):
            out.append(f"creatives[{i}].family: {family!r} is not one clean token (letter or digit first, then letters, digits, "
                       "dot, dash, underscore, at most 60)")
        out += _files(_list(c, "files"), f"creatives[{i}].files")
    return out + [f"creatives: family {f} twice" for f in _twice([c.get("family") for c in creatives])]


def _originals_items(doc: dict) -> list[str]:
    items = {i.get("item"): i for i in _list(doc, "items")}
    out = [f"items: item {x} twice" for x in _twice([i.get("item") for i in _list(doc, "items")])]
    for name, item in items.items():
        for p in item.get("products", []):
            if p not in items:
                out.append(f"items[{name}].products: {p} is no item of this document")
            elif "products" in items[p]:
                out.append(f"items[{name}].products: {p} is itself a group")
    return out


def _demand(doc: dict) -> list[str]:
    requests = _list(doc, "requests")
    out = [f"requests: request_id {x} twice" for x in _twice([r.get("request_id") for r in requests])]
    for i, r in enumerate(requests):
        places = [b.get("place") for b in _list(r, "basis")]
        if places != sorted(places) or _twice(places):
            out.append(f"requests[{i}].basis: ordered by place, each place once")
    return out


def _catalog(doc: dict) -> list[str]:
    rows = _list(doc, "products")
    out = [f"products: sku {sku} twice in market {market}" for sku, market in _twice([(p.get("sku"), p.get("market")) for p in rows])]
    styles: dict = {}
    for p in rows:
        if "group" in p:
            styles.setdefault(p["group"], set()).add(p.get("style"))
    out += [f"products[{i}]: unit_cost: what the goods cost the shop is never here, it is shop.costs/1"
            for i, p in enumerate(rows) if "unit_cost" in p]
    return out + [f"products: listing {g} carries more than one style" for g, s in sorted(styles.items()) if len(s) > 1]


def _costs(doc: dict) -> list[str]:
    rows = _list(doc, "costs")
    return [f"costs: sku {sku} twice in market {market}" for sku, market in _twice([(c.get("sku"), c.get("market")) for c in rows])]


def _briefs(r: Rules, doc: dict) -> list[str]:
    out = [f"briefs: brief_id {x} twice" for x in _twice([b.get("brief_id") for b in _list(doc, "briefs")])]
    packaging = r.attr_words.fields["packaging"]
    for b in _list(doc, "briefs"):
        look = b.get("look") if isinstance(b.get("look"), dict) else {}
        if (look.get("ground") == "plain") != ("ground_colour" in look):
            out.append(f"brief {b.get('brief_id')}: look.ground_colour goes with ground plain, and only with it")
        says = packaging.get(look.get("packaging"), {}).get("says") if isinstance(look.get("packaging"), str) else None
        if says in ("opinion", "quote", "figure") and not isinstance(b.get("words"), dict):
            out.append(f"brief {b.get('brief_id')}: look.packaging {look['packaging']} states {'an opinion' if says == 'opinion' else 'a quote' if says == 'quote' else 'a figure'}, "
                       "so the brief carries `words`, the client's confirmed ones; without them the picture has none to show")
        idea = _dict(b, "client_idea")
        if idea and not idea.get("words") and not idea.get("pictures"):
            out.append(f"brief {b.get('brief_id')}: client_idea has neither the client's words nor a picture, so the maker learns nothing from it")
        out += [f"brief {b.get('brief_id')}: words.parts{x}" for x in _word_parts(_list(_dict(b, "words"), "parts"))]
    return out


def _word_parts(parts: list[dict]) -> list[str]:
    kinds, out = [p.get("kind") for p in parts], []
    for i, p in enumerate(parts):
        for key, kind, asks in (("whose", "number", "says whose figure it is"), ("product", "item", "says which product it stands on")):
            if p.get("kind") == kind and key not in p:
                out.append(f"[{i}]: {'an' if kind == 'item' else 'a'} {kind} {asks} (`{key}`)")
            elif p.get("kind") != kind and key in p:
                out.append(f"[{i}]: {key} goes with kind {kind}, and only with it")
    out += [f": one {k} at most on a picture" for k in ("number", "tag") if kinds.count(k) > 1]
    if any(p.get("whose") == "third_party" for p in parts) and "source" not in kinds:
        out.append(": a number that is a third party's needs a part of kind source")
    return out


def _recipe_library(doc: dict) -> list[str]:
    return [f"recipes: recipe_id {x} twice" for x in _twice([r.get("recipe_id") for r in _list(doc, "recipes")])]


def _console(doc: dict) -> list[str]:
    cards = _list(doc, "cards")
    out = [f"cards: card {i} twice" for i in _twice([c.get("id") for c in cards])]
    if cards and cards[0].get("id") != "0.0":
        out.append("cards: the first card is the stopped-today card, id 0.0")
    for n, c in enumerate(cards):
        if c.get("state") == "none" and not c.get("missing"):
            out.append(f"cards: card {c.get('id')} is in state none and names nothing in missing")
        if n and "stopped" in c:
            out.append(f"cards: card {c.get('id')} has stopped: only the first card lists the stopped ads")
    return out


def _remake(doc: dict) -> list[str]:
    out: list[str] = []
    layers = _list(doc, "layers")
    names = [r.get("layer") for r in layers]
    out += [f"layer {n} is listed twice" for n in _twice(names)]
    for r in layers:
        at = f"layer {r.get('layer')}"
        if r.get("status") == "guess" and ("confirmed_by" in r or "confirmed_at" in r):
            out.append(f"{at}: a guess carries who answered it")
        if r.get("status") != "guess" and not ("confirmed_by" in r and "confirmed_at" in r):
            out.append(f"{at}: {r.get('status')} without confirmed_by and confirmed_at")
        if r.get("carries_value") != "unknown" and not r.get("evidence"):
            out.append(f"{at}: carries_value {r.get('carries_value')} rests on no evidence")
        for e in _list(r, "evidence"):
            if ("n" in e) != ("of" in e):
                out.append(f"{at}: {e.get('kind')} has one of n and of without the other")
            elif "n" in e and e["n"] > e["of"]:
                out.append(f"{at}: {e.get('kind')} has n above of")
    shots = _list(doc, "shots")
    out += [f"shots: n {x} twice" for x in _twice([x.get("n") for x in shots])]
    out += [f"shot {x.get('n')}: it ends before it starts" for x in shots if x.get("end_s", 0) <= x.get("start_s", 0)]
    if "cuts_s" in doc and not any(o.get("kind") == "verbatim" for o in _list(doc, "options")):
        out.append("cuts_s is in a verbatim brief only")
    ref, fit, proof = doc.get("reference") or {}, doc.get("fit") or {}, doc.get("proof") or {}
    if ref.get("kind") != "paid" and ({"run_days", "variants"} & set(ref)):
        out.append("run_days or variants on a reference that is not paid")
    if ("account_median_views" in ref) != ("median_of" in ref):
        out.append("account_median_views and median_of come together")
    same = fit.get("product_job") == fit.get("reference_job")
    if fit.get("can_do") == "yes" and not same:
        out.append("fit says the product can do the job, but product_job differs from reference_job")
    if fit.get("can_do") != "yes" and same:
        out.append(f"fit.can_do {fit.get('can_do')}: product_job names the job the product can do, not the reference's")
    options = _list(doc, "options")
    ids = [o.get("id") for o in options]
    verbatim = [o for o in options if o.get("kind") == "verbatim"]
    if options and options[0].get("kind") not in ("replica", "verbatim"):
        out.append("the first option is not the replica")
    if verbatim and len(options) > 1:
        out.append("a verbatim option stands alone: the client ordered it shot for shot")
    for o in options:
        if o.get("kind") == "verbatim" and not o.get("request_id"):
            out.append(f"option {o.get('id')}: verbatim without the client's order (request_id)")
        elif o.get("kind") != "verbatim" and "request_id" in o:
            out.append(f"option {o.get('id')}: request_id is on a verbatim option only")
        if o.get("kind") == "verbatim" and "changes" in o:
            out.append(f"option {o.get('id')}: a verbatim remake changes no layer")
    if len(options) > 1 and options[1].get("kind") != "variant":
        out.append("the second option is not a variant")
    for o in options:
        if o.get("kind") == "replica" and "changes" in o:
            out.append(f"option {o.get('id')}: a replica changes no layer")
        if o.get("kind") == "variant" and o.get("changes") not in names:
            out.append(f"option {o.get('id')}: a variant changes one layer of the list, not {o.get('changes')}")
    if _twice(ids):
        out.append("two options share an id")
    if sum(1 for o in options if o.get("recommended")) != 1:
        out.append("not exactly one option is recommended")
    if "chosen" in doc and (doc["chosen"] or {}).get("option") not in ids:
        out.append("chosen names an option the brief does not offer")
    if proof.get("state") == "stand_in" and proof.get("speaks_review") and not verbatim:
        out.append("an AI stand-in speaks a review or an endorsement")
    if proof.get("state") == "real" and "release" not in proof:
        out.append("a real customer in the proof part without where the release is kept")
    if proof.get("state") != "real" and "release" in proof:
        out.append(f"a release on a proof part that is {proof.get('state')}")
    return out


def _sentences(doc: dict) -> list[str]:
    rows = _list(doc, "sentences")
    out = [f"sentences: id {x} twice" for x in _twice([r.get("id") for r in rows])]
    for i, r in enumerate(rows):
        if isinstance(r.get("start_s"), (int, float)) and isinstance(r.get("end_s"), (int, float)) and r["end_s"] <= r["start_s"]:
            out.append(f"sentences[{i}]: ends before it starts")
    starts = [r["start_s"] for r in rows if isinstance(r.get("start_s"), (int, float))]
    if starts != sorted(starts):
        out.append("sentences: not in the order they are said")
    return out


def _slots(doc: dict) -> list[str]:
    recipes = _list(doc, "recipes")
    out = [f"recipes: {x} twice" for x in _twice([r.get("recipe") for r in recipes])]
    for i, r in enumerate(recipes):
        beats = _list(r, "beats")
        out += [f"recipes[{i}].beats: beat {x} twice" for x in _twice([b.get("n") for b in beats])]
        for b in beats:
            for x in _twice([f"{n.get('kind')}.{n.get('value')}" for n in _list(b, "needs")]):
                out.append(f"recipes[{i}] beat {b.get('n')}: {x} twice")
    return out


def _breakdown(doc: dict) -> list[str]:
    pieces = _list(doc, "pieces")
    out = [f"pieces: {of} {x} twice" for of, x in _twice([(p.get("of"), p.get("piece_id")) for p in pieces])]
    for i, p in enumerate(pieces):
        parts = _list(p, "parts")
        if [x.get("n") for x in parts] != list(range(1, len(parts) + 1)):
            out.append(f"pieces[{i}].parts: not numbered from 1 in order")
        for x in parts:
            timed = [k for k in ("start_s", "end_s", "beat") if k in x]
            if p.get("format") == "video" and not {"start_s", "end_s"} <= set(timed):
                out.append(f"pieces[{i}] part {x.get('n')}: a shot without where it starts and ends")
            if p.get("format") != "video" and timed:
                out.append(f"pieces[{i}] part {x.get('n')}: {timed[0]} in a piece that is not one video")
            if isinstance(x.get("start_s"), (int, float)) and isinstance(x.get("end_s"), (int, float)) and x["end_s"] <= x["start_s"]:
                out.append(f"pieces[{i}] part {x.get('n')}: ends before it starts")
        for x in _list(p, "products"):
            out += [f"pieces[{i}].products: part {n} is not there" for n in x.get("parts", []) if n not in range(1, len(parts) + 1)]
    return out


def _shares(node: object, where: str) -> list[str]:
    if isinstance(node, dict):
        out = []
        if isinstance(node.get("n"), int) and isinstance(node.get("of"), int) and node["n"] > node["of"]:
            out.append(f"{where}: n {node['n']} above of {node['of']}")
        return out + [p for k, v in node.items() for p in _shares(v, f"{where}.{k}")]
    if isinstance(node, list):
        return [p for i, v in enumerate(node) for p in _shares(v, f"{where}[{i}]")]
    return []


def _recipe(doc: dict) -> list[str]:
    forms = _list(doc, "forms")
    return [f"forms: id {x} twice" for x in _twice([f.get("id") for f in forms])] + _shares(forms, "forms")


def _recipe_videos(doc: dict) -> list[str]:
    """recipe/2: a form's videos are named once each and counted right; one video sits in one form."""
    forms = _list(doc, "forms")
    out = [f"forms: video {x} twice" for x in _twice([v for f in forms for v in (f.get("videos_sha256") or [])])]
    for i, f in enumerate(forms):
        n, named = (f.get("evidence") or {}).get("videos"), len(f.get("videos_sha256") or [])
        if n != named:
            out.append(f"forms[{i}]: evidence.videos is {n}, videos_sha256 names {named}")
    return out


def _brochure(doc: dict) -> list[str]:
    return ["files: a current catalog lists at least one file"] if doc.get("status") == "current" and not _list(doc, "files") else []


def _results(doc: dict) -> list[str]:
    rows = _list(doc, "rows")
    out = [f"rows: nk {x} twice" for x in _twice([r.get("nk") for r in rows])]
    for i, r in enumerate(rows):
        if r.get("date_from", "") > r.get("date_to", ""):
            out.append(f"rows[{i}]: date_from {r.get('date_from')} is after date_to {r.get('date_to')}")
    return out


def _outcomes(doc: dict) -> list[str]:
    """A creative's outcome follows its units; a reason that explains a result is written for a result only."""
    out = []
    for i, c in enumerate(_list(doc, "creatives")):
        units = {u.get("outcome") for u in _list(c, "units")}
        if "outcome" in c and units:
            want = "won" if "won" in units and "lost" not in units else "lost" if "lost" in units and "won" not in units else "not_enough_data"
            if c["outcome"] != want:
                out.append(f"creatives[{i}]: outcome {c['outcome']}, its units say {want}")
        if c.get("outcome") == "not_enough_data":
            kinds = sorted({r.get("kind") for r in _list(c, "reasons")} & {"funnel", "audience", "placement"})
            if kinds:
                out.append(f"creatives[{i}]: a {', '.join(kinds)} reason on a creative with not enough data")
    return out


def _orders(doc: dict) -> list[str]:
    orders = _list(doc, "orders")
    out = [f"orders: batch {x} twice" for x in _twice([o.get("batch") for o in orders])]
    for i, o in enumerate(orders):
        if _twice(list(o.get("sources") or [])):
            out.append(f"orders[{i}].sources: one file twice")
        if o.get("creatives"):
            out += _creatives(o, f"orders[{i}]")
    return out


def _creatives(order: dict, where: str) -> list[str]:
    """creative.order/1 `creatives`: as many different ids as `count`, one version per channel, and no file the order does not list."""
    entries = _list(order, "creatives")
    out = [f"{where}.creatives: {i} twice for {c}" for i, c in _twice([(e.get("id"), e.get("channel")) for e in entries])]
    if len({e.get("id") for e in entries}) != order.get("count"):
        out.append(f"{where}.count: not the number of different creatives[].id")
    files = set(order.get("sources") or []) | {p.get("sha256") for p in _list(order, "portraits")}
    voices = {v.get("sha256") for v in _list(order, "voiceovers")}
    for j, e in enumerate(entries):
        if e.get("voiceover") and e["voiceover"] not in voices:
            out.append(f"{where}.creatives[{j}].voiceover: not one of `voiceovers`")
        out += [f"{where}.creatives[{j}].scenes[{k}].source: not one of `sources` or `portraits`"
                for k, scene in enumerate(_list(e, "scenes")) if scene.get("source") not in files]
        for k, scene in enumerate(_list(e, "scenes")):
            if scene.get("speaks") and not e.get("voiceover"):
                out.append(f"{where}.creatives[{j}].scenes[{k}].speaks: the creative names no `voiceover` to say")
            if scene.get("speaks") and "start_s" in scene:
                out.append(f"{where}.creatives[{j}].scenes[{k}].start_s: a speaking piece is made from a picture, which has no start")
            out += _generate(scene, f"{where}.creatives[{j}].scenes[{k}]", k, files, set(order.get("sources") or []))
            if scene.get("second") and scene["second"].get("source") not in files:
                out.append(f"{where}.creatives[{j}].scenes[{k}].second.source: not one of `sources` or `portraits`")
        ends = sum(s.get("seconds") or 0 for s in _list(e, "scenes")) + 0.001      # the seconds are sums of decimals
        for k, words in enumerate(_list(e, "callouts")):
            if not words.get("from_s", 0) < words.get("to_s", 0) <= ends:
                out.append(f"{where}.creatives[{j}].callouts[{k}]: from_s before to_s, and to_s inside the video")
        if e.get("cta") and not e["cta"].get("from_s", 0) < ends - 0.002:
            out.append(f"{where}.creatives[{j}].cta.from_s: not inside the video")
        if e.get("music") and e["music"].get("source") not in (order.get("sources") or []):
            out.append(f"{where}.creatives[{j}].music.source: not one of `sources`")
        out += [f"{where}.creatives[{j}].sounds[{k}].source: not one of `sources`"
                for k, snd in enumerate(_list(e, "sounds")) if snd.get("source") not in (order.get("sources") or [])]
    out += [f"{where}.ai_sources: {x} is not one of `sources`" for x in (order.get("ai_sources") or []) if x not in (order.get("sources") or [])]
    if _twice(list(order.get("ai_sources") or [])):
        out.append(f"{where}.ai_sources: one file twice")
    return out


def _generate(scene: dict, where: str, k: int, files: set, sources: set) -> list[str]:
    """creative.order/1 scenes[].generate: the pictures it names are the order's, a seam needs a piece before it, and a seam and a redo are not both."""
    gen = scene.get("generate")
    if not isinstance(gen, dict):
        return []
    out = []
    if "start_s" in scene:
        out.append(f"{where}.start_s: a generated piece has no start in a clip")
    if gen.get("last") and gen["last"] not in files:
        out.append(f"{where}.generate.last: not one of `sources` or `portraits`")
    if gen.get("last") and gen.get("media") != "first_last_frame":
        out.append(f"{where}.generate.last: only with `media` first_last_frame")
    if gen.get("media") == "first_last_frame" and not gen.get("last"):
        out.append(f"{where}.generate.media: first_last_frame names no `last`")
    if gen.get("pictures") and gen.get("media", "reference_image") != "reference_image":
        out.append(f"{where}.generate.pictures: only with `media` reference_image")
    out += [f"{where}.generate.pictures[{n}].source: not one of `sources` or `portraits`"
            for n, pic in enumerate(gen.get("pictures") or []) if pic.get("source") not in files]
    if gen.get("continues") and k == 0:
        out.append(f"{where}.generate.continues: the first piece has none before it")
    if gen.get("continues") and gen.get("redo"):
        out.append(f"{where}.generate: `continues` and `redo` are not written together")
    if isinstance(gen.get("redo"), dict) and gen["redo"].get("source") not in sources:
        out.append(f"{where}.generate.redo.source: not one of `sources`")
    shot = gen.get("shot") if isinstance(gen.get("shot"), dict) else {}
    seconds, last = scene.get("seconds") or 0, 0.0
    for n, step in enumerate(shot.get("steps") or []):
        if not step.get("from_s", 0) < step.get("to_s", 0) or step.get("from_s", 0) < last - 1e-9 or step.get("to_s", 0) > seconds + 1e-9:
            out.append(f"{where}.generate.shot.steps[{n}]: from_s before to_s, after the step before, and inside the piece's `seconds`")
        last = step.get("to_s", 0)
    return out


def _reuse_result(doc: dict) -> list[str]:
    """video.reuse_result/1: one row per film, and the totals, the share and the verdict follow from the rows."""
    films = _list(doc, "films")
    out = [f"films: {x} twice" for x in _twice([f.get("film") for f in films])]
    for i, f in enumerate(films):
        keys = list(f.get("reused") or [])
        if _twice(keys):
            out.append(f"films[{i}].reused: one shot twice")
        if len(keys) > f.get("shots", 0):
            out.append(f"films[{i}].reused: more than its shots")
    shots, reused = sum(f.get("shots", 0) for f in films), sum(len(f.get("reused") or []) for f in films)
    if doc.get("shots") != shots:
        out.append("shots: not the sum of films[].shots")
    if doc.get("reused") != reused:
        out.append("reused: not the number of films[].reused")
    share, cap = doc.get("share"), doc.get("shot_reuse_max_share")
    if shots and isinstance(share, (int, float)):
        if abs(share - reused / shots) > 1e-6:
            out.append("share: not reused over shots")
        if isinstance(cap, (int, float)) and doc.get("over") != (reused / shots > cap):
            out.append("over: not whether the share is above shot_reuse_max_share")
    return out


def _kb_writes(doc: dict) -> list[str]:
    """kb.writes/1: each op once, and a page named by its id is named by nothing else."""
    out = [f"ops: op {x} twice" for x in _twice([o.get("op") for o in _list(doc, "ops")])]
    for i, op in enumerate(_list(doc, "ops")):
        if "page_id" in op:
            out += [f"ops[{i}].page_id: not together with {k}" for k in ("path", "key", "title", "on_conflict") if k in op]
            if op.get("kind") != "page":
                out.append(f"ops[{i}].page_id: only on a page step")
    return out


def _kb_receipts(doc: dict) -> list[str]:
    return [f"results: op {x} twice" for x in _twice([o.get("op") for o in _list(doc, "results")])]


def _kb_changes(doc: dict) -> list[str]:
    out = [f"{key}: node {x} twice" for key in ("files", "pages") for x in _twice([n.get("node_id") for n in _list(doc, key)])]
    if doc.get("seq") != 1 and not _list(doc, "files") and not _list(doc, "pages"):
        out.append("files, pages: both empty: only the first document of a root (seq 1) may be; after it, no change, no document")
    return out


def _ads_library(doc: dict) -> list[str]:
    """A source_url that carries a query (the schema lets only Meta's ad-id one through) names the row's own ad."""
    out = []
    for i, ad in enumerate(_list(doc, "ads")):
        _, mark, named = str(ad.get("source_url", "")).partition("?id=")
        if mark and named != ad.get("ad_id"):
            out.append(f"ads[{i}].source_url: id={named} is not the row's ad_id {ad.get('ad_id')}")
        out += _run_days(ad, f"ads[{i}]")
    return out


def _competitors(doc: dict) -> list[str]:
    """A partner of the client is class adjacent: the readers' rule for a partner rests on it."""
    return [f"brands[{i}]: partner is true, so class must be adjacent (it is {b.get('class')})"
            for i, b in enumerate(_list(doc, "brands")) if isinstance(b, dict) and b.get("partner") is True and b.get("class") != "adjacent"]


def _run_days(ad: dict, where: str) -> list[str]:
    """run_days and run_days_as_of come together, only for an ad with a source_start, and the count is the days from one to the other, both included."""
    has, on = "run_days" in ad, "run_days_as_of" in ad
    if has != on:
        return [f"{where}: run_days and run_days_as_of are written together ({'run_days_as_of' if has else 'run_days'} is missing)"]
    if not has:
        return []
    start = ad.get("source_start")
    if not start:
        return [f"{where}: run_days needs source_start; an ad with no start day gets no run days"]
    try:
        n = (datetime.date.fromisoformat(on_ := ad["run_days_as_of"]) - datetime.date.fromisoformat(start)).days + 1
    except (ValueError, TypeError):
        return []
    return [] if n == ad["run_days"] else [f"{where}: run_days {ad['run_days']} does not fit source_start {start} to run_days_as_of {on_} ({n} days, both included)"]


def _ids_once(doc: dict) -> list[str]:
    return [f"orders: order {x} twice" for x in _twice([o.get("order") for o in _list(doc, "orders")])]


def _voice_orders(doc: dict) -> list[str]:
    """One of lines and sources carries the text; a fit that keeps to the lines' times needs them."""
    out = []
    for i, o in enumerate(_list(doc, "orders")):
        lines, sources = _list(o, "lines"), o.get("sources") or []
        if bool(lines) == bool(sources):
            out.append(f"orders[{i}]: the text is either lines or one SRT file in sources")
        elif len(sources) > 1:
            out.append(f"orders[{i}].sources: more than one file")
        if o.get("fit") in ("total", "lines"):
            for x in lines:
                if "start_ms" not in x or "end_ms" not in x or x["end_ms"] <= x["start_ms"]:
                    out.append(f"orders[{i}]: fit {o['fit']} needs start_ms before end_ms on line {x.get('id')}")
        out += [f"orders[{i}].lines: id {x} twice" for x in _twice([x.get("id") for x in lines])]
    return out


def _wb_forms(doc: dict) -> list[str]:
    """A form id once; a scene's shortest length is not above its longest (3 and 8 seconds when absent)."""
    forms = _list(doc, "forms")
    out = [f"forms: id {x} twice" for x in _twice([f.get("id") for f in forms])]
    for i, f in enumerate(forms):
        sc = f.get("scenes") if isinstance(f.get("scenes"), dict) else {}
        lo, hi = sc.get("min_s", 3), sc.get("max_s", 8)
        if isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and lo > hi:
            out.append(f"forms[{i}].scenes: min_s {lo} is above max_s {hi}")
    return out


def _site_changes(doc: dict) -> list[str]:
    """An id and a file once in the plan, the layout's files included; a change that leaves its file as it is is no change."""
    rows, layout = _words_of(doc, "changes", "id", "file"), _dict(doc, "layout")
    registry = _dict(layout, "registry")
    own = [x["file"] for x in [*_list(layout, "files"), registry] if isinstance(x.get("file"), str)]
    out = [f"changes: id {x} twice" for x in _twice([c.get("id") for c in rows])]
    out += [f"changes: file {x} twice" for x in _twice([c.get("file") for c in rows] + own)]
    if registry and registry.get("before") == registry.get("after"):
        out.append("layout.registry: it stays as it is")
    if layout.get("action") == "add" and not any(isinstance(c.get("after"), str) for c in rows):
        out.append("layout: a layout is added with the page it is for")
    for i, c in enumerate(rows):
        after = c.get("after")
        new = hashlib.sha256(after.encode("utf-8")).hexdigest() if isinstance(after, str) else c.get("after_sha256")
        if c.get("before") == new:
            out.append(f"changes[{i}]: {c.get('file')} stays as it is")
    return out


# site.content/1 and site.edits/1: the fields an object of an online store has, by its kind
_PAGE_FIELDS = {"title", "body_html", "seo_title", "seo_description"}
STORE_FIELDS = {"product": _PAGE_FIELDS, "collection": _PAGE_FIELDS, "page": _PAGE_FIELDS,
                "article": _PAGE_FIELDS | {"summary_html"}, "file": {"alt"}}


def _dict(node: dict, key: str) -> dict:
    return node[key] if isinstance(node.get(key), dict) else {}


def _strings(node: dict, key: str) -> list[str]:
    return [x for x in node[key] if isinstance(x, str)] if isinstance(node.get(key), list) else []


def _words_of(node: dict, key: str, *names: str) -> list[dict]:
    """The rows of a list, with a value of `names` that is no text as None: the schema refuses it, the rules only have to survive it."""
    return [{**x, **{n: None for n in names if n in x and not isinstance(x[n], str)}} for x in _list(node, key)]


def _site_content(doc: dict) -> list[str]:
    """An object once; each field its kind has is read or unread, never both and never left out; no item of a kind that was not read."""
    items, kinds = _words_of(doc, "items", "kind", "id"), _strings(doc, "kinds")
    out = [f"kinds: {k} is both read and unread" for k in kinds if k in _dict(doc, "unread")]
    out += [f"items: {k} {i} twice" for k, i in _twice([(x.get("kind"), x.get("id")) for x in items])]
    for i, x in enumerate(items):
        kind, read, unread = x.get("kind"), set(_dict(x, "fields")), set(_dict(x, "unread"))
        if kind not in kinds:
            out.append(f"items[{i}]: {kind} was not read (kinds)")
        has = STORE_FIELDS.get(kind, set())
        out += [f"items[{i}]: a {kind} has no {f}" for f in sorted((read | unread) - has)]
        out += [f"items[{i}]: {f} is both in fields and in unread" for f in sorted(read & unread)]
        out += [f"items[{i}]: {f} is in neither fields nor unread" for f in sorted(has - read - unread)]
    return out


def _site_edits(doc: dict) -> list[str]:
    """An id once, a field of an object once; a line changes something, keeps what it must, and names a field its kind has; what a plan
    created is taken away only by the plan that takes it back."""
    rows, undoes = _words_of(doc, "changes", "id", "action", "kind", "object", "field"), doc.get("undoes")
    out = [f"changes: id {x} twice" for x in _twice([c.get("id") for c in rows])]
    out += [f"changes: {f or 'the removal'} of {k} {o} twice" for k, o, f in
            _twice([(c.get("kind"), c.get("object"), c.get("field")) for c in rows if c.get("action") != "create"])]
    if undoes is not None and undoes == doc.get("plan_id"):
        out.append("undoes: the plan takes itself back")
    gone = {(c.get("kind"), c.get("object")) for c in rows if c.get("action") == "remove"}
    for i, c in enumerate(rows):
        action, kind, field, before, after = (c.get(k) for k in ("action", "kind", "field", "before", "after"))
        has = STORE_FIELDS.get(kind, set())
        if action == "remove" and undoes is None:
            out.append(f"changes[{i}]: remove is only in a plan with undoes")
        if action == "create":
            if undoes is not None:
                out.append(f"changes[{i}]: a plan that takes one back has no create")
            made = _dict(c, "after")
            if (kind == "article") != ("blog" in made):
                out.append(f"changes[{i}]: an article names its blog, a page has none")
            out += [f"changes[{i}]: a {kind} has no {f}" for f in sorted((set(made) & {"summary_html"}) - has)]
            if not str(made.get("title", "")).strip():
                out.append(f"changes[{i}]: an empty title")
        if action != "set":
            continue
        if field not in has:
            out.append(f"changes[{i}]: a {kind} has no {field}")
        if (kind, c.get("object")) in gone:
            out.append(f"changes[{i}]: its object is taken away in the same plan")
        if before == after:
            out.append(f"changes[{i}]: it stays as it is")
        if field == "title" and not str(after).strip():
            out.append(f"changes[{i}]: an empty title")
        out += [f"changes[{i}].keep: {w!r} is not in both before and after" for w in _strings(c, "keep")
                if w not in str(before) or w not in str(after)]
    return out


def _page_task(doc: dict) -> list[str]:
    """The version of a batch is its site.edits/1; a kind of page, pictures and specs come with a copy, each picture once."""
    out = []
    if doc.get("kind") == "batch" and "approved_sha256" in doc and doc["approved_sha256"] != _dict(doc, "edits").get("sha256"):
        out.append("approved_sha256: a batch is approved as the file it names (edits.sha256)")
    if doc.get("kind") not in ("new", "change"):
        out += [f"{k}: only with a copy (new, change)" for k in ("page_type", "images", "specs") if k in doc]
    files = [x.get("file") for x in _words_of(doc, "images", "file")]
    out += [f"images: {x} twice" for x in _twice(files)]
    named = set(re.findall(r"\b[0-9a-f]{64}\.[a-z]+\b", doc["body"])) if isinstance(doc.get("body"), str) else set()
    return out + [f"body: it names {x}, which is not in images" for x in sorted(named - set(files))]


def _page_result(doc: dict) -> list[str]:
    """The lines of a batch say what its result says."""
    if "lines" not in doc:
        return []
    lines, result = _words_of(doc, "lines", "id", "result"), doc.get("result")
    said = {x.get("result") for x in lines}
    out = [f"lines: id {x} twice" for x in _twice([x.get("id") for x in lines])]
    if result == "preview" and said - {"ready", "stale", "not_written"}:
        out.append("lines: a preview has only ready, stale and not_written: nothing is written yet")
    if result != "preview" and "ready" in said:
        out.append("lines: ready is a line of a preview")
    if result == "live" and said != {"live"}:
        out.append("lines: live means every line is live")
    if result == "partial" and ("live" not in said or said == {"live"}):
        out.append("lines: partial means some lines are live and some are not")
    if result == "returned" and "live" in said:
        out.append("lines: a batch with a live line is partial, not returned")
    return out


WHOLE_CAMPAIGN = ("set_budget", "pause_campaign", "enable_campaign")
SPEND_LESS = ("over_cap", "stock_short", "not_buyable", "loses_money", "no_orders")


def _ads_change(c: dict, where: str) -> list[str]:
    """One change of an advertising account, in amazon.changes/1 and amazon.advice/1: it changes something, and one to a campaign names no target."""
    out = [f"{where}: it stays as it is"] if c.get("before") == c.get("after") else []
    if c.get("kind") in WHOLE_CAMPAIGN and ("target_id" in c or "ad_group_id" in c):
        out.append(f"{where}: {c['kind']} is for the whole campaign, but names an ad group or a target")
    return out


def _amazon_changes(doc: dict) -> list[str]:
    """An id and an object once in the plan; the changes of a plan the role approved itself say by which line and rule."""
    rows = _list(doc, "changes")
    out = [f"changes: id {x} twice" for x in _twice([c.get("id") for c in rows])]
    basis, seen = doc.get("basis"), set()
    by = basis.get("kind") if isinstance(basis, dict) else None
    for i, c in enumerate(rows):
        kind = str(c.get("kind"))
        if kind.startswith("add_"):
            key = (kind, c.get("ad_group_id"), c.get("match"), str(c.get("text") or c.get("asin")).casefold())
        elif kind in WHOLE_CAMPAIGN:
            key = ("budget" if kind == "set_budget" else "state", c.get("campaign_id"))
        else:
            key = (kind, c.get("target_id"))
        if key in seen:
            out.append(f"changes[{i}]: its object is changed twice")
        seen.add(key)
        out += _ads_change(c, f"changes[{i}]")
        if ("line" in c) != (by is not None):
            out.append(f"changes[{i}]: " + ("a line of the list, but the plan has no basis" if by is None else "it does not say which line of the list it is"))
        if ("rule" in c) != (by == "rules"):
            out.append(f"changes[{i}]: " + ("it does not say by which rule" if by == "rules" else "a rule, but the plan is not approved by rules"))
    return out


META_MAKES = {"create_campaign": "campaign", "create_ad_set": "ad_set", "create_ad": "ad", "create_product_set": "product_set"}
META_IN = {"create_ad_set": "campaign", "create_ad": "ad_set"}
META_PART = {"set_daily_budget": "budget", "set_spend_cap": "cap", "pause": "switch", "enable": "switch", "edit_ad": "creative", "set_products": "products",
             "set_ad_hours": "hours", "set_pixels": "pixels"}
META_STRETCH = {"add_stretch": "after", "remove_stretch": "before"}   # the side of the change that says which stretch


def _spends_more(c: dict) -> bool:
    """A change of meta.changes/1 after which more money may be spent than before."""
    kind, old, new = c.get("kind"), c.get("before"), c.get("after")
    if kind in ("set_daily_budget", "set_spend_cap"):
        return isinstance(old, (int, float)) and isinstance(new, (int, float)) and new > old
    if kind == "set_ad_hours":
        old, (was, to) = old if isinstance(old, dict) else None, (_meta_span(x) if isinstance(x, dict) else (None, None) for x in (old, new))
        return old is not None and (was[0] is not None and (to[0] is None or to[0] < was[0]) or was[1] is not None and (to[1] is None or to[1] > was[1]))
    return kind in ("enable", "add_stretch") or isinstance(new, dict) and new.get("status") == "active"


def _meta_span(x: dict) -> tuple:
    """(from, to) of a stretch or of an ad's hours, in seconds; None for an end that is not set or cannot be read."""
    return _moment(x.get("from")), _moment(x.get("to"))


def _moment(text) -> float | None:
    """A time or a day in seconds; None when there is no such time."""
    try:
        at = datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at.timestamp() if at.tzinfo or len(str(text)) == 10 else None


def _meta_times(rows: list) -> list[str]:
    """A stretch lasts three hours or more from one quarter of an hour to another and lies over no other of its campaign; an ad's hours end after they start."""
    out, laid, gone = [], [], [(c["object"].get("id") if isinstance(c.get("object"), dict) else None, *_meta_span(c["before"])) if c.get("kind") == "remove_stretch" and isinstance(c.get("before"), dict) else None for c in rows]
    for i, c in enumerate(rows):
        where, kind = f"changes[{i}]", c.get("kind")
        for side in ("before", "after") if kind == "set_ad_hours" or kind in META_STRETCH else ():
            if isinstance(c.get(side), dict):
                out += [f"{where}.{side}: {k} {c[side][k]} is no time there is" for k, at in zip(("from", "to"), _meta_span(c[side])) if k in c[side] and at is None]
        if kind == "set_ad_hours":
            for x in (c.get("before"), c.get("after")):
                start, end = _meta_span(x) if isinstance(x, dict) else (None, None)
                if None not in (start, end) and start >= end:
                    out.append(f"{where}: the hours end before they start")
        if kind != "add_stretch" or not isinstance(c.get("after"), dict):
            continue
        start, end = _meta_span(c["after"])
        if None in (start, end):
            continue
        if start % 900 or end % 900:
            out.append(f"{where}: a stretch starts and ends on a quarter of an hour")
        if end - start < 3 * 3600:
            out.append(f"{where}: a stretch lasts three hours or more")
        camp = c["object"].get("id") if isinstance(c.get("object"), dict) else None
        if any(camp == other and start < z and a < end for other, a, z in laid):
            out.append(f"{where}: it lies over another stretch of the campaign")
        if any(x and None not in x and camp == x[0] and start < x[2] and x[1] < end for x in gone[i + 1:]):
            out.append(f"{where}: it lies over a stretch that is only taken away after it")
        laid.append((camp, start, end))
    return out


META_BASIS = {"picked": {"heard_at"}, "rules": {"rules_sha256", "agreed_at", "card"}, "kept": {"rules_sha256", "started_on"}}   # what each kind of basis may say


def _meta_basis(doc: dict, rows: list) -> list[str]:
    """What a plan was approved on goes with what its changes name."""
    basis = doc.get("basis")
    by = basis.get("kind") if isinstance(basis, dict) else None
    out = [f"basis: {k} does not go with {by}" for k in sorted(set().union(*META_BASIS.values()) - META_BASIS.get(by, set())) if by in META_BASIS and k in basis]
    if basis is not None and doc.get("producer") != "meta":
        out.append(f"basis: only the role meta may go without a card (12.9.2), not {doc.get('producer')}")
    if isinstance(basis, dict):
        out += [f"basis: {k} {basis[k]} is no time there is" for k in ("heard_at", "agreed_at", "started_on") if k in basis and _moment(basis[k]) is None]
    for i, c in enumerate(rows):
        if ("rule" in c) != (by in ("rules", "kept")):
            out.append(f"changes[{i}]: " + ("it does not say by which rule" if by in ("rules", "kept") else "a rule, but the plan is not approved by rules"))
        if "ask" in c and by != "picked":
            out.append(f"changes[{i}]: the number of an ask, but the client did not pick the plan's changes")
    return out


META_WHOLE = {"CLP", "COP", "CRC", "HUF", "ISK", "IDR", "JPY", "KRW", "PYG", "TWD", "VND"}   # Meta counts these in whole units, whatever ISO 4217 says


def _meta_amounts(c: dict) -> list:
    new = c.get("after")
    stretch = c.get(META_STRETCH.get(c.get("kind"), ""))
    got = ([c.get("before"), new] if c.get("kind") in ("set_daily_budget", "set_spend_cap") else [stretch.get("add")] if isinstance(stretch, dict)
           else [new.get("daily_budget"), new.get("spend_cap")] if isinstance(new, dict) else [])
    return [x for x in got if isinstance(x, (int, float)) and not isinstance(x, bool)]


def _meta_changes(doc: dict) -> list[str]:
    """An id and one thing of an object once in the plan; what is made in the plan is named after it is made; a new ad set is
    shown only in the plan's countries; more money has the client's limit."""
    rows = _list(doc, "changes")
    out = [f"changes: id {x} twice" for x in _twice([c.get("id") for c in rows])]
    places = 0 if doc.get("currency") in META_WHOLE else 2
    finer = lambda where, xs: [f"{where}: {x} has more decimals than Meta takes in {doc.get('currency')} ({places})" for x in xs if round(x, places) != x]  # noqa: E731
    most = doc["limit"].get("amount") if isinstance(doc.get("limit"), dict) else None
    out += finer("limit.amount", [most] if isinstance(most, (int, float)) and not isinstance(most, bool) else [])
    out += _meta_basis(doc, rows) + _meta_times(rows)
    made, seen = {}, set()
    for i, c in enumerate(rows):
        where, kind, new = f"changes[{i}]", c.get("kind"), c.get("after")
        o = c.get("object") if isinstance(c.get("object"), dict) else {}
        if kind in META_PART or kind in META_STRETCH:
            stretch = c.get(META_STRETCH.get(kind, ""))
            key = (META_PART[kind], o.get("level"), o.get("id")) if kind in META_PART else (kind, o.get("id"), i if not isinstance(stretch, dict) else stretch.get("id") if kind == "remove_stretch" else _meta_span(stretch))
            if key in seen:
                out.append(f"{where}: its object is changed twice")
            seen.add(key)
            if "parent" in c:
                out.append(f"{where}: a parent, but nothing is made")
        elif "object" in c:
            out.append(f"{where}: an object, but the thing is only made here")
        old = c.get("before")
        hours = [_meta_span(x) for x in (old, new) if kind == "set_ad_hours" and isinstance(x, dict)]
        if old == new or kind in ("set_products", "set_pixels") and isinstance(old, list) and isinstance(new, list) and set(map(str, old)) == set(map(str, new)) or len(hours) == 2 and hours[0] == hours[1]:
            out.append(f"{where}: it stays as it is")
        new = new if isinstance(new, dict) else {}
        counted = new.get("counted_on") if isinstance(new.get("counted_on"), dict) else {}
        for ref, level in ((c.get("parent"), META_IN.get(kind)), (new.get("product_set"), "product_set"), (counted.get("product_set"), "product_set")):
            if isinstance(ref, dict) and "change" in ref and made.get(ref["change"]) != (level or "nothing"):
                out.append(f"{where}: change {ref['change']} makes no {level or 'catalog'} before it")
        if kind == "create_ad" and ("product_set" in new) == ("feed" in new or "tall" in new):
            out.append(f"{where}: an ad has files or a product set, one of the two")
        may = new.get("meta_may") if isinstance(new.get("meta_may"), list) else []
        if kind == "create_ad" and "expand" in may and new.get("status") == "active":
            out.append(f"{where}: what Meta draws by AI is looked at before the ad runs, so it is made paused")
        if kind == "create_ad" and may and (new.get("keep_as_is") or "product_set" in new):
            out.append(f"{where}: Meta may fit the file, but " + ("a catalog ad has none" if "product_set" in new else "it is to be kept as it is"))
        if kind == "add_stretch" and "id" in new:
            out.append(f"{where}: a stretch that is only made here has no id yet")
        who = new.get("audience") if isinstance(new.get("audience"), dict) else {}
        for a, z in ((who.get("age_min"), who.get("age_max")), who["age_hint"] if isinstance(who.get("age_hint"), list) and len(who["age_hint"]) == 2 else (None, None)):
            if isinstance(a, int) and isinstance(z, int) and a > z:
                out.append(f"{where}: ages from {a} to {z}")
        if kind == "edit_ad" and "creative_id" in new and (len(new) > 1 or new["creative_id"] == old):
            out.append(f"{where}: back to an earlier creative, and nothing else with it")
        if kind == "edit_ad" and len({"feed", "tall", "texts"} & set(new)) > 1:
            out.append(f"{where}: a file and the words, or two files, are edited in plans of their own")
        if kind == "create_campaign" and bool(new.get("special_ad_categories")) != bool(new.get("category_countries")):
            out.append(f"{where}: a special ad category goes with the countries it is declared for")
        if kind == "create_ad_set":
            if beyond := sorted({str(x) for x in new.get("countries") or []} - {str(x) for x in doc.get("countries") or []}):
                out.append(f"{where}: shown in {', '.join(beyond)}, which the plan does not name in countries")
        out += finer(where, _meta_amounts(c))
        undo = c.get("undo") if isinstance(c.get("undo"), dict) else {}
        if (undo.get("can") == "yes") == ("lost" in undo):
            out.append(f"{where}: " + ("it can be taken back whole, but something is lost" if "lost" in undo else "it does not say what stays lost"))
        if undo.get("can") == "yes" and (kind == "set_spend_cap" and old is None or kind == "remove_stretch" and isinstance(old, dict)
                                         and None not in (start := _meta_span(old)[0], now := _moment(doc.get("produced_at"))) and start <= now):
            out.append(f"{where}: it cannot be put back as it was: " + ("a cap is not taken off again" if kind == "set_spend_cap" else "the stretch has started"))
        if kind in META_MAKES:
            made[c.get("id")] = META_MAKES[kind]
        if _spends_more(c) and "limit" not in doc:
            out.append(f"{where}: it may spend more, but the plan has no limit")
    return out


def _approval_card(doc: dict) -> list[str]:
    """What is lost and what it costs agree with the words beside them."""
    undo, cost = (doc.get(k) if isinstance(doc.get(k), dict) else {} for k in ("undo", "cost"))
    out = []
    if undo.get("can") == "yes" and "lost" in undo:
        out.append("undo: it can be taken back whole, but something is lost")
    if undo.get("can") == "no" and "days" in undo:
        out.append("undo.days: a change that cannot be taken back has no undo days")
    if cost.get("kind") in ("per_day", "at_most") and cost.get("amount") == 0:
        out.append(f"cost: {cost['kind']} of nothing; that is none")
    return out


APPROVAL_EXECUTION = ("done", "partly_done", "not_done", "check_needed")
APPROVAL_ONLY = {
    "steps": ("steps_sent",),
    "changes": (*APPROVAL_EXECUTION, "undone"),
    "by": ("superseded",),
    "undo_until": ("done", "partly_done", "check_needed"),
}


def _approval_result(doc: dict) -> list[str]:
    """The status is the one its changes come to, and nothing stands beside a status it does not belong to."""
    status, rows = doc.get("status"), _list(doc, "changes")
    out = [f"{key}: does not go with {status}" for key, of in APPROVAL_ONLY.items() if key in doc and status not in of]
    out += [f"changes: id {x} twice" for x in _twice([c.get("id") for c in rows])]
    out += [f"changes[{i}]: applied, but nothing was read back; that is unverified" for i, c in enumerate(rows)
            if c.get("status") == "applied" and c.get("after") is None]
    if status in APPROVAL_EXECUTION and rows:
        got = {c.get("status") for c in rows}
        is_ = "check_needed" if "unverified" in got else "done" if got == {"applied"} else "partly_done" if "applied" in got else "not_done"
        if status != is_:
            out.append(f"status: {status}, but its changes come to {is_}")
    if doc.get("asked") is False:
        if status not in APPROVAL_ONLY["changes"]:
            out.append(f"status: requires a card for {status}")
        if "digest" in doc:
            out.append("digest: requires a card")
    elif "undo_until" in doc:
        out.append("undo_until: requires asked=false")
    by = doc.get("by")
    if isinstance(by, dict):
        if ("digest" in by) != ("digest" in doc):
            out.append("by.digest: must follow the same digest convention as the result")
        if (by.get("id"), by.get("digest")) == (doc.get("id"), doc.get("digest")):
            out.append("by: a card does not take its own place")
    return out


def _amazon_advice(doc: dict) -> list[str]:
    """A number once in the list; a reason to spend less never stands on a change that may spend more."""
    rows = _list(doc, "lines")
    out = [f"lines: number {x} twice" for x in _twice([r.get("number") for r in rows])]
    for i, r in enumerate(rows):
        c = r.get("change")
        if not isinstance(c, dict):
            continue
        out += _ads_change(c, f"lines[{i}].change")
        if c.get("kind") == "pause_target" and c.get("target_kind") == "keyword":
            out.append(f"lines[{i}]: one keyword is paused by a person in the console, so the line has no change")
        kind, old, new = str(c.get("kind")), c.get("before"), c.get("after")
        less = kind in ("pause_campaign", "pause_target", "add_negative") or (
            kind in ("set_bid", "set_budget") and isinstance(old, (int, float)) and isinstance(new, (int, float)) and new < old)
        if r.get("reason") in SPEND_LESS and not less:
            out.append(f"lines[{i}]: {r['reason']} is a reason to spend less, but the change may spend more")
    return out


# inbound's five: no person's address in any of them, and what each row says agrees with itself
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def _emails(node: object, where: str) -> list[str]:
    if isinstance(node, dict):
        if where.split(".")[-1].startswith("ways_in[") and node.get("kind") == "email":   # the company's own address, as its site gives it
            node = {k: v for k, v in node.items() if k != "value"}
        return [p for k, v in node.items() for p in _emails(v, f"{where}.{k}" if where else k)]
    if isinstance(node, list):
        return [p for i, v in enumerate(node) for p in _emails(v, f"{where}[{i}]")]
    if isinstance(node, str) and node.startswith(("http://", "https://")):   # a path may hold `@2x.png`: only what is asked is looked at
        node = node[min((i for i in (node.find("?"), node.find("#")) if i >= 0), default=len(node)):]
    return [f"{where}: an email address"] if isinstance(node, str) and EMAIL.search(node) else []


def _lookups(doc: dict) -> list[str]:
    return [f"lookups: request {x} twice" for x in _twice([r.get("request") for r in _list(doc, "lookups")])]


def _finding(f: object, where: str) -> list[str]:
    if not isinstance(f, dict):
        return []
    found, has = f.get("outcome") == "found", bool(_list(f, "statements"))
    if found == has:
        return []
    return [f"{where}: " + ("`found` without a statement" if found else "statements beside an outcome that is not `found`")]


def _profiles(doc: dict) -> list[str]:
    out = [f"profiles: request {x} twice" for x in _twice([r.get("request") for r in _list(doc, "profiles")])]
    for i, row in enumerate(_list(doc, "profiles")):
        for j, c in enumerate(_list(row, "candidates")):
            where = f"profiles[{i}].candidates[{j}]"
            for block in ("site_facts", "size"):
                for key, f in (c.get(block) or {}).items():
                    out += _finding(f, f"{where}.{block}.{key}")
            for key in ("downstream", "brand_listings", "exclusive", "register", "in_charge"):
                out += _finding(c.get(key), f"{where}.{key}")
            out += [f"{where}.in_charge: contact_id {x} twice" for x in _twice([p.get("contact_id") for p in _list(c.get("in_charge"), "statements")])]
            for k, h in enumerate(_list((c.get("size") or {}).get("headcount"), "statements")):
                if h.get("max") is not None and h["max"] < h.get("min", 0):
                    out.append(f"{where}.size.headcount.statements[{k}]: max is under min")
    out += [f"asked_for: batch and request {x} twice" for x in _twice([(a.get("batch"), a.get("request")) for a in _list(doc, "asked_for")])]
    for i, t in enumerate(_list(doc, "told")):
        if t.get("max") is not None and t["max"] < t.get("min", 0):
            out.append(f"told[{i}]: max is under min")
        if PHONE.search(str(t.get("claim", ""))):
            out.append(f"told[{i}].claim: a telephone number")
    return out


def _prospects(doc: dict) -> list[str]:
    """A person searched by name is in `searches`, and only a search for people has one."""
    rows = _list(doc, "searches")
    out = [f"searches[{i}]: `contact_id` with for {s.get('for')}" for i, s in enumerate(rows) if "contact_id" in s and s.get("for") != "people"]
    asked = {s.get("contact_id") for s in rows}
    return out + [f"companies[{i}].contacts[{j}].candidate_for: no search looked for {c['candidate_for']}" for i, row in enumerate(_list(doc, "companies"))
                  for j, c in enumerate(_list(row, "contacts")) if "candidate_for" in c and c["candidate_for"] not in asked]


def _dealers(doc: dict) -> list[str]:
    out = []
    targets = set(doc.get("countries") or [])
    for i, b in enumerate(_list(doc, "brands")):
        out += [f"brands[{i}].looked: country {x} twice" for x in _twice([x.get("country") for x in _list(b, "looked")])]
        looked = {x.get("country"): x.get("outcome") for x in _list(b, "looked")}
        out += [f"brands[{i}].looked: target country {c} is missing" for c in sorted(targets - set(looked))]
        listed = {d.get("country") for d in _list(b, "dealers")}
        out += [f"brands[{i}].looked: {c} says `found` with no dealer" for c, o in sorted(looked.items()) if o == "found" and c not in listed]
        out += [f"brands[{i}].dealers: a dealer in {c}, which `looked` does not say `found`" for c in sorted(listed & targets) if looked.get(c) != "found"]
    return out


def _verdict(doc: dict) -> list[str]:
    out = [f"leads: lead_id and product {x} twice" for x in _twice([(r.get("lead_id"), r.get("product")) for r in _list(doc, "leads")])]
    places = [(r.get("product"), r["order"].get("judged_in"), r["order"].get("place")) for r in _list(doc, "leads") if isinstance(r.get("order"), dict)]
    out += [f"leads: order {x} twice" for x in _twice(places)]
    for i, r in enumerate(_list(doc, "leads")):
        where = f"leads[{i}]"
        out += [f"{where}.positions: {x} twice" for x in _twice(r.get("positions") or [])]
        conclusion, intent = r.get("conclusion"), (r.get("intent") or {}).get("value")
        closed = conclusion in ("no_method", "declined")                    # concluded from the intent alone
        open_intent = conclusion == "unknown" and intent == "unclear" and "table" not in r
        if "positions" not in r and not closed and not open_intent:
            if "asked" not in r:
                out.append(f"{where}: neither `asked` (to be judged) nor `positions` (judged)")
        if "positions" not in r:
            out += [f"{where}.{k}: there is none without positions" for k in ("table",) if k in r]
        graded = [g.get("rule") for g in _list(r, "grades")]
        out += [f"{where}.grades: rule {x} twice" for x in _twice(graded)]
        out += [f"{where}.lacking: {x} is graded" for x in sorted(set(r.get("lacking") or []) & set(graded))]
        answered = {c.get("rule") for c in _list(r, "checks") if c.get("answer") in ("yes", "no")}
        out += [f"{where}.lacking: {x} is answered" for x in sorted(set(r.get("lacking") or []) & answered)]
        if "table" not in r and "grades" in r:
            out.append(f"{where}.grades: there is none without a table")
        if closed:
            if intent in (None, "unclear"):
                out.append(f"{where}.conclusion: {conclusion} comes with an intent that is known")
            out += [f"{where}.{k}: there is none with {conclusion}" for k in ("table", "checks", "unmet", "missing", "score", "score_max") if k in r]
        if open_intent:
            out += [f"{where}.{k}: there is none without a table" for k in ("checks", "unmet", "missing", "score", "score_max") if k in r]
        if "table" not in r and not closed and not open_intent:
            out += [f"{where}.{k}: there is none without a table" for k in ("checks", "conclusion", "score", "score_max") if k in r]
        company = r.get("company") or {}
        if company.get("outcome") in ("matched", "suspected") and not company.get("name"):
            out.append(f"{where}.company: {company.get('outcome')} without a name")
        out += [f"{where}.checks: rule {x} twice" for x in _twice([c.get("rule") for c in _list(r, "checks")])]
        musts = [c for c in _list(r, "checks") if c.get("must") is True]
        unmet, missing = r.get("unmet") or [], r.get("missing") or []
        graded_row = "grades" in r                      # judged by the server's module: bands, no score
        if graded_row:
            out += [f"{where}.{k}: there is none beside grades" for k in ("unmet", "missing", "score", "score_max") if k in r]
            if "table" in r and conclusion not in ("meets", "fails", "unknown"):
                out.append(f"{where}.conclusion: a graded row comes with its conclusion")
        elif "order" in r:
            out.append(f"{where}.order: only a row with grades has one")
        if closed or open_intent:
            continue
        if conclusion is None:
            out += [f"{where}.{k}: comes with a conclusion" for k in ("unmet", "missing", "score", "score_max") if k in r]
            continue
        if graded_row:                                  # its conclusion follows nothing here
            continue
        if not musts:
            out.append(f"{where}.conclusion: no required condition was checked")
        for key, listed, answer in (("unmet", unmet, "no"), ("missing", missing, "unknown")):
            want = sorted(str(c.get("rule")) for c in musts if c.get("answer") == answer)
            if sorted(listed) != want:
                out.append(f"{where}.{key}: {listed}, but the required conditions answered `{answer}` are {want}")
        want = "fails" if any(c.get("answer") == "no" for c in musts) else "unknown" if any(c.get("answer") == "unknown" for c in musts) else "meets"
        if conclusion != want:
            out.append(f"{where}.conclusion: {conclusion}, but the required conditions say {want}")
        if "score" not in r or "score_max" not in r:
            out.append(f"{where}: a conclusion comes with score and score_max")
        elif r["score"] > r["score_max"]:
            out.append(f"{where}.score: over score_max")
    return out


def _scoring(doc: dict) -> list[str]:
    tables = _list(doc, "tables")
    out = [f"tables: {x} twice" for x in _twice([t.get("kind") for t in tables])]
    out += [f"tables: rule id {x} twice" for x in _twice([q.get("id") for t in tables for k in ("musts", "bonuses", "factors") for q in _list(t, k)])]
    for i, t in enumerate(tables):
        asks = any(_list(t, k) for k in ("musts", "bonuses", "factors"))
        if _list(t, "factors") and _list(t, "bonuses"):
            out.append(f"tables[{i}]: `factors` and `bonuses` with points in one table")
        if t.get("defined") is False and asks:
            out.append(f"tables[{i}]: requirements in a table with `defined` false")
        if t.get("defined") is True and not asks:
            out.append(f"tables[{i}]: `defined` true with no requirement")
    out += [f"intents: {x} twice" for x in _twice([e.get("intent") for e in _list(doc, "intents")])]
    out += [f"sites: id {x} twice" for x in _twice([e.get("id") for e in _list(doc, "sites")])]
    defined = {t.get("kind") for t in tables if t.get("defined") is True}
    for i, e in enumerate(_list(doc, "intents")):
        named = e.get("tables") or []
        if e.get("take") is True and not named:
            out.append(f"intents[{i}]: a taken intent with no table")
        if e.get("take") is False and named:
            out.append(f"intents[{i}]: a table for an intent not taken")
        out += [f"intents[{i}].tables: {x} is not defined" for x in named if x not in defined]
    return out


def _sends(doc: dict) -> list[str]:
    return [f"changes: id {x} twice" for x in _twice([c.get("id") for c in _list(doc, "changes")])]


def _media_rates(doc: dict) -> list[str]:
    """A search id once, a medium once in its catalogue, and only by searches that are listed."""
    rows, ids = _list(doc, "media"), [x.get("id") for x in _list(doc, "searches")]
    out = [f"searches: id {x} twice" for x in _twice(ids)]
    out += [f"media: {k} {m} twice" for k, m in _twice([(x.get("media_kind"), x.get("media_id") or (x.get("name"), x.get("platform"), x.get("example_url")))
                                                         for x in rows])]
    return out + [f"media[{i}]: found by {s}, which is no search" for i, x in enumerate(rows) for s in _strings(x, "search") if s not in ids]


def _media_orders(doc: dict, rows: str) -> list[str]:
    """An order of a catalogue once."""
    return [f"{rows}: {k} order {o} twice" for k, o in _twice([(x.get("media_kind"), x.get("order_ref")) for x in _list(doc, rows)])]


# media.order_action/1: where an order must stand for each action
ACTION_ON = {"urge": {"publishing"}, "withdraw": {"waiting", "publishing"}, "correct": {"published"}, "remove": {"published"}}


def _order_actions(doc: dict) -> list[str]:
    """An action fits where the order stands; what the medium is asked to change on its page is said."""
    out = []
    for i, c in enumerate(_words_of(doc, "changes", "action", "before", "note")):
        action, before = c.get("action"), c.get("before")
        if action in ACTION_ON and before not in ACTION_ON[action]:
            out.append(f"changes[{i}]: {action} of an order that is {before}")
        if action in ("correct", "remove") and not str(c.get("note") or "").strip():
            out.append(f"changes[{i}]: {action} without a note to the medium")
    return out


PHONE = re.compile(r"\+?\d(?:[\s().-]?\d){8,}")   # nine digits or more: a day (2026-12-20) is eight


def _feedback(doc: dict) -> list[str]:
    return [f"answers[{i}]: both `lead_id` and `company`" for i, a in enumerate(_list(doc, "answers")) if "lead_id" in a and "company" in a]


def _choices(doc: dict) -> list[str]:
    """scoring.choices/1: a question and answerer once, the two companies differ in the same conditions, a change of mind names another row, no address or number in the words."""
    rows = _list(doc, "choices")
    out = [f"choices: {i} twice for {by}" for i, by in _twice([(c.get("choice_id"), c.get("by")) for c in rows])]
    for n, c in enumerate(rows):
        where = f"choices[{n}]"
        sides = {key: [x.get("condition_id") for x in _list(c, key)] for key in ("first", "second", "same")}
        for key, ids in sides.items():
            out += [f"{where}.{key}: condition {x} twice" for x in _twice(ids)]
        if set(sides["first"]) != set(sides["second"]):
            out.append(f"{where}: `first` and `second` do not list the same conditions")
        out += [f"{where}.same: condition {x} is also in `first`" for x in sorted(set(sides["same"]) & set(sides["first"]))]
        if c.get("replaces") == c.get("choice_id"):
            out.append(f"{where}.replaces: a row replaces itself")
        for key in ("first_shown", "second_shown", "words"):
            if PHONE.search(str(c.get(key, ""))):
                out.append(f"{where}.{key}: a telephone number")
    return out


def _overlay_elements(rows: list, where: str) -> list[str]:
    """One film's list of elements (overlay.elements/1, overlay.order/1): ids once, times and keyframes in order, a picture on a sticker only."""
    out = [f"{where}: id {x} twice" for x in _twice([e.get("id") for e in rows])]
    for i, e in enumerate(rows):
        w, keys = f"{where}[{i}]", [k.get("f") for k in _list(e, "keyframes")]
        if "image" in e and e.get("kind") != "sticker":
            out.append(f"{w}.image: on a sticker only")
        if e.get("from_s", 0) >= e.get("to_s", 1):
            out.append(f"{w}: from_s is not before to_s")
        if any(a >= b for a, b in zip(keys, keys[1:])):
            out.append(f"{w}.keyframes: f does not grow")
        if "stagger_f" in e and not (keys and "text" in e):
            out.append(f"{w}.stagger_f: without words that have keyframes")
        if "loop_f" in e and not keys:
            out.append(f"{w}.loop_f: without keyframes")
        if "stagger_f" in e and "loop_f" in e:
            out.append(f"{w}: both `stagger_f` and `loop_f`")
    return out


def _overlay_order(doc: dict) -> list[str]:
    items = _list(doc, "items")
    return ([f"items: id {x} twice" for x in _twice([i.get("id") for i in items])]
            + [p for n, i in enumerate(items) for p in _overlay_elements(_list(i, "elements"), f"items[{n}].elements")])


def _overlay_result(doc: dict) -> list[str]:
    """What is there says the same as `ok` and `pasted`."""
    items = _list(doc, "items")
    out = [f"items: id {x} twice" for x in _twice([i.get("id") for i in items])]
    for n, i in enumerate(items):
        w, rows = f"items[{n}]", _list(i, "elements")
        out += [f"{w}: `{k}` with ok {str(i.get('ok')).lower()}" for k in (("reason",) if i.get("ok") else ("film", "elements")) if k in i]
        out += [f"{w}.elements: id {x} twice" for x in _twice([e.get("id") for e in rows])]
        out += [f"{w}.elements[{m}]: `{k}` with pasted {str(e.get('pasted')).lower()}" for m, e in enumerate(rows)
                for k in (("reason",) if e.get("pasted") else ("box", "moved")) if k in e]
    return out


def _replies(doc: dict) -> list[str]:
    return [f"replies: id {x} twice" for x in _twice([r.get("id") for r in _list(doc, "replies")])]


def _phones(doc: dict) -> list[str]:
    return [f"answers[{i}].words: a telephone number" for i, a in enumerate(_list(doc, "answers")) if PHONE.search(str(a.get("words", "")))]


def _scoring_trial(doc: dict) -> list[str]:
    return ["approved_on: a `trial` file is not approved"] if doc.get("trial") and "approved_on" in doc else []


def _day(text: object) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None


def _no_such_day(node: object, where: str = "") -> list[str]:
    """Every text written as a day (YYYY-MM-DD) that the calendar does not have."""
    if isinstance(node, dict):
        return [p for k, v in node.items() for p in _no_such_day(v, f"{where}.{k}".lstrip("."))]
    if isinstance(node, list):
        return [p for i, v in enumerate(node) for p in _no_such_day(v, f"{where}[{i}]")]
    return [f"{where}: {node} is no day of the calendar"] if isinstance(node, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", node) and _day(node) is None else []


def _tracking_events(doc: dict) -> list[str]:
    """tracking.events/1: every day is one of the calendar, the window holds at least 14 days, every row is inside it, a day and market once."""
    out = _no_such_day(doc)
    start, end = _day(doc.get("from")), _day(doc.get("to"))
    if start is None or end is None:
        return out
    out += [] if (end - start).days + 1 >= 14 else [f"from {start} to {end}: fewer than 14 days"]
    rows = _list(doc, "days")
    out += [f"days: day and market {x} twice" for x in _twice([(r.get("day"), r.get("market")) for r in rows])]
    for i, r in enumerate(rows):
        d = _day(r.get("day"))
        if d is not None and not start <= d <= end:
            out.append(f"days[{i}]: day {d} is outside from {start} to {end}")
    return out


def _echoed(doc: dict) -> list[str]:
    """`params`: a default is echoed without its value, a role's override with it (protocol 12.5)."""
    return [f"params.{name}: " + ("a default is echoed without its value" if "value" in p else "a role's value is missing")
            for name, p in sorted((doc.get("params") or {}).items())
            if isinstance(p, dict) and (p.get("source") == "default") == ("value" in p)]


TRACKING_WORST = ("red", "amber", "unknown", "green")
TRACKING_BEFORE = {"add_to_cart": "view_content", "initiate_checkout": "add_to_cart", "add_payment_info": "initiate_checkout"}


def _ratio(value: object, base: object) -> float | None:
    return round(value / base, 4) if isinstance(value, int) and isinstance(base, int) and base > 0 else None


def _same(said: object, expect: float | None) -> bool:
    return expect is None if said is None else expect is not None and abs(said - expect) <= 0.00005


def _tracking_findings(doc: dict) -> list[str]:
    """tracking.findings/1: the two weeks, a market once, its level the worst of its checks, values and ratios of both weeks from
    the counts in `steps`, a key and a sentence on what is not green, params echoed without default values."""
    out = _no_such_day(doc)
    as_of, last, prev = _day(doc.get("as_of")), doc.get("last") or {}, doc.get("prev")
    lf, lt = _day(last.get("from")), _day(last.get("to"))
    if as_of and lf and lt and (lt != as_of or (lt - lf).days != 6):
        out.append(f"last: {lf} to {lt} is not the 7 days ending as_of {as_of}")
    if isinstance(prev, dict) and lf:
        pf, pt = _day(prev.get("from")), _day(prev.get("to"))
        if pf and pt and (pt != lf - datetime.timedelta(days=1) or (pt - pf).days != 6):
            out.append(f"prev: {pf} to {pt} is not the 7 days before last")
    markets, skipped = _list(doc, "markets"), _list(doc, "skipped")
    names = [m.get("market") for m in markets]
    out += [f"markets: {x} twice" for x in _twice(names)]
    out += [f"skipped: {x} twice" for x in _twice([s.get("market") for s in skipped])]
    out += [f"{s.get('market')}: both checked and skipped" for s in skipped if s.get("market") in names]
    spends = [m.get("spend_last", 0) for m in markets]
    if spends != sorted(spends, reverse=True):
        out.append("markets: not in order of spend_last, the largest first")
    for i, m in enumerate(markets):
        where = f"markets[{i}]"
        if not isinstance(prev, dict):
            if "spend_prev" in m or any(isinstance(s, dict) and s.get("prev") is not None for s in (m.get("steps") or {}).values()):
                out.append(f"{where}: a previous week's figure without prev")
        checks = _list(m, "checks")
        levels = {c.get("level") for c in checks}
        want = next((w for w in TRACKING_WORST if w in levels), "unknown")
        if m.get("level") != want:
            out.append(f"{where}: level {m.get('level')}, its checks say {want}")
        for j, c in enumerate(checks):
            at = f"{where}.checks[{j}]"
            for part, what in (("key", "a key"), ("text", "its sentence")):
                if c.get("level") != "green" and part not in c:
                    out.append(f"{at}: {c.get('level')} without {what}")
            v, b, r = c.get("value"), c.get("base"), c.get("ratio")
            if not _same(r, expect := _ratio(v, b)):
                out.append(f"{at}: ratio {r}, value / base gives {expect}")
            kind, _, event = str(c.get("id")).partition(".")
            of = TRACKING_BEFORE.get(event) if kind == "step" else "purchase"
            top, under = ((m.get("steps") or {}).get(x) or {} for x in (event, of))
            if (v, b) != (top.get("last"), under.get("last")):
                out.append(f"{at}: value {v} and base {b}, steps say {top.get('last')} and {under.get('last')}")
            if not _same(c.get("prev_ratio"), expect := _ratio(top.get("prev"), under.get("prev"))):
                out.append(f"{at}: prev_ratio {c.get('prev_ratio')}, the previous counts in steps give {expect}")
            if c.get("key") == "tracking_event_not_reported" and c.get("level") != "unknown":
                out.append(f"{at}: an event not reported is unknown, not {c.get('level')}")
    return out + _echoed(doc)


def _purchases(doc: dict) -> list[str]:
    """tracking.purchases/1: days of the calendar, the first not after the last, a tag once."""
    out, start, end = _no_such_day(doc), _day(doc.get("from")), _day(doc.get("to"))
    if start and end and start > end:
        out.append(f"from {start} is after to {end}")
    return out + [f"link_tags: {x} twice" for x in _twice([t.get("tag") for t in _list(doc, "link_tags")])]


def _orders_check(doc: dict) -> list[str]:
    """tracking.orders_check/1: counts and no reason when compared, a reason and no counts when not; the state on the side the counts are;
    the shop's zone and the file read, except when there was none."""
    out, state = _purchases(doc), doc.get("state")
    online, unplaced, tagged, reported = (doc.get(k) for k in ("online", "unplaced", "tagged", "reported"))
    missing = state == "not_compared" and doc.get("reason") == "orders_missing"      # else the shop's orders were read: whose days, and which file
    for k in ("shop_zone", "orders_produced_at"):
        if missing == (k in doc):
            out.append(f"{k}: of orders that were not there" if missing else f"without {k}, and the shop's orders were read")
    if state == "not_compared":
        out += [f"{k}: a count, and nothing was compared" for k in ("online", "unplaced", "tagged") if doc.get(k) is not None]
        return out + ([] if "reason" in doc else ["not_compared without its reason"]) + _echoed(doc)
    if "reason" in doc:
        out.append(f"reason: only with not_compared, not {state}")
    if not isinstance(online, int) or not isinstance(unplaced, int):
        return out + [f"{state} without the shop's counts"] + _echoed(doc)
    whole = online + unplaced
    if isinstance(tagged, int) and tagged > whole:
        out.append(f"tagged {tagged} is more than the shop's {whole}")
    if isinstance(reported, int):
        if state == "over_reported" and reported <= whole:
            out.append(f"over_reported, but {reported} is not more than the shop's {whole}")
        if state == "under_reported" and (tagged is None or reported >= tagged):
            out.append(f"under_reported, but {reported} is not fewer than tagged {tagged}")
    return out + _echoed(doc)


def _when(text: object) -> datetime.datetime | None:
    """An instant with its zone; None when the text is not one (the schema says so)."""
    try:
        t = datetime.datetime.fromisoformat(text.replace("Z", "+00:00")) if isinstance(text, str) else None
    except ValueError:
        return None
    return t if t is not None and t.tzinfo is not None else None


def _list_of(node: dict, key: str) -> list:
    """The list under `key`, whatever is in it; empty when it is no list."""
    return node[key] if isinstance(node.get(key), list) else []


def _spans(doc: dict) -> tuple[list[str], dict]:
    """The week, the one before, the 28 days before and the days after: their lengths and places. The spans with both days, by name."""
    span, out = {}, []
    for k in ("last", "prev", "before", "since"):
        v = doc.get(k)
        a, b = (_day(v.get("from")), _day(v.get("to"))) if isinstance(v, dict) else (None, None)
        if a and b:
            span[k] = (a, b)
        elif k in doc:
            out.append(f"{k}: its days are not days of the calendar")
    if "last" not in span:
        return out, span
    first, end = span["last"]
    day = datetime.timedelta(days=1)
    for k, a, b in (("last", first, first + 6 * day), ("prev", first - 7 * day, first - day), ("before", first - 28 * day, first - day)):
        if k in span and span[k] != (a, b):
            out.append(f"{k}: {span[k][0]} to {span[k][1]}, expected {a} to {b}")
    if "since" in span and (span["since"][0] != end + day or span["since"][1] < span["since"][0]):
        out.append(f"since: {span['since'][0]} to {span['since'][1]} does not start the day after last")
    return out, span


def _without_span(doc: dict, where: str, row: object) -> list[str]:
    """A figure of `before` or `since` in a document that does not say which days those are."""
    return [f"{where}: {k} without the document's {k}" for k in ("before", "since") if isinstance(row, dict) and row.get(k) is not None and k not in doc]


def _week_reads(doc: dict) -> list[str]:
    """ads.week_reads/1: the spans, ids once, the ads' spend against the account's, a picture's key, amounts only on budget changes, no change to a thing not listed."""
    out, _ = _spans(doc)
    out += _without_span(doc, "account", doc.get("account"))
    for name, key in (("markets", "market"), ("audiences", "segment"), ("campaigns", "campaign_id"), ("adsets", "adset_id"), ("ads", "ad_id")):
        out += [f"{name}: {x} twice" for x in _twice([r.get(key) for r in _list(doc, name)])]
    ads = _list(doc, "ads")
    for i, a in enumerate(ads):
        out += _without_span(doc, f"ads[{i}]", a)
        pic = a.get("picture")
        if isinstance(pic, dict) and pic.get("kind") == "catalog" and "thumb" in pic:
            out.append(f"ads[{i}].picture: a catalog has no thumb")
        if isinstance(pic, dict) and (pic.get("kind") == "catalog") == ("key" in pic):
            out.append(f"ads[{i}].picture: " + ("a catalog has no key" if "key" in pic else f"{pic.get('kind')} without its key"))
    for i, c in enumerate(_list(doc, "campaigns")):
        if (c.get("cap") is None) != (c.get("cap_spent") is None):
            out.append(f"campaigns[{i}]: cap and cap_spent are given together or not at all")
    whole = ((doc.get("account") or {}).get("last") or {}).get("spend")
    parts = sum((a.get("last") or {}).get("spend", 0) for a in ads)
    if isinstance(whole, int) and abs(whole - parts) > len(ads):
        out.append(f"ads: their last.spend adds up to {parts}, the account's is {whole}")
    rows = _list(doc, "changes")
    known = {kind: {r.get(f"{kind}_id") for r in _list(doc, f"{kind}s")} for kind in ("campaign", "adset", "ad")}
    for i, c in enumerate(rows):
        if c.get("object_kind") in known and c.get("object_id") not in known[c["object_kind"]]:
            out.append(f"changes[{i}]: {c['object_kind']} {c.get('object_id')} is not in {c['object_kind']}s")
        if (c.get("action") in ("daily_budget", "cap")) != ("from" in c and "to" in c) or ("from" in c) != ("to" in c):
            out.append(f"changes[{i}]: from and to belong to daily_budget and cap, both of them")
    times = [_when(c.get("at")) for c in rows]
    if None not in times and times != sorted(times):
        out.append("changes: not the oldest first")
    return out


UNSAID = object()  # a goods share the document does not carry, unlike None: one that could not be made


def _sum_problems(where: str, r: object, share: object) -> list[str]:
    """One `sum` of ads.weekly/1: the figures made from the others say what the others give."""
    if not isinstance(r, dict):
        return []
    out = []
    sp, o, sa, g, left = (r.get(k) for k in ("spend", "orders", "sales", "goods", "left"))
    want = sp / o if isinstance(sp, int) and o else None
    if (r.get("cost_per_order") is None) != (want is None) or (want is not None and abs(r["cost_per_order"] - want) > 0.51):
        out.append(f"{where}: cost_per_order {r.get('cost_per_order')}, spend / orders gives {want}")
    want = sa / sp if isinstance(sa, int) and sp else None
    if (r.get("sales_per_spend") is None) != (want is None) or (want is not None and abs(r["sales_per_spend"] - want) > 0.0051):
        out.append(f"{where}: sales_per_spend {r.get('sales_per_spend')}, sales / spend gives {want}")
    if (left is None) != (g is None) or (left is not None and None not in (sa, sp) and left != sa - g - sp):
        out.append(f"{where}: left {left} is not sales - goods - spend")
    if g is not None and sa is None:
        out.append(f"{where}: goods without sales")
    if share is None and g is not None:
        out.append(f"{where}: goods without the span's goods_share")
    if isinstance(share, (int, float)) and sa is not None and g is None:
        out.append(f"{where}: goods null, the span's goods_share is {share}")
    # the share is rounded to 4 places, so the goods may be off by half a unit of its last place
    if isinstance(share, (int, float)) and g is not None and sa is not None and abs(g - sa * share) > 0.51 + sa * 0.00005:
        out.append(f"{where}: goods {g}, sales x goods_share gives {round(sa * share)}")
    return out


def _raised(row: dict) -> int:
    """1 when a change of an amount ends higher than it began, -1 when lower, 0 when neither or unknown."""
    a, b = row.get("before"), row.get("after")
    return (b > a) - (b < a) if isinstance(a, int) and isinstance(b, int) else 0


def _against(a: dict, b: dict) -> bool:
    """Whether two changes to the same thing go against each other."""
    starts, stops = ("on", "made"), ("off", "deleted")
    x, y = a.get("action"), b.get("action")
    if x in ("daily_budget", "cap"):
        return x == y and _raised(a) * _raised(b) == -1
    return (x in starts and y in stops) or (x in stops and y in starts)


def _later(b: dict, a: dict) -> bool:
    """Whether all of row b came after all of row a; true when either time cannot be read (the schema says so).
    A row that began before the other had ended may hold a raise from before the stop only, so it shows nothing."""
    start, end = _when(b.get("first_at")), _when(a.get("last_at"))
    return start is None or end is None or start > end


def _clash_problems(where: str, c: dict, rows: list[dict]) -> list[str]:
    """One clash of ads.weekly/1: the rows it points at are about its `objects` and do what its `kind` says."""
    ids = lambda r: {x for x in _list_of(r, "objects") if isinstance(x, str)}  # noqa: E731
    mine, kind, out = ids(c), c.get("kind"), []
    person, program = ([r for r in rows if r.get("actor") == who] for who in ("person", "program"))
    about = rows
    if kind == "undone":
        met = set().union(*(ids(a) & ids(b) for a in person for b in program if a.get("object_kind") == b.get("object_kind") and _against(a, b)))
        out += [f"{where}: {x} was not done by one hand and undone by the other" for x in sorted(mine - met)]
    elif kind == "budget_after_stop":
        about = [r for r in rows if r.get("action") != "off"]
        if not any(a.get("action") == "off" and b.get("action") == "daily_budget" and _raised(b) == 1 and mine <= ids(b) and _later(b, a)
                   for a, b in [(a, b) for a in person for b in program] + [(b, a) for a in person for b in program]):
            out.append(f"{where}: no budget of its objects raised by one hand after the other's stop")
    elif kind == "left_off":
        made, on = (set().union(*(ids(r) for r in side if r.get("action") == what)) for side, what in ((program, "made"), (person, "on")))
        if not mine <= made:
            out.append(f"{where}: {sorted(mine - made)} not made by the program")
        if not mine & on or mine <= on:
            out.append(f"{where}: a person started none of its objects, or all of them")
    if any(not ids(r) & mine for r in about):
        out.append(f"{where}: points at a change to something else")
    return out


def _ads_weekly(doc: dict) -> list[str]:
    """ads.weekly/1: the spans; every sum's own arithmetic with the span's one goods share; pictures and markets add up to the total;
    rates agree with `fell`; caps, stock, changes and clashes; params echoed without default values."""
    out, _ = _spans(doc)
    totals, shop = doc.get("totals") or {}, doc.get("shop") or {}
    share = {k: (shop.get(k) or {}).get("goods_share") for k in ("last", "prev", "since")}
    out += _without_span(doc, "totals", totals) + _without_span(doc, "shop", shop)
    for k in ("last", "prev", "before", "since", "takeover"):
        out += _sum_problems(f"totals.{k}", totals.get(k), share.get(k, UNSAID))
    if (shop.get("last") is None) != ("orders_missing" in _list_of(doc, "notes")):
        out.append("shop.last: null and the note orders_missing go together")
    if shop.get("last") is None:
        # nothing made from the orders is there when they could not be read, whatever the span; the rows' goods follow the shares
        out += [f"shop.{k}: the orders could not be read" for k in ("prev", "since") if shop.get(k) is not None]
        if (totals.get("before") or {}).get("goods") is not None:
            out.append("totals.before: goods, and the orders could not be read")
        if _list_of(doc.get("goods") or {}, "uncosted"):
            out.append("goods.uncosted: listings sold, and the orders could not be read")
    if (totals.get("takeover") or {}).get("goods") is not None:
        out.append("totals.takeover: its goods are not known")
    pics, markets, rest = _list(doc, "pictures"), _list(doc, "markets"), doc.get("rest")
    unplaced = doc.get("unplaced")
    rows = [(f"{n}[{i}]", r) for n in ("pictures", "markets", "changes") for i, r in enumerate(_list(doc, n))] + [("rest", rest or {}), ("unplaced", unplaced or {})]
    for where, r in rows:
        for k in ("last", "prev", "since"):
            out += _sum_problems(f"{where}.{k}", r.get(k), share[k])
        out += _without_span(doc, where, r)
    for span, count in (("last", "ads"), ("prev", "ads_prev")):
        slack = sum(len(_list_of(p, "ads")) for p in pics) + ((rest or {}).get(count) or 0) + 1
        for name, parts in (("pictures and rest", [*pics, rest]), ("markets and unplaced", [*markets, unplaced])):
            for k, by in (("spend", slack), ("orders", 0)):
                whole, got = (totals.get(span) or {}).get(k), [p[span].get(k) for p in parts if isinstance(p, dict) and isinstance(p.get(span), dict)]
                if isinstance(whole, int) and None not in got and abs(sum(got) - whole) > by:
                    out.append(f"{name}: their {k} adds up to {sum(got)}, totals.{span} says {whole}")
    for name, rs in (("pictures", pics), ("markets", markets)):
        spends = [(r.get("last") or {}).get("spend", 0) for r in rs]
        if spends != sorted(spends, reverse=True):
            out.append(f"{name}: not in order of last.spend, the largest first")
    out += [f"markets: {x} twice" for x in _twice([m.get("market") for m in markets])]
    out += [f"pictures: ad {x} twice" for x in _twice([a for p in pics for a in _list_of(p, "ads")])]
    for i, p in enumerate(pics):
        if (p.get("kind") == "catalog") == ("key" in p):
            out.append(f"pictures[{i}]: " + ("a catalog has no key" if "key" in p else f"{p.get('kind')} without its key"))
        if p.get("kind") == "catalog" and "thumb" in p:
            out.append(f"pictures[{i}]: a catalog has no thumb")
        if (p.get("running") or 0) > len(_list_of(p, "ads")):
            out.append(f"pictures[{i}]: more running than its ads")
        at = _list(p, "markets")
        out += [f"pictures[{i}].markets: {x} twice" for x in _twice([m.get("market") for m in at])]
        if any((m.get("running") or 0) > (m.get("ads") or 0) for m in at):
            out.append(f"pictures[{i}].markets: more running than ads in a country")
        for k, whole in (("ads", len(_list_of(p, "ads"))), ("running", p.get("running") or 0)):
            if sum(m.get(k) or 0 for m in at) > whole:
                out.append(f"pictures[{i}].markets: more {k} than the picture has")
    funnel = _list(doc, "funnel")
    if funnel and funnel[0].get("market") is not None:
        out.append("funnel: the first row is the whole account's, market null")
    out += [f"funnel: {x} twice" for x in _twice([f.get("market") for f in funnel])]
    # which rates an event that is not trusted spoils
    bad = {step for event, steps in (("add_to_cart", ("cart", "buy")), ("orders", ("buy",))) if event in _list_of(doc, "untrusted") for step in steps}
    out += [f"funnel[{i}].{k}: {step} is made from an event that is untrusted" for i, f in enumerate(funnel) for k in ("last", "prev")
            for step in sorted(bad) if (f.get(k) or {}).get(step) is not None]
    fell = doc.get("fell")
    if isinstance(fell, dict):
        row = next((f for f in funnel if f.get("market") == fell.get("market")), None)
        for k in ("last", "prev"):
            if row is None or (row.get(k) or {}).get(fell.get("step")) != fell.get(k):
                out.append(f"fell.{k}: not the {fell.get('step')} rate of {fell.get('market')} in funnel")
        if not (fell.get("last") or 0) < (fell.get("prev") or 0):
            out.append("fell: the rate did not fall")
    for i, c in enumerate(_list(doc, "caps")):
        left, daily = max(0, (c.get("cap") or 0) - (c.get("spent") or 0)), c.get("daily_budget")
        if c.get("left") != left:
            out.append(f"caps[{i}]: left {c.get('left')}, cap - spent gives {left}")
        if c.get("days_left") != (left // daily if daily else None):
            out.append(f"caps[{i}]: days_left {c.get('days_left')}, left / daily_budget gives {left // daily if daily else None}")
    floor = ((doc.get("params") or {}).get("weekly_low_stock_days") or {}).get("value")
    for i, v in enumerate(_list(doc, "stock")):
        if "units_since" in v and "since" not in doc:
            out.append(f"stock[{i}]: units_since without the document's since")
        out += [f"stock[{i}]: {k}, and the orders could not be read" for k in ("units", "units_since") if shop.get("last") is None and v.get(k) is not None]
        if v.get("level") == "low" and (v.get("days_left") is None or (floor is not None and v["days_left"] >= floor)):
            out.append(f"stock[{i}]: low with days_left {v.get('days_left')}, the floor is {floor if floor is not None else 'the default'}")
        stock, units = v.get("stock") or 0, v.get("units")
        want = 0 if stock <= 0 else stock * 7 // units if units else None
        if v.get("days_left") != want:
            out.append(f"stock[{i}]: days_left {v.get('days_left')}, stock / units a day gives {want}")
        if (v.get("level") == "out") != (stock <= 0):
            out.append(f"stock[{i}]: level {v.get('level')} with {stock} on hand")
    changes = _list(doc, "changes")
    for i, c in enumerate(changes):
        a, b = _when(c.get("first_at")), _when(c.get("last_at"))
        if a and b and (a > b or (c.get("times") == 1 and a != b)):
            out.append(f"changes[{i}]: first_at {c['first_at']} and last_at {c['last_at']} do not fit {c.get('times')} change(s)")
        if a and b and isinstance(c.get("times"), int) and (b - a) / datetime.timedelta(days=1) > c["times"] - 1 > 0:
            out.append(f"changes[{i}]: {c['times']} changes at most a day apart do not reach from {c['first_at']} to {c['last_at']}")
        ends = [c.get(k) for k in ("before", "after")]
        if "peak" in c and (None in ends or c["peak"] <= max(ends)):
            out.append(f"changes[{i}]: peak {c['peak']} is not above both before and after")
        if (c.get("action") in ("daily_budget", "cap")) != ("before" in c and "after" in c) or ("before" in c) != ("after" in c):
            out.append(f"changes[{i}]: before and after belong to daily_budget and cap, both of them")
    times = [_when(c.get("first_at")) for c in changes]
    if None not in times and times != sorted(times):
        out.append("changes: not the oldest first")
    for i, c in enumerate(_list(doc, "clashes")):
        at = [n for n in _list_of(c, "changes") if isinstance(n, int)]
        if any(not 0 <= n < len(changes) for n in at):
            out.append(f"clashes[{i}]: points at no row of changes")
        elif not {"person", "program"} <= {changes[n].get("actor") for n in at}:
            out.append(f"clashes[{i}]: a person and the program are not both in it")
        else:
            out += _clash_problems(f"clashes[{i}]", c, [changes[n] for n in at])
    return out + _echoed(doc)


# contract -> its rules; each takes (Rules, document)
RULES = {"handoff.originals/1": (_originals, lambda r, d: _originals_items(d)),
         "handoff.scenes/1": (_scenes,),
         "image.recipe/1": (_image_recipe,),
         "shelf.delivery/1": (_delivery, lambda r, d: _delivery_note(d)),
         "handoff.batch/1": (_batch, lambda r, d: _batch_families(d)),
         "creative.learnings/1": (_learnings, lambda r, d: _outcomes(d)),
         "ads.demand/1": (lambda r, d: _demand(d),),
         "ads.results/2": (lambda r, d: _results(d),),
         "catalog/1": (lambda r, d: _catalog(d),),
         "shop.costs/1": (lambda r, d: _costs(d),),
         "creative.brief/1": (_briefs,),
         "creative.breakdown/1": (lambda r, d: _breakdown(d),),
         "recipe.library/1": (lambda r, d: _recipe_library(d),),
         "console.page/1": (lambda r, d: _console(d),),
         "remake.brief/1": (lambda r, d: _remake(d),),
         "recipe/1": (lambda r, d: _recipe(d),),
         "recipe/2": (lambda r, d: _recipe(d) + _recipe_videos(d),),
         "creative.order/1": (lambda r, d: _orders(d),),
         "video.reuse_result/1": (lambda r, d: _reuse_result(d),),
         "brochure.delivery/1": (lambda r, d: _brochure(d),),
         "vrec.sentences/1": (lambda r, d: _sentences(d),),
         "recipe.slots/1": (lambda r, d: _slots(d),),
         "voice.order/1": (lambda r, d: _ids_once(d) + _voice_orders(d),),
         "voice.clone_order/1": (lambda r, d: _ids_once(d),),
         "gpu.order/1": (lambda r, d: _ids_once(d),),
         "whiteboard.recipe/1": (lambda r, d: _wb_forms(d),),
         "kb.writes/1": (lambda r, d: _kb_writes(d),),
         "site.changes/1": (lambda r, d: _site_changes(d),),
         "site.content/1": (lambda r, d: _site_content(d),),
         "site.edits/1": (lambda r, d: _site_edits(d),),
         "site.page_task/1": (lambda r, d: _page_task(d),),
         "site.page_result/1": (lambda r, d: _page_result(d),),
         "amazon.advice/1": (lambda r, d: _amazon_advice(d),),
         "approval.card/1": (lambda r, d: _approval_card(d),),
         "approval.result/1": (lambda r, d: _approval_result(d),),
         "amazon.changes/1": (lambda r, d: _amazon_changes(d),),
         "meta.changes/1": (lambda r, d: _meta_changes(d),),
         "kb.receipts/1": (lambda r, d: _kb_receipts(d),),
         "kb.changes/1": (lambda r, d: _kb_changes(d),),
         "ads.library/1": (lambda r, d: _ads_library(d),),
         "posts.library/1": (lambda r, d: _posts_library(d),),
         "motion.cards/1": (lambda r, d: _motion_cards(d),),
         "competitors.list/1": (lambda r, d: _competitors(d),),
         "company.lookup/1": (lambda r, d: _lookups(d) + _emails(d, ""),),
         "company.profile/1": (lambda r, d: _profiles(d) + _emails(d, ""),),
         "prospect.list/1": (lambda r, d: _prospects(d),),
         "brand.dealers/1": (lambda r, d: _dealers(d) + _emails(d, ""),),
         "lead.verdict/1": (lambda r, d: _verdict(d) + _emails(d, ""),),
         "scoring.rules/1": (lambda r, d: _scoring(d) + _scoring_trial(d),),
         "lead.stages/1": (lambda r, d: _emails(d, ""),),
         "lead.progress/1": (lambda r, d: _emails(d, ""),),
         "lead.feedback/1": (lambda r, d: _emails(d, "") + _phones(d) + _feedback(d),),
         "scoring.choices/1": (lambda r, d: _emails(d, "") + _choices(d),),
         "overlay.elements/1": (lambda r, d: _overlay_elements(_list(d, "elements"), "elements"),),
         "overlay.order/1": (lambda r, d: _overlay_order(d),),
         "overlay.result/1": (lambda r, d: _overlay_result(d),),
         "mail.replies/1": (lambda r, d: _replies(d) + _emails(d, ""),),
         "mail.sends/1": (lambda r, d: _sends(d) + _emails(d, ""),),
         "form.sends/1": (lambda r, d: _sends(d) + _emails(d, ""),),
         "media.rates/1": (lambda r, d: _media_rates(d),),
         "media.orders/1": (lambda r, d: _media_orders(d, "orders"),),
         "media.order_action/1": (lambda r, d: _sends(d) + _media_orders(d, "changes") + _order_actions(d) + _emails(d, ""),),
         "tracking.events/1": (lambda r, d: _tracking_events(d),),
         "tracking.findings/1": (lambda r, d: _tracking_findings(d),),
         "tracking.purchases/1": (lambda r, d: _purchases(d),),
         "tracking.orders_check/1": (lambda r, d: _orders_check(d),),
         "ads.week_reads/1": (lambda r, d: _week_reads(d),),
         "ads.weekly/1": (lambda r, d: _ads_weekly(d),)}


def problems(cid: str, document: object, *, read: bool = False, vocab: pathlib.Path = VOCAB) -> list[str]:
    """What the document breaks of the rules written here for `cid`; [] also for a contract that has none."""
    rules = RULES.get(cid)
    if rules is None:
        return []
    if not isinstance(document, dict):
        return ["the document is not an object"]
    r, out = Rules(vocab, read), []
    for rule in rules:
        try:
            out += rule(r, document)
        except OverflowError:               # the schemas set no upper limit; the other rules still say what they find
            out.append("a number is too large to be checked")
    return out


def load(path: pathlib.Path) -> object:
    """A contract file as an object: the first line may be the contract's mark (`# <id>/<version>`). A TSV file reads as
    {"rows": [{column: cell}]}."""
    text = path.read_text(encoding="utf-8")
    if text.startswith("#"):
        text = text.split("\n", 1)[1]
    if text.lstrip().startswith(("{", "[")):
        return json.loads(text)
    lines = [line.rstrip("\r").split("\t") for line in text.split("\n") if line.strip()]
    if not lines or len(lines[0]) < 2:
        raise ValueError("neither JSON nor a TSV with a header")
    return {"rows": [dict(zip(lines[0], row)) for row in lines[1:]]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("contract", help="contract id, e.g. shelf.delivery/1")
    ap.add_argument("document", type=pathlib.Path)
    ap.add_argument("--read", action="store_true", help="a reader's check: a retired word reads as what replaced it")
    args = ap.parse_args(argv)
    if args.contract not in RULES:
        print(f"contract_rules: no rules written for {args.contract} (it has: {', '.join(sorted(RULES))})", file=sys.stderr)
        return 2
    try:
        found = problems(args.contract, load(args.document), read=args.read)
    except (OSError, ValueError, IndexError) as e:
        print(f"contract_rules: {args.document}: {e}", file=sys.stderr)
        return 2
    for p in found:
        print(p)
    print(f"contract_rules: {len(found)} problem(s)" if found else "contract_rules: clean")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
