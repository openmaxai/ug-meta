"""Which products may be advertised, by kind (flow 7 "看每款属于哪一类、能不能投", R56): the client says once which kinds of what they sell may be advertised. What comes
new is sorted by the same words; what fits no kind is not advertised before the client said so. The words are each shop's own and lie in its settings; none are written here."""

import re

from . import Refusal, Unclear, shelf
from .words import tr

FILE = "openmax-meta kinds --file FILE --dry"
PARTS = ("types", "tags", "words")
NOT_ADS = ("wholesale", "b2b", "trade", "subscription", "gift card", "gift", "sample", "course", "workshop", "class", "deposit", "shipping", "批发", "订阅", "赠品", "礼品卡", "课程", "样品", "押金", "运费", "定金")          # only for the first proposal: the client decides
OFF, UNCLEAR, UNREAD = "kind", "unclear", "unread"          # why a product is not advertised, beside the client's own "client"
SAID = {OFF: "属于「{}」，客户说这一类不投", UNCLEAR: "分不清是哪一类，等客户说一句", UNREAD: "标签和类型没有读到，先不投"}


def _word(x):
    return " ".join(str(x).split()).casefold()


def clean(doc):
    """[{"name", "on", "match"}] as the file says it, in its order."""
    rows, bad, names = doc.get("kinds") if isinstance(doc, dict) else doc, [], set()
    for x in rows if isinstance(rows, list) else ():
        name = x.get("name") if isinstance(x, dict) else None
        if not isinstance(name, str) or not name.strip() or _word(name) in names:
            bad.append(tr("每一类都要有自己的 name"))
            continue
        names.add(_word(name))
        match = x.get("match")
        if not isinstance(x.get("on"), bool):
            bad.append(tr("「{name}」要写 on：true（能投）或 false（不投）", name=name))
        if not isinstance(match, dict) or not match or not set(match) <= set(PARTS) or not all(isinstance(v, list) and v and all(isinstance(w, str) and w.strip() for w in v) for v in match.values()):
            bad.append(tr("「{name}」的 match 要写怎么认出它，例如 {{\"types\": [\"Coffee\"], \"tags\": [\"retail\"], \"words\": [\"beans\"]}}，至少一样", name=name))
    if bad or not isinstance(rows, list) or not rows:
        raise Refusal("bad_kinds", tr("；").join(dict.fromkeys(bad)) or tr('要写成 {"kinds": [{"name": "咖啡豆", "on": true, "match": {"types": ["Coffee"]}}]}'), FILE)
    return [{"name": x["name"].strip(), "on": x["on"], "match": x["match"]} for x in rows]


def _has(word, text):
    """A word of letters counts only as a whole word, or "sub" would be found in "subtle"."""
    word = _word(word)
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(word)}s?(?![a-z0-9])", text)) if word.isascii() else word in text


def _fits(kind, p):
    m, text = kind["match"], _word(f"{p['title']} {p['handle'].replace('-', ' ')}")
    return p["type"] is not None and _word(p["type"]) in map(_word, m.get("types", ())) or bool({*map(_word, p["tags"] or ())} & {*map(_word, m.get("tags", ()))}) or any(_has(w, text) for w in m.get("words", ()))


def unread(kinds, p):
    """The shop's file does not say what a kind goes by: this product cannot be sorted. A type that is not there may be one the shop never gave; tags are always there once read."""
    return p["tags"] is None and any("tags" in k["match"] or "types" in k["match"] and p["type"] is None for k in kinds)


def _named(book, p):
    return next((v for h, v in (book or {}).items() if h in p["names"]), None)


def of(s, p, had=None):
    """The kind of a product, or None when it fits none. A kind that is off goes before one that is on. `had`: what it was, for when it cannot be read now."""
    names = {k["name"] for k in s["kinds"]}
    if put := _named(s.get("placed"), p):           # into a kind that is gone: nobody knows, so the client is asked
        return put if put in names else None
    if unread(s["kinds"], p):
        return had if had in names else None
    hits = [k for k in s["kinds"] if _fits(k, p)]
    return next((k["name"] for k in hits if not k["on"]), hits[0]["name"] if hits else None)


def barred(s, cc, p, had=None):
    """Why the client does not want this product advertised in the country, or None. What they said of the one product goes before its kind."""
    if any({"*", cc} & {*where} for h, where in s["excluded"].items() if str(h).strip().lower() in p["names"]):
        return "client"
    if not s.get("kinds") or {"*", cc} & {*(_named(s.get("allowed"), p) or ())}:
        return None
    if (name := of(s, p, had)) is None:
        return UNREAD if unread(s["kinds"], p) else UNCLEAR
    return None if next(k["on"] for k in s["kinds"] if k["name"] == name) else OFF


