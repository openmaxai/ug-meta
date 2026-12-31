"""The morning report, and the same results for the makers of pictures and videos (ads.results/2)."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from promotion import kept, tired
from ug_meta_api import insights, listing
from ug_meta_api.insights import month_start
from ug_meta_api.results import document

from . import Refusal, ads, catalog, gate, money, say, shelf, standard
from .store import put
from .words import theirs, tr

WINDOW = 30                        # days in the file
AIM = 14                            # days in a row that count as stable
HOURS = range(9, 21)            # the hours a round runs in (host.json's cron)
READ = ("d28", "d1", "d7", "month")          # the console's ranges asked of Meta every morning, each ending yesterday
SIZES = (3, 6, 9, 12)                        # and the longer ones, in months, put together from the months kept
SPANS = (*READ, *(f"m{n}" for n in SIZES))
MOST, EACH, PICTURES, PAGES = 10, 6, 150, 8          # rows a table of the console shows, creatives under one product, pictures on the page, countries of the account with a page of their own before the start


def _campaigns(store):
    return {v["id"] for v in store.state["campaigns"].values()} | set(store.state["past"])


def _had(store, name):
    try:
        return json.loads((store.root / name).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def results(meta, store, settings, hub, now, out=None, write=True):
    """Read the last days and write the contract file. The rows, for the report."""
    today = now.astimezone(ZoneInfo(settings["zone"])).date()
    campaigns = _campaigns(store)
    if not campaigns and (not settings["started"] or gate.level(settings) == gate.SUGGEST):          # none of ours yet: nothing was spent by it
        return [], set(), None
    if not campaigns:
        raise Refusal("no_campaigns", tr("这里还没有广告系列的记录，要等下一轮从 Meta 认回来"), "openmax-meta round")
    rows = insights.ads(meta, campaigns, today - timedelta(days=WINDOW), today - timedelta(days=1))
    told = [{**r, "code": store.state["codes"].get((ads.key(r["ad_name"]) or " ").split(" ")[-1])} for r in rows]
    text, marks = document([r for r in told if r["code"]], settings["account"], _had(store, "results-seen.json"), now, today)
    unknown = {r["ad_name"] for r in told if not r["code"] and not re.fullmatch("[A-Z]{2} catalog", r["ad_name"])}      # the catalog ad shows the shop's catalog, no creative of anybody
    to = out or hub / "exchange" / "ads.results" / "2" / "meta" / f"{now.astimezone().date().isoformat()}.tsv"
    if out:
        put(to, text)
    elif write and not to.exists():         # a file handed over is never changed
        put(to, text)
        store.put("results-seen.json", json.dumps(marks))
    return rows, unknown, str(to)


def shelve(hub, html, now):
    """Order the knowledge base pack (kb.writes/1) to keep the console as it is today: one latest copy, the ones before it in its archive."""
    day, raw = now.astimezone().date(), html.encode()
    sha, request = hashlib.sha256(raw).hexdigest(), f"console_{day:%Y%m%d}"
    folder = hub / "exchange" / "kb.writes" / "1" / f"meta.{request}"
    to = folder / f"{day.isoformat()}.json"
    if to.exists():                         # a file handed over is never changed
        return
    put(folder / f"{sha}.html", html)
    put(to, "# kb.writes/1\n" + json.dumps({"contract": "kb.writes/1", "producer": "meta", "produced_at": now.astimezone().isoformat(timespec="seconds"),
        "request": request, "root": "main", "ops": [{"op": "console", "kind": "file", "path": "campaigns/meta", "name": "meta-console.html",
        "sha256": sha, "size": len(raw), "on_same_name": "archive_old"}]}, ensure_ascii=False) + "\n")


def first_day(key, last):
    """Where a range that ends on `last` begins: "d7" counts days back, "month" and "m3" count months, the one of `last` included."""
    return last - timedelta(days=int(key[1:]) - 1) if key[0] == "d" else month_start(last, 0 if key == "month" else int(key[1:]) - 1)


def lands(settings, ranges):
    """The countries the page is about: the client's, and before the start also every one the account's ads spent in, the most spent first."""
    if settings.get("started", True):          # the demonstration has no such word
        return sorted(settings["countries"])
    spent = {key: Counter() for key in ranges}
    for key, rows in ranges.items():
        for r in rows:
            if re.fullmatch("[A-Z]{2}", r["country"] or ""):
                spent[key][r["country"]] += r["spend"]
    whole = max(spent.values(), key=Counter.total, default=Counter())          # countries are compared over one range, the one that holds the most
    return [*sorted(settings["countries"]), *(cc for cc in sorted(set().union(*spent.values()), key=lambda cc: (-whole[cc], cc)) if cc not in settings["countries"])]


def shown(settings, ranges):
    """Of `lands`, those with a page of their own: the client's, and the PAGES most spent in."""
    return lands(settings, ranges)[:len(settings["countries"]) + PAGES]


