"""The client's console of a paid channel: `draw(data)` lays plain JSON data out as one HTML document, `check(data)` raises `BadData` naming
the field that is wrong. Standard library only. The menu, the range and the market are radio buttons, not script.

The library knows no platform: words are country, product, creative. It judges nothing: every verdict, conclusion, question and reply word
comes in the data, already written, and every text is escaped here. Money arrives as ready-made text (or whole minor units where a chart
needs a size); there is no float for money anywhere. Pictures come as data addresses. The shape, in one place (a key that starts with `?` may
be left out; ids are letters, digits, `_` or `-`, up to 24; `*` is the wildcard of a pick):

    data  = {"title": str, "?lang": en|zh, "?lines": [str], "ranges": [{"id", "name"}], "markets": [{"id", "name"}], "views": [VIEW], "?pictures": {key: "data:image/..."}}
    VIEW  = {"id", "name", "?badge": int, "blocks": [BLOCK]}        the first view is shown first; the badge is a count beside the name
    BLOCK = one of (`**x**` in a lead is bold)
      {"type": "lead",   "text"}                                     the conclusion a view starts with
      {"type": "note",   "text"}                                     a small grey line
      {"type": "asks",   "items": [{"tag", "title", "why", "?do", "?say", "?say_label"}]}   cards; the first 6 show, the rest fold. `say` is the words to
                                                                     reply, with a button that copies them; `say_label` is what stands before them and is
                                                                     not copied (the default is 同意就回：)
      {"type": "copy",   "text", "?label"}                           words to copy as they are (line breaks kept, never empty), with a button; `label` stands before them
      {"type": "choices", "items": [CHOICE], "?title", "?first_name", "?second_name"}   what somebody chose between two, a row a question; on a phone each
                                                                     row is a block of its own. The names of the two sides are 甲 and 乙 unless given
      {"type": "lists",  "lists": [{"title", "items": [{"name", "text", "?picture": key}]}]}
      {"type": "groups", "groups": [{"title", "tone": good|bad|gap|wait, "?unit", "?rows": [ROW], "?cards": [CARD]}]}
      {"type": "table",  "head": [str], "rows": [[str]], "?title", "?align": "lrr...", "?fold": bool}   l or r a column; the default is l, then r; fold: shut until clicked
      {"type": "kpis",   "items": [{"label", "value", "?delta"}], "?note"}
      {"type": "chart",  "caption", "columns": [{"label", "tip", "a": int, "b": int}], "?scales": shared|own, "?names": {"a", "b"}}
                                                                     a is drawn as columns, b as a line; `shared` (the default) is one scale for both. With `own`
                                                                     a goes by the top of a and b by the top of b, and both tops are written on the chart,
                                                                     named by `names` (the default words are 柱 and 线)
      {"type": "stages", "items": [{"label", "value", "?note", "?state": done|now|wait|gap, "?view": view id}]}   one row of steps, at least one. `now` is the
                                                                     step that is going on or stuck, `wait` waits for the client, `gap` has no data or not begun; each
                                                                     state is also written in words. A `view` makes the step a link to that view of the page
      {"type": "counts", "items": [{"value", "label", "?hot": bool}], "?title"}
      {"type": "logs",   "items": [{"title", "lines": [str], "?open": bool}]}   folding lists
      {"type": "posts",  "posts": [POST], "?unread": [{"account", "reason"}]}   every post a read brought, one card each, turned over in batches
      {"type": "recipes", "recipes": [RECIPE], "?waiting": [{"title", "text", "?case": CASE, "?how": [str], "?try"}], "?waiting_title"}   what to learn and how to shoot it; `waiting`
                                                                     is what is no recipe yet, and why: with a `case` it is a card with its pictures and link,
                                                                     `how` it was made and why it is worth a `try`
      {"type": "records", "records": [RECORD], "?title"}             one folding line per piece: what each picture or shot of it shows, a row each
      {"type": "works",  "works": [WORK], "?title"}                  finished pieces, one card each in the order given: the whole picture, large, and beside it why it is so
      {"type": "pick",   "by": {range id | "*": {market id | "*": [BLOCK]}}}   one choice of range and market shows one list of blocks
    ROW   = {"name", "cells": [{"label", "value", "?note"}], "?next", "?text", "?say", "?say_label", "?cards": [CARD]}     a folding line; the cards are under it,
                                                                       and `say` with its button too, as in asks
    CARD  = {"name", "big", "?tag", "?big_note", "?note", "?picture": key, "?steps": [{"label", "value", "?note", "?hot": bool}]}
                                                                       `steps`: how far people went, a line each (carts, checkouts, orders; or forms opened
                                                                       and sent); `hot` is a line worth a look. Which steps and which are hot the caller says
    CHOICE = {"first", "second", "answer", "by", "day": "YYYY-MM-DD", "?picked": first|second, "?words", "?before": [CHOICE without before]}
                                                                       `first` and `second` are the two sides in words, `answer` what was said to it, `picked` the
                                                                       side to mark (left out when neither was), `words` in the person's own words. `before`: the
                                                                       answers this one took the place of, the newest first; they fold under it
    POST  = {"account", "post_url", "?posted_at": "YYYY-MM-DD", "?caption", "?likes", "?comments", "?plays", "?vs_usual": {"metric", "percent": number},
             "?worth": bool, "?picture": key}                          names as the protocol's posts.library/1; the counts are ready-made text
    RECIPE = {"id", "title", "one", "rule": [str], "shots": [SHOT], "examples": [CASE], "?tag", "?people", "?voice", "?length", "?facts": [str], "?watch",
              "?beats": [{"kind", "label", "size": int}], "?ticks": [str], "?bring": [str], "?back": [str], "?do": [str], "?dont": [str], "?example", "?test": [str], "?counts": time|pictures,
              "?low": [CASE], "?gap"}
                                                                       `counts: pictures`: the bar and the list go by picture, not by second.
                                                                       `low`: cases that did it the same way and did less well; `gap`: what makes the difference
    SHOT  = {"name", "sees", "?kind", "?when", "?text", "?job"}          `job`: what this one does for the viewer
    CASE  = {"name", "post_url", "?big", "?note", "?stills": [{"picture": key, "?note"}], "?record": record id, "?say"}   `record` makes a link to the notes on this piece;
                                                                       `say` is a sentence under its pictures
    RECORD = {"id", "title", "post_url", "rows": [{"when", "sees", "?picture": key, "?text", "?who", "?job"}], "?note", "?facts": [{"label", "value"}]}
    WORK  = {"name", "reasons": [{"label", "value", "?note", "?link"}], "?tag", "?picture": key, "?width": int, "?height": int, "?without", "?shots": [{"says", "?when"}],
             "?reminders": [str]}                                      at least one reason; `note` is where it comes from and `link` leads there. The picture is never
                                                                       cropped: `width` and `height`, given together, are its shape. `without` says why there is no
                                                                       picture; `shots` is what each shot of a film says; `reminders` stand apart from the reasons

`lang` is the language of the library's own words (the menu, the buttons, 没有预览图, 同意就回：); the default is zh. What the data says is drawn as it is: the
caller writes it in that language. The words are in words.py.

A post's `post_url` must be `https://` (nothing else is drawn or accepted); it opens in a new window with `rel="noopener noreferrer"`. A number the read did
not show is left out of the post and drawn as 没有, never as 0. `worth` (the post is worth learning from) and `vs_usual.percent` (the post's figure as a percent
of the account's usual, 100 is the usual) are worked out by the caller; the library only draws and sorts by them. `unread` lists accounts the read could not
read, each with its reason in words. The covers of posts are small: one cover is at most COVER_MAX characters of data address (about 10 KB, 240 px square is
plenty) and the covers of one page at most COVERS_MAX together; `check` refuses more. A page of posts shows BATCH cards, and a button shows the next BATCH; the
choice of account, of sort (newest, or most above the account's usual) and of "only worth learning" is made with a small fixed script that comes only with a
posts block, holds no data and no address; without the script every card is shown in the order given. Covers are drawn only for the cards on show.

The same script comes with a page that has links inside it (a recipe card on top, a case's notes). It takes over those clicks: it opens the folds around the
target and scrolls to it, because a host that frames the page and sets a <base> would send a `#` link to another page.

It comes with a page that has words to copy as well. The button copies exactly the words, says 已复制, and where the browser gives no way to copy it selects the
words and says so. Without the script there is no button and the words can be selected by hand.

A whole page is at most PAGE_MAX bytes. When the pictures do not fit, draw() leaves out the ones that come later in `pictures` and writes so in their
place; nothing is refused for it. (A page whose words alone are longer is drawn with no picture.)

A recipe's id is used once in the whole page: the card on top leads to it. The recipes get their letters from their order. `beats` is the bar of time (or of
pictures): `size` is a whole number above 0 in any unit, `ticks` are the words under the bar, and a `kind` has one colour in the bar and in the shot list.
A record's id is used once in the page too, and a case names only a record that is there.
`facts` are ready-made figures (how many, how many times the usual). A case's `post_url` follows the rule of a post, and stills have the size rule of covers.
A reason's `link` follows the rule of a post too. The picture of a piece may be larger than a cover: at most WORK_MAX characters (about 200 KB of image).

A pick covers every range and every market, either as every range and every market, or with `*` for the one it does not depend on."""

