"""What the client decides: the first settings, and the orders after them. Written down first, then done on Meta, then read back."""

import json
import re
from datetime import date
from zoneinfo import ZoneInfo

from ug_meta_api import edit
from ug_meta_api.graph import MetaError, Unknown

from . import Refusal, Unclear, ads, fit, gate, kinds, money, shelf, texts
from . import words as speech
from .round import Round
from .words import theirs, tr

ASK = {"account": "广告账户编号"}          # enough for the daily check and advice (p1_A19)
BEGIN = {"page_id": "Facebook 主页编号", "pixel_id": "像素编号", "creatives": "素材文件夹"}
OPTIONAL = {"shop_id", "instagram_id", "brand", "excluded", "rules", "folders", "library", "stop_roas", "target_roas", "catalog_id", "console_url", "make_sizes", "level", "a_day", "language"}
ONCE = ("stop_first",)                       # a switch there was before the changes had classes (R62)
NAMED = {"stop": "waste", "stock": "stock", "less": "down", "catalog": "catalog", "build": "ad", "raise": "week", "open": "open", "back": "back"}          # what `always` is said of
RETIRED = ("min_stock", "no_sale")          # rules there were once: what a settings file or the kept settings still say is dropped
SAID = {"done": "改好了", "restored": "读回不对，已还原", "stuck": "读回不对，还原不了，要人看", "unclear": "Meta 没回话，要再查"}          # what a named ad's change came to
SIZE = {"tall": "9:16", "feed": "4:5"}          # the size that can be put on an ad that runs; the 4:5 on one of a 9:16 alone
CHANGE = 240            # seconds an order waits for the round that is running; the round is asked to end early


def setup(store, meta_for, doc, now, fresh=False, admin=False):
    """Check the client's settings and keep them. Nothing runs before `start`. `fresh`: what was kept before does not count."""
    if not isinstance(doc, dict) or not isinstance(doc.get("countries", {}), dict):
        raise Refusal("bad_settings", tr("设置文件要是一个 JSON 对象，countries 也是"), "openmax-meta setup --file FILE")
    account = _merged(doc, {} if fresh else kept(store))["account"]
    a = read(meta_for(account), account, "currency,timezone_name,account_status,min_campaign_group_spend_cap")
    if doc.get("catalog_id"):                       # a wrong number, or no right to the catalog: told now, not by a campaign that cannot be made
        read(meta_for(account), str(doc["catalog_id"]), "name")
    with store.lock(wait=10, name="settings"):      # Meta was asked before: an order does not wait for it
        return _keep(store, doc, {} if fresh else kept(store), a, now, admin)


def kept(store):
    try:
        return store.settings()
    except Refusal as e:
        if e.code != "not_set_up":
            raise Refusal(e.code, tr("投放设置读不了，没有改任何东西。先把它挪走，再重新上岗"), e.next) from None
        return {}


