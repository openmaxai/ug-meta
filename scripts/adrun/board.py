"""What the client's console says, as plain data for the library `ug_console` (R25): what only the client can decide, which product and which creative
is good, the countries and their budgets, and the records. The core judges (`ruled`), this module words it, the library lays it out. Numbers are the
morning's (report.keep) and what the hourly rounds kept; nothing here asks Meta. Where the core gave no answer the page says 没判, never good or bad."""

import re
from calendar import monthrange
from collections import Counter
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

import promotion
import shop_check
from promotion import tired

from . import Refusal, gate, kinds, money, report, shelf, standard, tracking, week
from .ads import ACTIVE
from .money import ratio
from .words import spoken, tr

RANGES = (("d28", "近 28 天"), ("d1", "昨天"), ("d7", "最近 7 天"), ("month", "本月至今"), *((f"m{n}", "近 {n} 个月") for n in report.SIZES))
FIXED = 28                                      # the days every verdict looks at
CARDS, EACH, ROWS = 12, 6, 30                   # creatives shown in a group, under a product, rows of a table
STEP = {"cart": "加购", "checkout": "结账"}          # the steps before an order
STEPS = {-2: "减两步", -1: "减一步", 0: "平常", 1: "加一步", 2: "加两步"}
PICTURE = re.compile(r"data:image/(jpeg|png|webp|gif);base64,[A-Za-z0-9+/=]+")
TONE = {"good": "卖得好，继续投", "bad": "花了钱不赚，建议停", "gap": "店里好卖，近 28 天没投广告", "wait": "还看不出，再等等", "old": "近 28 天没投也没卖，不下结论", "none": "没判：判断好坏的服务这次没有答上来"}
CREATIVE = {"good": ("已经赚钱，照着多做", "good", CARDS), "want": ("有人想买、单还少，也照着多做", "good", CARDS), "page": ("有人想买，钱没回来：创意留着，先查商品页、价格和运费", "gap", CARDS),
            "bad": ("换掉", "bad", CARDS), "wait": ("还看不出，再等等", "wait", 4), "old": ("近 28 天没花钱，不下结论", "wait", 4),
            "none": ("没判：判断好坏的服务这次没有答上来", "wait", CARDS)}          # {group: (title, tone, cards shown)}
WHY = ("怎么判，固定看近 {days} 天。赚钱：单够多，每花 1 元带回不低于最低回报 {least}。有人想买（标蓝）：加购或结账够多，每次花的钱不高于本国平均，也不高于按最低回报付得起的数。钱花得够多还到不了最低回报：有人想买的先查商品页，没人想买的换掉。这里只给建议，不会自动停广告。目录广告由系统自动出图，在商品里看。")
RULE = "结论固定看近 {days} 天，不随上面选的范围变；数字是所选范围的。怎么判：单够多、每花 1 元带回不低于最低回报 {least}，算好；钱花得够多还到不了，算不行；其余算还看不出。这条线只用来分组，不会自动停广告。"
UNSURE = "能不能投"          # the tag of the question about products that fit no kind
UNSAID = "这次没判好坏：判断的服务没有答上来，只列数字，明早再判。"
DPA = {"deleted": "目录广告被人删了，没有再建；要重新投请告诉 Agent", "no_id": "目录广告没建：没有商品目录编号", "campaign": "目录广告没建：这个广告系列不是按商品目录建的", "waiting": "目录广告建好了，等人打开"}


def add(rows):
    return list(money.total(rows).values())


def spans(key, last):
    """((first, last), (first, last) of the time before it) of a range that ends on `last`; months are compared with as many months before."""
    first = report.first_day(key, last)
    if key[0] == "d":
        n = timedelta(days=int(key[1:]))
        return (first, last), (first - n, last - n)
    back = 1 if key == "month" else int(key[1:])
    end = report.month_start(last, back)
    return (first, last), (report.month_start(first, back), end.replace(day=min(last.day, monthrange(end.year, end.month)[1])))