import re
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from .words import LANG, t

__all__ = ["BadData", "check", "draw"]

S, I, B = str, int, bool
CARD = {"name": S, "big": S, "?tag": S, "?big_note": S, "?note": S, "?picture": S,
        "?steps": [{"label": S, "value": S, "?note": S, "?hot": B}]}
ROW = {"name": S, "cells": [{"label": S, "value": S, "?note": S}], "?next": S, "?text": S, "?say": S, "?say_label": S, "?cards": [CARD]}
N = float                                       # a number: a whole number or a decimal, never true or false
POST = {"account": S, "post_url": S, "?posted_at": S, "?caption": S, "?likes": S, "?comments": S, "?plays": S, "?vs_usual": {"metric": S, "percent": N},
        "?worth": B, "?picture": S}
CHOICE = {"first": S, "second": S, "answer": S, "by": S, "day": S, "?picked": ("first", "second"), "?words": S}
SHOT = {"name": S, "sees": S, "?kind": S, "?when": S, "?text": S, "?job": S}
CASE = {"name": S, "post_url": S, "?big": S, "?note": S, "?stills": [{"picture": S, "?note": S}], "?record": S, "?say": S}
RECORD = {"id": S, "title": S, "post_url": S, "rows": [{"when": S, "sees": S, "?picture": S, "?text": S, "?who": S, "?job": S}], "?note": S, "?facts": [{"label": S, "value": S}]}
RECIPE = {"id": S, "title": S, "one": S, "rule": [S], "shots": [SHOT], "examples": [CASE], "?tag": S, "?people": S, "?voice": S, "?length": S, "?facts": [S], "?watch": S,
          "?beats": [{"kind": S, "label": S, "size": I}], "?ticks": [S], "?bring": [S], "?back": [S], "?do": [S], "?dont": [S], "?example": S, "?test": [S], "?counts": ("time", "pictures"),
          "?low": [CASE], "?gap": S}
WORK = {"name": S, "reasons": [{"label": S, "value": S, "?note": S, "?link": S}], "?tag": S, "?picture": S, "?width": I, "?height": I, "?without": S,
        "?shots": [{"says": S, "?when": S}], "?reminders": [S]}