def _merged(doc, old):
    """The file on top of what is kept. What it does not say stays as it was, and no product is let back in: that is what `include` is for."""
    if not old:                                     # who was set up before there was a choice goes on in Chinese
        doc = {"language": speech.NEW, **doc}
    doc = {k: v for k, v in doc.items() if k not in ONCE}
    unknown, had = sorted(set(doc) - {*ASK, *BEGIN} - OPTIONAL - {"countries"}), old.get("countries", {})
    doc = {**{k: old[k] for k in (*ASK, *BEGIN, *OPTIONAL) if k in old}, **doc,
           "countries": {**had, **{cc: {**had.get(cc, {}), **c} if isinstance(c, dict) else c for cc, c in doc.get("countries", {}).items()}}}
    if doc.get("language") in speech.LANGUAGES:
        speech.use(doc["language"])                  # what is wrong with the file is said in it too
    bad = [tr("缺 {k}（{why}）", k=k, why=tr(why)) for k, why in {**ASK, **(BEGIN if old.get("started") else {})}.items() if not doc.get(k)]
    bad += [tr("不认识 {k}", k=k) for k in unknown]
    lands = doc["countries"]
    for cc, c in lands.items():
        if not re.fullmatch("[A-Z]{2}", cc) or not isinstance(c, dict):
            bad.append(tr("国家「{cc}」要写两个大写字母的代码", cc=cc))
            continue
        bad += [tr("{cc} 缺 {k}（{why}）", cc=cc, k=k, why=why) for k, why in (("monthly", tr("每月多少钱")), ("stop_loss", tr("一条广告一天白花到多少钱就停；写了 stop_roas 就不用写"))) if not c.get(k) and not (k == "stop_loss" and doc.get("stop_roas"))]
        bad += [tr("{cc} 里不认识 {k}", cc=cc, k=k) for k in sorted(set(c) - {"monthly", "stop_loss", "path", "extra", "catalog_set", "stop_roas", "target_roas"})]
    own = {cc: {k: c[k] for k in ("stop_roas", "target_roas") if c.get(k) is not None} for cc, c in lands.items() if isinstance(c, dict)}
    lines = {k: doc.get(k) for k in ("stop_roas", "target_roas") if doc.get(k) is not None}
    wrong = [k for k, v in (*lines.items(), *((f"{cc} {k}", v) for cc, c in own.items() for k, v in c.items())) if not (isinstance(v, str) and re.fullmatch(r"\d{1,2}(\.\d{1,2})?", v) and float(v) > 0)]
    bad += [tr("{k}（卖的钱要是花费的几倍：低于 stop_roas 的广告就停，国家每天的钱按 target_roas 加减）要写成带引号的数，例如 \"2\"", k=k) for k in wrong]
    if not wrong and len(lines) == 2 and float(lines["target_roas"]) < float(lines["stop_roas"]):
        bad.append(tr("target_roas（目标回报）不能低于 stop_roas（最低回报）"))
    if not wrong and (some := [cc for cc, c in own.items() if "stop_roas" in c]) and "stop_roas" not in lines:          # the console judges every country, or none
        bad.append(tr("{list} 写了自己的 stop_roas，整个账户的 stop_roas 也要写：没单独写的国家用它", list=tr("、").join(some)))
    elif not wrong:
        bad += [tr("{cc} 的 target_roas（目标回报）不能低于它的最低回报 {least}", cc=cc, least=low) for cc, c in own.items() if c.get("target_roas") and (low := c.get("stop_roas") or lines.get("stop_roas")) and float(c["target_roas"]) < float(low)]
    if (url := doc.get("console_url")) is not None and not (isinstance(url, str) and re.fullmatch(r"https://[^\s<>\"']+", url)):
        bad.append(tr("console_url（客户打开控制台的网址）要写成 https:// 开头的一个地址，不带空格"))
    if (shop := doc.get("shop_id")) is not None and not (isinstance(shop, str) and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.myshopify\.com", shop)):
        bad.append(tr("shop_id 要写 Shopify 店铺的永久地址，例如 demo.myshopify.com"))
    rules, names = doc.get("rules") or {}, doc.get("folders") or {}
    if isinstance(rules, dict):
        rules = {k: v for k, v in rules.items() if k not in RETIRED}
        doc.update({"rules": rules} if "rules" in doc else {})
    if not _rules(rules):
        bad.append(tr('rules 要写成 {"key_variants": {"Size": ["S"]}, "open_units": 5}：哪个选项的哪个值没货就算整款缺货，至少剩几件才新建或重新打开（1 以上的整数，不写就是 1：有货就投）；客户没定就写 {}'))
    if not isinstance(names, dict) or not all(isinstance(v, str) for v in names.values()):
        bad.append(tr('folders 要写成 {"文件夹名": "商品"}'))
    if not isinstance(doc.get("library") or "", str):
        bad.append(tr('library 要写素材库在本机的文件夹，和 asset 的 ASSET_SHELF_DIR 一样'))
    if not isinstance(doc.get("make_sizes", False), bool):
        bad.append(tr("make_sizes（缺的尺寸以后都让 Agent 补，不再逐个问）写 true 或 false"))
    if (at := doc.get("level")) is not None and at not in (gate.SUGGEST, *gate.WRITES):
        bad.append(tr('level（要不要让程序动手）写 "suggest"（只给建议）、"ask"（花钱先问）或 "act"（直接做）'))
    if not _a_day(doc.get("a_day") or {}, lands):
        bad.append(tr('a_day（选了直接做，每个国家每天最多加多少）要写成 {"SG": "30"}，国家要在 countries 里'))
    if doc.get("language", speech.NEW) not in speech.LANGUAGES:
        bad.append(tr('language（给人看的字用哪种语言）写 "en"（英文）或 "zh"（中文）'))
    out = doc.get("excluded") or {}
    if not isinstance(out, dict) or not all(isinstance(v, list) and v and all(isinstance(c, str) for c in v) and set(v) <= {"*", *lands} for v in out.values()):
        bad.append(tr('excluded 要写成 {"商品": ["*"]} 或 {"商品": ["SG"]}，国家要在 countries 里'))
    if bad:
        raise Refusal("bad_settings", tr("；").join(bad), tr("改好设置文件，再跑 openmax-meta setup --file FILE"))
    doc["account"] = str(doc["account"]) if str(doc["account"]).startswith("act_") else f"act_{doc['account']}"
    doc["excluded"] = dict(old.get("excluded", {}))
    for handle, v in out.items():
        name = handle.strip().lower()
        doc["excluded"][name] = sorted({*doc["excluded"].get(name, []), *v})
    return doc


def lacks(s):
    """What has to be said before ads are made and money is planned, each in words. For the daily check nothing of it is needed."""
    return [tr("缺 {k}（{why}）", k=k, why=tr(why)) for k, why in BEGIN.items() if not s.get(k)] + ([] if s["countries"] else [tr("缺 countries（投哪些国家、每国每月多少钱）")])


def whole(s):
    """Refused while something of `lacks` is not said."""
    if no := lacks(s):
        raise Refusal("not_all_said", tr("开始投之前还要说清：{list}", list=tr("；").join(no)), "openmax-meta setup --file FILE")


def _rules(rules):
    if not isinstance(rules, dict) or not set(rules) <= {"key_variants", "size", "open_units"} or not isinstance(rules.get("size", ""), str):
        return False
    if (n := rules.get("open_units", 1)) is True or not isinstance(n, int) or n < 1:
        return False
    said = rules.get("key_variants", {})
    return isinstance(said, dict) and all(k and isinstance(v, list) and v and all(isinstance(x, str) and x.strip() for x in v) for k, v in said.items())


def _a_day(said, lands):
    return isinstance(said, dict) and set(said) <= set(lands) and all(isinstance(v, str) and re.fullmatch(r"\d{1,9}(\.\d{1,2})?", v) and float(v) > 0 for v in said.values())


def _keep(store, doc, old, a, now, admin):
    doc = _merged(doc, old)
    lands = doc["countries"]
    cur, low = a["currency"], int(a.get("min_campaign_group_spend_cap") or 0)
    for cc, c in lands.items():
        n, stop = money.amount(c["monthly"], cur), money.amount(c["stop_loss"], cur) if c.get("stop_loss") else None
        if n < max(low, 1) or stop == 0:
            raise Refusal("too_little", tr("{cc} 每月的钱至少要 {money}（Meta 的最低上限），停止线要大于 0", cc=cc, money=money.shown(low, cur)), tr("改好设置文件，再跑 openmax-meta setup --file FILE"))
    if old and old["account"] != doc["account"]:
        raise Refusal("other_account", tr("这里已经在管另一个广告账户，换账户要换一个数据文件夹"), "openmax-meta doctor --live")
    new = {"brand": "", "instagram_id": "", **doc, "currency": cur, "zone": a["timezone_name"], "least": low,
           "stopped": old.get("stopped", []), "started": old.get("started", False), "auto_open": old.get("auto_open", False), "sync_asked": old.get("sync_asked", 0) + 1, "sales": old.get("sales", []), **{k: old[k] for k in ("level_since", "kinds", "allowed", "placed", "always", "asks_first", "classes") if k in old}}
    _allowed(old, new, admin)
    if new.get("level") in gate.WRITES and old.get("level") != new["level"]:
        new["classes"] = True                       # read to the client when they chose (guide/approve.md)
    if new["started"] and new.get("level") != old.get("level"):
        _since(new, now)
    store.save_settings(new)
    day = now.astimezone(ZoneInfo(new["zone"])).date()
    high = [cc for cc, c in lands.items() if c.get("stop_loss") and money.minor(c["stop_loss"], cur) > money.daily(money.minor(c["monthly"], cur), day)]
    return {"countries": {cc: {"monthly": money.shown(money.minor(c["monthly"], cur), cur), "daily": money.shown(money.daily(money.minor(c["monthly"], cur), day), cur),
                               "stop_loss": money.shown(money.minor(c["stop_loss"], cur), cur) if c.get("stop_loss") else tr("按客单价和回报 {stop_roas} 算", stop_roas=money.least(doc, cc)),
                               **{k: c[k] for k in ("stop_roas", "target_roas") if c.get(k)}} for cc, c in lands.items()},
            **({"note": tr("停止线比每天的钱还高，几乎不会起作用：") + tr("、").join(high)} if high else {}),
            "language": new.get("language", "zh"), "level": tr(gate.NAMES[gate.level(new)]), "started": new["started"], **({} if new["started"] or not (no := lacks(new)) else {"before_start": no}), "account_open": a.get("account_status") == 1}


def _since(s, now):
    """From today on the shop is at this level: two weeks of `suggest` are counted from here."""
    s["level_since"] = now.astimezone(ZoneInfo(s["zone"])).date().isoformat()


def read(meta, path, fields):
    try:
        return meta.get(path, fields=fields)
    except (MetaError, Unknown) as e:
        raise Refusal("meta_refused", theirs(str(e)), "openmax-meta doctor --live") from None


def shop(hub, now, so=""):
    try:
        return shelf.catalog(hub, now)
    except Unclear as e:
        raise Refusal("no_shop", f"{e}{so}", tr("装好店铺数据包，让它先交一次商品数据")) from None


def admin_only(admin, what):
    if not admin:
        raise Refusal("admin_only", tr("{what}只认超管说的。没有改；请超管来说，是超管说的就加 --admin", what=what), "openmax-meta status")


def _allowed(old, new, admin):
    """Whichever way it is said: another level, and with `ask` and `act` more money for a month or for one more country, only on an admin's word (R62). The first choice of a level is made while setting up; the month's money is free until the start, nothing is spent yet."""
    begun = old.get("started")
    if begun or "level" in old:                               # what was chosen holds from the start on: changing it before is a change too
        if old.get("level") != new.get("level"):
            admin_only(admin, tr("换档"))
        if old.get("a_day", {}) != new.get("a_day", {}):      # at the other levels too: it would hold after the change to `act`
            admin_only(admin, tr("改每天最多加多少"))
    if not begun:
        return
    had = {cc: money.minor(c["monthly"], old["currency"]) for cc, c in old["countries"].items()}
    if gate.level(old) in gate.WRITES and any(money.minor(c["monthly"], new["currency"]) > had.get(cc, 0) for cc, c in new["countries"].items()):
        admin_only(admin, tr("提高每月上限"))


def _always(s, args, admin):
    """`off`: a class of changes is asked for from now on, or a word given earlier is taken back. `on` gives no new word (R62): it only lets go on what was taken back twice."""
    on, name, rest = args[0] if args else "", args[1] if len(args) > 1 else "", args[2:]
    kind, usage = NAMED.get(name), "openmax-meta always off raise SG"
    may = gate.CLASS.get(kind) == gate.MAY
    land = on == "off" and may and gate.level(s) != gate.ACT          # a word was for one country; at `act` there is none, and the whole class is asked for
    if on not in ("on", "off") or not kind or len(rest) != land:
        raise Refusal("bad_order", tr("写 on 或 off 和哪类动作；收回「以后都这样」的还要写哪个国家。动作有 {list}", list=" ".join(NAMED)), usage)
    if land and rest[0] not in s["countries"]:
        raise Refusal("no_country", tr("没有这个国家：{list}", list=rest[0]), usage)
    if on == "on":
        if kind not in s.get("asks_first", ()) or may and gate.level(s) != gate.ACT:
            raise Refusal("no_new_word", tr("「以后都这样」不再新收。加预算、打开新广告、重新打开广告也不想问的，请超管把这家店换成「直接做」"), "openmax-meta level act SG=30 --admin")
        admin_only(admin, tr("恢复不用问"))
        s["asks_first"] = [k for k in s["asks_first"] if k != kind]
    elif land:
        if kind == "open" and s.get("auto_open"):          # it was said for every country: from now on for the others
            s["auto_open"], s.setdefault("always", {})["open"] = False, {cc: {} for cc in s["countries"]}
        s.get("always", {}).get(kind, {}).pop(rest[0], None)
    else:
        s["asks_first"] = sorted({*s.get("asks_first", []), kind})
        s.update({"auto_open": False} if kind == "open" else {})


def order(store, verb, args, hub, now, doc=None, admin=False):
    """Change the settings for one order. Returns the countries it touches. doc: the whole list of kinds, with `kinds`."""
    with store.lock(wait=10, name="settings"):
        s = store.settings()
        old = {**s, "countries": {cc: {**c} for cc, c in s["countries"].items()}}
        if verb == "start":
            if not s["started"] and not s.get("kinds"):          # what the client did not say may be advertised is not
                raise Refusal("no_kinds", tr("还没有和客户定好哪几类商品能投"), "openmax-meta kinds")
            if not s["started"]:                    # who began before there were levels stays as they are
                s.setdefault("level", gate.SUGGEST)
                _since(s, now)
            s["started"] = True
        elif verb == "level":
            more = dict(x.partition("=")[::2] for x in args[1:])
            if args[:1] not in ([gate.SUGGEST], [gate.ASK], [gate.ACT]) or more and args[0] != gate.ACT or not _a_day({k: v for k, v in more.items() if v != "0"}, s["countries"]) or not set(more) <= set(s["countries"]):
                raise Refusal("bad_order", tr("要不要让程序动手，写 suggest（只给建议）、ask（花钱先问）或 act（直接做）；act 后面写每个国家每天最多加多少，0 是不再直接加"), "openmax-meta level act SG=30 --admin")
            if more:
                s["a_day"] = {k: v for k, v in {**s.get("a_day", {}), **more}.items() if v != "0"}
            if s.get("level") != args[0]:
                s["level"], s["classes"] = args[0], args[0] in gate.WRITES or s.get("classes", False)
                _since(s, now)
            lands = []
        elif verb == "always":
            _always(s, args, admin)
            lands = []
        elif verb == "autoopen":
            if args not in (["on"], ["off"]):
                raise Refusal("bad_order", tr("新广告要不要自动打开，写 on 或 off"), "openmax-meta autoopen on")
            if args == ["on"] and (gate.level(s) in gate.WRITES or gate.level(s) == gate.SUGGEST and s["started"]):          # on `suggest` it does nothing yet, and would hold after the change to `ask`
                admin_only(admin, tr("「以后都这样」"))
            s["asks_first"] = [k for k in s.get("asks_first", []) if k != "open"] + ["open"] * (args == ["off"] and gate.level(s) == gate.ACT)          # the level opens them: only this has them wait
            s["auto_open"], lands = args == ["on"], []
            s.get("always", {}).pop("open", None)          # this word is for every country, and goes before what was said of one
        elif verb in ("exclude", "include"):
            _product(s, verb, args, hub, now, store.peek())
        elif verb == "kinds":
            s = kinds.change(s, args, doc, kinds.shop(hub, now))
        elif verb == "sync":
            lands = args or list(s["countries"])
            if not set(lands) <= set(s["countries"]):
                raise Refusal("no_country", tr("没有这个国家：{list}。在投的有 {list2}", list=' '.join(lands), list2=' '.join(s['countries'])), "openmax-meta sync")
        elif not s["countries"]:
            raise Refusal("no_country", tr("还没说投哪些国家、每国每月多少钱"), "openmax-meta setup --file FILE")
        else:
            lands = list(s["countries"]) if args == ["all"] else args[:1] if verb in ("budget", "keep") else args
            if not lands or not set(lands) <= set(s["countries"]):
                raise Refusal("no_country", tr("没有这个国家：{list}。在投的有 {list2}，全部写 all", list=' '.join(lands), list2=' '.join(s['countries'])), f"openmax-meta {verb} {next(iter(s['countries']))}")
            if verb == "budget":
                if len(args) != 2:
                    raise Refusal("bad_order", tr("改预算要写一个国家和每月的钱"), "openmax-meta budget SG 3000")
                if money.amount(args[1], s["currency"]) < max(s["least"], 1):
                    raise Refusal("bad_amount", tr("每月的钱至少要 {money}（Meta 的最低上限）；要停请用 stop", money=money.shown(s['least'], s['currency'])), f"openmax-meta stop {args[0]}")
                s["countries"][args[0]]["monthly"] = args[1]
            elif verb == "keep":
                s["countries"][args[0]]["monthly"] = _asked(store, s, args[0], now)
            else:
                s["stopped"] = sorted(set(s["stopped"]) | set(lands) if verb == "stop" else set(s["stopped"]) - set(lands))
        if verb in ("sync", "exclude", "include", "kinds"):
            s["sync_asked"] = s.get("sync_asked", 0) + 1      # the catalog ads follow this at once, or by the next round
        _allowed(old, s, admin)
        store.save_settings(s)
        return list(s["countries"]) if verb in ("start", "exclude", "include", "kinds") else lands


def _asked(store, s, cc, now):
    """The month's money that goes with the amount somebody set by hand, as the client was asked."""
    q = (store.peek()["campaigns"].get(cc) or {}).get("asked")
    if not q or not q["monthly"] or (now.astimezone(ZoneInfo(s["zone"])).date() - date.fromisoformat(q["day"])).days > 7:
        raise Refusal("nothing_asked", tr("{cc} 这几天没有人手改过预算，没有可以保持的", cc=cc), f"openmax-meta budget {cc} AMOUNT")
    return q["monthly"]


def _product(s, verb, args, hub, now, state):
    if not args:
        raise Refusal("bad_order", tr("要写是哪一款商品"), f"openmax-meta {verb} HANDLE")
    name, lands = args[0].strip().lower(), args[1:] or ["*"]
    if not set(lands) <= {"*", *s["countries"]}:
        raise Refusal("no_country", tr("没有这个国家：{list}", list=' '.join(lands)), f"openmax-meta {verb} {args[0]}")
    kept_out = verb == "include" and name != "catalog" and bool(s.get("kinds"))          # until the shop says otherwise: these words are for a product its kind keeps out
    try:
        products = shelf.catalog(hub, now)
        hits = shelf.called(products, name)
        if not hits and not (verb == "include" and (name == "catalog" or name in s["excluded"])):
            raise Refusal("no_product", tr("店铺里没有「{x}」这款商品，用商品链接最后那一段", x=args[0]), f"openmax-meta {verb} HANDLE")
        if hits and name not in hits[0]["names"]:          # said by the name people see: kept by the handle, when that is one product
            if len(hits) > 1:
                raise Refusal("which_product", tr("有 {n} 款都叫「{x}」：{list}，要说是哪一款", n=len(hits), x=args[0], list=tr('、').join(p['handle'] for p in hits)), f"openmax-meta {verb} {hits[0]['handle']}")
            name = hits[0]["handle"].strip().lower()
        other = sorted({k for k in s["excluded"] for p in hits if k in p["names"]} - {name})
        if verb == "include" and other and name not in s["excluded"]:
            raise Refusal("other_name", tr("这款是按「{list}」不投的，要用这个名字恢复（同一名字的商品会一起恢复）", list=tr('、').join(other)), f"openmax-meta include {other[0]}")
        kept_out = kept_out and any(kinds.barred({**s, "excluded": {}}, cc, p, kinds.had(state, pid)) for pid, p in products.items() if p in hits for cc in (s["countries"] if lands == ["*"] else lands))
    except Unclear:
        pass                                        # the shop cannot be read now: keep the client's word as it is
    had = s["excluded"].get(name, [])
    if verb == "include":
        s["excluded"][name] = [] if lands == ["*"] else [c for c in (s["countries"] if "*" in had else had) if c not in lands]
        if not s["excluded"][name]:
            del s["excluded"][name]
        if kept_out:                                # its kind is not advertised, or nobody knows its kind: this one is, by the client's word
            s["allowed"] = {**s.get("allowed", {}), name: sorted({*s.get("allowed", {}).get(name, []), *lands})}
        return
    if lands == ["*"]:
        s["allowed"] = {h: v for h, v in s.get("allowed", {}).items() if h != name}
    s["excluded"][name] = sorted({*had, *lands})


def remake(store, meta, args, hub, now):
    """`include` is also the client's word for an ad set somebody deleted in Ads Manager: where no ad set of the product is left, forget what was made of it, so that the next round makes it anew. What did not work, in words."""
    name, wrong = args[0].strip().lower(), []
    if name == "catalog":                           # the client wants the catalog ad back that somebody deleted
        for cc in [c for c in args[1:] if c != "*"] or list(store.state["campaigns"]):
            if (rec := store.state["catalog"].get(cc)) and rec.get("state") in ("deleted", "none"):
                rec.pop("seen", None)
                rec.update({"again": True} if gate.level(store.settings()) in gate.WRITES else {})          # these words are the yes to make it
        store.save()
        return wrong
    try:
        products = shelf.catalog(hub, now)
        hits = shelf.called(products, name)
    except Unclear as e:
        return [tr("{e}。删掉过的广告组要等店铺读得到以后再说一次", e=e)]
    lands = [c for c in args[1:] if c != "*"] or list(store.state["campaigns"])
    for cc, code in [(cc, ads.code(cc, pid)) for cc in lands for pid, p in products.items() if p in hits]:
        rec, made = store.state["campaigns"].get(cc), store.state["made"]
        mine = [k for k in made if k == code or k.startswith(code + " ")]
        if not rec or not mine:
            continue
        try:
            if code in made:                        # our ad set: forgotten, with its ads, only when the campaign holds none of the product
                gone = [] if any(ads.key(a["name"]) == code or a["id"] == made[code]["id"] for a in meta.all(rec["id"] + "/adsets", fields="id,name")) else mine
            else:                                   # taken over without an ad set: only the ads Meta says are deleted, one by one
                had = {k: meta.get(made[k]["id"], fields="status,effective_status") for k in mine}
                gone = [k for k, a in had.items() if a["status"] in ("DELETED", "ARCHIVED") or a.get("effective_status") in ("DELETED", "ARCHIVED")]
        except (MetaError, Unknown) as e:
            wrong.append(tr("{cc}：{e}", cc=cc, e=theirs(str(e))))
            continue
        store.state["made"] = {k: v for k, v in made.items() if k not in gone}
        if gone and gate.level(store.settings()) in gate.WRITES:          # the client's word is the yes to make it again
            rec["again"] = sorted({*rec.get("again", []), code})
    store.save()
    return wrong


def carry_out(store, meta, verb, lands, hub, now, args=()):
    """Do on Meta what the settings now say, and read it back. {country: what Meta has}, and what did not take effect."""
    with store.lock(wait=CHANGE, ask=True):
        store.open(now)
        s = store.settings()
        for cc in lands if verb == "resume" else ():            # the client's word: also what a person paused by hand, or took away
            revive(store, meta, cc)
        unmade = remake(store, meta, args, hub, now) if verb == "include" else []
        r = Round(store, meta, s, now, hub, only=set(lands), make=False, sync=verb in ("sync", "exclude", "include", "kinds"), agree=verb in ("budget", "keep"), said=_named(verb, args, hub, now))
        r.run()
        if gate.level(s) == gate.SUGGEST:           # nothing was to be written: only said
            wrong = unmade + [t for k, t in r.found.items() if k.split(":")[1] in ("read", "account")]
            return {cc: gate.said(store.state, [cc]) for cc in lands}, list(dict.fromkeys(wrong))
        wrong = unmade + [t for k, t in r.found.items() if k.split(":")[1] in ("read", "late", "month", "switch", "account", "campaign", "set", "ships")
                 and (k != "shop:read" and not k.endswith(":ships") or verb in ("sync", "exclude", "include", "kinds"))]
        got = {}
        for cc in lands:
            rec = store.state["campaigns"].get(cc)
            if not rec:
                got[cc] = {"status": "none"}
                if verb == "resume":
                    wrong.append(tr("{cc}：要等下一轮建好广告系列，建出来是暂停的，要人去打开", cc=cc))
                continue
            try:
                c = meta.get(rec["id"], fields="status,daily_budget,spend_cap")
            except (MetaError, Unknown) as e:
                wrong.append(tr("{cc}：{e}", cc=cc, e=theirs(str(e))))
                continue
            stopped, monthly = cc in s["stopped"], money.minor(s["countries"][cc]["monthly"], s["currency"])
            got[cc] = {"status": c["status"], "daily": money.shown(int(c.get("daily_budget") or 0), s["currency"]), "monthly": money.shown(monthly, s["currency"])}
            if stopped and c["status"] == ads.ACTIVE:
                wrong.append(tr("{cc}：Meta 上还开着", cc=cc))
            if verb == "resume" and c["status"] != ads.ACTIVE:
                wrong.append(tr("{cc}：Meta 上还停着", cc=cc) + (tr("，这个月的钱花完了") if store.state["off"].get(rec["id"]) == "month" else ""))
            if verb in ("budget", "keep") and ((rec.get("plan") or [0, 0])[1] != monthly or [int(c.get("daily_budget") or 0)] != rec.get("daily")):
                wrong.append(tr("{cc}：今天的钱还没有改成", cc=cc))
        return got, list(dict.fromkeys(wrong))


def _named(verb, args, hub, now):
    """The products the client just named: for them their word is the yes."""
    if verb not in ("exclude", "include") or not args:
        return ()
    try:
        products = shelf.catalog(hub, now)
        hits = shelf.called(products, args[0].strip().lower())
        return [pid for pid, p in products.items() if p in hits]
    except Unclear:
        return ()


def revive(store, meta, cc):
    """Let a country run again although a person paused its campaign, or deleted it (a new one is then made)."""
    rec = store.state["campaigns"].get(cc)
    if not rec:
        return
    try:
        c = meta.get(rec["id"], fields="status")
    except (MetaError, Unknown):
        return                                      # the round that follows says what is wrong
    if c["status"] in ("DELETED", "ARCHIVED"):
        store.state["past"][rec["id"]] = cc             # what it spent still counts, for the month and for the report
        del store.state["campaigns"][cc]
        store.state["made"] = {k: v for k, v in store.state["made"].items() if v.get("country") != cc}
    elif c["status"] == ads.PAUSED:
        store.state["off"].setdefault(rec["id"], "client")
    store.save()


def beside(store, seen, hub, now, side):
    """{ad number: (the newest creative with the accepted size made for the file that ad shows, the file to add, the file it shows)} (R37, R38). An ad without one is refused before any write."""
    s, state, got, size = store.settings(), store.peek(), {}, SIZE[side]
    if not s.get("creatives"):
        raise Refusal("not_all_said", tr("还没说素材放在哪个文件夹，没有动"), "openmax-meta setup --file FILE")
    shelves = shelf.Creatives(now, dict(state["hashes"]), shop(hub, now, tr("。没有动")), s.get("folders")).read(s["creatives"], hub, s.get("library"))
    for c in sorted((c for rows in shelves.found.values() for c in rows if c["upright"]), key=lambda c: (not c["unseen"], c["at"]), reverse=True):
        got = {**{i: (c, c["upright"] if side == "tall" else c, own) for i, own in shelf.showing(state["made"], c).items() if i in seen and (own == c["upright"]["sha"]) == (side == "feed")}, **got}
    def why(c, new, _own):
        return tr("补的 {size} 客户还没验收", size=size) if c["unseen"] else tr("；").join((fits := fit.judge({**c, **new, "tall": None}))["blocked"]) or (tr("那个文件不是 {size}", size=size) if size in fits["absent"] else "")
    if bad := [tr("{i}：{no}", i=i, no=no) for i in seen if (no := why(*got[i]) if i in got else tr("没有给它现在这个文件做的 {size}（或者不是程序建的广告）", size=size))]:
        raise Refusal("no_size", tr("这几条广告补不了，都没有动。") + tr("；").join(bad), "openmax-meta check FILE")
    return got


def words(store, ids, hub, now):
    """({ad number: what to ask of it: the texts a new ad of its product would get now}, {text: [formula, last day]}) (R41). All or none of them."""
    s, doc, got, told = store.settings(), texts.agreed(hub), {}, {}
    goods = {ads.code(cc, pid): (cc, p) for pid, p in shop(hub, now, tr("。没有动")).items() for cc in s["countries"]}
    for i, (cc, p) in [(v["id"], goods[k.split()[0]]) for k, v in store.peek()["made"].items() if v["id"] in ids and " " in k and k.split()[0] in goods]:
        got[i], said = texts.deck(doc, p["names"], cc, shelf.label(p), s.get("brand", ""), now.astimezone(ZoneInfo(s["zone"])).date())
        told.update(said)
    if lost := [i for i in ids if i not in got]:
        raise Refusal("not_ours", tr("这几条广告认不出是哪款在售的商品，都没有动：{list}", list=tr('、').join(lost)), "openmax-meta status")
    return {i: {"texts": x} for i, x in got.items()}, told


def _taken(before, after, file):
    """What a named ad's change is remembered by: its switch, and its creative with the file it is given back from."""
    was, now = (((x.get("creative") or {}).get("id"), x.get("status")) for x in (before, after))
    return ([{"thing": before["id"], "was": {"creative": was[0]}, "now": {"creative": now[0]}, "ad": file}] if was[0] != now[0] else []) + (
        [{"thing": before["id"], "was": {"status": was[1]}, "now": {"status": now[1]}}] if was[1] != now[1] else [])


def named(store, meta, ids, want, now, dry=False, hub=None):
    """Flow 4, the ads of the client's account that the client names (R29). Dry (D9): each as it is and what is asked. Else (D11): each is kept as it is first, and the first goes alone: the others only when it reads back right and Meta has nothing against it. No round turns an ad on."""
    seen, have = {i: edit.read(meta, i) for i in ids}, store.peek()["media"]
    if other := [i for i, b in seen.items() if f"act_{b.get('account_id')}" != meta.account]:
        raise Refusal("other_account", tr("这几条广告不在客户的广告账户里：{list}", list=tr('、').join(other)), "openmax-meta edit AD --set status=PAUSED --dry")
    files = beside(store, seen, hub, now, side) if (side := next((x for x in SIZE if want == {x: True}), None)) else {}
    wants, told = words(store, ids, hub, now) if want == {"texts": True} else ({}, {})
    if dry or (idle := gate.level(store.settings()) == gate.SUGGEST):
        look = wants or {i: {side: {"hash" if c["kind"] == "image" else "video_id": have.get(new["sha"], "new"), **({} if c["kind"] == "image" else {"thumbnail_url": "new"}), **({"beside": have[own]} if own in have else {})}} for i, (c, new, own) in files.items()}
        return {"ads": [{**edit.brief(b), "to": {side: files[i][1]["path"]} if files else wants.get(i, want), **edit.plan(b, look.get(i, want))} for i, b in seen.items()], **({} if dry or not idle else {"not_changed": tr("这家店是「只给建议」，程序不动广告，没有改。要程序改，请超管换成「花钱先问」或「直接做」")})}
    with store.lock(wait=CHANGE, ask=True):
        state = store.open(now)
        state["wrote"].update(told)
        r, recs, was = Round(store, meta, store.settings(), now, hub), {v["id"]: v for v in state["made"].values()}, {}

        def size(i):
            """What to ask of this ad. Written down before it is done: the rounds make no second ad of that file, and a stop of it stops this ad."""
            c, new, own = files[i]
            if not (media := r.media(new, 8)):
                raise Unknown(tr("Meta 还在处理这段视频，过几分钟再跑一次同样的命令"))
            if c["kind"] == "image" and (mine := next((f for f in (c, c["upright"]) if f["sha"] == own), None)):
                r.media(mine, 1)                       # an ad taken over: Meta gives the same bytes the same name
            was[i], recs[i]["size"] = recs[i].get("size"), [c["id"], new["sha"]]
            store.save()
            return {side: {**media, "beside": state["media"].get(own, "unknown")}}

        no, kept_ = gate.number(state), []

        def keep(b):
            """The ad as it was, under its number (the last one written) and under this change's, which it can be taken back by."""
            for name in (f"edited/{b['id']}.json", f"edited/{no}-{b['id']}.json"):
                store.put(name, json.dumps(b, ensure_ascii=False))
            kept_.append(b)

        with r.gate.own():                          # the client named them: their word is the yes
            got = edit.each(meta, ids, size if files else wants.get if wants else want, keep, one_first=True)
        for i, code in [(a["ad"], a["code"]) for a in got["ads"]]:
            if i in was and code in ("untouched", "moved", "restored"):
                recs[i]["size"] = was[i]            # it is not on this ad
            if code in SAID:
                state["journal"].append({"at": now.isoformat(), "country": recs.get(i, {}).get("country") or tr("广告"), "text": tr("按客户点名改了 {i}：{x}", i=i, x=tr(SAID[code]))})
        if changes := [c for b in kept_ for a in got["ads"] if a["ad"] == b["id"] and a["code"] == "done" for c in _taken(b, a["after"], f"edited/{no}-{b['id']}.json")]:
            state["did"].append({"no": no, "at": now.isoformat(), "day": store.day(now).isoformat(), "key": f"edit:{no}", "by": "own", "parts": [], "changes": changes, "told": True, "undone": "", "kind": "edit",
                                 "country": next((recs[c["thing"]].get("country") for c in changes if c["thing"] in recs), "") or tr("广告"), "what": tr("按您点名改了 {n} 条广告", n=len({c["thing"] for c in changes})), "why": "", "urgent": False})
            got["no"] = no
        store.save()
    return {**got, "waiting": theirs(got["waiting"]), "ads": [{**edit.brief(a["after"]), **{k: v for k, v in a.items() if k != "after"}, "why": theirs(a["why"])} for a in got["ads"]]}
