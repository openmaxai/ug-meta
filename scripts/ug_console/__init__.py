"""The client's console of a paid channel: `draw(data)` lays plain JSON data out as one HTML document, `check(data)` raises `BadData` naming
the field that is wrong. Standard library only. No script in the page: the menu, the range and the market are radio buttons.

The library knows no platform: words are country, product, creative. It judges nothing: every verdict, conclusion, question and reply word
comes in the data, already written, and every text is escaped here. Money arrives as ready-made text (or whole minor units where a chart
needs a size); there is no float for money anywhere. Pictures come as data addresses. The shape, in one place (a key that starts with `?` may
be left out; ids are letters, digits, `_` or `-`, up to 24; `*` is the wildcard of a pick):

    data  = {"title": str, "?lines": [str], "ranges": [{"id", "name"}], "markets": [{"id", "name"}], "views": [VIEW], "?pictures": {key: "data:image/..."}}
    VIEW  = {"id", "name", "?badge": int, "blocks": [BLOCK]}        the first view is shown first; the badge is a count beside the name
    BLOCK = one of (`**x**` in a lead is bold)
      {"type": "lead",   "text"}                                     the conclusion a view starts with
      {"type": "note",   "text"}                                     a small grey line
      {"type": "asks",   "items": [{"tag", "title", "why", "?do", "?say"}]}   cards; the first 6 show, the rest fold. `say` is the words to reply
      {"type": "lists",  "lists": [{"title", "items": [{"name", "text", "?picture": key}]}]}
      {"type": "groups", "groups": [{"title", "tone": good|bad|gap|wait, "?unit", "?rows": [ROW], "?cards": [CARD]}]}
      {"type": "table",  "head": [str], "rows": [[str]], "?title", "?align": "lrr..."}   l or r a column; the default is l, then r
      {"type": "kpis",   "items": [{"label", "value", "?delta"}], "?note"}
      {"type": "chart",  "caption", "columns": [{"label", "tip", "a": int, "b": int}]}  a is drawn as columns, b as a line, on one scale
      {"type": "counts", "items": [{"value", "label", "?hot": bool}], "?title"}
      {"type": "logs",   "items": [{"title", "lines": [str], "?open": bool}]}   folding lists
      {"type": "posts",  "posts": [POST], "?unread": [{"account", "reason"}]}   every post a read brought, one card each, turned over in batches
      {"type": "recipes", "recipes": [RECIPE], "?waiting": [{"title", "text", "?case": CASE}], "?waiting_title"}   what to learn and how to shoot it; `waiting`
                                                                     is what is no recipe yet, and why: with a `case` it is a card with its pictures and link
      {"type": "pick",   "by": {range id | "*": {market id | "*": [BLOCK]}}}   one choice of range and market shows one list of blocks
    ROW   = {"name", "cells": [{"label", "value", "?note"}], "?next", "?text", "?cards": [CARD]}     a folding line; the cards are under it
    CARD  = {"name", "big", "?tag", "?big_note", "?note", "?picture": key, "?steps": [{"label", "value", "?note", "?hot": bool}]}
                                                                       `steps`: how far people went, a line each (carts, checkouts, orders; or forms opened
                                                                       and sent); `hot` is a line worth a look. Which steps and which are hot the caller says
    POST  = {"account", "post_url", "?posted_at": "YYYY-MM-DD", "?caption", "?likes", "?comments", "?plays", "?vs_usual": {"metric", "percent": number},
             "?worth": bool, "?picture": key}                          names as the protocol's posts.library/1; the counts are ready-made text
    RECIPE = {"id", "title", "one", "rule": [str], "shots": [SHOT], "examples": [CASE], "?tag", "?people", "?voice", "?length", "?facts": [str], "?watch",
              "?beats": [{"kind", "label", "size": int}], "?ticks": [str], "?bring": [str], "?back": [str], "?do": [str], "?dont": [str], "?example", "?test": [str], "?counts": time|pictures}
                                                                       `counts: pictures`: the bar and the list go by picture, not by second
    SHOT  = {"name", "sees", "?kind", "?when", "?text"}
    CASE  = {"name", "post_url", "?big", "?note", "?stills": [{"picture": key, "?note"}]}

A post's `post_url` must be `https://` (nothing else is drawn or accepted); it opens in a new window with `rel="noopener noreferrer"`. A number the read did
not show is left out of the post and drawn as 没有, never as 0. `worth` (the post is worth learning from) and `vs_usual.percent` (the post's figure as a percent
of the account's usual, 100 is the usual) are worked out by the caller; the library only draws and sorts by them. `unread` lists accounts the read could not
read, each with its reason in words. The covers of posts are small: one cover is at most COVER_MAX characters of data address (about 10 KB, 240 px square is
plenty) and the covers of one page at most COVERS_MAX together; `check` refuses more. A page of posts shows BATCH cards, and a button shows the next BATCH; the
choice of account, of sort (newest, or most above the account's usual) and of "only worth learning" is made with a small fixed script that comes only with a
posts block, holds no data and no address; without the script every card is shown in the order given. Covers are drawn only for the cards on show.

A recipe's id is used once in the whole page: the card on top leads to it. The recipes get their letters from their order. `beats` is the bar of time (or of
pictures): `size` is a whole number above 0 in any unit, `ticks` are the words under the bar, and a `kind` has one colour in the bar and in the shot list.
`facts` are ready-made figures (how many, how many times the usual). A case's `post_url` follows the rule of a post, and stills have the size rule of covers.

A pick covers every range and every market, either as every range and every market, or with `*` for the one it does not depend on."""