def keep(meta, store, settings, now, hub):
    """Read what the client's console shows of the past, and keep it: for each range what every ad of the account brought, the whole account by country and day, and small pictures of the ads the page names. The near days are asked anew; older months once, into console-past.json."""
    today, cur = now.astimezone(ZoneInfo(settings["zone"])).date(), settings["currency"]
    last, land = today - timedelta(days=1), _campaigns(store)
    known = {v["id"]: k for k, v in store.state["made"].items()}          # an ad set taken over keeps its name: only its number says whose
    read = {key: insights.by_ad(meta, first_day(key, last), last, cur) for key in READ}
    near = insights.history(meta, min(first_day("month", last), first_day("d28", last)), last, cur)
    past, stopped = insights.months(meta, _had(store, "console-past.json"), last, today, cur, SIZES[-1], lambda got: store.put("console-past.json", json.dumps(got, ensure_ascii=False)))
    stopped = theirs(stopped)
    old = console(store) or {}
    if stopped and not past and set(old.get("ranges") or {}) - set(READ):          # the month just closed did not come: better yesterday's page
        return {**old, "stopped": stopped}                                          # with its long ranges than today's without them
    months = list(past.values())
    for n in SIZES:
        if len(months) >= n - 1:
            read[f"m{n}"] = insights.together(read["month"], *(m["ads"] for m in months[:n - 1]), sums=money.SUMS)
    account = {}
    for days_of in (*(m["days"] for m in reversed(months)), near):          # what was asked last goes over what was kept
        for cc, days in days_of.items():
            account.setdefault(cc, {}).update(days)
    ranges = {key: [_line(store.state, r, r["campaign"] in land, known) for r in rows] for key, rows in read.items()}
    pictures, why = _pictures(meta, ranges, shown(settings, ranges), old.get("pictures") or {})
    doc = {"day": last.isoformat(), "account": account, "ranges": ranges, "pictures": pictures, "no_pictures": why, "stopped": stopped,
           "shop": _sold(shelf.orders(hub), last), "standard": kept(standard.read, meta, read["d28"], last, cur), "tired": kept(tired.read, meta, store.state, settings, today)}
    store.put("console-data.json", json.dumps(doc, ensure_ascii=False))
    return doc


def _line(state, r, ours, known):
    """One ad over a range, as the page reads it. A creative of ours is its file, in however many ads; anyone else's ads are each their own, for two of the same name need not show the same thing."""
    code = state["codes"].get((ads.key(r["ad_name"]) or " ").split(" ")[-1])
    mine = (known.get(r["adset"]) or known.get(r["ad"]) or ads.key(r["set_name"])) if ours else None
    return {"country": r["country"], "ad": r["ad"], "name": r["ad_name"], "campaign": r["campaign_name"], "campaign_id": r["campaign"],
            "set": mine.split(" ")[0] if mine else None, "catalog": bool(ours and not mine and catalog.NAMED.search(r["set_name"])),
            "creative": code or (r["ad_name"] if ours else r["ad"]),
            "product": r["set_name"].split(" | ")[0] if ours else None,          # only our ad sets are named by product
            **{k: r[k] for k in money.SUMS}}


def _sold(read, last):
    """What the shop itself sold, for each range its orders reach back far enough for: {range: {country: {"orders": n, "net": money, "goods": {product id: [units, money]}}}}. No order and no person is kept, only these sums."""
    if not read:
        return None
    start, end, rows = read
    currency = next((o["currency"] for o in rows if o.get("currency")), None)
    out = {"from": start, "to": end, "currency": currency, "ranges": {}}
    for key in SPANS:
        first = first_day(key, last).isoformat()
        if first < start or last.isoformat() > end:          # part of the range is not in the file: no number is better than a short one
            continue
        got = out["ranges"][key] = {}
        for o in rows:
            if o.get("status") != "counted" or o.get("currency") != currency or not first <= o.get("day", "") <= last.isoformat() or not o.get("country"):
                continue
            land = got.setdefault(o["country"], {"orders": 0, "net": 0, "goods": {}})
            land["orders"] += 1
            for line in o.get("lines") or []:
                net = money.minor(max(line.get("net") or 0, 0), currency)
                land["net"] += net
                had = land["goods"].setdefault(str(line.get("product_id") or ""), [0, 0])
                had[0], had[1] = had[0] + int(line.get("quantity") or 0), had[1] + net
    return out


