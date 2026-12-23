"""The ad texts: written by a formula and checked by the capability adcopy, said yes to by the client (flow 11), kept here by product. A set is
{"bodies", "titles", "descriptions"}, each text {"text", "formula", "until"?}; one kept before there were formulas is the text alone.
{title} and {brand} are filled in here."""

import json
from pathlib import Path

from . import Refusal

CHANNELS = json.loads(Path(__file__).with_name("channels.json").read_text("utf-8"))          # what adcopy is told of Meta's fields (channels/1)
FIELDS = {"primary_text": "bodies", "headline": "titles", "description": "descriptions"}
LIMITS = {FIELDS[r["field"]]: (r["max_chars"], r["max_count"]) for r in CHANNELS["copy"]}
WRITE = "openmax-meta import adcopy.proposals/1 FILE ID ..."


def take(decks, doc, ids):
    """`decks` with the texts of an adcopy.proposals/1 document the client said yes to; `ids` ["all"]: every one written by a formula. The fields
    given of a product go in place of what it had there."""
    rows = {p.get("base_id") or p["id"]: p for p in doc["proposals"] if p["placement"] == "meta_feed" and p["field"] in FIELDS and p["status"] != "blocked" and p.get("angle") and p.get("item")}
    ids = list(rows) if ids == ["all"] else ids
    if lost := [i for i in ids if i not in rows]:
        raise Refusal("unknown_text", f"文件里没有这些按公式写的文案：{'、'.join(lost[:5])}", WRITE)
    new = {}
    for p in (rows[i] for i in dict.fromkeys(ids)):
        until = (p.get("source") or {}).get("until")
        new.setdefault(p["item"], {}).setdefault(FIELDS[p["field"]], []).append({"text": p["text"], "formula": p["angle"], **({"until": until} if until else {})})
    out = {**decks, **{item: {**decks.get(item, {}), **deck} for item, deck in new.items()}}
    bad = [f"{item} 还没有{name}" for item in new for kind, name in (("bodies", "正文"), ("titles", "标题")) if not out[item].get(kind)]
    bad += [f"{item} 的 {kind} 最多 {LIMITS[kind][1]} 条" for item, deck in new.items() for kind, texts in deck.items() if len(texts) > LIMITS[kind][1]]
    if not new or not all(any(isinstance(x, str) or not x.get("until") for x in (out.get("default") or {}).get(kind, ())) for kind in LIMITS):
        bad.append("还要有一套 default（通用的），正文、标题、描述各至少一条没有截止日的")
    if bad:
        raise Refusal("bad_texts", "；".join(bad[:10]), WRITE)
    return out


def _fill(text, title, brand, high):
    """The text with the product's name in it; a name too long for the line is cut at a word."""
    out = text.replace("{brand}", brand)
    room = max(0, high - len(out.replace("{title}", "")))
    if "{title}" in out and len(title) > room:
        title = title[:room].rsplit(" ", 1)[0] if " " in title[:room] else title[:room]
    return out.replace("{title}", title).strip()[:high]


def deck(decks, product, title, brand, today):
    """({kind: the texts of a new ad}, {text: [formula, last day]}): the product's own where it has them, else the shared ones; none past its last
    day. `title` is the name people see."""
    out, said = {}, {}
    for kind, (high, _n) in LIMITS.items():
        for rows in ((decks.get(item) or {}).get(kind) or [] for item in (product["handle"], "default")):
            rows = [x if isinstance(x, dict) else {"text": x} for x in rows]
            live = {_fill(x["text"], title, brand, high): [x.get("formula"), x.get("until")] for x in rows if x.get("until", "ongoing") >= today.isoformat()}          # a word sorts after a date
            if live:
                out[kind], said = list(live), {**said, **live}
                break
        else:
            raise Refusal("no_texts", "没有能用的广告文案，没有建新广告", WRITE)
    return out, said
