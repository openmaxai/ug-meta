"""The ad texts (R32, R41): the client's own first, word for word, then those written by a formula that the client said yes to, up to what an ad
holds. They are kept in the client's knowledge base alone, a page for each product; the capability adcopy reads the pages and hands over the whole
set, which is read here every time. {title} and {brand} are filled in here, in the texts that are not the client's."""

import json
from pathlib import Path

from . import Refusal, shelf
from .words import tr

CHANNELS = json.loads(Path(__file__).with_name("channels.json").read_text("utf-8"))          # what adcopy is told of Meta's fields (channels/1)
FIELDS, NAMES = {"primary_text": "bodies", "headline": "titles", "description": "descriptions"}, {"bodies": "正文", "titles": "标题", "descriptions": "描述"}
LIMITS = {FIELDS[r["field"]]: (r["max_chars"], r["max_count"], r["refused_above"]) for r in CHANNELS["copy"]}
CLIENT, SHARED = "client", "default"          # whose words a text is; the item of the texts that go for every product
WRITE = "openmax-adcopy export adcopy.proposals/1 --agreed --json"
WHY = {"page_country_unknown": "写的国家认不出来", "page_day_unknown": "最后一天要写成 2026-12-31 这样"}


def agreed(hub):
    """Everything the client keeps for the ads, as adcopy read it from the pages last."""
    try:
        if (doc := shelf.newest(hub, "adcopy.proposals", "adcopy.agreed*")) and (doc["agreed"] is not True or not all(p["item"] and p["text"] and p["status"] for p in doc["proposals"])):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise Refusal("texts_unread", tr("客户的广告文案读不了（{name}），没有建新广告", name=type(e).__name__), WRITE) from None
    if not doc or not doc["proposals"]:
        raise Refusal("no_texts", tr("知识库里还没有广告文案，没有建新广告"), WRITE)
    return {**doc, "proposals": [p for p in doc["proposals"] if p["placement"] == "meta_feed" and p["field"] in FIELDS]}


def refused(doc):
    """{number: what to tell} of the client's own texts that no ad can carry."""
    def why(p):
        n = LIMITS[FIELDS[p["field"]]][2]
        return tr("有 {length} 个字，Meta 最多收 {n} 个", length=p['length'], n=n) if p["length"] > n else tr("、").join(dict.fromkeys(tr(WHY[f["check"]]) if f["check"] in WHY else f["message"] for f in p.get("findings") or () if f["severity"] == "block"))
    return {p["id"]: tr("客户给{x}写的{x2}「{x3}」没有用上：{x4}", x=tr('所有商品') if p['item'] == SHARED else tr('「') + p['item'] + tr('」'), x2=tr(NAMES[FIELDS[p['field']]]), x3=p['text'][:30], x4=why(p)) for p in doc["proposals"] if p.get("origin") == CLIENT and p["status"] == "blocked"}


def _fill(text, title, brand, high):
    """The text with the product's name in it; a name too long for the line is cut at a word."""
    out = text.replace("{brand}", brand)
    room = max(0, high - len(out.replace("{title}", "")))
    if "{title}" in out and len(title) > room:
        title = title[:room].rsplit(" ", 1)[0] if " " in title[:room] else title[:room]
    return out.replace("{title}", title).strip()[:high]


def deck(doc, names, country, title, brand, today):
    """({kind: the texts of an ad, the one to lead first}, {text: [formula, or whose, last day]}). The client's before ours, those for this
    country before those for any, the product's before those for every product; none past its last day. `names`: what the product is called by;
    `title`: the name people see. Where the client wants only their own, none of ours is put beside them."""
    alone = any(i.lower() in (*names, SHARED) for i in doc.get("own_only") or ())
    rows = sorted((p for p in doc["proposals"] if p["item"].lower() in (*names, SHARED) and p["status"] != "blocked" and (p.get("origin") == CLIENT or not alone)
                   and country in (p.get("countries") or [country]) and (p.get("until") or "ongoing") >= today.isoformat()),          # a word sorts after a date
                  key=lambda p: (p.get("origin") != CLIENT, not p.get("countries"), p["item"] == SHARED))
    out, said = {}, {}
    for kind, (high, most, _refused) in LIMITS.items():
        for p in (p for p in rows if FIELDS[p["field"]] == kind and len(out.get(kind, ())) < most):
            text = p["text"] if (own := p.get("origin") == CLIENT) else _fill(p["text"], title, brand, high)
            if text and text not in out.setdefault(kind, []) and len(out[kind]) < most:
                out[kind].append(text)
                said[text] = [CLIENT if own else p.get("angle"), p.get("until")]
        if not out.get(kind):
            raise Refusal("no_texts", tr("「{title}」在 {country} 没有能用的{x}", title=title, country=country, x=tr(NAMES[kind])) + (tr("（客户说只用自己的）") if alone else "") + tr("，没有建新广告"), WRITE)
    return out, said