import re
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

__all__ = ["BadData", "check", "draw"]

S, I, B = str, int, bool
CARD = {"name": S, "big": S, "?tag": S, "?big_note": S, "?note": S, "?picture": S,
        "?steps": [{"label": S, "value": S, "?note": S, "?hot": B}]}
ROW = {"name": S, "cells": [{"label": S, "value": S, "?note": S}], "?next": S, "?text": S, "?cards": [CARD]}
N = float                                       # a number: a whole number or a decimal, never true or false
POST = {"account": S, "post_url": S, "?posted_at": S, "?caption": S, "?likes": S, "?comments": S, "?plays": S, "?vs_usual": {"metric": S, "percent": N},
        "?worth": B, "?picture": S}
SHOT = {"name": S, "sees": S, "?kind": S, "?when": S, "?text": S}
CASE = {"name": S, "post_url": S, "?big": S, "?note": S, "?stills": [{"picture": S, "?note": S}]}
RECIPE = {"id": S, "title": S, "one": S, "rule": [S], "shots": [SHOT], "examples": [CASE], "?tag": S, "?people": S, "?voice": S, "?length": S, "?facts": [S], "?watch": S,
          "?beats": [{"kind": S, "label": S, "size": I}], "?ticks": [S], "?bring": [S], "?back": [S], "?do": [S], "?dont": [S], "?example": S, "?test": [S], "?counts": ("time", "pictures")}
BLOCKS = {
    "lead": {"text": S}, "note": {"text": S},
    "asks": {"items": [{"tag": S, "title": S, "why": S, "?do": S, "?say": S}]},
    "lists": {"lists": [{"title": S, "items": [{"name": S, "text": S, "?picture": S}]}]},
    "groups": {"groups": [{"title": S, "tone": ("good", "bad", "gap", "wait"), "?unit": S, "?rows": [ROW], "?cards": [CARD]}]},
    "table": {"?title": S, "head": [S], "rows": [[S]], "?align": S},
    "kpis": {"items": [{"label": S, "value": S, "?delta": S}], "?note": S},
    "chart": {"caption": S, "columns": [{"label": S, "tip": S, "a": I, "b": I}]},
    "counts": {"?title": S, "items": [{"value": S, "label": S, "?hot": B}]},
    "logs": {"items": [{"title": S, "lines": [S], "?open": B}]},
    "posts": {"posts": [POST], "?unread": [{"account": S, "reason": S}]},
    "recipes": {"recipes": [RECIPE], "?waiting": [{"title": S, "text": S, "?case": CASE}], "?waiting_title": S},
}
ID = re.compile(r"[A-Za-z0-9_-]{1,24}")
PICTURE = re.compile(r"data:image/(?:jpeg|png|webp|gif);base64,[A-Za-z0-9+/=]+")
FIRST = 6                                       # asks shown before the fold
BATCH = 24                                      # post cards shown, and added by one press of the button
COLOURS = 6                                     # parts of a recipe that have a colour of their own; the next ones begin again
COVER_MAX = 14000                               # one post cover or still of a case, characters of data address (about 10 KB of image)
COVERS_MAX = 15_000_000                         # all covers and stills of one page together
METRIC = {"plays": "播放", "likes": "点赞", "comments": "评论"}      # the protocol's names of the figure compared, as a client reads them
CAPTION_FOLD = 110                              # characters of a caption shown before it folds
URL = re.compile(r"https://[^\s\"'<>\\]{1,2000}")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


class BadData(ValueError):
    """The data does not have the shape above; the text names the field."""


def _fail(path, what):
    raise BadData(f"{path}: {what}")


def _shape(v, spec, path):
    if isinstance(spec, tuple):
        if v not in spec:
            _fail(path, f"one of {', '.join(spec)}")
    elif isinstance(spec, dict):
        if not isinstance(v, dict):
            _fail(path, "an object")
        for k, sub in spec.items():
            name = k.lstrip("?")
            if name in v:
                _shape(v[name], sub, f"{path}.{name}")
            elif k == name:
                _fail(f"{path}.{name}", "missing")
        for k in v:
            if k not in {x.lstrip("?") for x in spec}:
                _fail(f"{path}.{k}", "not a field here")
    elif spec is N:
        if type(v) not in (int, float) or v != v or v in (float("inf"), float("-inf")):
            _fail(path, "a number")
    elif isinstance(spec, list):
        if not isinstance(v, list):
            _fail(path, "a list")
        for i, x in enumerate(v):
            _shape(x, spec[0], f"{path}[{i}]")
    elif type(v) is not spec:
        _fail(path, {S: "a string", I: "a whole number", B: "true or false", dict: "an object"}[spec])


