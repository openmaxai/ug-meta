#!/usr/bin/env python3
"""contract_rules.py — the x-rules of a contract that JSON Schema keywords cannot say, as code (protocol 12.2, #26, #27).

    python3 contract_rules.py <contract id> DOCUMENT [--read]     e.g. shelf.delivery/1 note.json

Exit 0: no problem; 1: problems, one a line. The document is checked against these rules only, not against its schema
(contract_check validates the shape). A writer's check by default: a retired word is a problem. `--read` takes a retired word
as the words that replaced it, which is what a reader does.

The words come from vocab/ beside this folder (scene-words, creative-attrs); nothing here keeps a second copy of them. The rules
are those of the contracts a role step uses (#43): a contract with none is not listed. A pack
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
OWN_ATTRS = ("content_kind", "voice", "talent", "person_style", "motion", "head", "view", "ground")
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
            kind = self.attr_words.fields["content_kind"].get(said.get("content_kind"), {})
            if kind.get("says"):
                out.append(f"{where}: talent ai_person with content_kind {said['content_kind']}, which states "
                           f"{'an opinion' if kind['says'] == 'opinion' else 'a result'}: a generated person gives none")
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
        for key in ("originals", "clips"):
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


# ---------------------------------------------------------------- the cross-field rules of the contracts a role step uses (#27)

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
    if doc.get("placeholders") and "creative" not in doc:
        out.append("placeholders: only on the note of a creative")
    if any(s.get("creative") == doc.get("creative") for s in _list(doc, "stop") if isinstance(s, dict)) and "creative" in doc:
        out.append("stop: names older creatives, never the one this note delivers")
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


def _briefs(doc: dict) -> list[str]:
    out = [f"briefs: brief_id {x} twice" for x in _twice([b.get("brief_id") for b in _list(doc, "briefs")])]
    for b in _list(doc, "briefs"):
        look = b.get("look") if isinstance(b.get("look"), dict) else {}
        if (look.get("ground") == "plain") != ("ground_colour" in look):
            out.append(f"brief {b.get('brief_id')}: look.ground_colour goes with ground plain, and only with it")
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
            if scene.get("action") and not scene.get("speaks"):
                out.append(f"{where}.creatives[{j}].scenes[{k}].action: only a piece that `speaks` has one")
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
    return [f"ops: op {x} twice" for x in _twice([o.get("op") for o in _list(doc, "ops")])]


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


def _run_days(ad: dict, where: str) -> list[str]:
    """run_days and run_days_as_of come together, only for an ad with a source_start, and the count is the days from one to the other, both included (#190)."""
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
    """An id and a file once in the plan; a change that leaves its file as it is is no change."""
    rows = _list(doc, "changes")
    out = [f"changes: {key} {x} twice" for key in ("id", "file") for x in _twice([c.get(key) for c in rows])]
    for i, c in enumerate(rows):
        after = c.get("after")
        new = hashlib.sha256(after.encode("utf-8")).hexdigest() if isinstance(after, str) else c.get("after_sha256")
        if c.get("before") == new:
            out.append(f"changes[{i}]: {c.get('file')} stays as it is")
    return out


def _amazon_changes(doc: dict) -> list[str]:
    """An id and an object once in the plan; a change that changes nothing is no change; a change to a campaign names no target."""
    rows = _list(doc, "changes")
    out = [f"changes: id {x} twice" for x in _twice([c.get("id") for c in rows])]
    seen = set()
    for i, c in enumerate(rows):
        kind = str(c.get("kind"))
        campaign = kind in ("set_budget", "pause_campaign")
        if kind.startswith("add_"):
            key = (kind, c.get("ad_group_id"), c.get("match"), str(c.get("text") or c.get("asin")).casefold())
        else:
            key = (kind, c.get("campaign_id") if campaign else c.get("target_id"))
        if key in seen:
            out.append(f"changes[{i}]: its object is changed twice")
        seen.add(key)
        if c.get("before") == c.get("after"):
            out.append(f"changes[{i}]: it stays as it is")
        if campaign and ("target_id" in c or "ad_group_id" in c):
            out.append(f"changes[{i}]: {kind} is for the whole campaign, but names an ad group or a target")
    return out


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
         "creative.brief/1": (lambda r, d: _briefs(d),),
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
         "amazon.changes/1": (lambda r, d: _amazon_changes(d),),
         "kb.receipts/1": (lambda r, d: _kb_receipts(d),),
         "kb.changes/1": (lambda r, d: _kb_changes(d),),
         "ads.library/1": (lambda r, d: _ads_library(d),)}


def problems(cid: str, document: object, *, read: bool = False, vocab: pathlib.Path = VOCAB) -> list[str]:
    """What the document breaks of the rules written here for `cid`; [] also for a contract that has none."""
    rules = RULES.get(cid)
    if rules is None:
        return []
    if not isinstance(document, dict):
        return ["the document is not an object"]
    r = Rules(vocab, read)
    return [p for rule in rules for p in rule(r, document)]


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
