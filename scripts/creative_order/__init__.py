"""Pictures ordered from the image role when the client asks (flows 13 to 15, R36). Off until the client turns it on. What is ordered and what may be
spent for it go into the exchange folder (ads.demand/1, spend.grant/1); what came is read back from asset's list and the makers' notes.
creative.json in the data folder holds the switch, the month's cap and every order."""

import hashlib
import json
import re
import shutil
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from adrun import Refusal, Unclear, kinds, money, shelf
from adrun.store import put
from adrun.words import tr

SCENES_CLEARED = False          # AI-drawn scenes: no grant is written and no ad is made of one until what a market asks to be labelled is settled
SHORT, CLI = "meta", "openmax-meta"
MAKER = "image-creative"
USAGE = f"{CLI} creative on [AMOUNT CURRENCY] | off | order PRODUCT COUNT YYYY-MM-DD [CC] [--note TEXT] | cancel ID | status"
BLOCKED = "AI 画的场景图现在还不能投（广告要不要标注还没查清）"


def run(app, a):
    """The `creative` verb."""
    store, (word, *rest) = app.store, a.rest or ["status"]
    s = store.settings()
    now = app.now.astimezone(ZoneInfo(s["zone"]))          # files are dated by the client's day
    with store.lock(wait=10, name="creative"):
        book = _load(store)
        if word == "status":
            return {"on": book["on"], "cap": book["cap"], "orders": [{**o["request"], "name": o["name"], "open": o["open"], "made": o["made"]} for o in book["orders"]]}
        if word == "on" and len(rest) in (0, 2):
            return _on(store, app.hub, s, book, rest, now)
        if word == "off" and not rest:
            gone = [o["request"]["request_id"] for o in book["orders"] if o["open"]]
            book["on"] = False
            return {"on": False, "withdrawn": _close(store, app.hub, book, gone, now)}
        if word == "cancel" and len(rest) == 1:
            if not any(o["open"] and o["request"]["request_id"] == rest[0] for o in book["orders"]):
                raise Refusal("no_order", tr("没有在等的这张单：{x}", x=rest[0]), f"{CLI} creative status")
            return {"withdrawn": _close(store, app.hub, book, rest, now)}
        if word == "order" and len(rest) in (3, 4):
            return _order(store, app.hub, s, book, rest, (a.note or "").strip(), now)
    raise Refusal("bad_order", tr("下单要写清哪款商品、几张、哪天要；开关写 on 或 off"), USAGE)


def _load(store):
    return store._kept("creative", tr("创意下单的记录"), {"on": False, "cap": None, "orders": [], "granted": {}})


def _save(store, book):
    store.put("creative.json", json.dumps(book, ensure_ascii=False, indent=1) + "\n")


# --- the switch ---
def _on(store, hub, s, book, cap, now):
    lacks = []
    if not shutil.which(f"openmax-{MAKER}", path=str(Path(hub) / "bin")) and not shutil.which(f"openmax-{MAKER}"):
        lacks.append(tr("这台主机上没有做图的岗位（openmax-{MAKER}）", MAKER=MAKER))
    if not s.get("library") or not Path(s["library"]).expanduser().is_dir():
        lacks.append(tr("投放设置里没有接好素材库（library），做好的图取不回来"))
    if lacks:
        raise Refusal("cannot_order", tr("先不能开：") + tr("；").join(lacks), f"{CLI} setup --file FILE")
    if cap:
        amount, currency = cap[0].replace(",", ""), cap[1].upper()
        if not re.fullmatch(r"[A-Z]{3}", currency) or not money.amount(cap[0], currency):
            raise Refusal("bad_amount", tr("画场景的钱上限要写一个大于 0 的数和三个字母的币种"), f"{CLI} creative on 200 USD")
        book["cap"] = {"amount": amount, "currency": currency}
        out_ = [o for o in book["orders"] if o["open"] and o["grant"]]
        if any(o["grant"]["cap"]["currency"] != currency for o in out_) or sum(Decimal(str(o["grant"]["cap"]["amount"])) for o in out_) > Decimal(amount):
            for o in out_:          # a lower cap holds for what is already out as well
                o["grant"] = None
    book["on"] = True
    _save(store, book)
    _publish(hub, book, now)
    note = "" if not book["cap"] else tr("上限记下了；{BLOCKED}，现在不授权画场景，只用现有照片做", BLOCKED=tr(BLOCKED)) if not SCENES_CLEARED else ""
    return {"on": True, "cap": book["cap"], **({"note": note} if note else {})}