def _ids(rows, path):
    if not isinstance(rows, list) or not rows:
        _fail(path, "a list with at least one choice")
    for i, r in enumerate(rows):
        if not ID.fullmatch(r["id"]):
            _fail(f"{path}[{i}].id", "letters, digits, _ or - only")
    if len({r["id"] for r in rows}) < len(rows):
        _fail(path, "an id twice")
    return [r["id"] for r in rows]


def check(data):
    """Raise BadData, naming the field, unless `data` has the shape in the module's text."""
    _shape(data, {"title": S, "?lines": [S], "ranges": [{"id": S, "name": S}], "markets": [{"id": S, "name": S}], "views": [{"id": S, "name": S, "?badge": I, "blocks": [dict]}],
                  "?pictures": dict}, "data")
    ranges, markets, _views = _ids(data["ranges"], "data.ranges"), _ids(data["markets"], "data.markets"), _ids(data["views"], "data.views")
    for k, u in (data.get("pictures") or {}).items():
        if not ID.fullmatch(k) or not isinstance(u, str) or not PICTURE.fullmatch(u):
            _fail(f"data.pictures.{k}", "a key of letters and digits and a base64 image data address")
    for v in data["views"]:
        for j, b in enumerate(v["blocks"]):
            where = f"data.views[{v['id']}].blocks[{j}]"
            kind = b.get("type") if isinstance(b, dict) else None
            if kind == "pick":
                _pick(b, ranges, markets, where, data.get("pictures") or {})
            elif kind in BLOCKS:
                _block(b, kind, where, data.get("pictures") or {})
            else:
                _fail(f"{where}.type", "one of " + ", ".join([*BLOCKS, "pick"]))
    _covers(data)
    seen = set()
    for b in _blocks(data, "recipes"):
        for r in b["recipes"]:
            if r["id"] in seen:
                _fail("data.views", f"the recipe id {r['id']!r} twice in the page")
            seen.add(r["id"])


def _block(b, kind, where, pictures):
    _shape({k: v for k, v in b.items() if k != "type"}, BLOCKS[kind], where)
    for i, c in enumerate(_cards(b)):
        if c.get("picture") not in (None, *pictures):
            _fail(f"{where}.picture[{i}]", f"{c['picture']!r} is not in data.pictures")
    for i, p in enumerate(b.get("posts", ())):
        _post(p, f"{where}.posts[{i}]")
    for i, r in enumerate(b.get("recipes", ())):
        _recipe_rules(r, f"{where}.recipes[{i}]")
    for i, w in enumerate(b.get("waiting", ())):
        if "case" in w:
            _link(w["case"]["post_url"], f"{where}.waiting[{i}].case")
    for i, u in enumerate(b.get("unread", ())):
        for k in ("account", "reason"):
            if not u[k].strip():
                _fail(f"{where}.unread[{i}].{k}", "not empty")
    for g in b.get("groups", ()):
        if ("rows" in g) == ("cards" in g):
            _fail(f"{where}.groups", "each group has rows or cards, not both, not neither")


def _recipe_rules(r, where):
    """The rules a recipe has beyond its shape."""
    if not ID.fullmatch(r["id"]):
        _fail(f"{where}.id", "letters, digits, _ or - only")
    for k in ("title", "one"):
        if not r[k].strip():
            _fail(f"{where}.{k}", "not empty")
    for k in ("rule", "shots", "examples"):
        if not r[k]:
            _fail(f"{where}.{k}", "at least one")
    for i, x in enumerate(r["examples"]):
        _link(x["post_url"], f"{where}.examples[{i}]")
    for i, x in enumerate(r.get("beats", ())):
        if x["size"] < 1:
            _fail(f"{where}.beats[{i}].size", "above 0")


def _link(u, where):
    ok = URL.fullmatch(u) and (n := urlsplit(u)).netloc and n.hostname and "@" not in n.netloc and not n.netloc.startswith(":")
    if not ok:
        _fail(f"{where}.post_url", "an https:// address (no other kind is taken)")


def _post(p, where):
    """The rules a post has beyond its shape."""
    for k in ("account", "caption", "likes", "comments", "plays"):
        if k in p and not p[k].strip():
            _fail(f"{where}.{k}", "not empty; leave the field out when the read did not show it")
    _link(p["post_url"], where)
    if "posted_at" in p:
        try:
            if not DAY.fullmatch(p["posted_at"]):
                raise ValueError
            date.fromisoformat(p["posted_at"])
        except ValueError:
            _fail(f"{where}.posted_at", "a day, YYYY-MM-DD")
    if "vs_usual" in p:
        if p["vs_usual"]["percent"] < 0:
            _fail(f"{where}.vs_usual.percent", "not below 0")
        if not p["vs_usual"]["metric"].strip():
            _fail(f"{where}.vs_usual.metric", "not empty")