def why(s, p, code, had=None):
    return tr("客户不投这款") if code == "client" else tr(SAID[code]).format(of(s, p, had))


def sort(r, products):
    """Write down the kind of every product; what the shop put up since the last round is told, once, with the morning's message. The first time nothing is new."""
    if not r.s.get("kinds"):
        return
    book, first = r.state["sorted"], not r.state["sorted"]
    if dark := [p for p in products.values() if unread(r.s["kinds"], p) and _named(r.s.get("placed"), p) is None]:
        r.bad("shop", "kinds", tr("店铺的数据里没有 {n} 款商品的标签和类型，分不出是哪一类：原来能投的照旧，新上的先不投", n=len(dark)))
    for pid, p in products.items():
        had = book.get(pid)
        if unread(r.s["kinds"], p) and _named(r.s.get("placed"), p) is None:
            continue
        name = of(r.s, p)
        if not had or had["kind"] != name:
            fresh = not first and not had
            book[pid] = {"kind": name, "new": fresh and name is not None and barred(r.s, "*", p) is None, "told": False}
            if book[pid]["new"]:
                r.did(tr("商品"), tr("新上的「{label}」算「{name}」，这一类能投", label=shelf.label(p), name=name))


def had(state, pid):
    return (state["sorted"].get(pid) or {}).get("kind")


def unsure(s, state):
    """{product id: its name} of what waits for the client's word, in any country."""
    return {pid: g["name"] for land in state["goods"].values() for pid, g in land.items() if g["why"] == UNCLEAR} if s.get("kinds") else {}


def news(s, state, asked):
    """(what the morning's message says of new products, what to write down once it was sent). asked: the question about what is unclear was in the message."""
    names = {pid: g["name"] for land in state["goods"].values() for pid, g in land.items()}
    may = {pid for land in state["goods"].values() for pid, g in land.items() if g["why"] not in ("client", OFF, UNCLEAR, UNREAD)}          # the client may have said no since
    new = [tr("{x}（{kind}）", x=names[pid], kind=x['kind']) for pid, x in state["sorted"].items() if x["new"] and pid in may]

    def sent():
        waits = unsure(s, state)
        for pid, x in state["sorted"].items():
            x.update(new=x["new"] and pid not in names, told=x["told"] or asked and pid in waits)
    return "\n\n" + tr("新上的 {n} 款能投，有货就进目录广告：", n=len(new)) + tr("、").join(new[:5]) + (tr("……") if len(new) > 5 else "") if new else "", sent


# --- the client's word ---
def shop(hub, now):
    try:
        return shelf.catalog(hub, now)
    except Unclear as e:
        raise Refusal("no_shop", tr("{e}。没有改", e=e), tr("装好店铺数据包，让它先交一次商品数据")) from None


def one(products, word, again):
    hits = shelf.called(products, word)
    if len(hits) != 1:
        raise Refusal("which_product" if hits else "no_product", tr("有 {n} 款都叫「{word}」：{list}，要说是哪一款", n=len(hits), word=word, list=tr('、').join(p['handle'] for p in hits)) if hits else tr("店铺里没有「{word}」这款商品，用商品链接最后那一段", word=word), again)
    return hits[0]


