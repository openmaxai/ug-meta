"""What the client's console says, as plain data for the library `ug_console` (R25): what only the client can decide, which product and which creative
is good, the countries and their budgets, and the records. This module judges; the library only lays out. Numbers are the morning's (report.keep)
and what the hourly rounds kept; nothing here asks Meta."""

import re
from calendar import monthrange
from collections import Counter
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

from . import money, report, standard, week
from .ads import ACTIVE
from .money import ratio

RANGES = (("d28", "近 28 天"), ("d1", "昨天"), ("d7", "最近 7 天"), ("month", "本月至今"), *((f"m{n}", f"近 {n} 个月") for n in report.SIZES))
GOOD_ORDERS, THREE = 5, 3                       # orders from which a result is good; orders' worth of ad money from which a poor one is judged
FIXED, SOON, FEW, GAP, THIRD = 28, 7, 3, 10, 3  # the days the questions look at; days of stock; units sold before a stock can be told; units a shop sells with no ad; a creative's share
CARDS, EACH, ROWS = 12, 6, 30                   # creatives shown in a group, under a product, rows of a table
STEP = {"cart": ("加购", 5), "checkout": ("结账", 3)}          # the steps before an order, and how many of each are enough to tell
ONE, STEPS = 1.2, ("减两步", "减一步", "平常", "加一步", "加两步")          # a step is two tenths (R30): shown here, worked with by the core
PICTURE = re.compile(r"data:image/(jpeg|png|webp|gif);base64,[A-Za-z0-9+/=]+")
TONE = {"good": "卖得好，继续投", "bad": "花了钱不赚，建议停", "gap": "店里好卖，近 28 天没投广告", "wait": "还看不出，再等等", "old": "近 28 天没投也没卖，不下结论"}
CREATIVE = {"good": ("已经赚钱，照着多做", "good", CARDS), "want": ("有人想买、单还少，也照着多做", "good", CARDS), "page": ("有人想买，钱没回来：创意留着，先查商品页、价格和运费", "gap", CARDS),
            "bad": ("换掉", "bad", CARDS), "wait": ("还看不出，再等等", "wait", 4), "old": ("近 28 天没花钱，不下结论", "wait", 4)}          # {group: (title, tone, cards shown)}
WHY = (f"怎么判，固定看近 {FIXED} 天。赚钱：至少 {GOOD_ORDERS} 单、每花 1 元带回不低于最低回报 {{0}}。有人想买（标蓝）：加购满 {STEP['cart'][1]} 次或结账满 {STEP['checkout'][1]} 次，每次花的钱不高于本国平均，也不高于按最低回报付得起的数。"
       f"花够 {THREE} 单的钱还到不了最低回报：有人想买的先查商品页，没人想买的换掉。这里只给建议，不会自动停广告。目录广告由系统自动出图，在商品里看。")