def top(rows, market, key):
    """[(key, the sums as in money.SUMS, the row that spent most)] of a market's rows, the most spent first. A row with no key is left out."""
    got = {}
    for r in rows:
        k = key(r)
        if k is None or market not in ("all", r["country"]):
            continue
        sums, best = got.get(k) or ([0] * len(money.SUMS), r)
        got[k] = ([a + r[n] for a, n in zip(sums, money.SUMS)], r if r["spend"] > best["spend"] else best)
    return sorted(((k, sums, best) for k, (sums, best) in got.items()), key=lambda x: (-x[1][0], x[0]))


def _pictures(meta, ranges, markets, had):
    """({ad: a small picture as a data address}, why some are missing) for the creatives the page names. The numbers come first, so no failure here stops them, and three downloads in a row that fail end the asking."""
    wanted = [best["ad"] for rows in ranges.values() for m in ("all", *markets) for _k, _s, best in top(rows, m, lambda r: r["creative"])[:MOST]]
    for rows in ranges.values():                       # then those under the products: the near ranges first, in each the most spent
        under = []
        for m in markets:
            by_set = defaultdict(list)
            for r in rows:
                by_set[r["set"]].append(r)
            under += [(sums[0], best["ad"]) for mine in by_set.values() for _k, sums, best in top(mine, m, lambda r: r["creative"])[:EACH]]
        wanted += [ad for _spend, ad in sorted(under, key=lambda x: (-x[0], x[1]))]
    wanted = list(dict.fromkeys(wanted))[:PICTURES]
    got, why = listing.pictures(meta, [a for a in wanted if a not in had], 160)
    out = {**{ad: had[ad] for ad in wanted if ad in had}, **got}
    return out, theirs(why) if why or len(out) == len(wanted) else tr("{x} 张小图没有取到", x=len(wanted) - len(out))


def console(store):
    try:
        doc = json.loads((store.root / "console-data.json").read_text("utf-8"))
        return doc if {"day", "account", "ranges", "pictures", "shop"} <= set(doc) and all("cart" in r for rows in doc["ranges"].values() for r in rows) else None
    except (OSError, ValueError, TypeError):
        return None


def unlisted(meta, store, rows, settings, now):
    """What yesterday's ads that were deleted since have spent: Meta no longer lists them one by one. None when it is only rounding."""
    day, cur = now.astimezone(ZoneInfo(settings["zone"])).date() - timedelta(days=1), settings["currency"]
    mine = [r["spend"] for r in rows if r["day"] == day.isoformat()]
    gone = sum(insights.spent(meta, c, day, day, cur) for c in _campaigns(store)) - sum(mine)
    return money.shown(gone, cur) if gone > len(mine) else None


def steady(state, now, zone):
    """(done, due): the rounds of the last 14 days. One is due in each of HOURS, counted by the account's clock (the host runs on its own, the same for every client so far)."""
    if not state["rounds"]:
        return 0, 0
    start = max(now - timedelta(days=AIM), datetime.fromisoformat(state["rounds"][0]["at"]))
    slots = {f"{t:%Y-%m-%d %H}" for n in range(int((now - start).total_seconds() // 3600) + 1)
             if (t := (start + timedelta(hours=n)).astimezone(zone)).hour in HOURS}
    done = {f"{t:%Y-%m-%d %H}" for r in state["rounds"] if r["ok"] and (t := datetime.fromisoformat(r["at"]).astimezone(zone))}
    due = min(len(slots), AIM * len(HOURS))
    return min(len(done & slots), due), due


def message(data, asks, link, why, today):
    """The morning's one message to the client: where the console is, what only they can decide (short), and what could not be read.
    `data` None: the numbers were not read, and the console stays as it was.
    `asks` None: nothing was judged, so nobody can say there is nothing to decide."""
    asks, waiting = asks and [a for a in asks if "no" not in a], bool(asks) and any("no" in a for a in asks)          # what waits for a yes is listed below them, with its numbers
    old, asks = sum(bool(a.get("asked")) for a in asks or ()), asks and [a for a in asks if not a.get("asked")]          # asked on an earlier morning: it stays on the console and is not sent again
    head = tr("控制台已更新") if data else tr("控制台这次没有更新，还是上一次的")
    out = [tr("{head}（{today:%m-%d}）：{link}", head=head, today=today, link=link) if link else tr("{head}（{today:%m-%d}）。控制台的地址还没有设置，请装包的人设一下。", head=head, today=today)]
    if data and asks:
        out += ["", tr("要您定的事（{n} 件，详情和回话的话在控制台第一栏）", n=len(asks))] + say.lines((a["title"] for a in asks), 6)
    elif data and asks is not None and not waiting:
        out += ["", tr("没有新的要您定的事，以前问过的还有 {old} 件在控制台第一栏。", old=old) if old else tr("现在没有要您定的事。")]
    return "\n".join(out + (["", tr("没读到的：{why}", why=why)] if why else []))
