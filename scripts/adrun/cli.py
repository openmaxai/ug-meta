"""The command line: what the host runs every hour and every morning, and what the agent runs for the client."""

import argparse
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import creative_order
import demo
import promotion
import shop_check
import ug_console
from approvals import cards, spend
from promotion import orders as promo
from ug_meta_api import edit
from ug_meta_api.graph import Meta, MetaError, OutOfTime, Unknown, mute
from weekly import reads

from . import Refusal, answer, board, checkup, fit, gate, kinds, money, orders, report, review, say, shelf, texts, tracking, undo, week, words
from .round import Round, ad_set_body
from .store import Dry, Store, put
from .words import tr

SHORT, CLI = "meta", "openmax-meta"
ROUND_SECONDS = 40 * 60                 # a round ends itself before the next one is due
CONSOLE_SECONDS = 900
ORDERS = ("start", "stop", "resume", "budget", "keep", "exclude", "include", "autoopen", "sync", "level", "always")
NAMED = {"status", "pixel", "link", "url_tags"}   # what `edit` takes together; where a click goes is not asked of the client (R29)
VERBS = ("round", "report", *ORDERS, "kinds", "approve", "decline", "done", "undo", "edit", "setup", "texts", "check", "status", "doctor", "checkup", "approvals", "export", "import", "pull", "creative", "promo", "demo")
HELP = {"approvals": "current workbench cards; --json", "round": "one hourly round; --dry lists what it would change", "report": "update the console and send the morning message with its link", "start": "begin, once the client agrees",
        "stop": "CC ... | all", "resume": "CC ... | all", "budget": "CC AMOUNT a month", "keep": "CC: the daily budget somebody set by hand stays", "exclude": "PRODUCT [CC ...]", "include": "PRODUCT [CC ...]: advertise it again, also after its ad set was deleted", "autoopen": "on | off: new ads run at once, or wait for a person",
        "level": "suggest | ask | act [CC=AMOUNT ...]: only advice; or what saves money made first and told, and what costs more asked first; or that made too, with at most so much more a day for a country (--admin)", "always": "off NAME [CC]: a class of changes is asked first from now on, or an older \"always\" is taken back; on NAME: what was taken back twice goes on without asking (--admin): stop stock less catalog build | raise open back",
        "approve": "N ...: the client said yes to these numbers of what waits for them", "decline": "N ...: they said no; not asked again for a week", "done": "N ...: they changed it themselves; read on Meta, and off the list when it is so", "undo": "N ...: take these changes back, within 7 days; --sure once they saw what changed since",
        "edit": "AD ... --set status=PAUSED|ACTIVE / pixel=N / link=URL / url_tags=TEXT / tall=true (the accepted 9:16) / feed=true (the accepted 4:5, for an ad of one 9:16) / texts=true (those a new ad of its product gets now) [--dry]",
        "kinds": "nothing: the kinds of products and which may be advertised, or a first proposal; --file FILE: keep the whole list; on NAME | off NAME; put PRODUCT NAME; --dry lists which products it would stop or let in",
        "sync": "[CC ...]: bring the catalog ads up to date now, from the shop's last read",
        "setup": "--file FILE: check and keep the settings",
        "texts": "the ad texts the client keeps, as adcopy read them from the knowledge base last", "import": "nothing: the shop, the creatives and the texts are read by the round itself",
        "check": "FILE ...: whether a picture or video can be advertised, and where it will not show", "status": "what runs, what waits, what is wrong", "creative": "on [AMOUNT CURRENCY] | off | order PRODUCT COUNT DATE [CC] [--note TEXT] | cancel ID | status: pictures from the image role", "promo": "plan CC START END [TOTAL] | set CC START END TOTAL within|extra [CREATIVE ...] --note NAME --set roas=N or cost=N --set stop=yes|no | fixed CC | add ID CREATIVE ... | no ID | end ID | past CC START END --note NAME | check | status: a sale the client agreed to",
        "doctor": "self-check; --live asks Meta too", "checkup": "before taking an account on: what is wrong with it, worst first (reads Meta, writes nothing)", "demo": "[--out FOLDER] [--language en|zh]: an invented shop and account, the console and the message; nothing is read or written elsewhere", "export": "ads.results/2 [--out FILE], or channels/1 for adcopy"}