DPA = {"deleted": "目录广告被人删了，没有再建；要重新投请告诉 Agent", "no_id": "目录广告没建：没有商品目录编号", "campaign": "目录广告没建：这个广告系列不是按商品目录建的",
       "waiting": "目录广告建好了，等人打开"}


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
        self.day, self.lands = now.astimezone(self.zone).date(), sorted(settings["countries"])
        self.last = date.fromisoformat(data["day"])
        self.pictures = {ad: u for ad, u in data["pictures"].items() if ad.isdigit() and PICTURE.fullmatch(str(u))}
        self.ranges = [(k, n) for k, n in RANGES if k in data["ranges"]]
        self.target = Fraction(settings["stop_roas"]) if settings.get("stop_roas") else None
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

    def rec(self, cc):
        return self.state["campaigns"].get(cc) or {}

    def count(self, cc):
        return self.state["count"].get(cc) or {}

    # --- judging ---
    def price(self, lands):
        """What one order brings on average in these countries (R8). Before there are orders enough to tell: the middle price of what is advertised. Or None."""
        goods = {cc: sorted(g["price"] for g in (self.state["goods"].get(cc) or {}).values() if g["ads"] and g.get("price")) for cc in lands}
        got = [v for cc in lands if (v := self.rec(cc).get("order") or (goods[cc][len(goods[cc]) // 2] if goods[cc] else None))]
        return sum(got) // len(got) if got else None

    def judge(self, a, lands):
        """good, bad or wait for (spend, orders, sales, ...); None when the client gave no lowest return, so nothing is told good from bad.
        Nothing is called bad while the whole account has no order: first it must be sure that orders are counted (`asks`)."""
        if not self.target:
            return None
        (spend, orders, sales), (n, d), price = a[:3], (self.target.numerator, self.target.denominator), self.price(lands)
        reached = sales * d >= n * spend
        if orders >= GOOD_ORDERS and reached:
            return "good"
        return "bad" if price and not reached and not self.blind and spend * n >= THREE * price * d else "wait"

    def line(self, x):
        """The name of a creative's ad and what it is, for a card: (name, tag)."""
        if not x["product"]:
            return x["name"][:48], x["campaign"][:32]
        path = self.files.get(x["creative"])
        kind = ("视频" if path.suffix.lower() in (".mp4", ".mov") else "图片") if path else ""
        bare = re.fullmatch("[0-9a-f]{64}", path.stem) if path else re.fullmatch("[0-9a-f]{12}", x["creative"])          # a file the shelf hands over is named by its hash
        shown = f"素材 {x['creative'][:6]}" if bare else path.stem if path else x["creative"][:48]
        return shown, " · ".join(filter(None, [self.names.get((x["country"], x.get("set"))) or x["product"].removeprefix(x["country"] + " "), kind]))

    def label(self, best):
        name, tag = self.line(best)
        return f"{tag.split(' · ')[0]}「{name}」"

    def card(self, best, a):
        name, tag = self.line(best)
        return {"name": name, "tag": tag, "big": ratio(a[2], a[0]), "big_note": "每花 1 元带回", "note": f"花 {self.m(a[0])}，{a[1]} 单",
                **({"picture": best["ad"]} if best["ad"] in self.pictures else {})}

    # --- products: what the shop sold and the ads did, by product, in the countries of a market ---
    def products(self, r, lands):
        sold, P = self.sold.get(r), {}
        days = (spans(r, self.last)[0][1] - spans(r, self.last)[0][0]).days + 1

        def get(key, name, fixed=None):
            return P.setdefault(key, {"name": name, "fixed": fixed, "ads": [0, 0, 0], "qty": 0, "net": 0, "stock": None, "on": False, "why": None, "files": False, "made": 0, "lines": [], "by": {}})

        for cc in lands:
            land, goods = (sold or {}).get(cc) or {"goods": {}}, self.state["goods"].get(cc) or {}
            for pid, g in goods.items():
                qty, net = land["goods"].get(pid) or (0, 0)
                p = get(pid, g["name"])
                p["qty"], p["net"], p["on"], p["why"], p["files"], p["made"] = p["qty"] + qty, p["net"] + net, p["on"] or g["on"], p["why"] or g["why"], p["files"] or g["files"], p["made"] + g["ads"]
                p["stock"] = p["stock"] if g["stock"] is None else (p["stock"] or 0) + g["stock"]
                p["by"][cc] = {"qty": qty, "net": net, "stock": g["stock"], "on": g["on"], "why": g["why"], "ads": [0, 0, 0]}
            if goods and (gone := [v for pid, v in land["goods"].items() if pid not in goods]):
                p = get("other", "不在现在商品表里的", "下架的款、以前或手工建的广告")
                p["qty"], p["net"] = p["qty"] + sum(v[0] for v in gone), p["net"] + sum(v[1] for v in gone)
        for x in self.data["ranges"].get(r) or []:
            if x["country"] not in lands:
                continue
            hit = self.codes.get(x.get("set") or "")
            p = P[hit[1]] if hit and hit[0] == x["country"] and hit[1] in P else get("catalog", "目录广告（全部商品）", "按商品目录投") if x.get("catalog") else get("other", "不在现在商品表里的", "下架的款、以前或手工建的广告")
            p["lines"].append(x)
            p["ads"] = [a + b for a, b in zip(p["ads"], add([x]))]
            if (b := p["by"].get(x["country"])):
                b["ads"] = [a + c for a, c in zip(b["ads"], add([x]))]
        for p in P.values():
            p["days"] = min((b["stock"] * days // b["qty"] for b in p["by"].values() if b["stock"] is not None and b["qty"] >= FEW), default=None)
        return P

    def next(self, p, group):
        if p["fixed"]:
            return p["fixed"]
        if group == "good":
            return "继续投" + (f"；约 {p['days']} 天卖完，先补货" if p["days"] is not None and p["days"] <= SOON else "")
        if group in ("bad", "old"):
            return "有新的花费或销量再看" if group == "old" else "建议停投" if p["on"] else "已经停着"
        if group == "gap":
            return {"client": "您说过不投", "deleted": "广告组被人删了", "stock": "缺货，先补货"}.get(p["why"]) or ("广告建好了，等人打开" if p["made"] else "素材有了，下一轮建广告" if p["files"] else "发素材来就能投")
        return ("全账户还没有一单，先不下结论" if self.blind and p["ads"][0] else "近 28 天花得还少，先不动" if p["ads"][0] else "近 28 天卖得还少，先不急着投") if self.target else "在投" if p["on"] else "没在投"

    def verdict(self, p, lands):
        """The group of a product by its 28 days (None: it is not in them). A day is too short to tell and would contradict the week (R28)."""
        if not self.target or not p or not (p["ads"][0] or p["qty"]):
            return "old" if self.target else "wait"
        return "gap" if not p["ads"][0] and p["qty"] >= GAP else self.judge(p["ads"], lands)

    def product_view(self, r, lands):
        P, fixed = self.products(r, lands), self.products("d28", lands)
        known = self.sold.get(r) is not None
        order = lambda goods: sorted(goods.items(), key=lambda kv: (-kv[1]["net"], -kv[1]["ads"][0], kv[1]["name"]))        # noqa: E731
        live, groups = [(k, p) for k, p in order(P) if p["ads"][0] or p["qty"]], {g: [] for g in TONE}
        for key, p in live:
            groups[self.verdict(fixed.get(key), lands)].append((key, p))

        def row(key, p, group):
            s, o, v = p["ads"]
            where = "；".join(f"{cc} 卖 {self.sale(b['net'])}，广告回报 {ratio(b['ads'][2], b['ads'][0])}" for cc, b in p["by"].items() if b["net"] or b["ads"][0]) if len(lands) > 1 else ""
            cells = [{"label": "店里卖了", "value": self.sale(p["net"]) if known and key != "catalog" else "—", **({"note": f"{p['qty']} 件"} if known and key != "catalog" else {})},
                     {"label": "广告花了", "value": self.m(s) if s else "没投"}, {"label": "每花 1 元带回", "value": ratio(v, s)},
                     {"label": "还有货", "value": "—" if p["stock"] is None else str(p["stock"])}]
            cards = [self.card(best, a) for _k, a, best in report.top(p["lines"], "all", lambda x: x["creative"])[:EACH]]
            return {"name": p["name"], "cells": cells, "next": self.next(fixed.get(key) or p, group), **({"text": where} if where else {}), **({"cards": cards} if cards else {})}

        told = {g: "、".join([f"**{p['name']}**" for k, p in order(fixed) if self.verdict(p, lands) == g and k != "other"
                              and (g != "bad" or p["on"] or p["fixed"]) and (g != "gap" or p["why"] != "stock")][:3]) for g in TONE}
        said = "；".join(text.format(told[g]) for g, text in (("good", "钱应该往 {} 上放"), ("bad", "{} 该停"), ("gap", "{} 值得一试")) if told[g])
        lead = f"按近 28 天看，{said or '还没有哪款商品好坏分明'}。" if self.target else "没有设最低回报，不分好坏，只列数字。"
        titles = TONE if self.target else {"wait": "全部在卖或在投的商品"}
        shown = [{"title": titles[g], "tone": "wait" if g == "old" else g, "unit": "款", "rows": [row(k, p, g) for k, p in groups[g]]} for g in titles if groups[g]]
        period = [(self.data.get("shop") or {}).get(k) or "—" for k in ("from", "to")]
        notes = [*([] if shown else ["这段时间没有花广告费，店里也没有卖出商品。"]), *([f"另有 {len(P) - len(live)} 款这段时间没花广告钱，店里也没卖，不用处理。"] if len(P) > len(live) else []),
                 *([] if known else ["店里的订单读的是 {} 至 {}，这段时间不全，不显示“店里卖了”。".format(*period)]), self.rule()]
        return [{"type": "lead", "text": lead}, *([{"type": "groups", "groups": shown}] if shown else []), *({"type": "note", "text": x} for x in notes)]

    def rule(self):
        t = self.s.get("stop_roas")
        return (f"结论固定看近 {FIXED} 天，不随上面选的范围变；数字是所选范围的。怎么判：至少 {GOOD_ORDERS} 单、每花 1 元带回不低于最低回报 {t}，算好；花够 {THREE} 单的钱还到不了，算不行；其余算还看不出。这条线只用来分组，不会自动停广告。"
                if t else "没有设最低回报，不分好坏。")

    # --- creatives ---
    def creatives(self, r, lands):
        """(the rows of these countries' creatives, {creative: its rows}). A catalog ad is nobody's creative: it is with the products."""
        rows = [x for x in self.data["ranges"].get(r) or [] if x["country"] in lands and not x["catalog"]]
        return rows, {c: [x for x in rows if x["creative"] == c] for c in {x["creative"] for x in rows}}

    def wants(self, rows, lands):
        """{step: (how many, how many the same money brings in these countries on average)}, for the steps that say people want it: enough of them, each
        at no more than the average and, once a country's orders tell what a step is worth, than the lowest return allows. A country counts where its other ads have enough of them too."""
        out, whole = {}, {cc: money.total([x for x in self.data["ranges"].get("d28") or [] if x["country"] == cc]) for cc in lands}
        for step, (_name, least) in STEP.items():
            mine, fair, due = 0, Fraction(0), Fraction(0)
            for cc, w in whole.items():
                if w[step] - (n := sum(x[step] for x in rows if x["country"] == cc)) < least:          # nothing there to compare it with
                    continue
                mine, part = mine + n, Fraction(sum(x["spend"] for x in rows if x["country"] == cc) * w[step], w["spend"] or 1)
                fair, due = fair + part, due + part * (max(1, self.target * w["spend"] / w["sales"]) if w["orders"] >= GOOD_ORDERS and w["sales"] else 1)
            if mine >= max(least, due):
                out[step] = (mine, fair)
        return out

    def told(self, rows, lands):
        """(the group of a creative by its rows of 28 days, its `wants`). Money first; where it cannot tell yet, or says no, the steps before an order do."""
        if not self.target or not rows:
            return "old" if self.target else "wait", {}
        by, wants = self.judge(add(rows), lands), self.wants(rows, lands)
        return {"wait": "want", "bad": "page"}.get(by, by) if wants else by, wants

    def cheaper(self, wants):
        step, (mine, fair) = max(wants.items(), key=lambda kv: kv[1][0] / kv[1][1])
        return STEP[step][0] + (f"便宜 {cut}%" if (cut := int(100 * (1 - fair / mine))) else "和平均一样")

    def creative_view(self, r, lands):
        rows, _ = self.creatives(r, lands)
        if not rows:
            return [{"type": "note", "text": "这段时间没有花钱的广告。"}]
        groups, fixed = {k: [] for k in CREATIVE}, {c: self.told(xs, lands) for c, xs in self.creatives("d28", lands)[1].items()}

        def steps(a, hot=()):          # carts, checkouts, orders: how many and what each cost
            return [{"label": n, "value": str(v), "note": f"每次 {self.m(a[0] // v)}" if v else "", "hot": k in hot} for k, n, v in (*((k, n, v) for (k, (n, _l)), v in zip(STEP.items(), a[3:])), ("good", "下单", a[1]))]
        for c, a, best in report.top(rows, "all", lambda x: x["creative"]):
            group, wants = fixed.get(c) or self.told([], lands)
            back = {"big": self.cheaper(wants), "big_note": "近 28 天", "note": f"花 {self.m(a[0])}，每花 1 元带回 {ratio(a[2], a[0])}"} if group in ("want", "page") else {"note": f"花 {self.m(a[0])}"}
            groups[group].append({**self.card(best, a), **back, "steps": steps(a, {group, *wants})})
        shown = [{"title": title if self.target else "全部创意", "tone": tone, "unit": "个", "cards": groups[k][:most if self.target else CARDS]} for k, (title, tone, most) in CREATIVE.items() if groups[k]]
        left, n = sum(map(len, groups.values())) - sum(len(g["cards"]) for g in shown), Counter(g for g, _w in fixed.values())
        said = "，".join(text.format(n[k]) for k, text in (("good", "{} 个已经赚钱"), ("want", "{} 个单还少，但加购或结账比平均便宜")) if n[k])
        lead = "按近 28 天看，" + (f"**{n['good'] + n['want']} 个创意值得照着多做**：{said}。" if said else "还没有哪个创意看得出好。") + (f"**{n['bad']} 个该换掉**。" if n["bad"] else "")
        a = add([x for x in self.data["ranges"][r] if x["country"] in lands])
        return [{"type": "lead", "text": lead if self.target else "没有设最低回报，不分好坏，只列数字。"},
                {"type": "kpis", "items": [{"label": "花了", "value": self.m(a[0])}, *({"label": x["label"], "value": x["value"], "delta": x["note"]} for x in steps(a)), {"label": "每花 1 元带回", "value": ratio(a[2], a[0])}],
                 "note": "所选时间里全部广告合计。分组和「便宜多少」固定按近 28 天，和同一国家的平均比。"}, {"type": "groups", "groups": shown},
                *([{"type": "note", "text": f"另有 {left} 个没有列出，在记录里看全表。"}] if left else []), *({"type": "note", "text": x} for x in ((self.kinds(lands), WHY.format(self.s["stop_roas"])) if self.target else ()))]

    def kinds(self, lands):
        """Video against picture over the 28 days, only inside one product, by the line of a creative: by money where it tells of both, else good against not."""
        by, better, said = {}, [], []
        for x in self.creatives("d28", lands)[0]:
            hit, path = self.codes.get(x.get("set") or ""), self.files.get(x["creative"])
            if hit and path and hit[0] == x["country"]:
                by.setdefault(hit[1], {}).setdefault("视频" if path.suffix.lower() in (".mp4", ".mov") else "图片", []).append(x)
        for pid, pair in by.items():
            told, sums = {k: self.told(xs, lands)[0] for k, xs in pair.items()}, {k: add(xs) for k, xs in pair.items()}
            if len(pair) == 2 and "wait" not in told.values():
                worth = {k: g in ("good", "want") if {"want", "page"} & {*told.values()} else Fraction(sums[k][2], sums[k][0]) for k, g in told.items()}
                better.append(max(worth, key=worth.get) if len(set(worth.values())) == 2 else "")          # "": as good as one another
                said.append(f"{self.pname[pid]}：" + "、".join(f"{k}{ratio(a[2], a[0])}" + ("（有人想买）" if told[k] in ("want", "page") else "") for k, a in sums.items()))
        if not better:
            return "视频和图片哪个好，还看不出：近 28 天，同一款商品里，两边都看得出好坏才比。"
        head = f"下一批先做{better[0]}。" if len(set(better)) == 1 and better[0] else "视频和图片哪个好，各款不一样，或不相上下。"
        return head + "近 28 天，同一款商品里比，每花 1 元带回：" + "；".join(said[:3]) + "。"

    # --- what only the client can decide ---
    def asks(self):
        out, lands = [], self.lands
        P, base = self.products("d28", lands), self.data["ranges"].get("d28") or []
        for p in P.values():
            if p["fixed"]:
                continue
            short = [(b["stock"] * FIXED // b["qty"], cc, b) for cc, b in p["by"].items()
                     if b["stock"] is not None and b["qty"] >= FEW and b["stock"] * FIXED < SOON * b["qty"] and (b["on"] or b["why"] == "stock" or b["ads"][0])]
            if short and self.sold.get("d28") is not None:
                days, cc, b = min(short)
                out.append({"tag": "补货", "title": f"{p['name']}约 {days} 天卖完，补不补？" if days else f"{p['name']}已经没货，补不补？",
                            "why": f"{cc + '：' if len(lands) > 1 else ''}近 28 天卖了 {b['qty']} 件，只剩 {b['stock']} 件。卖完广告会自动停，到货后自动恢复。", "do": "您去补货就行，到货后广告自动恢复"})
            if self.judge(p["ads"], lands) == "bad" and p["on"]:
                out.append({"tag": "停投", "title": f"{p['name']}不赚钱，停掉吗？", "why": f"近 28 天花了 {self.m(p['ads'][0])}，广告只带回 {self.m(p['ads'][2])}，没到最低回报 {self.s['stop_roas']}。",
                            "say": f"不要再投 {p['name']}"})
        spend, _o, _s, cart, checkout = add(base)
        if self.target and self.blind and (price := self.price(lands)) and spend * self.target >= THREE * price:
            out.append({"tag": "先查下单", "title": "广告花了钱，一单都没有，先下一个测试单？", "why": f"近 28 天花了 {self.m(spend)}，加购 {cart} 次，结账 {checkout} 次，下单 0 次。可能是订单没有记到广告上，也可能是商品页、价格或运费留不住人。查清之前不判哪条广告不好。",
                        "do": "请在店里下一个测试单，再告诉 Agent 去查有没有记到；记到了，再看商品页、价格和运费"})
        out += self.raises()
        total = sum(x["sales"] for x in base)
        for _c, a, best in report.top(base, "all", lambda x: x["creative"]):
            if total and THIRD * a[2] >= total and self.judge(a, lands) == "good":
                out.append({"tag": "做素材", "title": f"{self.label(best)}这条，照着再做几条？", "why": f"它带回 {self.m(a[2])}，占全部广告收入的 {100 * a[2] // total}%。只靠一条，看腻了就断档。",
                            "do": "请让做素材的同事照它再做几条，放进素材库；有了新素材，下一轮会自动做成广告。"})
        for p in P.values():
            if not p["fixed"] and self.sold.get("d28") is not None and not p["ads"][0] and p["qty"] >= GAP and p["stock"] is not None and p["stock"] * FIXED >= SOON * p["qty"] \
                    and p["why"] != "stock" and not (p["files"] and p["why"] is None):
                back = p["why"] in ("client", "deleted")
                out.append({"tag": "新机会", "title": f"{p['name']}店里好卖，要投广告吗？", "why": f"近 28 天没花广告费，店里也卖了 {p['qty']} 件，库存 {p['stock']} 件。",
                            **({"say": f"把 {p['name']} 重新投"} if back else {"do": "发来 3 张图片或一段视频（放进素材库），就能开投"})})
        waiting = {cc: n["waiting"] for cc in lands if (n := self.count(cc)).get("waiting")}
        if waiting:
            out.append({"tag": "打开广告", "title": f"{sum(waiting.values())} 条新广告等您打开", "why": "、".join(f"{cc} {n} 条" for cc, n in waiting.items()) + "，都检查过能投。不打开就不花钱。",
                        "do": "请在 Meta 的广告管理工具里看过再打开", **({} if self.s.get("auto_open") else {"say": "新广告以后自动打开"})})
        if over := standard.past(self.state, (self.data.get("standard") or {}).get("running") or [], self.day):
            out.append({"tag": "改文案", "title": f"{len(over)} 条在投广告写的优惠已经过期，改掉吗？", "why": "、".join(over[:3]) + ("……" if len(over) > 3 else ""), "say": "把写着过期优惠的广告文案改掉"})
        out += [{"tag": "广告系列", "title": f"{cc} 的广告系列没有打开，现在不花钱", "why": "新建的广告系列都是暂停的，要有人打开。", "do": "请在 Meta 的广告管理工具里打开这个广告系列"}
                for cc in lands if self.count(cc).get("status") not in (None, ACTIVE) and cc not in self.s["stopped"] and self.rec(cc).get("spent", 0) < money.minor(self.s["countries"][cc]["monthly"], self.cur)]
        return out

    def raises(self):
        """The questions the morning check keeps (review.py), this month and while they still hold."""
        out = []
        for cc in self.lands:
            rec = self.rec(cc)
            q, step = rec.get("ask"), rec.get("step", 0)
            if not q or q["day"][:7] != f"{self.day:%Y-%m}" or cc in self.s["stopped"] or q["monthly"] != money.minor(self.s["countries"][cc]["monthly"], self.cur) or (step <= 0 or not rec.get("short") if q["to"] else step >= 0):
                continue
            why = f"近 14 天花了 {self.m(q['spend'])}，每花 1 元带回 {ratio(q["sales"], q["spend"])} 元，"
            if not q["to"]:
                out.append({"tag": "停投", "title": f"{cc} 减到头了还是不好，停掉吗？", "why": f"{why}没到最低回报 {self.s['stop_roas']}。也可以先不停，换一批新素材。", "say": f"停 {cc}"})
                continue
            last = "上次改每月的钱（{}）后 {} 天，比之前多花 {}，{}带回 {}。".format(q["last"][0][5:], q["last"][1], self.m(q["last"][2]), "多" if q["last"][3] >= 0 else "少", self.m(abs(q["last"][3]))) if q.get("last") else ""
            out.append({"tag": "加预算", "title": f"{cc} 这个月的钱不够了，加两成吗？", "why": f"{why}照这样花撑不到月底。每月上限从 {self.m(q['monthly'])} 到 {self.m(q['to'])}，以后每个月都按新数。{last}不回也不会断，只是每天少花一点。",
                        "say": f"{cc} 每月改成 {money.plain(q['to'], self.cur)}"})
        return out

    def ask_view(self, asks):
        base = self.data["ranges"].get("d28") or []
        spend, _o, sales, *_ = add(base)
        lead = f"近 28 天广告花了 **{self.m(spend)}**，带回 **{self.m(sales)}**，每花 1 元带回 **{ratio(sales, spend)}** 元" + (f"，目标 {money.target(self.s)}。" if self.target else "。没有设最低回报，不分好坏。")
        P = [p for p in self.products("d28", self.lands).values() if not p["fixed"] and (p["net"] or p["ads"][2])]
        top = sorted(P, key=lambda p: (-(p["net"] or p["ads"][2]), p["name"]))[:3]
        rows, mine = self.creatives("d28", self.lands)
        cards = [(a, best, *self.told(mine[c], self.lands)) for c, a, best in report.top(rows, "all", lambda x: x["creative"])]
        cards = sorted((c for c in cards if c[2] in ("good", "want")), key=lambda c: (c[2] != "good", -Fraction(c[0][2], c[0][0])))[:3]
        return [{"type": "lead", "text": lead + ("" if asks else " 现在没有要您定的事。")}, {"type": "asks", "items": asks},
                {"type": "lists", "lists": [{"title": "卖得最好的商品", "items": [{"name": p["name"], "text": f"店里卖 {self.sale(p['net'])}" if p["net"] else f"广告带回 {self.m(p['ads'][2])}"} for p in top]},
                                            {"title": "最好的创意", "items": [{"name": self.label(b), "text": f"每花 1 元带回 {ratio(a[2], a[0])}" if g == "good" else f"{self.cheaper(w)}，才 {a[1]} 单", **({"picture": b["ad"]} if b["ad"] in self.pictures else {})}
                                                                          for a, b, g, w in cards]}]}]

    # --- countries and their money ---
    def land_money(self, lands):
        """Each country: today's money and why, the step it is on, the week, the month."""
        out = [{"type": "note", "text": "每天早上每个国家各看一次，国家之间不挪钱：回报高出目标一成以上就加一步（两成），低一成以上就减一步，动一次后先看 3 天。每月的钱只有您能改。"}]
        for cc in lands:
            rec = self.rec(cc)
            if rec.get("level") is None:
                out.append({"type": "note", "text": f"{cc}：每天的预算从下一轮开始算，明早这里会有。"})
                continue
            monthly, days = money.minor(self.s["countries"][cc]["monthly"], self.cur), week.table(rec, self.day)
            spent = rec["spent"] if datetime.fromisoformat(rec["at"]).astimezone(self.zone).month == self.day.month else 0
            step, even, now = rec.get("step", 0), money.daily(monthly, self.day), next(x["plan"] for x in days if x["today"])
            off = "按您的要求停着。" if cc in self.s["stopped"] else "这个月的钱花完了，下个月第一天自动恢复。" if spent >= monthly else "广告系列在 Meta 上没有打开，现在不花钱。" if self.count(cc).get("status") not in (None, ACTIVE) else ""
            left = (self.day.replace(day=monthrange(self.day.year, self.day.month)[1]) - self.day).days + 1
            out += [{"type": "lead", "text": f"**{cc}** 今天 **{self.m(now or 0)}**。{off}{rec.get('said') or '预算检查还没有做过，明早开始'}。"},
                    {"type": "counts", "title": "平均每天的钱在哪一步", "items": [{"value": self.m(int(even * ONE ** k)), "label": STEPS[k + 2], "hot": k == step} for k in range(-2, 3)]},
                    {"type": "counts", "title": f"这周每天的预算：{rec['why']}", "items": [{"value": "没有记录" if x["plan"] is None else self.m(x["plan"]), "label": f"{x['name']} {x['date']:%m-%d}" + ("" if x["spent"] is None else f" 花了 {self.m(x['spent'])}") + ("，今天" if x["today"] else ""), "hot": x["today"]} for x in days]},
                    {"type": "note", "text": f"这个月花了 {self.m(spent)}，上限 {self.m(monthly)}，还有 {left} 天。" + ("今天的数还没到这一步：剩下的钱要匀到月底，每天也最多涨两成。" if rec["level"] < ONE ** step * 0.99 else "")},
                    *([{"type": "logs", "items": [{"title": f"{cc} 最近几次加减", "lines": [f"{d[5:]} {why}" for d, _a, _b, why in rec["moves"][::-1]]}]}] if rec.get("moves") else [])]
        return out

    def land_view(self, r, lands):
        sold, rows = self.sold.get(r), []
        for cc in lands:
            got, land = add([x for x in self.data["ranges"].get(r) or [] if x["country"] == cc]), (sold or {}).get(cc)
            rows.append([cc, self.sale(land["net"]) if land else "—", self.m(got[0]), self.m(got[2]), ratio(got[2], got[0])])
        others = sorted(((cc, v) for cc, v in (sold or {}).items() if cc not in self.lands), key=lambda x: -x[1]["net"])[:6]
        return [{"type": "table", "head": ["", "店里卖了", "广告花了", "广告带回", "每花 1 元带回"], "rows": rows},
                *([{"type": "note", "text": "没投广告的国家，店里也卖了：" + "、".join(f"{cc} {self.sale(v['net'])}" for cc, v in others)}] if others else [])]

    # --- records ---
    def total(self, lands, span):
        return money.total([x for cc in lands for d, x in self.data["account"].get(cc, {}).items() if span[0].isoformat() <= d <= span[1].isoformat()])

    def money_blocks(self, r, lands):
        (first, last), before = spans(r, self.last)
        a, b = self.total(lands, (first, last)), self.total(lands, before)
        whole = before[0].isoformat() >= min((d for days in self.data["account"].values() for d in days), default="9")
        b = b if whole else dict.fromkeys(b, 0)         # a change against part of the time before would mislead
        up = lambda new, old: "" if not new or not old else f"{'▲' if new >= old else '▼'} {abs(round(100 * (new - old) / old))}%"       # noqa: E731
        each = [x["spend"] // x["orders"] if x["orders"] else 0 for x in (a, b)]
        back = [Fraction(x["sales"], x["spend"]) if x["spend"] else 0 for x in (a, b)]
        kpis = [("花费", self.m(a["spend"]), up(a["spend"], b["spend"])), ("订单", str(a["orders"]), up(a["orders"], b["orders"])), ("销售额", self.m(a["sales"]), up(a["sales"], b["sales"])),
                ("花 1 元卖多少", ratio(a["sales"], a["spend"]), up(*back)), ("一单花多少", self.m(each[0]) if each[0] else "—", up(*each))]
        start = min(first, last - timedelta(days=6))          # a range shorter than a week is drawn with the week it ends
        step, unit = (1, "天") if (last - start).days < 31 else (7, "周") if (last - start).days < 92 else (0, "月")
        cuts, at = [], start
        while at <= last:
            end = min(last, at + timedelta(days=step - 1)) if step else min(last, (at.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
            cuts.append((at, end))
            at = end + timedelta(days=1)
        rows = [self.total(lands, c) for c in cuts]
        cols = [{"label": f"{c[0]:%m-%d}" if step else f"{c[0]:%y-%m}", "tip": f"{c[0]:%m-%d} 至 {c[1]:%m-%d}：花 {self.m(x['spend'])}，{x['orders']} 单，卖 {self.m(x['sales'])}", "a": x["spend"], "b": x["sales"]} for c, x in zip(cuts, rows)]
        same = "整个广告账户的数，Meta 报的，只算点击后一天内的单。"
        return [{"type": "note", "text": f"每天花了多少、卖了多少（{first:%Y-%m-%d} 至 {last:%Y-%m-%d}）"},
                {"type": "kpis", "items": [{"label": k, "value": v, "delta": d} for k, v, d in kpis],
                 "note": f"对比 {before[0]:%Y-%m-%d} 至 {before[1]:%Y-%m-%d}；{same}" if whole else f"更早没有完整的数，不做对比；{same}"},
                {"type": "chart", "caption": f"每{unit}一格。柱子是花费，线是销售额；最高一{unit} {self.m(max(max(x['spend'], x['sales']) for x in rows))}", "columns": cols}]

    def detail_tables(self, r, lands):
        rows = [x for x in self.data["ranges"].get(r) or [] if x["country"] in lands]
        camp = report.top(rows, "all", lambda x: x["campaign_id"])
        crea = report.top(rows, "all", lambda x: x["creative"])
        table = lambda title, got, name: {"type": "table", "title": f"{title}（{len(got)} 项，显示花得最多的 {min(len(got), ROWS)} 项）", "head": ["", "花费", "加购", "结账", "订单", "销售额", "每花 1 元带回"],      # noqa: E731
                                          "rows": [[name(b), self.m(a[0]), str(a[3]), str(a[4]), str(a[1]), self.m(a[2]), ratio(a[2], a[0])] for _k, a, b in got[:ROWS]]}
        return [table("全部广告系列，包括您自己投的", camp, lambda b: b["campaign"]), table("全部素材，包括您自己做的", crea, lambda b: " · ".join(self.line(b)))]

    def country_records(self, lands):
        out = []
        for cc in lands:
            n = self.count(cc)
            if "total" in n:
                steps = [(n.get("total", 0), "店里上架"), (n["sells"], "现在能投"), (n.get("with_files", 0), "有素材"), (n.get("with_ads", 0), "有广告"), (n.get("running", 0), "开着在跑")]
                why = [*(n.get("left_out") or {}).items(), *([("您说不投的", n["excluded"])] if n.get("excluded") else []), *([("有人暂停着，程序不会打开", len(n["held"]))] if n.get("held") else []),
                       *([("广告组被人删了，要投请告诉 Agent", len(n["deleted"]))] if n.get("deleted") else [])]
                out.append({"type": "counts", "title": f"{cc} 商品走到广告哪一步了", "items": [{"value": str(x), "label": t, "hot": i == 4} for i, (x, t) in enumerate(steps)]})
                out += [{"type": "table", "head": ["没有在投的原因", "商品数"], "rows": [[k, str(v)] for k, v in sorted(why, key=lambda x: -x[1])]}] if why else []
                out += [{"type": "note", "text": f"{cc} 还没有素材的商品：" + "、".join(n["no_files"][:30]) + ("……" if len(n["no_files"]) > 30 else "")}] if n.get("no_files") else []
            out += [{"type": "note", "text": f"{cc} {DPA[n['catalog']]}"}] if n.get("catalog") in DPA else []
        return out

    def records(self):
        days, since = {}, self.day - timedelta(days=6)
        for j in self.state["journal"]:
            if (d := datetime.fromisoformat(j["at"]).astimezone(self.zone).date()) >= since:
                days.setdefault(d, []).append(f"{j['country']} {j['text']}")
        bad = [f"{p['text']}（从 {datetime.fromisoformat(p['first']).astimezone(self.zone):%m-%d %H:%M} 起）" for _k, p in sorted(self.state["problems"].items(), key=lambda kv: kv[1]["first"])]
        done, due = report.steady(self.state, self.now, self.zone)
        logs = [{"title": f"AI 改了什么，{d:%m-%d}，{len(xs)} 项", "lines": xs[::-1][:30] + ([f"另有 {len(xs) - 30} 条"] if len(xs) > 30 else []), "open": d == max(days)} for d, xs in sorted(days.items(), reverse=True)]
        notes = [*self.notes, *([f"更早几个月的成绩这次没读完，明早接着读：{self.data['stopped']}"] if self.data.get("stopped") else []),
                 *([f"小图：{self.data['no_pictures']}"] if self.data.get("no_pictures") else []), *(["更早的几个月分几个早上读进来，读到一段多一个范围。"] if f"m{report.SIZES[-1]}" not in self.data["ranges"] else [])]
        return [{"type": "lead", "text": "流水账都在这里，平时不用看，想查的时候再打开。"}, *[{"type": "note", "text": x} for x in notes],
                {"type": "logs", "items": [*logs, {"title": f"还没修好的问题（{len(bad)} 个）", "lines": bad or ["没有"], "open": bool(bad)}, {"title": "每小时检查记录", "lines": [f"近 {report.AIM} 天该跑 {due} 轮，跑成 {done} 轮"]}]},
                self.by_range(self.detail_tables), self.by_market(self.country_records)]

    def choices(self):
        return [("all", self.lands), *((cc, [cc]) for cc in self.lands)]

    def by_range(self, fn):
        return {"type": "pick", "by": {r: {m: fn(r, lands) for m, lands in self.choices()} for r, _n in self.ranges}}

    def by_market(self, fn):
        return {"type": "pick", "by": {"*": {m: fn(lands) for m, lands in self.choices()}}}

    def build(self):
        asks = self.asks()
        return {"title": "客户控制台", "lines": [f"数据截至 {self.last}，每天早上更新一次；白天的改动第二天早上才在这里看到。币种 {self.cur}，日期按广告账户的时区（{self.s['zone']}）。", "只读：页面只提醒，要改什么请对 Agent 说。"],
                "ranges": [{"id": k, "name": n} for k, n in self.ranges], "markets": [{"id": m, "name": "全部" if m == "all" else m} for m, _l in self.choices()], "pictures": self.pictures,
                "views": [{"id": "ask", "name": "要您定的", **({"badge": len(asks)} if asks else {}), "blocks": self.ask_view(asks)}, {"id": "prod", "name": "商品", "blocks": [self.by_range(self.money_blocks), self.by_range(self.product_view)]},
                          {"id": "crea", "name": "创意", "blocks": [self.by_range(self.creative_view)]}, {"id": "land", "name": "国家和预算", "blocks": [self.by_market(self.land_money), self.by_range(self.land_view)]}, {"id": "set", "name": "文案和配置", "blocks": standard.blocks(self)}, {"id": "rec", "name": "记录", "blocks": self.records()}]}, asks