# --- an order ---
def _order(store, hub, s, book, rest, note, now):
    if not book["on"]:
        raise Refusal("creative_off", tr("创意下单没有开，现在不替您下单。要开跟我说一声"), f"{CLI} creative on")
    if not s["started"]:          # nothing is followed up before that
        raise Refusal("not_started", tr("投放还没有开始，开始以后再下单"), f"{CLI} status")
    word, count, by, *cc = rest
    try:
        by = datetime.strptime(by, "%Y-%m-%d").date()
    except ValueError:
        by = None
    if not (re.fullmatch(r"[1-9]\d?", count) and by and by >= now.date()):
        raise Refusal("bad_order", tr("张数写 1 到 99，哪天要写成 2026-01-31 这样、不早于今天"), USAGE)
    if cc and cc[0] not in s["countries"]:
        raise Refusal("no_country", tr("没有这个国家：{x}。在投的有 {list}", x=cc[0], list=' '.join(s['countries'])), USAGE)
    try:
        hits = shelf.called(shelf.catalog(hub, now), word)
    except Unclear as e:
        raise Refusal("no_shop", str(e), f"{CLI} doctor") from None
    if len(hits) != 1:
        which = tr("、").join(p["handle"] for p in hits)
        raise Refusal("which_product" if hits else "no_product", tr("有几款都叫「{word}」：{which}", word=word, which=which) if hits else tr("店铺里没有「{word}」这款商品", word=word), USAGE)
    handle = hits[0]["handle"]
    number = f"meta-{hashlib.sha256(handle.encode()).hexdigest()[:8]}-{now:%Y%m%d}-{len(book['orders']) + 1}"
    request = {"request_id": number, "platform": "meta", "product": handle, "format": "image", "count": int(count), "needed_by": by.isoformat(),
               **({"market": cc[0]} if cc else {}), **({"note": note} if note else {})}
    order = {"request": request, "name": shelf.label(hits[0]), "open": True, "made": [], "told": None, "grant": _grant(book, number, by, now)}
    book["orders"].append(order)
    _save(store, book)          # written down before it is handed over
    _publish(hub, book, now)
    off = [k for k in s.get("excluded", {}) if k in hits[0]["names"]] or all(kinds.barred({**s, "excluded": {}}, land, hits[0]) for land in cc or s["countries"])
    return {**request, "name": order["name"], "grant": order["grant"] and order["grant"]["cap"],
            **({"careful": tr("这款现在设了不投，单子照下了")} if off else {})}


def _grant(book, number, by, now):
    """What this order may spend on drawn scenes: what the month's cap has not granted yet. None when there is nothing."""
    if not SCENES_CLEARED or not book["cap"]:
        return None
    currency, month = book["cap"]["currency"], f"{now:%Y-%m}"
    had = book["granted"].setdefault(month, {})
    left = Decimal(book["cap"]["amount"]) - Decimal(had.get(currency, "0"))
    if left <= 0 or set(had) - {currency}:          # two currencies cannot be added: the next month starts again
        return None
    had[currency] = str(Decimal(had.get(currency, "0")) + left)
    next_month = (now.date().replace(day=1) + timedelta(days=32)).replace(day=1)          # what a month grants is spent in that month
    return {"id": f"{number}-scenes", "scope": {"request_id": number}, "cap": {"amount": float(left), "currency": currency},
            "validity": {"start": now.isoformat(timespec="seconds"), "end": datetime.combine(min(by + timedelta(days=1), next_month), time(), now.tzinfo).isoformat()},
            "granted_by": {"kind": "autopilot", "preset": "client_cap"}, "step": "p14_E4"}


# --- the files ---
def _publish(hub, book, now):
    """Everything that is still wanted, as one document each. The grant first: an order without one is drawn from photos only."""
    open_ = [o for o in book["orders"] if o["open"]]
    at = now.isoformat(timespec="seconds")
    grants = [o["grant"] for o in open_ if o["grant"] and SCENES_CLEARED]
    _put(hub, "spend.grant", now, "grants", {"contract": "spend.grant/1", "issued_at": at, "grants": grants})
    _put(hub, "ads.demand", now, "requests", {"producer": SHORT, "produced_at": at, "requests": [o["request"] for o in open_]})


def _put(hub, contract, now, key, doc):
    """A file is written once: a second one of a day goes beside the first. Nothing new: nothing written."""
    top = Path(hub) / "exchange" / contract / "1"
    there = sorted((p for p in top.glob(f"{SHORT}*/????-??-??.json") if re.fullmatch(rf"{SHORT}(-r\d+)?", p.parent.name)), key=lambda p: (p.stem, p.parent.name))
    last = json.loads(there[-1].read_text("utf-8").split("\n", 1)[1])[key] if there else []
    if last == doc[key]:
        return
    day, n = max([f"{now:%Y-%m-%d}", *(p.stem for p in there[-1:])]), 1          # never dated before what it replaces
    while (to := top / (SHORT if n == 1 else f"{SHORT}-r{n:02d}") / f"{day}.json").exists():
        n += 1
    put(to, f"# {contract}/1\n" + json.dumps(doc, ensure_ascii=False) + "\n")