class Board:
    def __init__(self, state, settings, now, data, notes=()):
        self.now, self.state, self.s, self.cur, self.data, self.notes = now, state, settings, settings["currency"], data, list(notes)
        self.zone = ZoneInfo(settings["zone"])
        self.day, self.lands, self.alone = now.astimezone(self.zone).date(), report.lands(settings, data["ranges"]), report.shown(settings, data["ranges"])
        self.last = date.fromisoformat(data["day"])
        self.pictures = {ad: u for ad, u in data["pictures"].items() if ad.isdigit() and PICTURE.fullmatch(str(u))}
        self.ranges = [(k, tr(name, n=k[1:])) for k, name in RANGES if k in data["ranges"]]
        self.target, self.answers, self.unjudged = settings.get("stop_roas"), {}, False
        self.blind = bool(near := data["ranges"].get("d28")) and not sum(x["orders"] for x in near)          # not one order came: poor ads, or orders nobody counts
        self.files = {v[2][:12]: Path(p) for p, v in state["hashes"].items()}
        self.codes = {g["code"]: (cc, pid) for cc, goods in state.get("goods", {}).items() for pid, g in goods.items()}
        self.names = {(cc, g["code"]): g["name"] for cc, goods in state.get("goods", {}).items() for g in goods.values()}
        self.pname = {pid: g["name"] for goods in state.get("goods", {}).values() for pid, g in goods.items()}
        self.sold = (data.get("shop") or {}).get("ranges") or {}
        self.shop_cur = (data.get("shop") or {}).get("currency") or self.cur          # the shop may sell in another currency than the ads are paid in

    def m(self, n):
        return money.shown(n, self.cur)

    def sale(self, n):
        return money.shown(n, self.shop_cur)

    def least(self, lands):
        return money.by_land(money.least, self.s, lands)

    def losing(self, key, p):
        """The countries to stop a product in that is judged poor: all it spent in, or, where their lowest returns differ, those that are poor by their own."""
        spent = [cc for cc, b in p["by"].items() if b["ads"][0]]
        return spent if len({Fraction(self.least([cc])) for cc in spent}) < 2 else [cc for cc in spent if p["by"][cc]["on"] and self.ruled([cc])["product"][key]["verdict"] == "bad"]

    def rec(self, cc):
        return self.state["campaigns"].get(cc) or {}

    def count(self, cc):
        return self.state["count"].get(cc) or {}

    # --- judging: the core's (R35) ---
    def worth(self, cc):
        """What one order brings on average in this country (R8). Before there are orders enough to tell: the middle price of what is advertised. Or None."""
        prices = sorted(g["price"] for g in (self.state["goods"].get(cc) or {}).values() if g["ads"] and g.get("price"))
        return self.rec(cc).get("order") or (prices[len(prices) // 2] if prices else None)

    def ruled(self, lands):
        """What the core says of these countries' 28 days: {"account": reminders, "product" | "creative" | "any" (every ad's, ours or not) | "mix" (video against
        picture in one product) | "text" | "budget": {key: its answer}}. Asked once for each choice of countries; all are "none" when it does not answer."""
        if (at := tuple(lands)) in self.answers:
            return self.answers[at]
        base, whole, cash = self.data["ranges"].get("d28") or [], lands == self.lands, lambda n: week.cash(n, self.cur)
        mine = {"product": {k: p for k, p in self.products("d28", lands).items() if p["ads"][0] or p["qty"]}, "creative": self.creatives("d28", lands)[1],
                "any": {c: [x for x in base if x["creative"] == c] for c in dict.fromkeys(x["creative"] for x in base) if c is not None} if whole else {},
                "mix": {(pid, k): xs for pid, pair in self.mixes(lands).items() for k, xs in pair.items()}, "text": standard.groups(self) if whole else {}}
        keys = [(what, k) for what, had in mine.items() for k in had]          # the core gets their numbers in this list, no names
        got = self.answers[at] = {"account": [], "budget": {}, **{what: {k: {"verdict": "none"} for k in had} for what, had in mine.items()}}
        if self.unjudged:          # it did not answer a moment ago: the page does not wait for it again
            return got

        def sums(a):
            return {"spend": cash(a[0]), "purchases": a[1], "purchaseValue": cash(a[2]), **({"addsToCart": a[3], "checkoutsStarted": a[4]} if a[3:] else {})}
        def by_land(xs, ccs=None):
            return [{"country": cc or "-", **sums(add([x for x in xs if x["country"] == cc]))} for cc in ccs or dict.fromkeys(x["country"] for x in xs)]
        def by_shelf(p):          # what is in no product table has no countries and no stock; its money counts by country once a country has its own line
            if not p["by"] and p["lines"] and any(c.get("stop_roas") for c in self.s["countries"].values()):
                return [{"country": cc, **sums(add([x for x in p["lines"] if x["country"] == cc])[:3]), "unitsSold": 0 if i else max(p["qty"], 0)} for i, cc in enumerate(dict.fromkeys(x["country"] for x in p["lines"]))]
            return [{**({"country": cc} if cc else {}), **sums(b["ads"]), "unitsSold": max(b["qty"], 0), **({} if b["stock"] is None else {"stockUnits": b["stock"]})} for cc, b in (p["by"] or {None: p}).items()]
        ask = {"windowDays": FIXED, **({"minimumRoas": float(self.target)} if self.target else {}), "account": sums(add(base)[:3]),
               "countries": [{**row, **({"orderValue": cash(n)} if (n := self.worth(row["country"])) else {}), **({"minimumRoas": float(x)} if (x := self.s["countries"].get(row["country"], {}).get("stop_roas")) else {})} for row in by_land(base, lands)],
               "products": [{"productId": str(i), "rows": by_shelf(mine[w][k])} for i, (w, k) in enumerate(keys) if w == "product"],
               "creatives": [{"creativeId": str(i), "rows": by_land(mine[w][k])} for i, (w, k) in enumerate(keys) if w in ("creative", "any", "mix")],
               "textGroups": [{"groupId": str(i), "kind": k[0], "named": bool(k[1]), **sums(add(mine[w][k]))} for i, (w, k) in enumerate(keys) if w == "text"],
               "dailyBudgets": [{"country": cc, "evenDay": cash(money.daily(money.minor(self.s["countries"][cc]["monthly"], self.cur), self.day)), "step": rec.get("step", 0), "level": rec["level"]}
                                for cc in lands if (rec := self.rec(cc)).get("level") is not None]}
        try:
            said = week.core("meta_judge_console_items", ask)
        except Refusal as e:
            self.unjudged, self.answers = True, {at: got}          # what it said of other countries goes too: one page does not judge by halves
            self.notes.append(tr("控制台这次没判好坏：{x}", x=e.text))
            return got
        for x, i in ((x, x[key]) for name, key in (("products", "productId"), ("creatives", "creativeId"), ("textGroups", "groupId")) for x in said[name]):
            got[keys[int(i)][0]][keys[int(i)][1]] = x
        got["account"], got["budget"] = said["accountReminders"], {x["country"]: x for x in said["dailyBudgets"]}
        return got

    def line(self, x):
        """The name of a creative's ad and what it is, for a card: (name, tag)."""
        if not x["product"]:
            return x["name"][:48], x["campaign"][:32]
        path = self.files.get(x["creative"])
        kind = (tr("视频") if path.suffix.lower() in (".mp4", ".mov") else tr("图片")) if path else ""
        bare = re.fullmatch("[0-9a-f]{64}", path.stem) if path else re.fullmatch("[0-9a-f]{12}", x["creative"])          # a file the shelf hands over is named by its hash
        shown = tr("素材 {creative}", creative=x['creative'][:6]) if bare else path.stem if path else x["creative"][:48]
        return shown, " · ".join(filter(None, [self.names.get((x["country"], x.get("set"))) or x["product"].removeprefix(x["country"] + " "), kind]))

    def label(self, best):
        name, tag = self.line(best)
        return tr("{x}「{name}」", x=tag.split(' · ')[0], name=name)

    def card(self, best, a):
        name, tag = self.line(best)
        return {"name": name, "tag": tag, "big": ratio(a[2], a[0]), "big_note": tr("每花 1 元带回"), "note": tr("花 {money}，{x} 单", money=self.m(a[0]), x=a[1]), **({"picture": best["ad"]} if best["ad"] in self.pictures else {})}

    # --- products: what the shop sold and the ads did, by product, in the countries of a market ---
    def products(self, r, lands):
        sold, P = self.sold.get(r), {}
        def get(key, name, fixed=None):
            return P.setdefault(key, {"name": name, "fixed": fixed, "ads": [0, 0, 0], "qty": 0, "net": 0, "stock": None, "on": False, "why": None, "files": False, "made": 0, "lines": [], "by": {}})

        for cc in lands:
            land, goods = (sold or {}).get(cc) or {"goods": {}}, self.state["goods"].get(cc) or {}
            for pid, g in goods.items():
                qty, net = land["goods"].get(pid) or (0, 0)
                p = get(pid, g["name"])
                p["qty"], p["net"], p["on"], p["why"], p["files"], p["made"], p["low"] = p["qty"] + qty, p["net"] + net, p["on"] or g["on"], p["why"] or g["why"], p["files"] or g["files"], p["made"] + g["ads"], p.get("low") or g.get("low")
                p["stock"] = g["stock"] if len(lands) == 1 else tr("、").join(filter(None, [p["stock"], None if g["stock"] is None else f"{cc} {g['stock']}"])) or None  # two countries may share one warehouse: never added
                p["by"][cc] = {"qty": qty, "net": net, "stock": g["stock"], "on": g["on"], "why": g["why"], "ads": [0, 0, 0]}
            if goods and (gone := [v for pid, v in land["goods"].items() if pid not in goods]):
                p = get("other", tr("不在现在商品表里的"), tr("下架的款、以前或手工建的广告"))
                p["qty"], p["net"] = p["qty"] + sum(v[0] for v in gone), p["net"] + sum(v[1] for v in gone)
        for x in self.data["ranges"].get(r) or []:
            if x["country"] not in lands:
                continue
            hit = self.codes.get(x.get("set") or "")
            p = P[hit[1]] if hit and hit[0] == x["country"] and hit[1] in P else get("catalog", tr("目录广告（全部商品）"), tr("按商品目录投")) if x.get("catalog") else get("other", tr("不在现在商品表里的"), tr("下架的款、以前或手工建的广告"))
            p["lines"].append(x)
            p["ads"] = [a + b for a, b in zip(p["ads"], add([x]))]
            if (b := p["by"].get(x["country"])):
                b["ads"] = [a + c for a, c in zip(b["ads"], add([x]))]
        return P

    def next(self, p, group, soon):
        if p["fixed"]:
            return p["fixed"]
        if group == "good":          # `soon`: the countries where it is sold out before long
            return tr("继续投") + (tr("；约 {n} 天卖完，先补货", n=min(x['daysLeft'] for x in soon)) if soon else "")
        if group in ("bad", "old", "none"):
            return {"old": tr("有新的花费或销量再看"), "none": tr("这次没判，明早再看")}.get(group) or (tr("建议停投") if p["on"] else tr("已经停着"))
        if group == "gap":
            if p.get("low") and (p["why"] == "stock" or not p["why"] and not p["made"]):
                return tr("货不够，本国到 {low} 件才投", low=p['low'])
            return {"client": tr("您说过不投"), "kind": tr("这一类您定了不投"), "unclear": tr("分不清是哪一类，等您说能不能投"), "unread": tr("标签和类型没读到，先不投"), "deleted": tr("广告组被人删了"), "stock": tr("缺货，先补货")}.get(p["why"]) or (tr("广告建好了，等人打开") if p["made"] else tr("素材有了，下一轮建广告") if p["files"] else tr("发素材来就能投"))
        return (tr("全账户还没有一单，先不下结论") if self.blind and p["ads"][0] else tr("近 28 天花得还少，先不动") if p["ads"][0] else tr("近 28 天卖得还少，先不急着投")) if self.target else tr("在投") if p["on"] else tr("没在投")

    def judged(self, what, key, lands):
        """What the core says of a product or a creative by its 28 days, "old" when it is not in them. A day is too short to tell and would contradict the week (R28)."""
        x = self.ruled(lands)[what].get(key, {"verdict": "old"})
        return x if self.target else {**x, "verdict": "wait"}

    def product_view(self, r, lands):
        P, fixed = self.products(r, lands), self.products("d28", lands)
        known = self.sold.get(r) is not None
        order = lambda goods: sorted(goods.items(), key=lambda kv: (-kv[1]["net"], -kv[1]["ads"][0], kv[1]["name"]))        # noqa: E731
        live, groups = [(k, p) for k, p in order(P) if p["ads"][0] or p["qty"]], {g: [] for g in TONE}
        for key, p in live:
            groups[self.judged("product", key, lands)["verdict"]].append((key, p))

        def row(key, p, group):
            s, o, v = p["ads"]
            where = tr("；").join(tr("{cc} 卖 {money}，广告回报 {ratio}", cc=cc, money=self.sale(b['net']), ratio=ratio(b['ads'][2], b['ads'][0])) for cc, b in p["by"].items() if b["net"] or b["ads"][0]) if len(lands) > 1 else ""
            cells = [{"label": tr("店里卖了"), "value": self.sale(p["net"]) if known and key != "catalog" else "—", **({"note": tr("{qty} 件", qty=p['qty'])} if known and key != "catalog" else {})},
                     {"label": tr("广告花了"), "value": self.m(s) if s else tr("没投")}, {"label": tr("每花 1 元带回"), "value": ratio(v, s)},
                     {"label": tr("还有货"), "value": "—" if p["stock"] is None else str(p["stock"])}]
            cards = [self.card(best, a) for _k, a, best in report.top(p["lines"], "all", lambda x: x["creative"])[:EACH]]
            return {"name": p["name"], "cells": cells, "next": self.next(fixed.get(key) or p, group, self.judged("product", key, lands).get("runningOut")), **({"text": where} if where else {}), **({"cards": cards} if cards else {})}

        told = {g: tr("、").join([f"**{p['name']}**" for k, p in order(fixed) if self.judged("product", k, lands)["verdict"] == g and k != "other"
                              and (g != "bad" or p["on"] or p["fixed"]) and (g != "gap" or p["why"] != "stock")][:3]) for g in TONE}
        said = tr("；").join(text.format(told[g]) for g, text in (("good", tr("钱应该往 {} 上放")), ("bad", tr("{} 该停")), ("gap", tr("{} 值得一试"))) if told[g])
        lead = tr("按近 28 天看，{x}。", x=said or tr('还没有哪款商品好坏分明')) if self.target and not self.unjudged else tr(UNSAID) if self.target else tr("没有设最低回报，不分好坏，只列数字。")
        titles = TONE if self.target else {"wait": tr("全部在卖或在投的商品")}
        shown = [{"title": tr(titles[g]), "tone": "wait" if g in ("old", "none") else g, "unit": tr("款"), "rows": [row(k, p, g) for k, p in groups[g]]} for g in titles if groups[g]]
        period = [(self.data.get("shop") or {}).get(k) or "—" for k in ("from", "to")]
        notes = [*([] if shown else [tr("这段时间没有花广告费，店里也没有卖出商品。")]), *([tr("另有 {x} 款这段时间没花广告钱，店里也没卖，不用处理。", x=len(P) - len(live))] if len(P) > len(live) else []),
                 *([] if known else [tr("店里的订单读的是 {} 至 {}，这段时间不全，不显示“店里卖了”。").format(*period)]), tr(RULE, days=FIXED, least=self.least(lands)) if self.target else tr("没有设最低回报，不分好坏。")]
        return [{"type": "lead", "text": lead}, *([{"type": "groups", "groups": shown}] if shown else []), *({"type": "note", "text": x} for x in notes), *self.every_product(lands)]

    def every_product(self, lands):
        """Every product of the shop, one table a country, never added up: stock of the named variant and of all, the days it lasts, why not advertised."""
        out, sold = [], self.sold.get("d28") or {}
        for cc in [cc for cc in lands if self.state["goods"].get(cc)]:
            goods, got = self.state["goods"][cc], (sold.get(cc) or {}).get("goods") or {}
            rows = sorted(goods.items(), key=lambda kv: (not kv[1]["on"], -(got.get(kv[0]) or (0,))[0], kv[1]["name"]))
            on = sum(g["on"] for g in goods.values())
            out.append({"type": "table", "title": tr("{cc} 全部商品 {n} 款：在投 {on}，没投 {x}", cc=cc, n=len(goods), on=on, x=len(goods) - on), "align": "lrrrll", "fold": True,
                        "head": [tr("商品"), tr("主规格库存"), tr("总库存"), tr("约够卖几天"), tr("在投吗"), tr("没投的原因 / 下一步")], "rows": [self.stock_row(g, (got.get(pid) or (0,))[0]) for pid, g in rows]})
        return out

    def stock_row(self, g, sold):
        left = g.get("key") if g.get("key") is not None else g["stock"]          # the named variant runs out first
        why = self.next({**g, "made": g["ads"], "fixed": None}, "gap", ()) + (tr("（{short}）", short=g['short']) if g["why"] == "stock" and g.get("short") else "")
        return [g["name"], *("—" if g.get(k) is None else str(g[k]) for k in ("key", "stock")), str(left * 28 // sold) if sold > 0 and left is not None else "—",
                tr("在投") if g["on"] else tr("没投"), "—" if g["on"] else why]

    # --- creatives ---
    def creatives(self, r, lands):
        """(the rows of these countries' creatives, {creative: its rows}). A catalog ad is nobody's creative: it is with the products."""
        rows = [x for x in self.data["ranges"].get(r) or [] if x["country"] in lands and not x["catalog"]]
        return rows, {c: [x for x in rows if x["creative"] == c] for c in dict.fromkeys(x["creative"] for x in rows)}

    def cheaper(self, wants):
        return tr(STEP[wants[0]["step"]]) + (tr("便宜 {cut}%", cut=cut) if (cut := wants[0]["cheaperPercent"]) else tr("和平均一样"))

    def creative_view(self, r, lands):
        rows, _ = self.creatives(r, lands)
        if not rows:
            return [{"type": "note", "text": tr("这段时间没有花钱的广告。")}, *tired.blocks(self)]
        groups, fixed = {k: [] for k in CREATIVE}, [self.judged("creative", c, lands)["verdict"] for c in self.creatives("d28", lands)[1]]

        def steps(a, hot=()):          # carts, checkouts, orders: how many and what each cost
            return [{"label": n, "value": str(v), "note": tr("每次 {money}", money=self.m(a[0] // v)) if v else "", "hot": k in hot} for k, n, v in (*((k, tr(n), v) for (k, n), v in zip(STEP.items(), a[3:])), ("good", tr("下单"), a[1]))]
        for c, a, best in report.top(rows, "all", lambda x: x["creative"]):
            group, wants = (x := self.judged("creative", c, lands))["verdict"], x.get("wanted", [])
            back = {"big": self.cheaper(wants), "big_note": tr("近 28 天"), "note": tr("花 {money}，每花 1 元带回 {ratio}", money=self.m(a[0]), ratio=ratio(a[2], a[0]))} if group in ("want", "page") else {"note": tr("花 {money}", money=self.m(a[0]))}
            groups[group].append({**self.card(best, a), **back, "steps": steps(a, {group, *(x["step"] for x in wants)})})
        shown = [{"title": tr(title) if self.target else tr("全部创意"), "tone": tone, "unit": tr("个"), "cards": groups[k][:most if self.target else CARDS]} for k, (title, tone, most) in CREATIVE.items() if groups[k]]
        left, n = sum(map(len, groups.values())) - sum(len(g["cards"]) for g in shown), Counter(fixed)
        said = tr("，").join(text.format(n[k]) for k, text in (("good", tr("{} 个已经赚钱")), ("want", tr("{} 个单还少，但加购或结账比平均便宜"))) if n[k])
        lead = tr("按近 28 天看，") + (tr("**{x} 个创意值得照着多做**：{said}。", x=n['good'] + n['want'], said=said) if said else tr("还没有哪个创意看得出好。")) + (tr("**{bad} 个该换掉**。", bad=n['bad']) if n["bad"] else "")
        a = add([x for x in self.data["ranges"][r] if x["country"] in lands])
        return [{"type": "lead", "text": tr("没有设最低回报，不分好坏，只列数字。") if not self.target else tr(UNSAID) if "none" in fixed else lead},
                {"type": "kpis", "items": [{"label": tr("花了"), "value": self.m(a[0])}, *({"label": x["label"], "value": x["value"], "delta": x["note"]} for x in steps(a)), {"label": tr("每花 1 元带回"), "value": ratio(a[2], a[0])}],
                 "note": tr("所选时间里全部广告合计。分组和「便宜多少」固定按近 28 天，和同一国家的平均比。")}, *tired.blocks(self), {"type": "groups", "groups": shown},
                *([{"type": "note", "text": tr("另有 {left} 个没有列出，在记录里看全表。", left=left)}] if left else []), *({"type": "note", "text": x} for x in ((*([] if self.unjudged else [self.kinds(lands)]), tr(WHY, days=FIXED, least=self.least(lands))) if self.target else ()))]

    def mixes(self, lands):
        """{product: {"视频": its rows, "图片": its rows}} of the 28 days, for the products that have both."""
        by = {}
        for x in self.creatives("d28", lands)[0]:
            hit, path = self.codes.get(x.get("set") or ""), self.files.get(x["creative"])
            if hit and path and hit[0] == x["country"]:
                by.setdefault(hit[1], {}).setdefault(tr("视频") if path.suffix.lower() in (".mp4", ".mov") else tr("图片"), []).append(x)
        return {pid: pair for pid, pair in by.items() if len(pair) == 2}

    def kinds(self, lands):
        """Video against picture over the 28 days, only inside one product, by the line of a creative: by money where it tells of both, else good against not."""
        better, said, ruled = [], [], self.ruled(lands)["mix"]
        for pid, pair in self.mixes(lands).items():
            told, sums = {k: ruled[pid, k]["verdict"] for k in pair}, {k: add(xs) for k, xs in pair.items()}
            if not {"wait", "none"} & {*told.values()}:
                worth = {k: g in ("good", "want") if {"want", "page"} & {*told.values()} else Fraction(sums[k][2], sums[k][0]) for k, g in told.items()}
                better.append(max(worth, key=worth.get) if len(set(worth.values())) == 2 else "")          # "": as good as one another
                said.append(tr("{x}：", x=self.pname[pid]) + tr("、").join(f"{k}{' ' * k.isascii()}{ratio(a[2], a[0])}" + (tr("（有人想买）") if told[k] in ("want", "page") else "") for k, a in sums.items()))
        if not better:
            return tr("视频和图片哪个好，还看不出：近 28 天，同一款商品里，两边都看得出好坏才比。")
        head = tr("下一批先做{x}。", x=better[0]) if len(set(better)) == 1 and better[0] else tr("视频和图片哪个好，各款不一样，或不相上下。")
        return head + tr("近 28 天，同一款商品里比，每花 1 元带回：") + tr("；").join(said[:3]) + tr("。")

    # --- what only the client can decide ---
    def asks(self):
        lands = self.lands
        out = [{"tag": tr("待拍板"), "title": tr("第 {no} 条：{what}", no=x['no'], what=x['what']), "why": (x["why"] or tr("不回就不改。")), "say": tr("{no} 做好了", no=x['no']) if gate.level(self.s) == gate.SUGGEST else tr("批 {no}", no=x['no']), "no": x["no"]} for x in gate.rows(self.state)] if gate.level(self.s) != gate.AUTO else []
        P, base, ruled = self.products("d28", lands), self.data["ranges"].get("d28") or [], self.ruled(self.lands)
        for key, p in P.items():
            if p["fixed"] or not (told := ruled["product"].get(key)):
                continue
            short = [(x["daysLeft"], x["country"], b) for x in told.get("runningOut", []) if x["restock"] and ((b := p["by"][x["country"]])["on"] or b["why"] == "stock" or b["ads"][0])]
            if short and self.sold.get("d28") is not None:
                days, cc, b = min(short, key=lambda x: x[:2])
                out.append({"tag": tr("补货"), "title": tr("{name}约 {days} 天卖完，补不补？", name=p['name'], days=days) if days else tr("{name}已经没货，补不补？", name=p['name']),
                            "why": tr("{x}近 28 天卖了 {qty} 件，只剩 {stock} 件。", x=cc + tr('：') if len(lands) > 1 else '', qty=b['qty'], stock=b['stock']) + (tr("只剩 {LAST} 件广告会自动停，补到 {n} 件后自动恢复。", LAST=shelf.LAST, n=n) if (n := (self.s.get("rules") or {}).get("open_units", shelf.OPEN)) > 1 else tr("卖完广告会自动停，到货后自动恢复。")), "do": tr("您去补货就行，补到 {n} 件后广告自动恢复", n=n) if n > 1 else tr("您去补货就行，到货后广告自动恢复")})
            if told["verdict"] == "bad" and p["on"] and (poor := self.losing(key, p)):
                a, some = [sum(n) for n in zip(*(p["by"][cc]["ads"] for cc in poor))], "" if {*(self.s.get("countries") or {})} <= {*poor} else tr("、").join(poor)          # without a country the order holds everywhere: only when every country was judged
                out.append({"tag": tr("停投"), "title": tr("{name}在 {cc} 不赚钱，停掉吗？", name=p['name'], cc=some) if some else tr("{name}不赚钱，停掉吗？", name=p['name']),
                            "why": tr("近 28 天花了 {money}，广告只带回 {money2}，没到最低回报 {stop_roas}。", money=self.m(a[0]), money2=self.m(a[2]), stop_roas=self.least(poor)),
                            "say": tr("{cc} 不要再投 {name}", name=p['name'], cc=some) if some else tr("不要再投 {name}", name=p['name'])})
        spend, _o, _s, cart, checkout = add(base)
        if "CHECK_ORDER_TRACKING" in ruled["account"]:
            out.append({"tag": tr("先查下单"), "title": tr("广告花了钱，一单都没有，先下一个测试单？"), "why": tr("近 28 天花了 {money}，加购 {cart} 次，结账 {checkout} 次，下单 0 次。可能是订单没有记到广告上，也可能是商品页、价格或运费留不住人。查清之前不判哪条广告不好。", money=self.m(spend), cart=cart, checkout=checkout),
                        "do": tr("请在店里下一个测试单，再告诉 Agent 去查有没有记到；记到了，再看商品页、价格和运费")})
        if tracking.broken(self.state, self.day):
            dark = "NO_EVENTS_WHILE_SPENDING" in self.state["tracking"]["reasons"]
            out.append({"tag": tr("查追踪"), "title": tr("Meta 记的购买数现在不可信，先查一下？"), "why": (tr("最近几天广告在花钱，像素却一个事件都没收到。") if dark else tr("最近几天购买事件的质量一直不够：认不出是谁买的、漏记，或者重复算单、金额币种不对。"))
                        + (tr("修好之前，自动停广告和加减预算都先不动，只报。") if self.s.get("started", True) else tr("修好之前，哪条广告好、哪条不好都不能全信。")), "do": tr("请检查店铺的 Meta 渠道里像素还连没连着") if dark else
                        tr("请在店铺的 Meta 渠道里把数据共享设成最大；装了两个往 Meta 回传订单的应用的，只留一个，免得重复算单")})
        out += shop_check.question(self.state, self.day)
        out += self.raises()
        total = sum(x["sales"] for x in base)
        for c, a, best in report.top(base, "all", lambda x: x["creative"]):
            if ruled["any"].get(c, {}).get("makeMore"):
                out.append({"tag": tr("做素材"), "title": tr("{label}这条，照着再做几条？", label=self.label(best)), "why": tr("它带回 {money}，占全部广告收入的 {x}%。只靠一条，看腻了就断档。", money=self.m(a[2]), x=100 * a[2] // total),
                            "do": tr("请让做素材的同事照它再做几条，放进素材库；有了新素材，下一轮会自动做成广告。") if self.s.get("started", True) else tr("请让做素材的同事照它再做几条。")})
        for key, p in P.items():
            if not p["fixed"] and self.sold.get("d28") is not None and ruled["product"].get(key, {}).get("tryAds") and p["why"] not in ("stock", kinds.OFF, kinds.UNCLEAR, kinds.UNREAD) and not (p["files"] and p["why"] is None):
                out.append({"tag": tr("新机会"), "title": tr("{name}店里好卖，要投广告吗？", name=p['name']), "why": tr("近 28 天没花广告费，店里也卖了 {qty} 件，库存 {stock} 件。", qty=p['qty'], stock=p['stock']),
                            **({"say": tr("把 {name} 重新投", name=p['name'])} if p["why"] in ("client", "deleted") else {"do": tr("发来 3 张图片或一段视频（放进素材库），就能开投")})})
        if lost := kinds.unsure(self.s, self.state):
            heard = {pid for pid in lost if (self.state["sorted"].get(pid) or {}).get("told")}
            names = [lost[pid] for pid in sorted(lost, key=lambda pid: (pid in heard, lost[pid]))]          # the new ones first: the message names three
            out.append({"tag": tr(UNSURE), "title": tr("{n} 款分不清是哪一类，能投吗：", n=len(names)) + tr("、").join(names[:3]) + (tr("……") if len(names) > 3 else ""), "why": tr("您说一句之前都不投。") + (tr("全部是：{list}", list=tr('、').join(names[:30])) + (tr("……") if len(names) > 30 else "") if len(names) > 3 else ""),
                        "say": tr("{x} 能投", x=names[0]), **({"asked": True} if len(heard) == len(lost) else {})})
        if waiting := {cc: n for cc in lands if (n := self.count(cc).get("waiting", 0) - sum(len({*x["parts"]} - {"campaign"}) for x in gate.rows(self.state) if x["kind"] in ("open", "look") and x["country"] == cc)) > 0}:          # those with a number are among what waits for a yes
            out.append({"tag": tr("打开广告"), "title": tr("{n} 条新广告等您打开", n=sum(waiting.values())), "why": tr("、").join(tr("{cc} {n} 条", cc=cc, n=n) for cc, n in waiting.items()) + tr("，都检查过能投。不打开就不花钱。"),
                        "do": tr("请在 Meta 的广告管理工具里看过再打开"), **({} if gate.runs(self.s) else {"say": tr("新广告以后自动打开")})})
        if over := standard.past(self.state, (self.data.get("standard") or {}).get("running") or [], self.day):
            out.append({"tag": tr("改文案"), "title": tr("{n} 条在投广告写的优惠已经过期，改掉吗？", n=len(over)), "why": tr("、").join(over[:3]) + (tr("……") if len(over) > 3 else ""), "say": tr("把写着过期优惠的广告文案改掉")})
        if lacking := sorted({x for cc in lands for x in self.count(cc).get("no_texts") or ()}):
            out.append({"tag": tr("写文案"), "title": tr("{n} 款商品没有广告文案，新素材没做成广告，补上吗？", n=len(lacking)), "why": tr("、").join(lacking[:5]) + (tr("……（共 {n} 款，全部名单在控制台各国家那一节）", n=len(lacking)) if len(lacking) > 5 else "") + tr("。有文案的商品照常建了。"),
                        "do": tr("请在知识库的「广告文案」页上给这几款写文案，或写一条所有商品都能用的；写完一两个小时后自动建")})
        out += [{"tag": tr("改文案"), "title": tr("您写的一条文案用不上，改一下吗？"), "why": p["text"], "do": tr("请在知识库的「广告文案」页上改，改完一两个小时后自动用上")} for k, p in self.state["problems"].items() if k.startswith("creatives:word:")]
        out += [{"tag": tr("广告系列"), "title": tr("{cc} 的广告系列没有打开，现在不花钱", cc=cc), "why": tr("新建的广告系列都是暂停的，要有人打开。"), "do": tr("请在 Meta 的广告管理工具里打开这个广告系列")}
                for cc in lands if self.count(cc).get("status") not in (None, ACTIVE) and cc not in self.s["stopped"] and self.rec(cc).get("spent", 0) < money.minor(self.s["countries"][cc]["monthly"], self.cur)]
        return out

    def raises(self):
        """The questions the morning check keeps (review.py), this month and while they still hold. More money is not asked for while Meta reports too many (R61)."""
        out, over = [], (shop_check.gap(self.state, self.day) or {}).get("state") == "over_reported"
        for cc in self.lands:
            q, step = (rec := self.rec(cc)).get("ask"), rec.get("step", 0)
            if not q or q["to"] and over or q["day"][:7] != f"{self.day:%Y-%m}" or cc in self.s["stopped"] or q["monthly"] != money.minor(self.s["countries"][cc]["monthly"], self.cur) or (step <= 0 or not rec.get("short") if q["to"] else step >= 0 or not (low := money.least(self.s, cc)) or q["sales"] >= q["spend"] * Fraction(low)):
                continue
            why = tr("近 14 天花了 {money}，每花 1 元带回 {ratio} 元，", money=self.m(q['spend']), ratio=ratio(q["sales"], q["spend"]))
            if not q["to"]:
                out.append({"tag": tr("停投"), "title": tr("{cc} 减到头了还是不好，停掉吗？", cc=cc), "why": tr("{why}没到最低回报 {stop_roas}。也可以先不停，换一批新素材。", why=why, stop_roas=self.least([cc])), "say": tr("停 {cc}", cc=cc)})
                continue
            last = tr("上次改每月的钱（{}）后 {} 天，比之前多花 {}，{}带回 {}。").format(q["last"][0][5:], q["last"][1], self.m(q["last"][2]), tr("多") if q["last"][3] >= 0 else tr("少"), self.m(abs(q["last"][3]))) if q.get("last") else ""
            out.append({"tag": tr("加预算"), "title": tr("{cc} 这个月的钱不够了，每月加到 {money} 吗？", cc=cc, money=self.m(q['to'])), "why": tr("{why}照这样花撑不到月底。每月上限从 {money} 到 {money2}，以后每个月都按新数。{last}不回也不会断，只是每天少花一点。", why=why, money=self.m(q['monthly']), money2=self.m(q['to']), last=last),
                        "say": tr("{cc} 每月改成 {x}", cc=cc, x=money.plain(q['to'], self.cur))})
        return out

    def ask_view(self, asks):
        base = self.data["ranges"].get("d28") or []
        spend, _o, sales, *_ = add(base)
        lead = tr("近 28 天广告花了 **{money}**，带回 **{money2}**，每花 1 元带回 **{ratio}** 元", money=self.m(spend), money2=self.m(sales), ratio=ratio(sales, spend)) + (tr("，目标 {x}。", x=money.by_land(money.target, self.s, self.lands)) if self.target else tr("。没有设最低回报，不分好坏。"))
        P = [p for p in self.products("d28", self.lands).values() if not p["fixed"] and (p["net"] or p["ads"][2])]
        top = sorted(P, key=lambda p: (-(p["net"] or p["ads"][2]), p["name"]))[:3]
        cards = sorted(((a, best, x["verdict"], x.get("wanted")) for c, a, best in report.top(self.creatives("d28", self.lands)[0], "all", lambda x: x["creative"]) if (x := self.judged("creative", c, self.lands))["verdict"] in ("good", "want")), key=lambda c: (c[2] != "good", -Fraction(c[0][2], c[0][0])))[:3]
        return [{"type": "lead", "text": lead + (f" {tr(UNSAID)}" if self.unjudged else "" if asks else tr(" 现在没有要您定的事。"))}, {"type": "asks", "items": [{k: v for k, v in a.items() if k not in ("no", "asked")} for a in asks]},
                {"type": "lists", "lists": [{"title": tr("卖得最好的商品"), "items": [{"name": p["name"], "text": tr("店里卖 {money}", money=self.sale(p['net'])) if p["net"] else tr("广告带回 {money}", money=self.m(p['ads'][2]))} for p in top]},
                                            {"title": tr("最好的创意"), "items": [{"name": self.label(b), "text": tr("每花 1 元带回 {ratio}", ratio=ratio(a[2], a[0])) if g == "good" else tr("{x}，才 {x2} 单", x=self.cheaper(w), x2=a[1]), **({"picture": b["ad"]} if b["ad"] in self.pictures else {})}
                                                                          for a, b, g, w in cards]}]}]

    # --- countries and their money ---
    def land_money(self, lands):
        """Each country: today's money and why, the step it is on, the week, the month."""
        if not self.s.get("started", True):
            return [{"type": "note", "text": tr("还没有开始投，这里先不排每天的预算：定好投哪些国家、每国每月花多少，开始以后才排。")}]
        out = [{"type": "note", "text": tr("每天早上每个国家各看一次，国家之间不挪钱：回报明显高于目标就加一步，明显低于就减一步，动一次后先看几天。每月的钱只有您能改。")}]
        for cc in lands:
            rec = self.rec(cc)
            if rec.get("level") is None:
                out.append({"type": "note", "text": tr("{cc}：每天的预算从下一轮开始算，明早这里会有。", cc=cc)})
                continue
            monthly, days = money.minor(self.s["countries"][cc]["monthly"], self.cur), week.table(rec, self.day)
            spent = rec["spent"] if datetime.fromisoformat(rec["at"]).astimezone(self.zone).month == self.day.month else 0
            step, at, now = rec.get("step", 0), self.ruled(lands)["budget"].get(cc), next(x["plan"] for x in days if x["today"])
            off = tr("按您的要求停着。") if cc in self.s["stopped"] else tr("这个月的钱花完了，下个月第一天自动恢复。") if promotion.used_up(self.s, cc, {**rec, "spent": spent}, monthly, self.day) else tr("广告系列在 Meta 上没有打开，现在不花钱。") if self.count(cc).get("status") not in (None, ACTIVE) else ""
            left = (self.day.replace(day=monthrange(self.day.year, self.day.month)[1]) - self.day).days + 1
            out += [{"type": "lead", "text": tr("**{cc}** 今天 **{money}**。{off}{x}。", cc=cc, money=self.m(now or 0), off=off, x=rec.get('said') or tr('预算检查还没有做过，明早开始'))},
                    {"type": "counts", "title": tr("平均每天的钱在哪一步"), "items": [{"value": self.m(money.minor(x["amount"]["amount"], self.cur)), "label": tr(STEPS[k]) if (k := x["step"]) in STEPS else tr("{k:+d} 步", k=k), "hot": k == step} for x in at["amounts"]]}
                    if at else {"type": "note", "text": tr("每一步是多少钱，这次没有算出来，明早再看。")},
                    {"type": "counts", "title": tr("这周每天的预算：{why}", why=rec['why']), "items": [{"value": tr("没有记录") if x["plan"] is None else self.m(x["plan"]), "label": f"{x['name']} {x['date']:%m-%d}" + ("" if x["spent"] is None else tr(" 花了 {money}", money=self.m(x['spent']))) + (tr("，今天") if x["today"] else ""), "hot": x["today"]} for x in days]},
                    {"type": "note", "text": tr("这个月花了 {money}，上限 {money2}，还有 {left} 天。", money=self.m(spent), money2=self.m(monthly + promotion.extra(self.s, cc, rec, self.day)), left=left) + (tr("今天的数还没到这一步：剩下的钱要匀到月底，每天也只能涨一步。") if at and at["belowStep"] else "")}, *promotion.blocks(self, cc),
                    *([{"type": "logs", "items": [{"title": tr("{cc} 最近几次加减", cc=cc), "lines": [f"{d[5:]} {why}" for d, _a, _b, why in rec["moves"][::-1]]}]}] if rec.get("moves") else [])]
        return out

    def land_view(self, r, lands):
        sold, rows = self.sold.get(r), []
        for cc in lands:
            got, land = add([x for x in self.data["ranges"].get(r) or [] if x["country"] == cc]), (sold or {}).get(cc)
            rows.append([cc, self.sale(land["net"]) if land else "—", self.m(got[0]), self.m(got[2]), ratio(got[2], got[0])])
        others = sorted(((cc, v) for cc, v in (sold or {}).items() if cc not in self.lands), key=lambda x: -x[1]["net"])[:6]
        return [{"type": "table", "head": ["", tr("店里卖了"), tr("广告花了"), tr("广告带回"), tr("每花 1 元带回")], "rows": rows},
                *([{"type": "note", "text": tr("没投广告的国家，店里也卖了：") + tr("、").join(f"{cc} {self.sale(v['net'])}" for cc, v in others)}] if others else [])]

    # --- records ---
    def total(self, lands, span):
        return money.total([x for cc in lands for d, x in self.data["account"].get(cc, {}).items() if span[0].isoformat() <= d <= span[1].isoformat()])

    def comparison(self, r, lands):
        (first, last), before = spans(r, self.last)
        a, b = self.total(lands, (first, last)), self.total(lands, before)
        whole = before[0].isoformat() >= min((d for days in self.data["account"].values() for d in days), default="9")
        return (first, last), a, before, b if whole else None

    def trend(self, first, last, lands):
        start = min(first, last - timedelta(days=6))          # a range shorter than a week is drawn with the week it ends
        step, unit = (1, tr("天")) if (last - start).days < 31 else (7, tr("周")) if (last - start).days < 92 else (0, tr("月"))
        cuts, at = [], start
        while at <= last:
            end = min(last, at + timedelta(days=step - 1)) if step else min(last, (at.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
            cuts.append((at, end))
            at = end + timedelta(days=1)
        return step, unit, cuts, [self.total(lands, c) for c in cuts]

    def money_blocks(self, r, lands):
        (first, last), a, before, previous = self.comparison(r, lands)
        whole = previous is not None
        b = previous if whole else dict.fromkeys(a, 0)
        up = lambda new, old: "" if not new or not old else f"{'▲' if new >= old else '▼'} {abs(round(100 * (new - old) / old))}%"       # noqa: E731
        each = [x["spend"] // x["orders"] if x["orders"] else 0 for x in (a, b)]
        back = [Fraction(x["sales"], x["spend"]) if x["spend"] else 0 for x in (a, b)]
        kpis = [(tr("花费"), self.m(a["spend"]), up(a["spend"], b["spend"])), (tr("订单"), str(a["orders"]), up(a["orders"], b["orders"])), (tr("销售额"), self.m(a["sales"]), up(a["sales"], b["sales"])),
                (tr("花 1 元卖多少"), ratio(a["sales"], a["spend"]), up(*back)), (tr("一单花多少"), self.m(each[0]) if each[0] else "—", up(*each))]
        step, unit, cuts, rows = self.trend(first, last, lands)
        cols = [{"label": f"{c[0]:%m-%d}" if step else f"{c[0]:%y-%m}", "tip": tr("{x:%m-%d} 至 {x2:%m-%d}：花 {money}，{orders} 单，卖 {money2}", x=c[0], x2=c[1], money=self.m(x['spend']), orders=x['orders'], money2=self.m(x['sales'])), "a": x["spend"], "b": x["sales"]} for c, x in zip(cuts, rows)]
        same = tr("整个广告账户的数，Meta 报的，只算点击后一天内的单。")
        return [{"type": "note", "text": tr("每天花了多少、卖了多少（{first:%Y-%m-%d} 至 {last:%Y-%m-%d}）", first=first, last=last)},
                {"type": "kpis", "items": [{"label": k, "value": v, "delta": d} for k, v, d in kpis],
                 "note": tr("对比 {x:%Y-%m-%d} 至 {x2:%Y-%m-%d}；{same}", x=before[0], x2=before[1], same=same) if whole else tr("更早没有完整的数，不做对比；{same}", same=same)},
                {"type": "chart", "caption": tr("每{unit}一格。柱子是花费，线是销售额；最高一{unit} {money}", unit=unit, money=self.m(max(max(x['spend'], x['sales']) for x in rows))), "columns": cols}]

    def detail_tables(self, r, lands):
        rows = [x for x in self.data["ranges"].get(r) or [] if x["country"] in lands]
        camp = report.top(rows, "all", lambda x: x["campaign_id"])
        crea = report.top(rows, "all", lambda x: x["creative"])
        table = lambda title, got, name: {"type": "table", "title": tr("{title}（{n} 项，显示花得最多的 {n2} 项）", title=title, n=len(got), n2=min(len(got), ROWS)), "head": ["", tr("花费"), tr("加购"), tr("结账"), tr("订单"), tr("销售额"), tr("每花 1 元带回")],      # noqa: E731
                                          "rows": [[name(b), self.m(a[0]), str(a[3]), str(a[4]), str(a[1]), self.m(a[2]), ratio(a[2], a[0])] for _k, a, b in got[:ROWS]]}
        return [table(tr("全部广告系列，包括您自己投的"), camp, lambda b: b["campaign"]), table(tr("全部素材，包括您自己做的"), crea, lambda b: " · ".join(self.line(b)))]

    def country_records(self, lands):
        out = []
        for cc in lands:
            n = self.count(cc)
            if "total" in n:
                steps = [(n.get("total", 0), tr("店里上架")), (n["sells"], tr("现在能投")), (n.get("with_files", 0), tr("有素材")), (n.get("with_ads", 0), tr("有广告")), (n.get("running", 0), tr("开着在跑"))]
                why = [*(n.get("left_out") or {}).items(), *([(tr("您说不投的"), n["excluded"])] if n.get("excluded") else []), *([(tr("这一类您定了不投"), n["by_kind"])] if n.get("by_kind") else []), *([(tr("分不清是哪一类，等您说一句"), n["unclear"])] if n.get("unclear") else []), *([(tr("标签和类型没读到，先不投"), n["unread"])] if n.get("unread") else []), *([(tr("有人暂停着，程序不会打开"), len(n["held"]))] if n.get("held") else []),
                       *([(tr("广告组被人删了，要投请告诉 Agent"), len(n["deleted"]))] if n.get("deleted") else [])]
                out.append({"type": "counts", "title": tr("{cc} 商品走到广告哪一步了", cc=cc), "items": [{"value": str(x), "label": t, "hot": i == 4} for i, (x, t) in enumerate(steps)]})
                out += [{"type": "table", "head": [tr("没有在投的原因"), tr("商品数")], "rows": [[k, str(v)] for k, v in sorted(why, key=lambda x: -x[1])]}] if why else []
                out += [{"type": "note", "text": tr("{cc} 一款要剩 {top} 件才新建或重新打开广告，在投的只剩 {LAST} 件或没货才停（您定的）", cc=cc, top=top, LAST=shelf.LAST)}] if (top := (self.s.get("rules") or {}).get("open_units", shelf.OPEN)) > 1 else []
                out += [{"type": "note", "text": tr("{cc} {what}：", cc=cc, what=what) + tr("、").join(sorted(set(n[k]))[:None if k == "no_texts" else 30]) + (tr("……") if k == "no_files" and len(set(n[k])) > 30 else "")} for k, what in (("no_files", tr("还没有素材的商品")), ("no_texts", tr("有素材、没有广告文案的商品"))) if n.get(k)]
            out += [{"type": "note", "text": f"{cc} {tr(DPA[n['catalog']])}"}] if n.get("catalog") in DPA else []
            if (no := (self.state.get("catalog", {}).get(cc) or {}).get("refused", [])) != []:
                out.append({"type": "note", "text": tr("{cc} 目录里有 {n} 款没过 Meta 审核，目录广告里不会出现：", cc=cc, n=len(no)) + tr("、").join(tr("{name}（{x}）", name=name, x=tr('，').join(why) or tr('Meta 没说原因')) for name, why in no[:5]) if no else tr("{cc} 目录里有没有商品没过 Meta 审核，这次没有读到。", cc=cc)})
        return out

    def records(self):
        days, since = {}, self.day - timedelta(days=6)
        for j in self.state["journal"]:
            if (d := datetime.fromisoformat(j["at"]).astimezone(self.zone).date()) >= since:
                days.setdefault(d, []).append(f"{j['country']} {j['text']}")
        bad = [tr("{x}（从 {x2:%m-%d %H:%M} 起）", x=p['text'], x2=datetime.fromisoformat(p['first']).astimezone(self.zone)) for _k, p in sorted(self.state["problems"].items(), key=lambda kv: kv[1]["first"])]
        done, due = report.steady(self.state, self.now, self.zone)
        did = [tr("第 {no} 条：{what}", no=x["no"], what=f"{x['day'][5:]} {x['what']}") + (tr("（已撤销）") if x["undone"] else "") for x in self.state.get("did", [])[::-1] if x["by"] in gate.MADE and gate.read(x) and (self.day - date.fromisoformat(x["day"])).days < gate.QUIET]
        first = [{"title": tr("没问您就先做的，7 天内能撤销（{n} 条）", n=len(did)), "lines": did[:30], "open": True}] if did else []
        logs = [{"title": tr("AI 改了什么，{d:%m-%d}，{n} 项", d=d, n=len(xs)), "lines": xs[::-1][:30] + ([tr("另有 {x} 条", x=len(xs) - 30)] if len(xs) > 30 else []), "open": d == max(days)} for d, xs in sorted(days.items(), reverse=True)]
        notes = [*self.notes, *([tr("更早几个月的成绩这次没读完，明早接着读：{stopped}", stopped=self.data['stopped'])] if self.data.get("stopped") else []),
                 *([tr("小图：{no_pictures}", no_pictures=self.data['no_pictures'])] if self.data.get("no_pictures") else []), *([tr("更早的几个月分几个早上读进来，读到一段多一个范围。")] if f"m{report.SIZES[-1]}" not in self.data["ranges"] else [])]
        return [{"type": "lead", "text": tr("流水账都在这里，平时不用看，想查的时候再打开。")}, *[{"type": "note", "text": x} for x in notes],
                {"type": "logs", "items": [*first, *logs, {"title": tr("还没修好的问题（{n} 个）", n=len(bad)), "lines": bad or [tr("没有")], "open": bool(bad)}, {"title": tr("每小时检查记录"), "lines": [tr("近 {AIM} 天该跑 {due} 轮，跑成 {done} 轮", AIM=report.AIM, due=due, done=done)]}]},
                self.by_range(self.detail_tables), self.by_market(self.country_records)]

    def choices(self):
        return [("all", self.lands), *((cc, [cc]) for cc in self.alone)]

    def by_range(self, fn):
        return {"type": "pick", "by": {r: {m: fn(r, lands) for m, lands in self.choices()} for r, _n in self.ranges}}

    def by_market(self, fn):
        return {"type": "pick", "by": {"*": {m: fn(lands) for m, lands in self.choices()}}}

    def build(self):
        for _m, lands in self.choices():
            self.ruled(lands)          # before a word is written: what fails is said on every view
        asks = self.asks()
        return {"title": tr("客户控制台"), "lang": spoken(), "lines": [tr("数据截至 {last}，每天早上更新一次；白天的改动第二天早上才在这里看到。币种 {cur}，日期按广告账户的时区（{zone}）。", last=self.last, cur=self.cur, zone=self.s['zone']), tr("只读：页面只提醒，要改什么请对 Agent 说。"), *filter(None, [gate.stands(self.s)])],
                "ranges": [{"id": k, "name": n} for k, n in self.ranges], "markets": [{"id": m, "name": tr("全部") if m == "all" else m} for m, _l in self.choices()], "pictures": self.pictures,
                "views": [{"id": "ask", "name": tr("要您定的"), **({"badge": len(asks)} if asks else {}), "blocks": self.ask_view(asks)}, {"id": "prod", "name": tr("商品"), "blocks": [self.by_range(self.money_blocks), self.by_range(self.product_view)]},
                          {"id": "crea", "name": tr("创意"), "blocks": [self.by_range(self.creative_view)]}, {"id": "land", "name": tr("国家和预算"), "blocks": [self.by_market(self.land_money), self.by_range(self.land_view)]}, {"id": "set", "name": tr("文案和配置"), "blocks": standard.blocks(self)}, {"id": "rec", "name": tr("记录"), "blocks": self.records()}]}, asks or (None if self.unjudged else [])