def _blocks(data, kind):
    """Every block of one kind, the ones inside a pick too."""
    for v in data["views"]:
        for b in v["blocks"]:
            for x in (y for r in b["by"].values() for m in r.values() for y in m) if b["type"] == "pick" else [b]:
                if x["type"] == kind:
                    yield x


def _covers(data):
    """The covers of posts and the stills of cases are small, each and together."""
    pictures, used = data.get("pictures") or {}, {}
    for b in [*_blocks(data, "posts"), *_blocks(data, "recipes")]:
        for p in _cards(b):
            if "picture" in p:
                used[p["picture"]] = len(pictures[p["picture"]])
    for k, n in used.items():
        if n > COVER_MAX:
            _fail(f"data.pictures.{k}", f"a cover of at most {COVER_MAX} characters of data address (it has {n}); make it smaller")
    if sum(used.values()) > COVERS_MAX:
        _fail("data.pictures", f"the covers and stills together at most {COVERS_MAX} characters (they have {sum(used.values())})")


def _cards(b):
    """Every card, and every list item, that may carry a picture."""
    yield from b.get("posts", ())
    for r in b.get("recipes", ()):
        for x in r["examples"]:
            yield from x.get("stills", ())
    for w in b.get("waiting", ()):
        yield from w.get("case", {}).get("stills", ())
    for g in b.get("groups", ()):
        yield from g.get("cards", ())
        for r in g.get("rows", ()):
            yield from r.get("cards", ())
    for x in b.get("lists", ()):
        yield from x["items"]


def _pick(b, ranges, markets, where, pictures):
    by = b.get("by")
    if not isinstance(by, dict) or set(by) not in ({"*"}, set(ranges)):
        _fail(f"{where}.by", "every range id, or only *")
    for r, row in by.items():
        if not isinstance(row, dict) or set(row) not in ({"*"}, set(markets)):
            _fail(f"{where}.by.{r}", "every market id, or only *")
        for m, blocks in row.items():
            if not isinstance(blocks, list):
                _fail(f"{where}.by.{r}.{m}", "a list of blocks")
            for i, x in enumerate(blocks):
                if not isinstance(x, dict) or x.get("type") not in BLOCKS:
                    _fail(f"{where}.by.{r}.{m}[{i}].type", "one of " + ", ".join(BLOCKS))
                _block(x, x["type"], f"{where}.by.{r}.{m}[{i}]", pictures)


# --- drawing: every text goes through e() ---
def e(x):
    return escape(str(x))


def rich(x):
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e(x))


def _pic(c, cls):
    key = c.get("picture")
    return f"<i class=\"{cls} p-{key}\" role=img aria-label=预览></i>" if key else f"<i class={cls}><small>没有预览图</small></i>" if cls == "pic" else f"<i class={cls}></i>"


def _card(c):
    steps = "".join(f"<div{' class=hot' if x.get('hot') else ''}><dt>{e(x['label'])}</dt><dd>{e(x['value'])}</dd><dd>{e(x.get('note', ''))}</dd></div>" for x in c.get("steps") or [])
    return (f"<figure class=cv>{_pic(c, 'pic')}<figcaption><b>{e(c['name'])}</b>" + (f"<small>{e(c['tag'])}</small>" if c.get("tag") else "")
            + f"<span><b>{e(c['big'])}</b> {e(c.get('big_note', ''))}</span>" + (f"<small>{e(c['note'])}</small>" if c.get("note") else "")
            + (f"<dl class=stp>{steps}</dl>" if steps else "") + "</figcaption></figure>")


def _row(r):
    cells = "".join(f"<span><small>{e(c['label'])}</small>{e(c['value'])}" + (f"<small>{e(c['note'])}</small>" if c.get("note") else "") + "</span>" for c in r["cells"])
    inner = (f"<p>{e(r['text'])}</p>" if r.get("text") else "") + (f"<div class=cvs>{''.join(map(_card, r['cards']))}</div>" if r.get("cards") else "")
    return (f"<details class=row><summary><b class=nm>{e(r['name'])}</b>{cells}<span class=nx>{e(r.get('next', ''))}</span></summary>"
            f"<div class=in>{inner}</div></details>")


def _ask(a):
    return (f"<article class=ask><span class=tag>{e(a['tag'])}</span><h3>{e(a['title'])}</h3><p>{e(a['why'])}</p>"
            + (f"<p class=say>{e(a['do'])}</p>" if a.get("do") else "") + (f"<p class=say>同意就回：{e(a['say'])}</p>" if a.get("say") else "") + "</article>")


