"""What can be advertised: the shop's products (catalog/1) and the finished creatives (the client's Asset Library by way of handoff.batch/1, and a folder)."""

import hashlib
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

import creative_order

from . import Unclear
from .words import tr

FRESH = timedelta(hours=26)           # the shop's file is written new every day, and again whenever something changes
SETTLED = 120                         # seconds a file must lie still: before that it may still be on its way in
IMAGE, VIDEO = {".jpg", ".jpeg", ".png"}, {".mp4", ".mov"}
SIZES = ("4x5", "1x1", "", "9x16")    # the first size a creative has is what its ad shows; a 9x16 beside it goes to Stories and Reels
SIZE = re.compile(r"(?:^|[ _-])(4x5|1x1|9x16)(?=$|[ _-])", re.I)         # anywhere in the name: people write a_feed_4x5_1080x1350 too
BESIDE = re.compile(r"[ _-](?:\d{3,4}x\d{3,4}|feed|stor(?:y|ies)|reels?)(?=$|[ _-])", re.I)       # what differs between two sizes of one picture
SKIP = {"archive", "archived", "source", "sources", "raw", "reference", "originals"}
MAX = {"image": 30 << 20, "video": 500 << 20}
OPEN, LAST, SHORT = 1, 1, "不到 {} 件，到了才投"     # R50: made or opened again at `open_units` of what counts (OPEN when not said); raised, a running one stops at LAST


def short(text, n=12):
    return hashlib.sha256(text.encode()).hexdigest()[:n]


def showing(made, c):
    """{ad number: the file it shows} of the ads we made of one of a creative's files, or of the file its sizes were made of."""
    files = {short(x[:12]): x for x in (c["sha"], (c.get("tall") or c)["sha"], *c["from"])}
    return {v["id"]: own for k, v in made.items() if " " in k and (own := v["sha"] if v.get("sha") in files.values() else files.get(k.split()[1]))}


def newest(hub, contract, who="*"):
    """The last file written on the newest day of a contract, by whom it may be; None when there is none."""
    files = list((Path(hub) / "exchange" / contract / "1").glob(who + "/????-??-??.json"))
    return max((creative_order.read_file(p) for p in files if p.stem == max(f.stem for f in files)), key=lambda d: datetime.fromisoformat(d["produced_at"]), default=None)


# --- the shop ---
def catalog(hub, now):
    """{product id: product} of everything the shop has published. Unclear when there is no file, it is old or it is not whole."""
    try:
        doc, out = newest(hub, "catalog"), {}
        if not doc:
            raise Unclear(tr("店铺的商品数据还没有送来"))
        _fresh(doc["produced_at"], now, tr("商品数据"))
        for r in doc["products"]:
            _add(out, r)
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Unclear(tr("店铺的商品数据读不了（{name}）", name=type(e).__name__)) from None
    return out


def _fresh(text, now, what):
    if (at := datetime.fromisoformat(text)).tzinfo is None or now - at > FRESH:
        raise Unclear(tr("店铺的{what}停在 {at:%m-%d %H:%M}，没有更新", what=what, at=at) if at.tzinfo else tr("店铺的{what}没写时区，分不清新旧", what=what))