class App:
    def __init__(self, env=None, now=None, meta=Meta):
        self.env, self.now, self.maker = env if env is not None else os.environ, now or datetime.now(timezone.utc), meta

    def folder(self, name, code):
        v = (self.env.get(name) or "").strip()
        if not v:
            raise Refusal(code, tr("没有设 {name}", name=name), tr("用主机上的 {CLI} 命令跑，它会设好", CLI=CLI))
        return Path(v).expanduser()

    @property
    def store(self):
        return Store(self.folder("META_DATA_DIR", "no_data_folder"))

    @property
    def hub(self):
        return self.folder("UG_HUB_DIR", "no_hub_folder")

    def language(self):
        """The one the shop reads, before any command says a word. The settings themselves are looked at, and refused, where a command needs them."""
        root = (self.env.get("META_DATA_DIR") or "").strip()
        try:
            return json.loads((Path(root).expanduser() / "settings.json").read_text("utf-8")).get("language") or "zh" if root else words.NEW
        except FileNotFoundError:
            return words.NEW
        except (OSError, ValueError, AttributeError):
            return "zh"

    def meta(self, account, seconds=None):
        token = (self.env.get("META_ACCESS_TOKEN") or "").strip()
        if not token:
            raise Refusal("no_token", tr("没有 Meta 的令牌"), tr("在主机上把 META_ACCESS_TOKEN 接好"))
        return gate.lock(self.maker(token, account, deadline=time.time() + seconds if seconds else None))

    # --- the two tasks ---
    def round(self, a, **more):
        store = self.store
        if a.dry and not more:
            return self._rehearse(store.settings())
        s = orders.kept(store)
        if not s.get("started"):
            return {"idle": tr("客户还没有点头，没有跑")}
        with store.lock(wait=orders.CHANGE if more else 0, ask=bool(more)):
            state = store.open(self.now)
            r, begun = Round(store, self.meta(s["account"], ROUND_SECONDS), s, self.now, self.hub, **more), time.time()
            gate.confirm(state, r.meta)
            whole = r.run()
            state["rounds"] += [] if more else [{"at": self.now.isoformat(), "ok": whole, "made": r.made, "seconds": int(time.time() - begun)}]
            why = tr("；").join(filter(None, (say.new_problems(state) if not more or promotion.awake(r.here) else None, say.questions(state), promotion.tell(state, r.here), gate.tell(s, state, r.day) if gate.level(s) != gate.AUTO and (not more or promotion.awake(r.here)) else None))) or None
            store.save()
        if why:
            raise Refusal("not_told", tr("有新的问题，但没能告诉装包的人：{why}", why=why), f"{CLI} status")
        if not whole:
            raise Refusal("round_not_whole", tr("这一轮有国家没做完，下一轮会从头再来"), f"{CLI} status")
        return {"made": r.made, "problems": len(state["problems"])}

    def _rehearse(self, s):
        """The next round with every write left out: what it would change, and what it would report."""
        orders.whole(s)
        store, meta = Dry(self.store.root), self.meta(s["account"], ROUND_SECONDS)
        state, sent, meta.dry = store.open(self.now), mute(meta), True          # nothing is sent, so there is nothing to read back
        before, r = len(state["journal"]), Round(store, meta, s, self.now, self.hub)
        whole = r.run()
        return {"dry": tr("只是预演，什么都没有动"), "whole": whole, "would_change": [f"{j['country']} {j['text']}" for j in state["journal"][before:]], "would_ask": [gate.line(x) for x in gate.rows(state)], "writes": len(sent),
                "problems": [p["text"] for p in state["problems"].values()], "countries": state["count"]}

    def report(self, a):
        """Every morning: read yesterday's numbers, draw the console, and send one short message with its link. Numbers that could not be read leave the console as it was, and the message says so."""
        store = self.store
        s = orders.kept(store)
        if not s:                                   # who is set up and has not started gets it too: nothing is written to Meta (p1_A19)
            return {"idle": tr("还没有投放设置，没有更新控制台")}
        with store.lock(wait=ROUND_SECONDS, ask=True):
            state, notes = store.open(self.now), []

            def tried(what, do):
                try:
                    return do()
                except Exception as e:              # whatever it is, the message goes out and says so
                    notes.append(tr("{what}：{x}", what=what, x=words.theirs(getattr(e, 'text', None)) or tr("{name}：{e}", name=type(e).__name__, e=words.theirs(str(e)))))

            def read():
                rows, unknown, _to = report.results(meta, store, s, self.hub, self.now, write=not a.dry)
                if not a.dry:
                    spend.keep(state, rows, store.day(self.now), s["account"], s["currency"])
                notes.extend([tr("{n} 条广告认不出是哪份素材，没有写进交给创意岗位的成绩", n=len(unknown))] if unknown else [])
                gone = tried(tr("后来被人删掉的广告昨天花了多少没有读到"), lambda: report.unlisted(meta, store, rows, s, self.now))
                notes.extend([tr("昨天还有 {gone} 花在后来被人删掉的广告上，上面没有算进去", gone=gone)] if gone else [])
                return rows

            def draw():
                doc, asks = board.Board(state, s, self.now, data, notes).build()
                html = ug_console.draw(doc)
                if not a.dry:
                    store.put("console/index.html", html)
                return doc, asks, html

            meta = tried(tr("Meta 连不上"), lambda: self.meta(s["account"]))
            rows = meta and tried(tr("昨天的花费和订单没有读到"), read)
            data = report.console(store) if rows is not None and a.dry else None          # a look at the report shows today's page over the numbers kept
            if rows is not None:
                meta.deadline = meta.now() + CONSOLE_SECONDS          # neither the check nor the console's numbers may hold the message back
                r = Round(store, meta, s, self.now, self.hub)
                tried(tr("购买数没有核对"), lambda: tracking.read(r))          # before the check, which it may hold
                notes += [x] if not a.dry and (x := tried(tr("Meta 的购买数没有和店铺订单对"), lambda: shop_check.compare(r))) and s["started"] else []          # it hands files over: not on a look; before the start the shop may not be connected yet, which is no news
                notes += tried(tr("预算检查没有做完"), lambda: review.check(r)) or []
                if s["started"] and gate.level(s) != gate.AUTO and not a.dry:      # the step just taken changes the week's money: what waits says today's amounts
                    tried(tr("待拍板的没有重新算"), lambda: Round(store, meta, s, self.now, self.hub, make=False, look=True).run())
            if rows is not None and not a.dry:
                meta.deadline = meta.now() + CONSOLE_SECONDS          # without its numbers the console keeps the page it had
                data = tried(tr("客户控制台上的成绩没有更新"), lambda: report.keep(meta, store, s, self.now, self.hub))
                notes += [tr("客户控制台更早几个月的成绩这次没读完，明早接着读：{stopped}", stopped=data['stopped'])] if data and data["stopped"] else []
            waits, shown = gate.morning(s, state, self.now.astimezone(ZoneInfo(s["zone"])).date(), a.dry)          # first: the console and the message say the same numbers
            doc, asks, html = data and tried(tr("控制台没有画成"), draw) or (None, [], None)
            if html and not a.dry:                  # one copy of it, too, for the client's knowledge base
                tried(tr("控制台的最新版没有交给知识库"), lambda: report.shelve(self.hub, html, self.now))
            news, told = tried(tr("创意单的进展没有读到"), lambda: creative_order.news(self)) or ("", None)
            sale, noted = tried(tr("大促的提醒没有读到"), lambda: promo.news(self, store, s)) or ("", None)
            text = report.message(doc, asks, s.get("console_url"), tr("；").join(notes), self.now.astimezone(ZoneInfo(s["zone"])).date())
            fresh, seen = kinds.news(s, state, any(x["tag"] == tr(board.UNSURE) and x["title"] in text for x in asks or ()))          # the message holds only the first few
            text += waits + fresh + news + sale
            if a.dry:
                return {"text": text, "console": doc}
            failed = say.tell(["client", "operator"], text)
            if not failed:
                state["reported"] = self.now.isoformat()
                [f() for f in (told, noted, shown, seen) if f]
            store.save()
        if failed:
            raise Refusal("not_told", tr("消息写好了，但没有送到：{failed}", failed=failed), f"{CLI} report")
        if rows is None:
            raise Refusal("results_unread", tr("消息送到了，但昨天的数没有读到：{list}", list=tr('；').join(notes)), f"{CLI} doctor --live")
        return {"sent": True}

    # --- the client's orders ---
    def kinds(self, a):
        """Which kinds of products may be advertised (R56). Asked with nothing, it only shows."""
        store = self.store
        s, state, products = store.settings(), store.peek(), kinds.shop(self.hub, self.now)
        if not a.rest and not a.file:
            return {"kept": True, **kinds.table(s, products, state)} if s.get("kinds") else {"kept": False, **kinds.propose(products), "then": tr("和客户过一遍，存成文件：{FILE}", FILE=kinds.FILE)}
        if a.rest and a.file:
            raise Refusal("bad_order", tr("--file 是换掉整份分类，不和 on、off、put 一起写"), f"{CLI} kinds")
        doc = self._file(a) if a.file else None
        new = kinds.change(s, a.rest, doc, products)
        would = kinds.differ(s, new, products, state)
        if a.dry:
            return {"dry": tr("只是预演，什么都没有存"), **would, "kinds": kinds.table(new, products, state)["kinds"]}
        return {**would, **self.order(a, doc)}

    def order(self, a, doc=None):
        store = self.store
        s = store.settings()
        if a.verb == "start":
            orders.whole(s)
            texts.agreed(self.hub)                  # nothing is begun without a word to advertise with
        lands = orders.order(store, a.verb, a.rest, self.hub, self.now, doc, a.admin)
        if a.verb == "autoopen":
            return {"auto_open": a.rest == ["on"], "then": tr("只管以后新建的广告，现在停着的还是停着")}
        if a.verb in ("level", "always"):
            s = store.settings()
            return {"level": tr(gate.NAMES[gate.level(s)]), **gate.always(s), "then": tr("下一轮起照这个来")}
        if a.verb == "start":
            return {"started": True, "then": f"{CLI} round"}
        if not s["started"]:
            return {"idle": tr("还没有开始投，没有同步")} if a.verb == "sync" else {"saved": True, "then": tr("还没有开始投，开始以后照这个来")}
        try:
            got, wrong = orders.carry_out(store, self.meta(s["account"]), a.verb, lands, self.hub, self.now, a.rest)
        except (Refusal, MetaError, Unknown, OutOfTime) as e:
            got, wrong = {}, [words.theirs(getattr(e, "text", None) or str(e))]
        if gate.level(s) == gate.SUGGEST and not wrong:
            return {"saved": True, "suggested": got, "then": tr("这家店是「只给建议」，只记下了设置，Meta 上还没变")}
        if a.verb == "sync":
            if wrong:
                raise Refusal("not_synced", tr("没有同步成：") + tr("；").join(wrong), f"{CLI} status")
            state = store.peek()
            return {"countries": {cc: {"products": (state["count"].get(cc) or {}).get("sells"), "catalog_ad": (state["catalog"].get(cc) or {}).get("state")} for cc in lands},
                    "changed": [f"{j['country']} {j['text']}" for j in state["journal"] if j["at"] == self.now.isoformat()]}
        if wrong:
            again = " ".join((CLI, a.verb, *a.rest)) if a.verb == "include" else ""             # only this command brings a deleted ad set back: no round does it later
            raise Refusal("not_in_effect", tr("记下了，但 Meta 上还没有全部生效：") + tr("；").join(wrong) + (tr("。过几分钟再跑一次 {again}", again=again) if again else tr("。每小时那一轮会接着改")), again or f"{CLI} status")
        return {"on_meta": got}

    def approve(self, a):
        """Flow 18: only what was said yes to."""
        s = self.store.settings()
        return {"answers": answer.approve(self.store, self.meta(s["account"], ROUND_SECONDS), a.rest, self.hub, self.now)}

    def decline(self, a):
        return {"answers": answer.decline(self.store, a.rest, self.now)}

    def done(self, a):
        """Flow 18: the client changed it themselves."""
        return {"answers": answer.done(self.store, self.meta(self.store.settings()["account"], ROUND_SECONDS), a.rest, self.hub, self.now)}

    def undo(self, a):
        """Flow 21: back to how it was before we wrote."""
        return {"answers": undo.undo(self.store, self.meta(self.store.settings()["account"]), a.rest, self.now, a.sure, a.admin)}

    def edit(self, a):
        """Flow 4, the ads the client names (R29)."""
        if not a.rest or not all(x.isdigit() for x in a.rest) or not a.set:
            raise Refusal("bad_order", tr("写广告编号，再用 --set 写改什么"), f"{CLI} edit 120000000000 --set status=PAUSED --dry")
        if (plain := a.set not in (["tall=true"], ["feed=true"], ["texts=true"])) and {x.partition("=")[0] for x in a.set} - NAMED:
            raise Refusal("bad_order", tr("--set 只收 status、pixel、link、url_tags；补尺寸（tall=true、feed=true）和换文案（texts=true）一次只写一样，不和别的一起写"), f"{CLI} edit AD --set status=PAUSED --dry")
        try:
            want = edit.wants(a.set) if plain else {a.set[0][:-5]: True}
        except ValueError as e:
            raise Refusal("bad_order", str(e), f"{CLI} edit AD --set status=PAUSED --dry") from None
        return orders.named(self.store, self.meta(self.store.settings()["account"]), a.rest, want, self.now, a.dry, self.hub)

    def setup(self, a):
        return orders.setup(self.store, self.meta, self._file(a), self.now, admin=a.admin)

    def texts(self, a):
        doc = texts.agreed(self.hub)
        return {"read": doc["produced_at"], "own_only": doc.get("own_only") or [], "texts": [{k: p[k] for k in ("item", "field", "text", "origin", "angle", "countries", "until", "status") if p.get(k)} for p in doc["proposals"]]}

    def _file(self, a):
        try:
            return json.loads(Path(a.file or "").expanduser().read_text("utf-8"))
        except (OSError, ValueError) as e:
            raise Refusal("no_file", tr("文件读不了（{name}）", name=type(e).__name__), f"{CLI} {a.verb} --file FILE") from None

    def check(self, a):
        paths = [Path(x).expanduser() for x in a.rest]
        for p in paths:
            if not p.is_dir() and not (p.is_file() and p.suffix.lower() in (*shelf.IMAGE, *shelf.VIDEO)):
                raise Refusal("no_file", tr("没有这个文件，或者不是能投的图片、视频格式：{name}", name=p.name), f"{CLI} check FILE|FOLDER ...")
        seen = shelf.Creatives(self.now + timedelta(days=1))            # a file that came this minute counts too
        rows = [(c, fit.judge(c)) for c in seen.look(paths)]
        if not rows and not seen.problems:
            raise Refusal("no_file", tr("没说看哪个文件，或者里面没有图片和视频"), f"{CLI} check FILE|FOLDER ...")
        return {"files": [{"file": c["path"], "tall": (c.get("tall") or {}).get("path"), "decided": c["sizes"], "ads": [*shelf.showing(self.store.peek()["made"], c)], **{k: v for k, v in got.items() if k not in ("absent", "full")}} for c, got in rows],
                "make_sizes": orders.kept(self.store).get("make_sizes", False), "problems": [*seen.problems.values()]}

    # --- looking ---
    def status(self, _a):
        store = self.store
        s, state = store.settings(), store.peek()
        done, due = report.steady(state, self.now, ZoneInfo(s["zone"]))
        return {"started": s["started"], "stopped": s["stopped"], "excluded": s["excluded"], "kinds": {k["name"]: k["on"] for k in s.get("kinds", ())}, "unclear": sorted(kinds.unsure(s, state).values()), "auto_open": gate.runs(s), "level": tr(gate.NAMES[gate.level(s)]), **gate.always(s),
                "can_be_undone": [{k: x[k] for k in ("no", "at", "country", "what", "by")} for x in state["did"][::-1] if not x["undone"] and (self.now.astimezone(ZoneInfo(s["zone"])).date() - datetime.fromisoformat(x["day"]).date()).days < gate.QUIET][:50],
                "waits_for_a_yes": [{"country": x["country"], **gate.said({"asks": {0: x}}, [x["country"]])[0]} for x in gate.rows(state)], "countries": {cc: state["count"].get(cc) or {} for cc in s["countries"]},
                "problems": [p["text"] for p in state["problems"].values()], "last_round": state["rounds"][-1] if state["rounds"] else None,
                "rounds_14_days": {"due": due, "done": done}, "last_report": state["reported"] or None, "changes": state["journal"][-20:],
                "this_week": {cc: self._week(s, state["campaigns"].get(cc) or {}) for cc in s["countries"]}, "console": str(store.root / "console" / "index.html")}

    def _week(self, s, rec):
        def show(n):
            return None if n is None else money.shown(n, s["currency"])
        day = self.now.astimezone(ZoneInfo(s["zone"])).date()
        return {"why": rec.get("why"), "step": rec.get("step", 0), "why_step": rec.get("said"), "changed_by_hand": show(rec.get("hand")),
                "days": [{"date": r["date"].isoformat(), "budget": show(r["plan"]), "spent": show(r["spent"])} for r in week.table(rec, day)]}

    def approvals(self, _a):
        return cards.snapshot(self.store, self.store.settings(), self.now)

    def checkup(self, _a):
        s = self.store.settings()
        return checkup.run(self.meta(s["account"]), self.now.astimezone(ZoneInfo(s["zone"])).date(), s["currency"])

    def doctor(self, a):
        """Never fails for what is not set up yet: it says so, line by line."""
        checks = []

        def check(name, do):
            try:
                checks.append({"name": name, "ok": True, "text": do() or ""})
                return True
            except (Refusal, MetaError, Unknown, OSError) as e:
                checks.append({"name": name, "ok": False, "text": words.theirs(getattr(e, "text", None) or str(e)), "next": getattr(e, "next", f"{CLI} doctor --live")})

        s = {}
        check("settings", lambda: s.update(self.store.settings()))
        early = bool(s) and not s["started"] and bool(orders.lacks(s))          # only the daily check so far
        check("texts", lambda: self._texts(early))
        check("shop", lambda: tr("{n} 款商品", n=len(orders.shop(self.hub, self.now))))
        check("core", lambda: week.core(None, None) if not a.live else week.spread({"spent": 0, "went": {}, "weights": week.EVEN}, self.now.date(), 310000, 100, "USD") and None)
        if a.live:              # a service older than this pack answers the one and not the other
            check("verdicts", lambda: week.core("meta_judge_console_items", {"windowDays": 28, "account": {"purchases": 0, **dict.fromkeys(("spend", "purchaseValue"), week.cash(0, "USD"))}, "countries": []}) and None)
        if s:
            if gate.level(s) != gate.AUTO:
                if not s["started"] and not s.get("shop_id"):
                    check("shop_id", lambda: tr("还没写，开始投之前才要"))
                else:
                    check("shop_id", lambda: cards.shop_id(s) and None)
            later = set() if s["started"] else {k for k in ("creatives", "library", "page_id", "pixel_id") if not s.get(k)}
            check("creatives", lambda: tr("还没写，开始投之前才要") if "creatives" in later else None if Path(s["creatives"]).expanduser().is_dir() else _no("no_creatives", tr("素材文件夹不存在"), f"{CLI} setup --file FILE"))
            check("library", lambda: tr("还没写，开始投之前才要") if "library" in later else self._library(s.get("library")))
        if a.live and s and check("token", lambda: self._account(s)):
            m = self.meta(s["account"])
            check("page", lambda: tr("还没写，开始投之前才要") if "page_id" in later else m.get(s["page_id"], fields="name").get("name"))
            check("pixel", lambda: tr("还没写，开始投之前才要") if "pixel_id" in later else self._pixel(m, s))
            for cc, c in ((cc, c) for cc, c in self.store.peek()["campaigns"].items() if cc in s["countries"]):
                check(f"identity {cc}", lambda: self._identity(m, s, cc, c["id"]))
        return {"checks": checks, "ready": bool(s) and all(c["ok"] for c in checks)}

    def _texts(self, early):
        try:
            return tr("{n} 条", n=len(texts.agreed(self.hub)['proposals']))
        except Refusal as e:
            if early and e.code == "no_texts":
                return tr("还没写，开始投之前才要")
            raise

    def _library(self, top):
        if not top or not Path(top).expanduser().is_dir():
            _no("no_library", tr("素材库没有接好（投放设置里的 library ") + (tr("指的文件夹不存在") if top else tr("没写")) + tr("），放进素材库的图和视频不会变成广告"), f"{CLI} setup --file FILE")
        if not list((Path(self.hub) / "exchange" / "handoff.batch" / "1").glob("asset*/*.json")):
            _no("no_batch", tr("asset 还没有交过成品清单"), "openmax-asset pull shelf --export handoff.batch/1 --json")

    def _account(self, s):
        a = orders.read(self.meta(s["account"]), s["account"], "name,account_status,funding_source,currency")
        if a.get("account_status") != 1:
            _no("account_closed", tr("这个广告账户现在不能投放"), tr("在 Meta 的广告管理工具里看账户状态"))
        if not a.get("funding_source"):
            _no("no_payment", tr("这个广告账户还没有付款方式"), tr("请客户在 Meta 的付款设置里加一张卡"))
        return tr("{x}，{x2}", x=a.get('name'), x2=a.get('currency'))

    def _pixel(self, m, s):
        last = m.get(s["pixel_id"], fields="name,last_fired_time").get("last_fired_time")
        return tr("最近一次收到数据：{last}", last=last) if last else _no("pixel_silent", tr("像素从来没有收到过数据"), tr("检查店铺里的像素有没有装好"))

    def _identity(self, m, s, cc, campaign):
        """Some countries want the verified advertiser on every ad set, and only Meta knows which: asked, nothing made."""
        try:
            m.post(s["account"] + "/adsets", {**ad_set_body(s, cc, "check", campaign, None), "execution_options": ["validate_only"]})
        except MetaError as e:
            if e.subcode not in (3858634, 3858636):
                raise
            _no("no_identity", tr("Meta 要求 {cc} 的广告组带已验证的广告主身份，投放设置里没写对", cc=cc), tr("问清受益人和付款人，写进这个国家的 extra（guide/setup.md）"))

    def export(self, a):
        if a.verb == "export" and a.rest == ["channels/1"]:
            to = Path(a.out).expanduser() if a.out else self.hub / "exchange" / "channels" / "1" / "meta" / f"{self.now.astimezone():%Y-%m-%d}.json"
            put(to, "# channels/1\n" + json.dumps({**texts.CHANNELS, "produced_at": f"{self.now:%Y-%m-%dT%H:%M:%SZ}"}, ensure_ascii=False) + "\n")
            return {"path": str(to)}
        if a.verb == "export" and a.rest == [reads.CONTRACT]:
            store = self.store
            s = store.settings()
            to = Path(a.out).expanduser() if a.out else self.hub / "exchange" / "ads.week_reads" / "1" / SHORT / f"{self.now.astimezone():%Y-%m-%d}.json"
            if not a.out and to.exists():          # a file handed over is never changed
                return {"path": str(to), "kept": tr("今天已经交过，没有重写")}
            return reads.hand_over(reads.read(self.meta(s["account"]), s, store.peek(), self.hub, self.now), to)
        if a.verb != "export" or a.rest != ["ads.results/2"]:
            raise Refusal("no_contract", tr("只交 ads.results/2、ads.week_reads/1 和 channels/1；店铺、素材和文案的数据每小时那一轮自己读，不用收"), f"{CLI} export ads.results/2")
        store = self.store
        s = store.settings()
        with store.lock(wait=orders.CHANGE, ask=True):
            store.open(self.now)
            rows, _unknown, to = report.results(self.meta(s["account"]), store, s, self.hub, self.now, out=Path(a.out).expanduser() if a.out else None)
        return {"path": to, "rows": len(rows)}