def _close(store, hub, book, ids, now):
    for o in book["orders"]:
        if o["request"]["request_id"] in ids:
            o["open"] = False
    _save(store, book)
    _publish(hub, book, now)
    return list(ids)


# --- what came of it ---
def read_file(path):
    text = path.read_text("utf-8")
    return json.loads(text.split("\n", 1)[1] if text.startswith("#") else text)


def read_marked(path, contract):
    text = path.read_text("utf-8")
    first, _, rest = text.partition("\n")
    if first.startswith("#"):
        if first.rstrip() != f"# {contract}":
            raise ValueError(tr("{path}：首行应是 '# {contract}'，实际是 {first!r}", path=path, contract=contract, first=first))
        return json.loads(rest)
    return json.loads(text)


def _short(hub, number):
    """What the newest note about this request says will not be delivered, as [count, why]. Notes are never added up."""
    notes = []
    for p in (Path(hub) / "exchange" / "shelf.delivery" / "1").glob("*/*.json"):
        try:
            d = read_marked(p, "shelf.delivery/1")
            if d.get("request_id") == number and d.get("not_made"):
                notes.append((datetime.fromisoformat(d["made_at"]), [[int(r["count"]), str(r["reason"])] for r in d["not_made"]]))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue          # the round reports a note that cannot be read
    return max(notes)[1] if notes else []


def _made(hub, library, number):
    """{creative: it is a drawn scene} of this request, from asset's newest list and the makers' notes beside the files."""
    out = {}
    try:
        lists = list((Path(hub) / "exchange" / "handoff.batch" / "1").glob("asset*/*.json"))
        rows = read_file(max(lists, key=lambda p: (p.stem, len(p.parent.name), p.parent.name)))["creatives"]
    except (OSError, ValueError, KeyError, TypeError):
        return out
    for c in rows:
        if c.get("request_id") != number or c.get("status") != "ready":
            continue
        scene = False
        for f in c.get("files") or []:
            try:
                scene = read_marked(Path(library).expanduser() / Path(f["path"]).parent / "sources.json", "shelf.delivery/1").get("ai_generated") is True
                break
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
        out[str(c["family"])] = scene
    return out


def news(app):
    """(lines the client has not been told yet, what to call once they were). Orders that are done, refused or past their day are closed then."""
    store = app.store
    s = store.settings()
    now = app.now.astimezone(ZoneInfo(s["zone"]))
    lines, seen = [], {}
    for o in _load(store)["orders"]:
        if not o["open"]:
            continue
        number, count = o["request"]["request_id"], o["request"]["count"]
        here = _made(app.hub, s.get("library") or "", number)
        made, short = sorted({*o["made"], *here}), _short(app.hub, number)
        over = o["request"]["needed_by"] < now.date().isoformat()
        lost = sum(n for n, _ in short)
        closing = over or len(made) >= count or bool(short) and len(made) + lost >= count
        said = [made, short, over]
        seen[number] = (made, said, closing)
        if said == o["told"] or not (made or short or over):
            continue
        blocked = 0 if SCENES_CLEARED else sum(here.values())
        parts = [tr("做好 {n} 张，广告一律先暂停，等人打开", n=len(made)) if made and not blocked else "", tr("做好 {n} 张", n=len(made)) if blocked else "",
                 tr("其中 {blocked} 张没有建广告：{BLOCKED}", blocked=blocked, BLOCKED=tr(BLOCKED)) if blocked else "",
                 tr("少做 {lost} 张：{list}", lost=lost, list=tr('；').join(r for _, r in short)) if short else "", tr("到期了，还没有图") if over and not made else tr("到期了") if over else "",
                 tr("这张单关了，还要的话再跟我说一次") if closing and len(made) < count else ""]
        lines.append(tr("创意单 {name}（要 {count} 张）：", name=o['name'], count=count) + tr("；").join(filter(None, parts)))

    def told():
        with store.lock(wait=10, name="creative"):
            book = _load(store)
            for o in book["orders"]:
                if (got := seen.get(o["request"]["request_id"])) and o["open"]:
                    o["made"], o["told"], o["open"] = got[0], got[1], not got[2]
            _save(store, book)
            _publish(app.hub, book, now)

    return "".join(f"\n{x}" for x in lines), told


# --- the ads ---
def allowed(rows, note, problems, name):
    """What may become ads of a creative's files, each marked when it answers an order of this role (those open paused)."""
    note = note or {}
    if not SCENES_CLEARED and note.get("maker") == MAKER and note.get("ai_generated") is True and rows and rows[0]["kind"] == "image":
        problems["scene:" + name] = tr("素材「{name}」没有建广告：{BLOCKED}", name=name, BLOCKED=tr(BLOCKED))
        return []
    ordered = str(note.get("request_id", "")).startswith(f"{SHORT}-")
    return [{**c, "ordered": ordered} for c in rows]