def orders(hub):
    """(first day, last day, [order]) of the shop's newest file of orders (shop.orders/1, written every night); None when there is none or it cannot be read. Only the console counts them: no ad is stopped or made by them."""
    try:
        doc = newest(hub, "shop.orders")
        return doc and (doc["meta"]["from"], doc["meta"]["to"], list(doc["orders"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def units(product, country):
    """How many of the product the country has; None when the shop does not count them."""
    rows = product["rows"]
    if any(country in v["geo"] for v in rows):
        return sum(v["geo"].get(country) or 0 for v in rows)
    counted = [v["stock"] for v in rows if v["stock"] is not None]
    return sum(counted) if counted else None


def key_units(product, country, rules):
    """How many of the variants the client named (such as size S) the country has; None when none was named, the product has none or it is not counted."""
    named = keys(rules)
    has = [v for v in product["rows"] if any(v["options"].get(_word(option)) == _word(value) for option, value in named)]   # a variant once, however many rules name it
    return sum(n for v in has if (n := v["geo"].get(country, v["stock"])) is not None) if has and any(v["geo"].get(country, v["stock"]) is not None for v in has) else None


def price(product, country, currency):
    """The middle list price in this currency, the country's own where the shop has one; None when there is none that can be read."""
    rows = [(market, n) for market, cur, n in (v["price"] for v in product["rows"]) if cur == currency and re.fullmatch(r"\d+(\.\d+)?", n)]
    got = sorted((n for market, n in rows if market == country), key=float) or sorted((n for _m, n in rows), key=float)
    return got[len(got) // 2] if got else None


def options(hub, products, rules, now):
    """The product list only says size and colour. Where a rule names another option, every variant gets all of its options from the shop's
    stock verdicts: the newest revision of the newest day. Unclear when they are old or do not cover every variant: a rule would pass what it missed."""
    if all(_word(option) in ("size", "colour") for option, _value in keys(rules)):
        return
    files = sorted((Path(hub) / "exchange" / "stock.verdict" / "1").glob("shopify*/????-??-??.json"),          # under shopify, shopify-r02, …
                   key=lambda p: (p.stem, int(p.parent.name.rpartition("-r")[2]) if "-r" in p.parent.name else 1))
    if not files:
        raise Unclear(tr("店铺的库存判断没有覆盖全部商品，缺货规则算不准"))
    try:
        doc = creative_order.read_file(files[-1])
        said = {str(row["variant_id"]): {_word(o["name"]): _word(o["value"]) for o in row["options"]} for v in doc["verdicts"] for row in v["variants"]}
        _fresh(doc["read"]["stock_taken_at"], now, tr("库存判断"))
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Unclear(tr("店铺的库存判断读不了（{name}）", name=type(e).__name__)) from None
    if any(v["variant"] not in said for p in products.values() for v in p["rows"]):
        raise Unclear(tr("店铺的库存判断没有覆盖全部商品，缺货规则算不准"))
    for v in (v for p in products.values() for v in p["rows"]):
        v["options"] = {**said[v["variant"]], **v["options"]}


def _word(text):
    return str(text).strip().casefold()


def _add(out, r):
    ids = {x["kind"]: x["value"] for x in r.get("refs") or []}
    handle = r.get("group") or ids.get("handle")
    if not handle or r.get("gift_card") or not r.get("url"):
        return
    p = out.setdefault(ids.get("product_id") or handle, {"handle": handle, "title": r.get("title") or handle, "colour": set(), "url": r["url"], "names": set(), "rows": [], "type": None, "tags": None})
    p["type"], p["tags"] = p["type"] or r.get("product_type"), p["tags"] if r.get("tags") is None else [*(p["tags"] or ()), *(t for t in r["tags"] if t not in (p["tags"] or ()))]          # tags None: the shop pack did not read them
    p["colour"] |= {r["colour"]} if r.get("colour") else {r["option"]["value"]} if (r.get("option") or {}).get("name") == "colour" else set()
    p["names"] |= {str(x).strip().lower() for x in (handle, r.get("style"), r.get("sku"), r.get("item_id"), *ids.values()) if x}
    said = r.get("option") or {}
    options = ({_word(said["name"]): _word(said["value"])} if said.get("name") and said.get("value") else {}) | ({"colour": _word(r["colour"])} if r.get("colour") else {})
    p["rows"].append({"variant": str(ids.get("variant_id")), "options": options, "open": r["availability"] in ("in_stock", "preorder"), "stock": r.get("stock"), "price": (r.get("market"), r.get("currency"), str(r.get("price"))),
                      "geo": {g["geo"]: g["stock"] for g in r.get("stock_by_geo") or []}})


def keys(rules):
    """[(option, value)]: the variants the client cannot do without. `size` is how the settings said it before."""
    said = [*(rules.get("key_variants") or {}).items(), *([("size", [rules["size"]])] if rules.get("size") else [])]
    return [(option, value) for option, values in said for value in values]


def unmatched(products, rules):
    """The key variants no product in the shop has: a wrong word, which would let everything through."""
    have = {pair for p in products.values() for v in p["rows"] for pair in v["options"].items()}
    return [f"{option} {value}" for option, value in keys(rules) if (_word(option), _word(value)) not in have]


def barred(product, country, rules, was=True):
    """Why the product is not advertised in the country; None when it is. It is in stock when any of its variants can be bought there (it is
    open, and where the shop counts stock by destination, the country has some). Where the client named variants that matter, such as
    {"size": ["S"]}: a product that has one and holds none of it for the country is out of stock too. `was`: it could be advertised the round before.
    Then, where the client raised `open_units`, it stops only at LAST; else it waits for `open_units`, so that one or two back do not switch it on and off."""
    rows = product["rows"]
    here = [v for v in rows if v["open"] and not (v["stock"] and v["geo"].get(country) == 0)]
    if not here:
        return tr("缺货或下架")
    for option, value in keys(rules):
        has = [v for v in rows if v["options"].get(_word(option)) == _word(value)]
        if has and not any(v["open"] and v["geo"].get(country, v["stock"]) != 0 for v in has):
            return tr("{option} {value} 没货", option=option, value=value)
    n, top = counted(product, country, rules), rules.get("open_units", OPEN)
    line = min(LAST + 1, top) if was else top
    return None if n is None or n >= line else tr("本国没货") if line == 1 else tr("只剩 {LAST} 件或没货", LAST=LAST) if was else tr(SHORT).format(line)


def counted(product, country, rules):
    """How many the country has of what counts: of each key variant the product has, the fewest; else of the whole product. None where the
    line does not apply: a variant the shop does not count, or, with no key variant, one sold although none is left (preorder, sold when out)."""
    rows = [v for v in product["rows"] if v["open"]]
    named = [x for x in ([v for v in rows if v["options"].get(_word(o)) == _word(val)] for o, val in keys(rules)) if x]
    if any(v["stock"] is None or not named and v["stock"] <= 0 for has in named or [rows] for v in has):
        return None
    by_land = any(country in v["geo"] for v in product["rows"])          # a variant that does not name the country has none there
    return min(sum(max(v["geo"].get(country, 0) if by_land else v["stock"], 0) for v in has) for has in named or [rows])


def label(product):
    """The name people see: the title, with the colour when the listing is one colour and the title does not say it."""
    colour = next(iter(product["colour"])) if len(product["colour"]) == 1 else ""
    return (product["title"] if not colour or colour.lower() in product["title"].lower() else f"{product['title']} - {colour}").replace("|", "/").strip()


def called(products, word):
    """The products a word means: by handle, style, item number or id; or else by the name people see."""
    word = word.strip().lower()
    return [p for p in products.values() if word in p["names"]] or [p for p in products.values() if label(p).lower() == word]


# --- the creatives ---
def _walk(top):
    for d, subs, files in os.walk(top):
        subs[:] = sorted(s for s in subs if s.lower() not in SKIP and not s.startswith("."))
        yield Path(d), files


class Creatives:
    """found: {product id: [creative]}, stop: {creative id: why}, problems: {key: text}."""

    def __init__(self, now, hashes=None, products=None, folders=None):
        self.found, self.stop, self.problems, self.hashes, self.now = {}, {}, {}, {} if hashes is None else hashes, now
        self.replaced, self.names, self.folders = set(), {}, folders or {}        # folders: {a folder's name: the product it is for}
        for pid, p in (products or {}).items():
            for n in p["names"]:
                self.names.setdefault(n, set()).add(pid)

    def look(self, paths):
        """[creative] of these files and folders, whatever product they are for; nothing is said of what the shelf holds beside them."""
        out, alone = [], {}
        for p in paths:
            if not p.is_dir():
                alone.setdefault(p.parent, []).append(p.name)
        for d, files in [*alone.items(), *(row for p in paths if p.is_dir() for row in _walk(p))]:
            try:
                note = self._note(d / "sources.json") if (d / "sources.json").is_file() else None
                out += self._families(d, files, note and {"creative": d.name, "sources": [], **note})
            except (OSError, LookupError, TypeError, ValueError, AttributeError) as e:
                self.problems["folder:" + short(str(d))] = tr("素材「{name}」读不了（{name2}）", name=d.name, name2=type(e).__name__)
        return out

    def read(self, folder, hub, library=None):
        """Fill `found`, `stop` and `problems` from what the client's library hands over and the folder."""
        inside = Path(library).expanduser().resolve().glob("**/sources.json") if library else ()      # all of them, listed or not: a stop is never taken back
        for p in [*sorted((Path(hub) / "exchange" / "shelf.delivery" / "1").glob("*/*.json")), *sorted(inside)]:
            self._note(p)
        if library:
            try:
                self._library(Path(library).expanduser().resolve(), Path(hub) / "exchange" / "handoff.batch" / "1")
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError) as e:      # not the folder alone: it may hold copies of what the library made ads of
                self.found, self.problems["library"] = {}, tr("素材库的清单读不了（{name}），这一轮没有建新广告", name=type(e).__name__)
                return self
        else:
            self.problems["library"] = tr("素材库没有接好（投放设置里没写 library），放进素材库的图和视频没有建广告")
        try:
            shelves = sorted(d for d in Path(folder).expanduser().iterdir() if d.is_dir() and not d.name.startswith("."))
        except OSError as e:
            if not (library and isinstance(e, FileNotFoundError)):       # it may hold a stop nobody can see now
                self.found, self.problems["creatives"] = {}, tr("素材文件夹读不到，这一轮没有建新广告")
                return self
            shelves, self.problems["creatives"] = [], tr("素材文件夹不在了，只用了素材库里的素材")
        for d in shelves:
            self._product(d)
        for rows in self.found.values():            # what is stopped or replaced; sizes made of a file go with it
            rows[:] = [c for c in rows if c["id"] not in self.replaced and not {c["id"], *(sha[:12] for sha in c["from"])} & {*self.stop}]
        resized = {sha for rows in self.found.values() for c in rows for sha in c["from"]}         # no ads of their own beside the sizes made of them
        for pid, rows in self.found.items():
            seen = set()
            self.found[pid] = [c for c in sorted(sorted(rows, key=lambda c: c["at"], reverse=True), key=lambda c: not c["replaces"]) if (c["fitted"] or c["sha"] not in resized) and not seen & {c["key"], c["sha"]} and not seen.update((c["key"], c["sha"]))]
        return self

    def _library(self, top, root):
        """The finished creatives as the asset pack hands them over, made by people or by a role. It says which are ready; we take no other."""
        lists = [p for p in root.glob("asset*/*.json") if re.fullmatch(r"asset(-r\d+)?", p.parent.name)]       # asset-r02: the day's second one
        newest = creative_order.read_file(max(lists, key=lambda p: (p.stem, len(p.parent.name), p.parent.name)))
        if newest["producer"] != "asset" or not isinstance(newest["creatives"], list):
            raise ValueError
        waits, lost = [], set()
        for c in newest["creatives"]:
            try:
                self._handed(top, c, waits, lost)
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError) as e:     # only this one is left out
                self.problems["family:" + str(c)[:60]] = tr("素材库里的「{x}」读不了（{name}），没有投", x=str(c.get('family') if isinstance(c, dict) else c)[:60], name=type(e).__name__)
        for k, rows, text in (("waits", waits, tr("个成品还不能投，原因看 asset 的 show files")), ("lost", sorted(lost), tr("个商品文件夹对不上店里的商品，里面的成品没有投"))):
            if rows:
                self.problems[k] = tr("素材库里有 {n} {x}：{list}{x2}", n=len(rows), x=text, list=tr('、').join(rows[:3]), x2=tr('…') if len(rows) > 3 else '')

    def _handed(self, top, c, waits, lost):
        mine = [x for x in (*(c.get("ready_for") or []), *(c.get("live") or [])) if x["destination"] == "meta"]
        if any("ref_value" in x for x in mine):             # it runs there already: a record, no file to upload
            return
        paths = {top / f["path"]: f for f in c["files"]}
        homes = {p.parent for p in paths}           # beside the files, the maker's note has what the list does not carry: what it replaces, the verdicts
        note = next((n for d in homes if (p := d / "sources.json").resolve().is_relative_to(top) and p.is_file() and ((n := self._note(p)) is None or n)), {})
        self.replaced.add((note or {}).get("replaces"))
        if c["status"] != "ready" or c.get("rights") in ("pending", "blocked") or any(x["status"] != "ready" for x in mine):
            waits.append(str(c["family"]))
            return
        if note is None or len(homes) != 1 or not all(p.resolve().is_relative_to(top) for p in paths):
            raise ValueError
        pids = set().union(*(self.names.get(str(c[k]).strip().lower(), set()) for k in ("product_id", "product") if c.get(k)))
        made = self._families(homes.pop(), {p.name: f.get("size") for p, f in paths.items()}, c | {"creative": c["family"], "variant": note.get("variant"), "replaces": note.get("replaces"), "ai_generated": note.get("ai_generated")})
        listed, why, other = {f["sha256"] for f in paths.values()}, None, note.get("creative", c["family"]) != c["family"]
        if not pids:
            lost.add(str(c.get("product") or c["product_id"]))
        elif other or len(pids) > 1:
            why = tr("的说明写的是另一个编号") if other else tr("对上了好几款商品")
        elif not any(p.suffix.lower() in (*IMAGE, *VIDEO) for p in paths):
            why = tr("的文件格式 Meta 这边不收")
        elif any(f["sha"] not in listed for m in made for f in (m, m.get("tall")) if f):
            why = tr("在清单之后改过，等 asset 的下一份清单")
        else:
            self.found.setdefault(next(iter(pids)), []).extend(made)
        if why:
            self.problems["family:" + c["family"]] = tr("素材库里的「{family}」{why}，没有投", family=c['family'], why=why)

    def _note(self, path):
        try:
            note = creative_order.read_marked(path, "shelf.delivery/1")
            for x in note.get("stop") or []:
                self.stop[str(x["creative"])] = x.get("reason") or tr("做素材的人要求停")
            return note
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.problems["note:" + short(str(path))] = tr("素材说明读不了：{name}/{name2}", name=path.parent.name, name2=path.name)

    def _product(self, top):
        own = self.names.get(self.folders.get(top.name, top.name).strip().lower(), set())
        for d, files in _walk(top):
            try:
                self._folder(top, d, files, own)
            except (OSError, LookupError, TypeError, ValueError, AttributeError) as e:          # whatever is in it, only this folder is left out
                self.problems["folder:" + short(str(d))] = tr("素材「{name}/{name2}」读不了（{name3}），没有投", name=top.name, name2=d.name, name3=type(e).__name__)

    def _folder(self, top, d, files, own):
        note = None
        if "sources.json" in files:
            note = self._note(d / "sources.json")
            if note is None or not self._usable(d, note):
                return
        pids = own
        if note and note.get("item"):
            named = [self.names.get(str(x).strip().lower(), set()) for x in note["item"]]
            pids = own & set().union(*named) or (set().union(*named) if not own else own)
        made = self._families(d, files, note)
        if made and len(pids) != 1:
            self.problems["folder:" + top.name] = tr("素材文件夹「{name}」", name=top.name) + (tr("对不上在售的商品") if not pids else tr("对上了好几款商品，分不清是哪一款"))
        elif made:
            self.found.setdefault(next(iter(pids)), []).extend(made)

    def _usable(self, d, note):
        if note.get("replaces"):
            self.replaced.add(note["replaces"])
        for key, bad, what in (("sample:", note.get("placeholders"), tr("还是样稿")), ("name:", note.get("creative") != d.name, tr("的说明写的是另一个编号"))):
            if bad:
                self.problems[key + d.name] = tr("素材「{name}」{what}，没有投", name=d.name, what=what)
                return False
        return True

    def _families(self, d, files, note):
        """One creative for each picture or video, whatever sizes it comes in. With a note the folder is one creative."""
        fams = {}
        for name in sorted(files):
            (stem, ext), path = os.path.splitext(name), d / name
            kind = "image" if ext.lower() in IMAGE else "video" if ext.lower() in VIDEO else None
            if not kind or name.startswith("."):
                continue
            try:
                st = path.stat()
                path.open("rb").close()
            except OSError as e:
                self.problems["file:" + short(str(path))] = tr("素材文件「{name}/{name2}」打不开（{name3}），没有投", name=d.name, name2=name, name3=type(e).__name__)
                continue
            if self.now.timestamp() - st.st_mtime < SETTLED:
                if note:                            # the folder is one creative: not half of it
                    return []
                continue
            if not 0 < st.st_size <= MAX[kind]:
                self.problems["file:" + short(str(path))] = tr("素材文件「{name}/{name2}」", name=d.name, name2=name) + (tr("太大") if st.st_size else tr("是空的")) + tr("，没有投")
                continue
            m, said = SIZE.search(stem), files[name] if isinstance(files, dict) else None       # the library's list says the size
            size = said if said in SIZES else m.group(1).lower() if m else ""
            fams.setdefault((kind, "" if note else SIZE.sub("", stem)), {}).setdefault(size, (path, st))
        for k in [k for k, sizes in fams.items() if {*sizes} == {"9x16"}]:          # a 9x16 alone goes to the picture whose name is the same but for BESIDE
            if home := next((v for o, v in fams.items() if o[0] == k[0] and "9x16" not in v and BESIDE.sub("", o[1]) == BESIDE.sub("", k[1])), None):
                home.update(fams.pop(k))
        fams = {k: v for k, v in fams.items() if k[0] == "video"} if note and len(fams) > 1 else fams          # a video's own cover is no second creative
        out = []
        for (kind, _stem), sizes in sorted(fams.items(), key=lambda kv: kv[0][0] != "video"):
            main = next(s for s in SIZES if s in sizes)
            c = {"kind": kind, "path": str(sizes[main][0]), "sha": self._sha(*sizes[main])}
            c["id"] = note["creative"] if note else c["sha"][:12]
            c["key"], c["warnings"] = short(c["id"]), [w.get("detail") or w.get("check") or "" for w in (note or {}).get("warnings") or []]
            if "9x16" in sizes and main != "9x16" and (tall := self._sha(*sizes["9x16"])) != c["sha"]:        # Meta refuses one file twice in an ad
                c["tall"] = {"kind": kind, "path": str(sizes["9x16"][0]), "sha": tall}
            said = (note or {}).get("variant") or {}        # {"4:5" or "9:16": how} of the sizes with a verdict; "none" is not made, and says why
            c["sizes"], c["replaces"] = {s: v["how"] for s in ("4:5", "9:16") if isinstance(v := said.get(s.replace(":", "x")), dict) and v.get("how") in ("whole", "crop", "blur", "ground", "none") and (v["how"] != "none" or v.get("reason") in ("client_declined", "source_too_small", "share_too_small", "refused_at_check"))}, (note or {}).get("replaces")
            c["fitted"] = fitted = (note or {}).get("maker") == "placement-fit"          # sizes the image or video capability made of the client's file
            made, yes = {"frame", "ground"} & {*said} or {*c["sizes"].values()} & {"crop", "blur", "ground"}, said.get("approved")
            c["unseen"] = bool(fitted and made and not (isinstance(yes, dict) and yes.get("by") and yes.get("on")))       # made by an agent, and the client has not said yes to it
            c["from"], c["at"] = set(note["sources"]) if fitted else set(), str(note.get("made_at") or "") if fitted else ""
            c["upright"] = c.get("tall") or ({k: c[k] for k in ("kind", "path", "sha")} if main == "9x16" and c["from"] - {c["sha"]} else None)          # the 9:16 for the ads that show the file already
            out.append(c)
        return creative_order.allowed(out, note, self.problems, d.name)

    def _sha(self, path, st):
        seen = self.hashes.get(str(path))
        if seen and seen[:2] == [st.st_size, st.st_mtime_ns]:
            return seen[2]
        with open(path, "rb") as f:
            h = hashlib.file_digest(f, "sha256")
        self.hashes[str(path)] = [st.st_size, st.st_mtime_ns, h.hexdigest()]
        return h.hexdigest()