BLOCKS = {
    "lead": {"text": S}, "note": {"text": S},
    "asks": {"items": [{"tag": S, "title": S, "why": S, "?do": S, "?say": S, "?say_label": S}]},
    "copy": {"text": S, "?label": S},
    "choices": {"items": [CHOICE | {"?before": [CHOICE]}], "?title": S, "?first_name": S, "?second_name": S},
    "lists": {"lists": [{"title": S, "items": [{"name": S, "text": S, "?picture": S}]}]},
    "groups": {"groups": [{"title": S, "tone": ("good", "bad", "gap", "wait"), "?unit": S, "?rows": [ROW], "?cards": [CARD]}]},
    "table": {"?title": S, "head": [S], "rows": [[S]], "?align": S, "?fold": B},
    "kpis": {"items": [{"label": S, "value": S, "?delta": S}], "?note": S},
    "chart": {"caption": S, "columns": [{"label": S, "tip": S, "a": I, "b": I}], "?scales": ("shared", "own"), "?names": {"a": S, "b": S}},
    "stages": {"items": [{"label": S, "value": S, "?note": S, "?state": ("done", "now", "wait", "gap"), "?view": S}]},
    "counts": {"?title": S, "items": [{"value": S, "label": S, "?hot": B}]},
    "logs": {"items": [{"title": S, "lines": [S], "?open": B}]},
    "posts": {"posts": [POST], "?unread": [{"account": S, "reason": S}]},
    "recipes": {"recipes": [RECIPE], "?waiting": [{"title": S, "text": S, "?case": CASE, "?how": [S], "?try": S}], "?waiting_title": S},
    "records": {"records": [RECORD], "?title": S},
    "works": {"works": [WORK], "?title": S},
}
ID = re.compile(r"[A-Za-z0-9_-]{1,24}")
PICTURE = re.compile(r"data:image/(?:jpeg|png|webp|gif);base64,[A-Za-z0-9+/=]+")
FIRST = 6                                       # asks shown before the fold
BATCH = 24                                      # post cards shown, and added by one press of the button
COLOURS = 6                                     # parts of a recipe that have a colour of their own; the next ones begin again
COVER_MAX = 14000                               # one post cover or still of a case, characters of data address (about 10 KB of image)
WORK_MAX = 280_000                              # the picture of one finished piece, characters of data address (about 200 KB of image)
COVERS_MAX = 15_000_000                         # all covers and stills of one page together
PAGE_MAX = 9_500_000                            # a whole page, bytes: a host takes about 10 MB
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
    _shape(data, {"title": S, "?lang": ("en", "zh"), "?lines": [S], "ranges": [{"id": S, "name": S}], "markets": [{"id": S, "name": S}], "views": [{"id": S, "name": S, "?badge": I, "blocks": [dict]}],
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
                _pick(b, ranges, markets, where, data.get("pictures") or {}, _views)
            elif kind in BLOCKS:
                _block(b, kind, where, data.get("pictures") or {}, _views)
            else:
                _fail(f"{where}.type", "one of " + ", ".join([*BLOCKS, "pick"]))
    _covers(data)
    notes = [x["id"] for b in _blocks(data, "records") for x in b["records"]]
    if len(set(notes)) < len(notes):
        _fail("data.views", "a record id twice in the page")
    for b in _blocks(data, "recipes"):
        for x in _cases(b):
            if x.get("record", notes[0] if notes else None) not in (None, *notes):
                _fail("data.views", f"a case names the record {x['record']!r}, which is not in the page")
    seen = set()
    for b in _blocks(data, "recipes"):
        for r in b["recipes"]:
            if r["id"] in seen:
                _fail("data.views", f"the recipe id {r['id']!r} twice in the page")
            seen.add(r["id"])


def _block(b, kind, where, pictures, views):
    _shape({k: v for k, v in b.items() if k != "type"}, BLOCKS[kind], where)
    if kind == "stages":
        if not b["items"]:
            _fail(f"{where}.items", "at least one")
        for i, x in enumerate(b["items"]):
            if "view" in x and x["view"] not in views:
                _fail(f"{where}.items[{i}].view", f"{x['view']!r} is not the id of a view of this page")
    if kind == "copy" and not b["text"].strip():
        _fail(f"{where}.text", "not empty")
    if kind == "choices":
        for i, x in enumerate(b["items"]):
            _choice_rules(x, f"{where}.items[{i}]")
    for i, c in enumerate(_cards(b)):
        if c.get("picture") not in (None, *pictures):
            _fail(f"{where}.picture[{i}]", f"{c['picture']!r} is not in data.pictures")
    for i, p in enumerate(b.get("posts", ())):
        _post(p, f"{where}.posts[{i}]")
    for i, r in enumerate(b.get("recipes", ())):
        _recipe_rules(r, f"{where}.recipes[{i}]")
    for i, x in enumerate(b.get("records", ())):
        if not ID.fullmatch(x["id"]):
            _fail(f"{where}.records[{i}].id", "letters, digits, _ or - only")
        if not x["rows"]:
            _fail(f"{where}.records[{i}].rows", "at least one")
        _link(x["post_url"], f"{where}.records[{i}]")
    for i, x in enumerate(b.get("works", ())):
        _work_rules(x, f"{where}.works[{i}]", pictures)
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


def _choice_rules(x, where):
    """The rules an answer has beyond its shape: no empty text, real days, and what it took the place of is not later than it."""
    last = None
    for at, y in ((where, x), *((f"{where}.before[{i}]", y) for i, y in enumerate(x.get("before", ())))):
        for k in ("first", "second", "answer", "by", "words"):
            if k in y and not y[k].strip():
                _fail(f"{at}.{k}", "not empty")
        _day(y["day"], f"{at}.day")
        if last and y["day"] > last:
            _fail(f"{at}.day", "not after the answer above it (the newest first)")
        last = y["day"]


def _day(x, where):
    try:
        if not DAY.fullmatch(x):
            raise ValueError
        date.fromisoformat(x)
    except ValueError:
        _fail(where, "a day, YYYY-MM-DD")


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
    for k in ("examples", "low"):
        for i, x in enumerate(r.get(k, ())):
            _link(x["post_url"], f"{where}.{k}[{i}]")
    for i, x in enumerate(r.get("beats", ())):
        if x["size"] < 1:
            _fail(f"{where}.beats[{i}].size", "above 0")


def _work_rules(x, where, pictures):
    """The rules a finished piece has beyond its shape."""
    if not x["name"].strip():
        _fail(f"{where}.name", "not empty")
    if not x["reasons"]:
        _fail(f"{where}.reasons", "at least one")
    for i, r in enumerate(x["reasons"]):
        for k in ("label", "value"):
            if not r[k].strip():
                _fail(f"{where}.reasons[{i}].{k}", "not empty")
        if "link" in r:
            _link(r["link"], f"{where}.reasons[{i}]", "link")
    if ("width" in x) != ("height" in x):
        _fail(where, "width and height together, or neither")
    for k in ("width", "height"):
        if x.get(k, 1) < 1:
            _fail(f"{where}.{k}", "above 0")
    key = x.get("picture")
    if key and len(pictures[key]) > WORK_MAX:
        _fail(f"data.pictures.{key}", f"a picture of a piece of at most {WORK_MAX} characters of data address (it has {len(pictures[key])}); make it smaller")


def _link(u, where, key="post_url"):
    ok = URL.fullmatch(u) and (n := urlsplit(u)).netloc and n.hostname and "@" not in n.netloc and not n.netloc.startswith(":")
    if not ok:
        _fail(f"{where}.{key}", "an https:// address (no other kind is taken)")


def _post(p, where):
    """The rules a post has beyond its shape."""
    for k in ("account", "caption", "likes", "comments", "plays"):
        if k in p and not p[k].strip():
            _fail(f"{where}.{k}", "not empty; leave the field out when the read did not show it")
    _link(p["post_url"], where)
    if "posted_at" in p:
        _day(p["posted_at"], f"{where}.posted_at")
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
    for b in [*_blocks(data, "posts"), *_blocks(data, "recipes"), *_blocks(data, "records")]:
        for p in _cards(b):
            if "picture" in p:
                used[p["picture"]] = len(pictures[p["picture"]])
    for k, n in used.items():
        if n > COVER_MAX:
            _fail(f"data.pictures.{k}", f"a cover of at most {COVER_MAX} characters of data address (it has {n}); make it smaller")
    if sum(used.values()) > COVERS_MAX:
        _fail("data.pictures", f"the covers and stills together at most {COVERS_MAX} characters (they have {sum(used.values())})")


def _cases(b):
    """Every case of a block of recipes."""
    for r in b["recipes"]:
        yield from (*r["examples"], *r.get("low", ()))
    for w in b.get("waiting", ()):
        if "case" in w:
            yield w["case"]


def _cards(b):
    """Every card, and every list item, that may carry a picture."""
    yield from (*b.get("posts", ()), *b.get("works", ()))
    for x in _cases(b) if "recipes" in b else ():
        yield from x.get("stills", ())
    for x in b.get("records", ()):
        yield from x["rows"]
    for g in b.get("groups", ()):
        yield from g.get("cards", ())
        for r in g.get("rows", ()):
            yield from r.get("cards", ())
    for x in b.get("lists", ()):
        yield from x["items"]


def _pick(b, ranges, markets, where, pictures, views):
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
                _block(x, x["type"], f"{where}.by.{r}.{m}[{i}]", pictures, views)


# --- drawing: every text goes through e() ---
def e(x):
    return escape(str(x))


def rich(x):
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e(x))


def _pic(c, cls):
    key = c.get("picture")
    return f"<i class=\"{cls} p-{key}\" role=img aria-label={t('预览')}></i>" if key else f"<i class={cls}><small>{t('没有预览图')}</small></i>" if cls == "pic" else f"<i class={cls}></i>"


def _card(c):
    steps = "".join(f"<div{' class=hot' if x.get('hot') else ''}><dt>{e(x['label'])}</dt><dd>{e(x['value'])}</dd><dd>{e(x.get('note', ''))}</dd></div>" for x in c.get("steps") or [])
    return (f"<figure class=cv>{_pic(c, 'pic')}<figcaption><b>{e(c['name'])}</b>" + (f"<small>{e(c['tag'])}</small>" if c.get("tag") else "")
            + f"<span><b>{e(c['big'])}</b> {e(c.get('big_note', ''))}</span>" + (f"<small>{e(c['note'])}</small>" if c.get("note") else "")
            + (f"<dl class=stp>{steps}</dl>" if steps else "") + "</figcaption></figure>")


def _words(text, label):
    """Words to copy: the button is hidden until the script is there to serve it."""
    return f"<p class=say>{e(label)}<span class=cyt>{e(text)}</span><button type=button class=cyb aria-live=polite hidden>{t('复制')}</button></p>"


def _reply(x):
    return _words(x["say"], x.get("say_label") or t("同意就回：")) if x.get("say") else ""


def _row(r):
    cells = "".join(f"<span><small>{e(c['label'])}</small>{e(c['value'])}" + (f"<small>{e(c['note'])}</small>" if c.get("note") else "") + "</span>" for c in r["cells"])
    inner = (f"<p>{e(r['text'])}</p>" if r.get("text") else "") + _reply(r) + (f"<div class=cvs>{''.join(map(_card, r['cards']))}</div>" if r.get("cards") else "")
    return (f"<details class=row><summary><b class=nm>{e(r['name'])}</b>{cells}<span class=nx>{e(r.get('next', ''))}</span></summary>"
            f"<div class=in>{inner}</div></details>")


def _ask(a):
    return (f"<article class=ask><span class=tag>{e(a['tag'])}</span><h3>{e(a['title'])}</h3><p>{e(a['why'])}</p>"
            + (f"<p class=say>{e(a['do'])}</p>" if a.get("do") else "") + _reply(a) + "</article>")


def _table(b):
    heads = b["head"]
    align = b.get("align") or "l" + "r" * (len(heads) - 1)
    cell = lambda i, x, tag: f"<{tag}{' class=n' if align[i:i + 1] == 'r' else ''}>{e(x)}</{tag}>"      # noqa: E731
    body = ("<div class=scroll><table class=blk><thead><tr>" + "".join(cell(i, h, "th") for i, h in enumerate(heads))
            + "</tr></thead><tbody>" + "".join("<tr>" + "".join(cell(i, x, "td") for i, x in enumerate(r)) + "</tr>" for r in b["rows"]) + "</tbody></table></div>")
    if b.get("fold"):               # shut until clicked: the summary says what is inside and how many rows
        return f"<details class=more><summary>{e(t('{title}（{n} 行，点开看）', title=b.get('title') or t('表'), n=len(b['rows'])))}</summary>{body}</details>"
    return (f"<h4>{e(b['title'])}</h4>" if b.get("title") else "") + body


def _choices(b):
    title = f"<h3>{e(b['title'])}</h3>" if b.get("title") else ""
    if not b["items"]:
        return f"<section class=mod>{title}<p class=muted>{t('还没有回答')}</p></section>"
    names = (b.get("first_name") or t("甲"), b.get("second_name") or t("乙"), t("选了"), t("原话"), t("谁答的"))

    def row(x):
        said = (e(x["first"]), e(x["second"]), f"<b>{e(x['answer'])}</b>", e(x.get("words") or "—"), f"{e(x['by'])} <span class=qd>{x['day']}</span>")
        return "<tr>" + "".join(f"<td{' class=qp' if side and side == x.get('picked') else ''}><small>{e(n)}</small>{cell}</td>"      # the small name shows on a phone, where there is no head
                                for side, n, cell in zip(("first", "second", "", "", ""), names, said, strict=True)) + "</tr>"

    def fold(x):
        old = x.get("before")
        return (f"<tr class=qo><td colspan=5><details class=more><summary>{t('以前的回答（{n} 次）', n=len(old))}</summary><table class=\"blk qa\"><tbody>{''.join(map(row, old))}</tbody></table></details></td></tr>"
                if old else "")
    return (f"<section class=mod>{title}<table class=\"blk qa\"><thead><tr>{''.join(f'<th>{e(n)}</th>' for n in names)}</tr></thead><tbody>"
            + "".join(row(x) + fold(x) for x in b["items"]) + "</tbody></table></section>")


def _chart(b):
    cols, w = b["columns"], 560 / max(len(b["columns"]), 1)
    ta = tb = max([1] + [max(c["a"], c["b"]) for c in cols])
    own = b.get("scales") == "own"
    if own:
        ta, tb = max([1] + [c["a"] for c in cols]), max([1] + [c["b"] for c in cols])
    bars = "".join(f"<g><title>{e(c['tip'])}</title><rect x={w * i:.1f} y=0 width={w:.1f} height=124 fill=transparent></rect><rect x={w * i + w / 5:.1f} y={124 - 112 * c['a'] / ta:.1f} "
                   f"width={3 * w / 5:.1f} height={112 * c['a'] / ta:.1f} rx=2 fill=var(--t-l)></rect></g>" for i, c in enumerate(cols))
    line = " ".join(f"{w * i + w / 2:.1f},{124 - 112 * c['b'] / tb:.1f}" for i, c in enumerate(cols))
    names = "".join(f"<text x={w * i + w / 2:.1f} y=140 font-size=11 fill=var(--muted) text-anchor=middle>{e(cols[i]['label'])}</text>" for i in range(0, len(cols), max(1, len(cols) // 5)))
    tops, box, said = "", "0 0 560 146", b["caption"]
    if own:
        nm = b.get("names") or {}
        left, right = t("{name}：最高 {top}", name=nm.get("a") or t("柱"), top=ta), t("{name}：最高 {top}", name=nm.get("b") or t("线"), top=tb)
        tops = (f"<text x=0 y=-3 font-size=11 fill=var(--muted)>{e(left)}</text><text x=560 y=-3 font-size=11 fill=var(--muted) text-anchor=end>{e(right)}</text>")
        box, said = "0 -16 560 162", t("{caption}（两边刻度不同。{left}；{right}）", caption=said, left=left, right=right)
    return (f"<figure class=chart><svg viewBox=\"{box}\" role=img aria-label=\"{e(said)}\">{tops}<line x1=0 x2=560 y1=124 y2=124 stroke=var(--rule)></line>{bars}"
            f"<polyline points=\"{line}\" fill=none stroke=var(--d-l) stroke-width=2 pointer-events=none></polyline>{names}</svg><figcaption>{e(b['caption'])}</figcaption></figure>")


STATE = {"done": "已完成", "now": "现在", "wait": "等您", "gap": "缺数据"}


def _stages(b):
    def one(x):
        st = x.get("state")
        word = f"<em class=\"sw{' sr' if st == 'done' else ''}\">{t(STATE[st])}</em>" if st else ""
        inner = f"<small>{e(x['label'])}</small><b>{e(x['value'])}</b>" + (f"<small>{e(x['note'])}</small>" if x.get("note") else "") + word
        tag = f"label for=vw-{e(x['view'])}" if x.get("view") else "div"
        return f"<li class=\"{'s-' + st if st else 's-none'}\"><{tag} class=sg>{inner}</{tag.split()[0]}></li>"
    return f"<ol class=stages style=\"--n:{len(b['items'])}\">{''.join(map(one, b['items']))}</ol>"


def _asks(b):
    items = b["items"]
    more = (f"<details class=more><summary>{t('另有 {n} 件，点开看', n=len(items) - FIRST)}</summary><div class=asks>{''.join(map(_ask, items[FIRST:]))}</div></details>") if len(items) > FIRST else ""
    return f"<div class=asks>{''.join(map(_ask, items[:FIRST]))}</div>{more}" if items else ""


def _group(g):
    unit = e(g.get("unit", ""))
    body = "".join(map(_row, g["rows"])) if "rows" in g else f"<div class=cvs>{''.join(map(_card, g['cards']))}</div>"
    n = len(g.get("rows") or g.get("cards"))
    return f"<section class=\"grp-s g-{g['tone']}\"><h3>{e(g['title'])} <small>{n} {unit}</small></h3>{body}</section>"


# One fixed text; it holds no data and no address. It takes over the clicks on links inside the page and on the copy buttons (see the module's text): the old
# copy command comes first, because it works in a framed page where the clipboard interface is refused. For posts it reads the cards' own data-* keys, re-orders and shows them BATCH at a time.
SCRIPT = (
    "(function(){document.addEventListener('click',function(v){var a=v.target.closest('a[href^=\"#\"]');if(!a)return;v.preventDefault();"
    "var t=document.getElementById(a.getAttribute('href').slice(1));if(!t)return;"
    "for(var d=t.closest('details');d;d=d.parentElement.closest('details'))d.open=true;t.scrollIntoView()});"
    "document.querySelectorAll('.cyb').forEach(function(b){b.hidden=false;b.addEventListener('click',function(){var w=b.previousElementSibling,s=w.textContent,"
    "a=document.createElement('textarea'),ok=false;function say(x){b.textContent=x;clearTimeout(b.t);b.t=setTimeout(function(){b.textContent='复制'},2500)}"
    "function pick(){var g=getSelection(),r=document.createRange();r.selectNodeContents(w);g.removeAllRanges();g.addRange(r);say('已选中，请手动复制')}"
    "a.value=s;a.readOnly=true;a.style.cssText='position:fixed;top:0;left:0;opacity:0;font-size:16px';document.body.appendChild(a);a.select();"
    "a.setSelectionRange(0,s.length);try{ok=document.execCommand('copy')}catch(x){}a.remove();b.focus({preventScroll:true});if(ok)say('已复制');"
    "else if(navigator.clipboard)navigator.clipboard.writeText(s).then(function(){say('已复制')},pick);else pick()})});"
    "document.querySelectorAll('.px').forEach(function(r){var L=r.querySelector('.pl'),cs=[].slice.call(L.children),"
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
    num = lambda label, k: f"<span><small>{t(label)}</small>{e(p[k]) if k in p else t('没有')}</span>"      # noqa: E731
    if mult:
        times = f"{mult['percent'] / 100:.1f}"
        ratio = f"<span class=mx><small>{e(t('比账号平常（{metric}）', metric=t(METRIC[mult['metric']]) if mult['metric'] in METRIC else mult['metric']))}</small>{t('{n} 倍', n=times)}</span>"
    else:
        ratio = f"<span class=mx><small>{t('比账号平常')}</small>{t('没有')}</span>"
    cap = p.get("caption")
    if cap is None:
        words = f"<p class=cp><small>{t('没有文案')}</small></p>"
    elif len(cap) <= CAPTION_FOLD:
        words = f"<p class=cp>{e(cap)}</p>"
    else:
        words = f"<details class=cp><summary><span class=pv>{e(cap[:CAPTION_FOLD])}…</span><small>{t(' 展开')}</small></summary>{e(cap)}</details>"
    key = p.get("picture")
    cover = f"<i class=\"pc p-{key}\" role=img aria-label={t('封面')}></i>" if key else f"<i class=pc><small>{t('没有封面')}</small></i>"
    when = e(p["posted_at"]) if "posted_at" in p else t("没有日期")
    pct = format(mult["percent"], "g") if mult else ""
    return (f"<article class=\"post\" data-a=\"{e(p['account'])}\" data-t=\"{e(p.get('posted_at', ''))}\" data-m=\"{pct}\" data-w=\"{int(bool(p.get('worth')))}\" data-i=\"{i}\">"
            f"{cover}<div class=pb><div class=ph><b>{e(p['account'])}</b><small>{when}</small>" + (f"<mark>{t('值得学')}</mark>" if p.get("worth") else "") + f"</div>{words}"
            f"<div class=pn>{num('点赞', 'likes')}{num('评论', 'comments')}{num('播放', 'plays')}{ratio}</div>"
            f"<a class=go href=\"{e(p['post_url'])}\" target=\"_blank\" rel=\"noopener noreferrer\">{t('点开原帖')}</a></div></article>")


def _unread(b):
    if not b.get("unread"):
        return ""
    return (f"<section class=unread><h4>{t('没读到的账号')}</h4><ul>" + "".join(f"<li><b>{e(u['account'])}</b> {e(u['reason'])}</li>" for u in b["unread"]) + "</ul></section>")


def _posts(b):
    posts = b["posts"]
    if not posts:
        return f"<p class=muted>{t('没有帖子')}</p>" + _unread(b)
    accounts = list(dict.fromkeys(p["account"] for p in posts))
    opts = f"<option value=\"\">{t('全部账号')}</option>" + "".join(f"<option value=\"{e(a)}\">{e(a)}</option>" for a in accounts)
    bar = (f"<div class=pbar hidden><label>{t('账号')} <select class=fa>{opts}</select></label>"
           f"<label>{t('排序')} <select class=fs><option value=t>{t('按时间，新的在前')}</option><option value=m>{t('按比平常高几倍，高的在前')}</option></select></label>"
           f"<label><input type=checkbox class=fw> {t('只看值得学')}</label><span class=fn aria-live=polite></span></div>")
    return (f"<div class=px data-batch=\"{BATCH}\">{bar}<div class=pl>{''.join(_post_card(p, i) for i, p in enumerate(posts))}</div>"
            f"<p class=fz hidden>{t('没有符合的帖子')}</p><button type=button class=fm hidden>{t('再看更多')}</button></div>" + _unread(b))


def _lists(b):
    one = lambda x: (f"<section class=mod><h3>{e(x['title'])}</h3><ol class=best>" + "".join(    # noqa: E731
        f"<li>{_pic(i, 'mini') if 'picture' in i else ''}<b>{e(i['name'])}</b><span>{e(i['text'])}</span></li>" for i in x["items"]) + "</ol></section>")
    return f"<div class=two>{''.join(map(one, b['lists']))}</div>"


def _letter(i):
    """A to Z, then AA, AB and on."""
    return (_letter(i // 26 - 1) if i >= 26 else "") + chr(65 + i % 26)


WIDE = 3                                        # a case with more stills than this has the whole width


def _case(x, more="", cls=""):
    stills = "".join(f"<figure><i class=\"st p-{s['picture']}\" role=img aria-label={t('案例截图')}></i>" + (f"<figcaption>{e(s['note'])}</figcaption>" if s.get("note") else "") + "</figure>"
                     for s in x.get("stills", ()))
    cls += " wide" if len(x.get("stills", ())) > WIDE else ""
    more = (f"<p>{e(x['say'])}</p>" if x.get("say") else "") + more
    note = f"<a class=go href=\"#rd-{x['record']}\">{t('看逐张记录')}</a>" if x.get("record") else ""
    return (f"<article class={f'"ex{cls}"' if cls else 'ex'}><p class=hd><b>{e(x['name'])}</b>" + (f"<b>{e(x['big'])}</b>" if x.get("big") else "") + (f"<small>{e(x['note'])}</small>" if x.get("note") else "") + "</p>"
            + (f"<div class=sts>{stills}</div>" if stills else "") + more + note + f"<a class=go href=\"{e(x['post_url'])}\" target=\"_blank\" rel=\"noopener noreferrer\">{t('点开原帖')}</a></article>")


SAID = {"time": ("时间轴", "镜头表", "时间", "镜头", "屏幕文字"), "pictures": ("张序", "每张内容表", "第几张", "部分", "图上文字")}


def _said(r):
    return tuple(map(t, SAID[r.get("counts", "time")]))


def _bar(r, colour):
    beats = r["beats"]
    names = list(dict.fromkeys(b["kind"] for b in beats))
    return (f"<h4>{_said(r)[0]}</h4><div class=tl><div class=bar>" + "".join(f"<div class=\"bt k{colour[b['kind']]}\" style=\"flex:{b['size']}\" title=\"{e(b['label'])}\"><span>{e(b['label'])}</span></div>" for b in beats)
            + "</div>" + (f"<p class=tk>{''.join(f'<span>{e(x)}</span>' for x in r['ticks'])}</p>" if r.get("ticks") else "")
            + f"<p class=lgd>{''.join(f'<span><i class="dot k{colour[k]}"></i>{e(k)}</span>' for k in names)}</p></div>")


def _shots(r, colour):
    cell = lambda x: f"<td>{e(x)}</td>"      # noqa: E731
    dot = lambda s: f"<i class=\"dot k{colour[s['kind']]}\"></i>" if "kind" in s else ""      # noqa: E731
    _, title, when, part, text = _said(r)
    jobs = any("job" in s for s in r["shots"])
    return (f"<h4>{title}</h4><div class=scroll><table class=\"blk sht\"><thead><tr><th>{when}</th><th>{part}</th><th>{t('画面里有什么')}</th><th>{text}</th>{f'<th>{t("起什么作用")}</th>' if jobs else ''}</tr></thead><tbody>"
            + "".join(f"<tr>{cell(s.get('when', ''))}<td>{dot(s)}{e(s['name'])}</td>{cell(s['sees'])}{cell(s.get('text', ''))}{cell(s.get('job', '')) if jobs else ''}</tr>" for s in r["shots"]) + "</tbody></table></div>")


def _recipe(r, letter):
    points = lambda k: "<ul>" + "".join(f"<li>{e(x)}</li>" for x in r[k]) + "</ul>"      # noqa: E731
    boxes = lambda *ks: "".join(f"<div class=\"bx {c}\"><h4>{t(name)}</h4>{points(k)}</div>" for k, name, c in ks if r.get(k))      # noqa: E731
    two = lambda x: f"<div class=two>{x}</div>" if x else ""      # noqa: E731
    kinds = dict.fromkeys([b["kind"] for b in r.get("beats", ())] + [s["kind"] for s in r["shots"] if "kind" in s])
    colour = {k: i % COLOURS + 1 for i, k in enumerate(kinds)}
    chips = [*r.get("facts", ()), *(r[k] for k in ("people", "voice", "length") if r.get(k))]
    return (f"<section class=\"mod rcp\" id=\"rc-{r['id']}\"><small>{t('配方 {letter}', letter=letter)}</small><h3>{e(r['title'])}</h3><p>{e(r['one'])}</p>"
            + (f"<p class=chs>{''.join(f'<span>{e(x)}</span>' for x in chips)}</p>" if chips else "") + f"<h4>{t('这种拍法的共同点')}</h4>{points('rule')}"
            + f"<h4>{t('可以去看的案例')}</h4><div class=exs>{''.join(map(_case, r['examples']))}</div>" + (f"<p><b>{t('看什么：')}</b>{e(r['watch'])}</p>" if r.get("watch") else "")
            + (f"<h4>{t('同样的路子，没那么好的')}</h4><div class=exs>{''.join(_case(x, cls=' low') for x in r['low'])}</div>" if r.get("low") else "")
            + (f"<p class=gap><b>{t('差在哪：')}</b>{e(r['gap'])}</p>" if r.get("gap") else "")
            + (_bar(r, colour) if r.get("beats") else "") + _shots(r, colour)
            + two(boxes(("bring", "要带什么", ""), ("back", "要交什么", ""))) + two(boxes(("do", "要做", "yes"), ("dont", "不要做", "no")))
            + (f"<div class=\"bx eg\"><h4>{t('用你们的商品拍，示例')}</h4><p>{e(r['example'])}</p></div>" if r.get("example") else "")
            + (f"<h4>{t('下一步测什么')}</h4>{points('test')}" if r.get("test") else "") + "</section>")


def _recipes(b):
    rows = [(r, _letter(i)) for i, r in enumerate(b["recipes"])]
    top = "".join(f"<a class=pk1 href=\"#rc-{r['id']}\"><small>{t('配方 {letter}', letter=n)}</small>" + (f"<span class=tag>{e(r['tag'])}</span>" if r.get("tag") else "") + f"<b>{e(r['title'])}</b><span>{e(r['one'])}</span>"
                  + (f"<small>{e(' · '.join(r['facts']))}</small>" if r.get("facts") else "") + "</a>" for r, n in rows)
    waiting, title = b.get("waiting", ()), e(b.get("waiting_title") or t("还没成配方的"))
    made = lambda w: (f"<h4>{t('怎么拍的')}</h4><ul>{''.join(f'<li>{e(x)}</li>' for x in w['how'])}</ul>" if w.get("how") else "") + (f"<p><b>{t('值不值得试：')}</b>{e(w['try'])}</p>" if w.get("try") else "")      # noqa: E731
    cards = "".join(_case(w["case"], f"<p><b>{e(w['title'])}</b> {e(w['text'])}</p>{made(w)}") for w in waiting if "case" in w)
    lines = "".join(f"<li><b>{e(w['title'])}</b> {e(w['text'])}</li>" for w in waiting if "case" not in w)
    return ((f"<div class=pks>{top}</div>" if rows else f"<p class=muted>{t('还没有配方')}</p>") + (f"<section class=mod><h3>{title}</h3><div class=exs>{cards}</div></section>" if cards else "")
            + "".join(_recipe(r, n) for r, n in rows) + (f"<section class=mod><h3>{title}</h3><ul class=log>{lines}</ul></section>" if lines else ""))


def _record(x):
    pics, jobs = any("picture" in r for r in x["rows"]), any("job" in r for r in x["rows"])
    cell = lambda r, k: f"<td>{e(r.get(k) or '—')}</td>"      # noqa: E731
    rows = "".join("<tr>" + (f"<td>{_pic(r, 'th')}</td>" if pics else "") + cell(r, "when") + cell(r, "sees") + cell(r, "text") + cell(r, "who") + (cell(r, "job") if jobs else "") + "</tr>" for r in x["rows"])
    # the id is inside the fold: a browser opens the fold a link leads into
    return (f"<details class=\"lg rec\"><summary><b>{e(x['title'])}</b>" + (f" <small>{e(x['note'])}</small>" if x.get("note") else "") + f"</summary><div id=\"rd-{x['id']}\" class=rd>"
            f"<a class=go href=\"{e(x['post_url'])}\" target=\"_blank\" rel=\"noopener noreferrer\">{t('点开原帖')}</a>"
            + (f"<dl>{''.join(f'<dt>{e(f["label"])}</dt><dd>{e(f["value"])}</dd>' for f in x['facts'])}</dl>" if x.get("facts") else "")
            + f"<div class=scroll><table class=\"blk sht\"><thead><tr>{f'<th>{t("画面")}</th>' if pics else ''}<th>{t('位置')}</th><th>{t('画面里有什么')}</th><th>{t('图上文字')}</th><th>{t('景别 / 谁')}</th>{f'<th>{t("起什么作用")}</th>' if jobs else ''}</tr></thead>"
            f"<tbody>{rows}</tbody></table></div></div></details>")


def _work(x):
    key = x.get("picture")
    shape = f" style=\"aspect-ratio:{x['width']}/{x['height']}\"" if "width" in x else ""
    pic = f"<i class=\"wp p-{key}\"{shape} role=img aria-label=\"{e(x['name'])}\"></i>" if key else f"<i class=\"wp wno\"><small>{e(x.get('without') or t('没有图'))}</small></i>"
    why = "".join(f"<dt>{e(r['label'])}</dt><dd><b>{e(r['value'])}</b>" + (f"<small>{e(r['note'])}</small>" if r.get("note") else "")
                  + (f"<a class=go href=\"{e(r['link'])}\" target=\"_blank\" rel=\"noopener noreferrer\">{t('点开看')}</a>" if r.get("link") else "") + "</dd>" for r in x["reasons"])
    shots = "".join("<li>" + (f"<small>{e(s['when'])}</small>" if s.get("when") else "") + f"{e(s['says'])}</li>" for s in x.get("shots", ()))
    told = "".join(f"<li>{e(y)}</li>" for y in x.get("reminders", ()))
    return (f"<article class=wk>{pic}<div class=wt><h3>{e(x['name'])}" + (f" <span class=tag>{e(x['tag'])}</span>" if x.get("tag") else "") + f"</h3><dl>{why}</dl>"
            + (f"<h4>{t('每个镜头说什么')}</h4><ol class=wsh>{shots}</ol>" if shots else "") + (f"<h4>{t('提醒')}</h4><ul class=wrm>{told}</ul>" if told else "") + "</div></article>")


def _works(b):
    return (f"<h3>{e(b['title'])}</h3>" if b.get("title") else "") + ("".join(map(_work, b["works"])) or f"<p class=muted>{t('还没有成品')}</p>")


DRAW = {
    "lead": lambda b: f"<p class=lead>{rich(b['text'])}</p>", "note": lambda b: f"<p class=muted>{e(b['text'])}</p>", "asks": _asks, "copy": lambda b: _words(b["text"], b.get("label", "")), "stages": _stages, "lists": _lists, "choices": _choices,
    "posts": _posts, "recipes": _recipes, "works": _works,
    "records": lambda b: (f"<h3>{e(b['title'])}</h3>" if b.get("title") else "") + "".join(map(_record, b["records"])),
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


def _pictures(pictures, room):
    """The style rules of the pictures that fit in `room` bytes, taken in the order given; the places of the others say that theirs was left out."""
    room -= sum(len(k) + 10 for k in pictures) + 100          # what naming the ones left out may take
    rules, left = [], []
    for k, u in pictures.items():
        rule = f".p-{k}{{background-image:url({u})}}"
        if len(rule) <= room:
            rules.append(rule)
            room -= len(rule)
        else:
            left.append(f".p-{k}:after")
    if left:
        rules.append(",".join(left) + "{content:\"" + t("图未放入") + "\";font:11px sans-serif;color:var(--muted)}")
    return "".join(rules)


SAYS = ("复制", "已复制", "已选中，请手动复制", "显示 ", " 条")          # the words in the script
EN_CSS = "body{overflow-wrap:break-word}.cp{overflow-wrap:anywhere}.stp div{grid-template-columns:auto 1fr auto}"          # a word breaks only where it fits no line of its own


def _script():
    """The fixed script, its words in the page's language."""
    script = SCRIPT
    for x in SAYS:
        script = script.replace(f"'{x}'", f"'{t(x)}'")
    return script


def draw(data):
    """The whole HTML document, from data that passes check()."""
    check(data)
    was = LANG.set(data.get("lang", "zh"))
    try:
        return _draw(data)
    finally:
        LANG.reset(was)


def _draw(data):
    ranges, markets, views, pictures = data["ranges"], data["markets"], data["views"], data.get("pictures") or {}
    picks, rules, bodies = [], [], []
    for v in views:
        before = len(picks)
        bodies.append((v, _view(v, picks, rules, ranges, markets), len(picks) > before))
    inputs = "".join(f"<input type=radio name={g} id={g}-{x['id']} aria-label=\"{e(x['name'])}\"{' checked' if i == 0 else ''}>"
                     for g, rows in (("vw", views), ("rg", ranges), ("sd", markets)) for i, x in enumerate(rows))
    menu = "".join(f"<label for=vw-{v['id']}>{e(v['name'])}" + (f" <i>{v['badge']}</i>" if v.get("badge") else "") + "</label>" for v in views)
    bar = "".join(f"<span class=grp><span class=gl>{t(name)}</span>" + "".join(f"<label for={g}-{x['id']}>{e(x['name'])}</label>" for x in rows) + "</span>"
                  for g, name, rows in (("rg", "范围", ranges), ("sd", "市场", markets)) if len(rows) > 1)
    for v, _body, picked in bodies:
        k = v["id"]
        rules.append(f"#vw-{k}:checked~.views .v-{k}{{display:grid}}#vw-{k}:checked~.menu label[for=vw-{k}]{{background:var(--p-f);color:var(--p-t);border-color:var(--p-f);font-weight:700}}"
                     f"#vw-{k}:focus-visible~.menu label[for=vw-{k}]{{outline:3px solid var(--t-l);outline-offset:2px}}" + ("" if picked else f"#vw-{k}:checked~.cbar{{display:none}}"))
    rules += [f"#{g}-{x['id']}:checked~.cbar label[for={g}-{x['id']}]{{background:var(--soft);border-color:var(--ink);font-weight:700}}#{g}-{x['id']}:focus-visible~.cbar label[for={g}-{x['id']}]"
              f"{{outline:3px solid var(--t-l);outline-offset:2px}}" for g, rows in (("rg", ranges), ("sd", markets)) for x in rows]
    posted = any(True for _ in _blocks(data, "posts"))
    has = lambda *ks: any(True for k in ks for _ in _blocks(data, k))      # noqa: E731
    sheets = ["console.css", *(["posts.css"] if posted else []), *(["recipes.css"] if has("recipes", "records") else []), *(["works.css"] if has("works") else [])]
    css = "".join(Path(__file__).with_name(n).read_text("utf-8") for n in sheets) + (EN_CSS if LANG.get() == "en" else "") + "".join(rules)
    head = "".join(f"<p class=muted>{e(x)}</p>" for x in data.get("lines") or [])
    views_html = "".join(f"<div class=\"view v-{v['id']}\">{body}</div>" for v, body, _p in bodies)
    script = f"<script>{_script()}</script>" if posted or 'href="#' in views_html or "<button type=button class=cyb" in views_html else ""
    document = lambda style: (f"<!doctype html><html lang={'en' if LANG.get() == 'en' else 'zh-CN'}><head><meta charset=utf-8><meta name=viewport content=\"width=device-width,initial-scale=1\"><title>{e(data['title'])}</title><style>{style}</style></head>"
            f"<body><main><header><h1>{e(data['title'])}</h1>{head}</header><div class=cc>{inputs}<nav class=menu aria-label={t('菜单')}>{menu}</nav><div class=cbar role=group>{bar}</div><div class=views>"
            + views_html + "</div></div></main>" + script + "</body></html>\n")
    return document(css + _pictures(pictures, PAGE_MAX - len(document(css).encode("utf-8"))))