def _table(b):
    heads = b["head"]
    align = b.get("align") or "l" + "r" * (len(heads) - 1)
    cell = lambda i, x, tag: f"<{tag}{' class=n' if align[i:i + 1] == 'r' else ''}>{e(x)}</{tag}>"      # noqa: E731
    return ((f"<h4>{e(b['title'])}</h4>" if b.get("title") else "") + "<div class=scroll><table class=blk><thead><tr>" + "".join(cell(i, h, "th") for i, h in enumerate(heads))
            + "</tr></thead><tbody>" + "".join("<tr>" + "".join(cell(i, x, "td") for i, x in enumerate(r)) + "</tr>" for r in b["rows"]) + "</tbody></table></div>")


def _chart(b):
    cols, w = b["columns"], 560 / max(len(b["columns"]), 1)
    top = max([1] + [max(c["a"], c["b"]) for c in cols])
    bars = "".join(f"<g><title>{e(c['tip'])}</title><rect x={w * i:.1f} y=0 width={w:.1f} height=124 fill=transparent></rect><rect x={w * i + w / 5:.1f} y={124 - 112 * c['a'] / top:.1f} "
                   f"width={3 * w / 5:.1f} height={112 * c['a'] / top:.1f} rx=2 fill=var(--t-l)></rect></g>" for i, c in enumerate(cols))
    line = " ".join(f"{w * i + w / 2:.1f},{124 - 112 * c['b'] / top:.1f}" for i, c in enumerate(cols))
    names = "".join(f"<text x={w * i + w / 2:.1f} y=140 font-size=11 fill=var(--muted) text-anchor=middle>{e(cols[i]['label'])}</text>" for i in range(0, len(cols), max(1, len(cols) // 5)))
    return (f"<figure class=chart><svg viewBox=\"0 0 560 146\" role=img aria-label=\"{e(b['caption'])}\"><line x1=0 x2=560 y1=124 y2=124 stroke=var(--rule)></line>{bars}"
            f"<polyline points=\"{line}\" fill=none stroke=var(--d-l) stroke-width=2 pointer-events=none></polyline>{names}</svg><figcaption>{e(b['caption'])}</figcaption></figure>")


def _asks(b):
    items = b["items"]
    more = (f"<details class=more><summary>另有 {len(items) - FIRST} 件，点开看</summary><div class=asks>{''.join(map(_ask, items[FIRST:]))}</div></details>") if len(items) > FIRST else ""
    return f"<div class=asks>{''.join(map(_ask, items[:FIRST]))}</div>{more}" if items else ""


def _group(g):
    unit = e(g.get("unit", ""))
    body = "".join(map(_row, g["rows"])) if "rows" in g else f"<div class=cvs>{''.join(map(_card, g['cards']))}</div>"
    n = len(g.get("rows") or g.get("cards"))
    return f"<section class=\"grp-s g-{g['tone']}\"><h3>{e(g['title'])} <small>{n} {unit}</small></h3>{body}</section>"


# One fixed text; it holds no data and no address. It reads the cards' own data-* keys, re-orders and shows them BATCH at a time.
SCRIPT = (
    "(function(){document.querySelectorAll('.px').forEach(function(r){var L=r.querySelector('.pl'),cs=[].slice.call(L.children),"
    "fa=r.querySelector('.fa'),fs=r.querySelector('.fs'),fw=r.querySelector('.fw'),fn=r.querySelector('.fn'),fm=r.querySelector('.fm'),"
    "B=+r.getAttribute('data-batch'),k=B;r.querySelector('.pbar').hidden=false;"
    "function cmp(f){return function(x,y){var p=x.getAttribute('data-'+f),q=y.getAttribute('data-'+f);"
    "if(p===''||q===''){if(p!==q)return p===''?1:-1}else if(p!==q){var d=f==='m'?q-p:(q<p?-1:1);if(d)return d}"
    "return x.getAttribute('data-i')-y.getAttribute('data-i')}}"
    "function go(){var a=fa.value,v=cs.filter(function(c){return(!a||c.getAttribute('data-a')===a)&&(!fw.checked||c.getAttribute('data-w')==='1')});"
    "v.sort(cmp(fs.value));cs.forEach(function(c){c.hidden=true});"
    "v.forEach(function(c,i){c.hidden=i>=k;L.appendChild(c)});"
    "var n=Math.min(k,v.length);fn.textContent='\u663e\u793a '+n+' / '+v.length+' \u6761';"
    "fm.hidden=v.length<=k;r.querySelector('.fz').hidden=v.length>0}"
    "[fa,fs,fw].forEach(function(e){e.addEventListener('change',function(){k=B;go()})});"
    "fm.addEventListener('click',function(){k+=B;go()});go()})})();"
)


def _post_card(p, i):
    mult = p.get("vs_usual")
    num = lambda label, k: f"<span><small>{label}</small>{e(p[k]) if k in p else '没有'}</span>"      # noqa: E731
    if mult:
        times = f"{mult['percent'] / 100:.1f}"
        ratio = f"<span class=mx><small>比账号平常（{e(METRIC.get(mult['metric'], mult['metric']))}）</small>{times} 倍</span>"
    else:
        ratio = "<span class=mx><small>比账号平常</small>没有</span>"
    cap = p.get("caption")
    if cap is None:
        words = "<p class=cp><small>没有文案</small></p>"
    elif len(cap) <= CAPTION_FOLD:
        words = f"<p class=cp>{e(cap)}</p>"
    else:
        words = f"<details class=cp><summary><span class=pv>{e(cap[:CAPTION_FOLD])}…</span><small> 展开</small></summary>{e(cap)}</details>"
    key = p.get("picture")
    cover = f"<i class=\"pc p-{key}\" role=img aria-label=封面></i>" if key else "<i class=pc><small>没有封面</small></i>"
    when = e(p["posted_at"]) if "posted_at" in p else "没有日期"
    pct = format(mult["percent"], "g") if mult else ""
    return (f"<article class=\"post\" data-a=\"{e(p['account'])}\" data-t=\"{e(p.get('posted_at', ''))}\" data-m=\"{pct}\" data-w=\"{int(bool(p.get('worth')))}\" data-i=\"{i}\">"
            f"{cover}<div class=pb><div class=ph><b>{e(p['account'])}</b><small>{when}</small>" + ("<mark>值得学</mark>" if p.get("worth") else "") + f"</div>{words}"
            f"<div class=pn>{num('点赞', 'likes')}{num('评论', 'comments')}{num('播放', 'plays')}{ratio}</div>"
            f"<a class=go href=\"{e(p['post_url'])}\" target=\"_blank\" rel=\"noopener noreferrer\">点开原帖</a></div></article>")


def _unread(b):
    if not b.get("unread"):
        return ""
    return ("<section class=unread><h4>没读到的账号</h4><ul>" + "".join(f"<li><b>{e(u['account'])}</b> {e(u['reason'])}</li>" for u in b["unread"]) + "</ul></section>")


def _posts(b):
    posts = b["posts"]
    if not posts:
        return "<p class=muted>没有帖子</p>" + _unread(b)
    accounts = list(dict.fromkeys(p["account"] for p in posts))
    opts = "<option value=\"\">全部账号</option>" + "".join(f"<option value=\"{e(a)}\">{e(a)}</option>" for a in accounts)
    bar = (f"<div class=pbar hidden><label>账号 <select class=fa>{opts}</select></label>"
           "<label>排序 <select class=fs><option value=t>按时间，新的在前</option><option value=m>按比平常高几倍，高的在前</option></select></label>"
           "<label><input type=checkbox class=fw> 只看值得学</label><span class=fn aria-live=polite></span></div>")
    return (f"<div class=px data-batch=\"{BATCH}\">{bar}<div class=pl>{''.join(_post_card(p, i) for i, p in enumerate(posts))}</div>"
            "<p class=fz hidden>没有符合的帖子</p><button type=button class=fm hidden>再看更多</button></div>" + _unread(b))


def _lists(b):
    one = lambda x: (f"<section class=mod><h3>{e(x['title'])}</h3><ol class=best>" + "".join(    # noqa: E731
        f"<li>{_pic(i, 'mini') if 'picture' in i else ''}<b>{e(i['name'])}</b><span>{e(i['text'])}</span></li>" for i in x["items"]) + "</ol></section>")
    return f"<div class=two>{''.join(map(one, b['lists']))}</div>"


def _letter(i):
    """A to Z, then AA, AB and on."""
    return (_letter(i // 26 - 1) if i >= 26 else "") + chr(65 + i % 26)


def _case(x, more=""):
    stills = "".join(f"<figure><i class=\"st p-{s['picture']}\" role=img aria-label=案例截图></i>" + (f"<figcaption>{e(s['note'])}</figcaption>" if s.get("note") else "") + "</figure>"
                     for s in x.get("stills", ()))
    return (f"<article class=ex><p class=hd><b>{e(x['name'])}</b>" + (f"<b>{e(x['big'])}</b>" if x.get("big") else "") + (f"<small>{e(x['note'])}</small>" if x.get("note") else "") + "</p>"
            + (f"<div class=sts>{stills}</div>" if stills else "") + more + f"<a class=go href=\"{e(x['post_url'])}\" target=\"_blank\" rel=\"noopener noreferrer\">点开原帖</a></article>")


SAID = {"time": ("时间轴", "镜头表", "时间", "镜头", "屏幕文字"), "pictures": ("张序", "每张内容表", "第几张", "部分", "图上文字")}


def _said(r):
    return SAID[r.get("counts", "time")]


def _bar(r, colour):
    beats = r["beats"]
    names = list(dict.fromkeys(b["kind"] for b in beats))
    return (f"<h4>{_said(r)[0]}</h4><div class=tl><div class=bar>" + "".join(f"<div class=\"bt k{colour[b['kind']]}\" style=\"flex:{b['size']}\" title=\"{e(b['label'])}\"><span>{e(b['label'])}</span></div>" for b in beats)
            + "</div>" + (f"<p class=tk>{''.join(f'<span>{e(t)}</span>' for t in r['ticks'])}</p>" if r.get("ticks") else "")
            + f"<p class=lgd>{''.join(f'<span><i class="dot k{colour[k]}"></i>{e(k)}</span>' for k in names)}</p></div>")


def _shots(r, colour):
    cell = lambda x: f"<td>{e(x)}</td>"      # noqa: E731
    dot = lambda s: f"<i class=\"dot k{colour[s['kind']]}\"></i>" if "kind" in s else ""      # noqa: E731
    _, title, when, part, text = _said(r)
    return (f"<h4>{title}</h4><div class=scroll><table class=\"blk sht\"><thead><tr><th>{when}</th><th>{part}</th><th>画面里有什么</th><th>{text}</th></tr></thead><tbody>"
            + "".join(f"<tr>{cell(s.get('when', ''))}<td>{dot(s)}{e(s['name'])}</td>{cell(s['sees'])}{cell(s.get('text', ''))}</tr>" for s in r["shots"]) + "</tbody></table></div>")


def _recipe(r, letter):
    points = lambda k: "<ul>" + "".join(f"<li>{e(x)}</li>" for x in r[k]) + "</ul>"      # noqa: E731
    boxes = lambda *ks: "".join(f"<div class=\"bx {c}\"><h4>{t}</h4>{points(k)}</div>" for k, t, c in ks if r.get(k))      # noqa: E731
    two = lambda x: f"<div class=two>{x}</div>" if x else ""      # noqa: E731
    kinds = dict.fromkeys([b["kind"] for b in r.get("beats", ())] + [s["kind"] for s in r["shots"] if "kind" in s])
    colour = {k: i % COLOURS + 1 for i, k in enumerate(kinds)}
    chips = [*r.get("facts", ()), *(r[k] for k in ("people", "voice", "length") if r.get(k))]
    return (f"<section class=\"mod rcp\" id=\"rc-{r['id']}\"><small>配方 {letter}</small><h3>{e(r['title'])}</h3><p>{e(r['one'])}</p>"
            + (f"<p class=chs>{''.join(f'<span>{e(x)}</span>' for x in chips)}</p>" if chips else "") + f"<h4>这种拍法的共同点</h4>{points('rule')}"
            + f"<h4>可以去看的案例</h4><div class=exs>{''.join(map(_case, r['examples']))}</div>" + (f"<p><b>看什么：</b>{e(r['watch'])}</p>" if r.get("watch") else "")
            + (_bar(r, colour) if r.get("beats") else "") + _shots(r, colour)
            + two(boxes(("bring", "要带什么", ""), ("back", "要交什么", ""))) + two(boxes(("do", "要做", "yes"), ("dont", "不要做", "no")))
            + (f"<div class=\"bx eg\"><h4>用你们的商品拍，示例</h4><p>{e(r['example'])}</p></div>" if r.get("example") else "")
            + (f"<h4>下一步测什么</h4>{points('test')}" if r.get("test") else "") + "</section>")


def _recipes(b):
    rows = [(r, _letter(i)) for i, r in enumerate(b["recipes"])]
    top = "".join(f"<a class=pk1 href=\"#rc-{r['id']}\"><small>配方 {n}</small>" + (f"<span class=tag>{e(r['tag'])}</span>" if r.get("tag") else "") + f"<b>{e(r['title'])}</b><span>{e(r['one'])}</span>"
                  + (f"<small>{e(' · '.join(r['facts']))}</small>" if r.get("facts") else "") + "</a>" for r, n in rows)
    waiting, title = b.get("waiting", ()), e(b.get("waiting_title") or "还没成配方的")
    cards = "".join(_case(w["case"], f"<p><b>{e(w['title'])}</b> {e(w['text'])}</p>") for w in waiting if "case" in w)
    lines = "".join(f"<li><b>{e(w['title'])}</b> {e(w['text'])}</li>" for w in waiting if "case" not in w)
    return ((f"<div class=pks>{top}</div>" if rows else "<p class=muted>还没有配方</p>") + (f"<section class=mod><h3>{title}</h3><div class=exs>{cards}</div></section>" if cards else "")
            + "".join(_recipe(r, n) for r, n in rows) + (f"<section class=mod><h3>{title}</h3><ul class=log>{lines}</ul></section>" if lines else ""))


DRAW = {
    "lead": lambda b: f"<p class=lead>{rich(b['text'])}</p>", "note": lambda b: f"<p class=muted>{e(b['text'])}</p>", "asks": _asks, "lists": _lists,
    "posts": _posts, "recipes": _recipes,
    "groups": lambda b: "".join(map(_group, b["groups"])), "table": lambda b: f"<section class=mod>{_table(b)}</section>", "chart": _chart,
    "kpis": lambda b: "<div class=kpis>" + "".join(f"<div class=kpi><span class=kl>{e(i['label'])}</span><b class=kn>{e(i['value'])}</b><span class=kd>{e(i.get('delta') or '—')}</span></div>"
                                                for i in b["items"]) + "</div>" + (f"<small>{e(b['note'])}</small>" if b.get("note") else ""),
    "counts": lambda b: (f"<h4>{e(b['title'])}</h4>" if b.get("title") else "") + "<div class=counts>" + "".join(
        f"<div{' class=hot' if i.get('hot') else ''}><b>{e(i['value'])}</b>{e(i['label'])}</div>" for i in b["items"]) + "</div>",
    "logs": lambda b: "".join(f"<details class=lg{' open' if i.get('open') else ''}><summary>{e(i['title'])}</summary><ul class=log>" + "".join(f"<li>{e(x)}</li>" for x in i["lines"])
                              + "</ul></details>" for i in b["items"]),
}


def _view(v, picks, rules, ranges, markets):
    """The view's html; every pick adds its variants to `picks` and their rules to `rules`."""
    out = []
    for b in v["blocks"]:
        if b["type"] != "pick":
            out.append(DRAW[b["type"]](b))
            continue
        for r, row in b["by"].items():
            for m, blocks in row.items():
                n = len(picks)
                picks.append(n)
                shows = "".join(f"#{g}-{x}:checked~" for g, x in (("rg", r), ("sd", m)) if x != "*")
                rules.append(f"{shows}.views .v-{v['id']} .pk[data-v=\"{n}\"]{{display:grid}}")
                out.append(f"<div class=pk data-v={n}>{''.join(DRAW[x['type']](x) for x in blocks)}</div>")
    return "".join(out)


def draw(data):
    """The whole HTML document, from data that passes check()."""
    check(data)
    ranges, markets, views, pictures = data["ranges"], data["markets"], data["views"], data.get("pictures") or {}
    picks, rules, bodies = [], [], []
    for v in views:
        before = len(picks)
        bodies.append((v, _view(v, picks, rules, ranges, markets), len(picks) > before))
    inputs = "".join(f"<input type=radio name={g} id={g}-{x['id']} aria-label=\"{e(x['name'])}\"{' checked' if i == 0 else ''}>"
                     for g, rows in (("vw", views), ("rg", ranges), ("sd", markets)) for i, x in enumerate(rows))
    menu = "".join(f"<label for=vw-{v['id']}>{e(v['name'])}" + (f" <i>{v['badge']}</i>" if v.get("badge") else "") + "</label>" for v in views)
    bar = "".join(f"<span class=grp><span class=gl>{name}</span>" + "".join(f"<label for={g}-{x['id']}>{e(x['name'])}</label>" for x in rows) + "</span>"
                  for g, name, rows in (("rg", "范围", ranges), ("sd", "市场", markets)) if len(rows) > 1)
    for v, _body, picked in bodies:
        k = v["id"]
        rules.append(f"#vw-{k}:checked~.views .v-{k}{{display:grid}}#vw-{k}:checked~.menu label[for=vw-{k}]{{background:var(--p-f);color:var(--p-t);border-color:var(--p-f);font-weight:700}}"
                     f"#vw-{k}:focus-visible~.menu label[for=vw-{k}]{{outline:3px solid var(--t-l);outline-offset:2px}}" + ("" if picked else f"#vw-{k}:checked~.cbar{{display:none}}"))
    rules += [f"#{g}-{x['id']}:checked~.cbar label[for={g}-{x['id']}]{{background:var(--soft);border-color:var(--ink);font-weight:700}}#{g}-{x['id']}:focus-visible~.cbar label[for={g}-{x['id']}]"
              f"{{outline:3px solid var(--t-l);outline-offset:2px}}" for g, rows in (("rg", ranges), ("sd", markets)) for x in rows]
    rules += [f".p-{k}{{background-image:url({u})}}" for k, u in pictures.items()]
    posted = any(True for _ in _blocks(data, "posts"))
    sheets = ["console.css", *(f"{k}.css" for k in ("posts", "recipes") if any(True for _ in _blocks(data, k)))]
    css = "".join(Path(__file__).with_name(n).read_text("utf-8") for n in sheets) + "".join(rules)
    head = "".join(f"<p class=muted>{e(x)}</p>" for x in data.get("lines") or [])
    return (f"<!doctype html><html lang=zh-CN><head><meta charset=utf-8><meta name=viewport content=\"width=device-width,initial-scale=1\"><title>{e(data['title'])}</title><style>{css}</style></head>"
            f"<body><main><header><h1>{e(data['title'])}</h1>{head}</header><div class=cc>{inputs}<nav class=menu aria-label=菜单>{menu}</nav><div class=cbar role=group>{bar}</div><div class=views>"
            + "".join(f"<div class=\"view v-{v['id']}\">{body}</div>" for v, body, _p in bodies) + "</div></div></main>" + (f"<script>{SCRIPT}</script>" if posted else "") + "</body></html>\n")