def change(s, args, doc, products):
    """The settings with one word of the client on kinds in them: a whole new list, a kind on or off, or one product put into a kind."""
    s = {**s}
    if doc is not None:
        was, s["kinds"] = s.get("kinds") or [], clean(doc)
        if s.get("placed"):                         # a kind with another name and the same words is the same kind
            now = {k["name"]: next((x["name"] for x in s["kinds"] if x["match"] == k["match"]), k["name"]) for k in was if k["name"] not in {x["name"] for x in s["kinds"]}}
            s["placed"] = {h: now.get(v, v) for h, v in s["placed"].items()}
        if dark := sum(unread(s["kinds"], p) for p in products.values()):
            raise Refusal("not_read", tr("店铺的数据里没有 {dark} 款商品的标签和类型，按它们分不了类。没有改", dark=dark), tr("升级店铺数据包，让它再交一次商品数据；或者 match 里只用 words"))
        return s
    if not s.get("kinds"):
        raise Refusal("no_kinds", tr("还没有和客户分过类"), "openmax-meta kinds")
    names = {_word(k["name"]): k["name"] for k in s["kinds"]}
    verb, rest = (args[0], args[1:]) if args else ("", [])
    if verb not in ("on", "off", "put") or len(rest) != (2 if verb == "put" else 1):
        raise Refusal("bad_order", tr("写 on 类名、off 类名，或者 put 商品 类名"), "openmax-meta kinds")
    if (name := names.get(_word(rest[-1]))) is None:
        raise Refusal("no_kind", tr("没有「{x}」这一类。现在有：{list}", x=rest[-1], list=tr('、').join(names.values())), "openmax-meta kinds")
    if verb == "put":
        p = one(products, rest[0], f"openmax-meta kinds put HANDLE {name}")
        s["placed"] = {**{h: v for h, v in s.get("placed", {}).items() if h not in p["names"]}, p["handle"].strip().lower(): name}
        s["allowed"] = {h: v for h, v in s.get("allowed", {}).items() if h not in p["names"]}          # the newer word counts
    else:
        s["kinds"] = [{**k, "on": verb == "on"} if k["name"] == name else k for k in s["kinds"]]
    return s


def differ(old, new, products, state):
    """What a change stops and what it lets in: {"stops": [names], "starts": [names], "unclear": [names], "stay": [names]: of a kind that is off, advertised by the client's word for the one product}. What runs now stands first."""
    runs = {pid for land in state["goods"].values() for pid, g in land.items() if g["on"]}
    was, now = ({(pid, cc): barred(x, cc, p, had(state, pid)) for pid, p in products.items() for cc in x["countries"]} for x in (old, new))
    def names(keys):
        return [shelf.label(products[pid]) for pid in sorted({pid for pid, _cc in keys}, key=lambda pid: (pid not in runs, shelf.label(products[pid])))]
    return {"stops": names(k for k in was if not was[k] and now[k]), "starts": names(k for k in was if was[k] and not now[k]), "unclear": names(k for k in now if now[k] == UNCLEAR),
            "stay": names(k for k in now if not now[k] and barred({**new, "allowed": {}}, k[1], products[k[0]], had(state, k[0])) == OFF)}


def table(s, products, state):
    """Each kind with how many products it has and some of them, and what fits none."""
    got = {k["name"]: [] for k in s["kinds"]}
    lost = []
    for pid, p in products.items():
        got.get(of(s, p, had(state, pid)), lost).append(shelf.label(p))
    return {"kinds": [{**k, "products": len(got[k["name"]]), "examples": sorted(got[k["name"]])[:3]} for k in s["kinds"]], "unclear": sorted(lost), "placed": s.get("placed", {}), "allowed": s.get("allowed", {})}


def propose(products):
    """A first list to go through with the client: one kind for each type the shop files its products under, and what looks like no advertising apart. Every sign a
    product shows gets its kind, not the first alone: the next product may have only the other one."""
    off, types, lost = {}, {}, []
    for pid, p in products.items():
        signs = [("tags", t) for t in p["tags"] or () if any(_has(w, _word(t)) for w in NOT_ADS)]
        signs += [("types", p["type"])] * (p["type"] is not None and any(_has(w, _word(p["type"])) for w in NOT_ADS))
        text = _word(f"{p['title']} {p['handle'].replace('-', ' ')}")
        for w in sorted(NOT_ADS, key=len, reverse=True):
            if _has(w, text):
                signs.append(("words", w))
                text = text.replace(w, " | ")          # "gift card" is not a "gift" as well
        for part, name in dict.fromkeys(signs):
            off.setdefault((part, _word(name)), (name, {}))[1][pid] = p
        if not signs and p["type"] is not None:
            types.setdefault(_word(p["type"]), (p["type"], []))[1].append(p)
        elif not signs:
            lost.append(shelf.label(p))
    rows = [(name, False, part, name, [*ps.values()]) for (part, _w), (name, ps) in off.items()] + [(name, True, "types", name, ps) for name, ps in types.values()]
    names = [_word(x[0]) for x in rows]
    return {"kinds": [{"name": name if names.count(_word(name)) == 1 else tr("{name}（{x}）", name=name, x={'tags': tr('标签'), 'types': tr('类型'), 'words': tr('名字')}[part]), "on": on, "match": {part: [w]}, "products": len(ps), "examples": sorted(shelf.label(p) for p in ps)[:3]} for name, on, part, w, ps in rows],
            "unclear": sorted(lost), "not_read": sum(p["tags"] is None and p["type"] is None for p in products.values())}