def _no(code, text, nxt):
    raise Refusal(code, text, nxt)


def main(argv=None, app=None):
    p = argparse.ArgumentParser(prog=CLI, description="Meta ads: one campaign per country, one ad set per product.",
                                epilog="\n".join(f"{k:8} {v}" for k, v in HELP.items()), formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("verb", choices=VERBS)
    p.add_argument("rest", nargs="*")
    p.add_argument("--file")
    p.add_argument("--note")
    p.add_argument("--out")
    p.add_argument("--language", choices=words.LANGUAGES, help="demo: en or zh; when not said, the language of the settings, en before there are any")
    p.add_argument("--set", action="append", help="edit: KEY=VALUE, what to change on the named ads; promo set: roas=N or cost=N, stop=yes or no")
    p.add_argument("--admin", action="store_true", help="an admin of the workspace said it: level (with the most more a day), always on, autoopen on, more money a month (budget, keep, setup), undo of a cap")
    p.add_argument("--sure", action="store_true", help="undo: the client saw how it is now and still wants it back")
    p.add_argument("--live", action="store_true", help="doctor: ask Meta too")
    p.add_argument("--dry", action="store_true", help="report, round, edit, kinds: show it; nothing is sent or changed")
    p.add_argument("--json", action="store_true", help="print one JSON document on stdout")
    a = p.parse_intermixed_args(argv)
    app = app or App()
    speaks = a.language or app.language()
    words.use(speaks)
    do = app.order if a.verb in ORDERS else {"import": app.export, "pull": app.export, "creative": lambda a: creative_order.run(app, a), "promo": lambda a: promo.run(app, a), "demo": lambda a: demo.show(app.now, demo.folder(app.folder("META_DATA_DIR", "no_data_folder"), app.env.get("UG_HUB_DIR"), a.out), speaks)}.get(a.verb) or getattr(app, a.verb)
    out, code = {"ok": True, "verb": a.verb, "pack": SHORT}, 0
    try:
        out.update(do(a))
    except Refusal as e:
        out, code = {**out, "ok": False, "code": e.code, "error": e.text, "next": e.next}, 2
    except (MetaError, Unknown, OutOfTime) as e:
        out, code = {**out, "ok": False, "code": "meta_refused", "error": words.theirs(str(e)), "next": f"{CLI} doctor --live"}, 2
    if a.json or code == 0 and a.verb != "report":
        print(json.dumps(out, ensure_ascii=False, sort_keys=True, indent=None if a.json else 1))
    else:
        print(out.get("text") or (f"{a.verb}: {out['error']}\nnext: {out['next']}" if code else f"{a.verb}: ok"))
    return code
