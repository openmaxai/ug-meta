"""The demonstration: an invented shop and ad account, so that somebody with neither (a reviewer, a merchant who wants to look first, the Agent of a
new host) sees what this pack does: the console, the morning's message, what the client is asked. Nothing is read from or written to Meta,
the shop or the hub; the page and the message go into a folder of their own and say on top that they are a demonstration. The judging is
the core's own answers to this invented account, written down beside this file (answers.json): a host has no copy of the core (R35) and the
demonstration needs no key and no service. `record()` asks the core's own code again (only where it is installed, as in the tests) and the
tests fail when its answers have changed."""

import hashlib
import json
import os
import random
import stat
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import ug_console

from adrun import Refusal, ads, board, report, week, words
from adrun.words import tr

ZONE, CUR = "Asia/Singapore", "USD"
SAID = "这是演示：商店、广告账户和所有数字都是编的，没有连 Meta 和店铺，也不会改任何东西。"
# name, price in cents, stock of the named size and of all in SG, in MY, how the client stands to it
GOODS = [("托特包", 3900, (42, 160), (20, 70), "on"), ("连衣裙", 5900, (7, 31), (9, 25), "on"), ("开衫", 4900, (18, 55), (0, 4), "on"),
         ("短裤", 2900, (2, 9), (12, 40), "on"), ("衬衫", 3500, (0, 4), (6, 18), "stock"), ("长裤", 4500, (3, 12), (15, 44), "files"),
         ("帽子", 1900, (None, 80), (None, 30), "client"), ("围巾", 2500, (None, 25), (None, 12), "none")]
# per product: (spend a day in cents, orders in 28 days, carts, checkouts) in SG; MY gets about half
SPEND = {0: (2400, 46, 160, 80), 1: (1500, 9, 70, 30), 2: (1100, 14, 40, 22), 3: (900, 1, 30, 6)}
RANGES = {"d1": 1, "d7": 7, "d28": 28}
ANSWERS = Path(__file__).with_name("answers.json")
MARK = ".openmax-meta-demo"                  # written first: only a folder that has it may be written over
NAMES = {"index.html", "message.txt", "console.json", MARK}


def world(now):
    """(state, settings, data) as the round and the morning would have left them, for the day before `now`."""
    rnd, day = random.Random(7), now.astimezone(ZoneInfo(ZONE)).date() - timedelta(days=1)
    settings = {"currency": CUR, "zone": ZONE, "stop_roas": "2", "stopped": [], "countries": {"SG": {"monthly": "3000"}, "MY": {"monthly": "1500"}}}
    state = {"campaigns": {}, "count": {}, "goods": {}, "hashes": {}, "journal": [], "problems": {}, "rounds": [], "wrote": {}}
    ranges, sold = {k: [] for k in (*RANGES, "month")}, {}
    for cc, share, stock_at in (("SG", 1.0, 2), ("MY", 0.5, 3)):
        goods, got = {}, {}
        for i, (name, price, *stocks, stand) in enumerate(GOODS):
            name = tr(name)
            pid, (key, units) = f"9{i:05d}", stocks[stock_at - 2]
            code, on = ads.code(cc, pid), stand == "on" and units > 1
            goods[pid] = {"name": name, "code": code, "stock": units, "key": key, "why": {"stock": "stock", "client": "client"}.get(stand) or (None if units else "stock"),
                          "short": tr("S 码没货") if not key and key is not None or stand == "stock" else None, "ads": 2 if i in SPEND else int(stand == "files"),
                          "files": stand != "none", "price": price, "on": on}
            daily, orders, carts, checks = SPEND.get(i, (0, 0, 0, 0))
            qty = round((orders + rnd.randint(2, 9)) * share) if stand != "none" else rnd.randint(0, 3)
            got[pid] = [qty, qty * price]
            for k, days in RANGES.items():
                if daily and on:
                    for j, sha in enumerate((f"{i:02d}a1{cc.lower()}0000000", f"{i:02d}b2{cc.lower()}0000000")):
                        part, n = (0.65, 0.35)[j] * share * days / 28, round(orders * (0.65, 0.35)[j] * share * days / 28)
                        ranges[k].append({"country": cc, "ad": f"{70 + i}{j}{len(cc)}", "name": f"{cc} {name} {sha[:6]}", "campaign": tr("{cc} 销售", cc=cc), "campaign_id": f"c{cc}",
                                          "set": code, "catalog": False, "creative": sha[:12], "product": f"{cc} {name} | id-{code}", "spend": round(daily * share * days * (0.65, 0.35)[j]),
                                          "orders": n, "sales": n * price, "cart": round(carts * part), "checkout": round(checks * part)})
        ranges["month"] = list(ranges["d28"])
        state["goods"][cc], sold[cc] = goods, {"orders": sum(q for q, _ in got.values()), "net": sum(v for _, v in got.values()), "goods": got}
        state["campaigns"][cc] = {"order": 4200, "monthly": int(settings["countries"][cc]["monthly"]) * 100, "spent": sum(x["spend"] for x in ranges["d28"] if x["country"] == cc),
                                  "month": f"{day:%Y-%m}", "days": {}, "id": f"c{cc}"}
        state["count"][cc] = {"running": sum(g["on"] for g in goods.values()), "waiting": 1 if cc == "SG" else 0}
    data = {"day": day.isoformat(), "account": {}, "ranges": ranges, "pictures": {}, "stopped": "",
            "shop": {"from": (day - timedelta(days=27)).isoformat(), "to": day.isoformat(), "currency": CUR, "ranges": {"d28": sold}}}
    return state, settings, data


def show(now, folder, language=None):
    """Draw the console and write the morning's message into `folder`, in English when no language is named; nothing else is touched."""
    words.use(language or words.NEW)
    said = {a["ask"]: a["answer"] for a in json.loads(ANSWERS.read_text(encoding="utf-8"))}

    def answer(tool, args):
        if (got := said.get(_ask(tool, args))) is None:
            raise Refusal("core_failed", tr("演示没有录下核心服务对这个问题的答案"), "openmax-meta demo")
        return got

    doc, asks = _build(now, answer)
    doc["title"], doc["lines"] = tr("客户控制台（演示）"), [tr(SAID), *doc["lines"]]
    text = tr("【演示】") + report.message(doc, asks, tr("（演示没有链接，页面在下面的文件里）"), "", now.astimezone(ZoneInfo(ZONE)).date())
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MARK).write_text(tr(SAID) + "\n", encoding="utf-8")
    (folder / "index.html").write_text(ug_console.draw(doc), encoding="utf-8")
    (folder / "message.txt").write_text(text + "\n", encoding="utf-8")
    (folder / "console.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return {"demo": True, "folder": str(folder), "console": str(folder / "index.html"), "text": text, "asks": len(asks or []),
            "then": tr("打开 index.html 看控制台；真的开始投要先上岗：openmax-meta setup --file FILE")}


def _build(now, core):
    """The console and the questions, with `core` answering in place of the service; only here, put back after."""
    state, settings, data = world(now)
    was, week.core = week.core, core
    try:
        return board.Board(state, settings, now, data).build()
    finally:
        week.core = was


def _ask(tool, args):
    return hashlib.sha256(json.dumps([tool, args], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def record(now):
    """[{ask, tool, answer}] the core's own code gives for the invented account (needs ug-mcp-mod-meta, as in the tests); the questions do not
    depend on the day. Written to answers.json when the core's rules change: `uv run python -c 'import sys; sys.path.insert(0, "scripts");
    import demo; demo.write()'`."""
    got, was = [], os.environ.get("UG_MCP_MODE")
    os.environ["UG_MCP_MODE"] = "local"
    real = week.core
    try:
        _build(now, lambda tool, args: got.append({"ask": _ask(tool, args), "tool": tool, "answer": _plain(real(tool, args))}) or got[-1]["answer"])
    finally:
        os.environ.pop("UG_MCP_MODE") if was is None else os.environ.update(UG_MCP_MODE=was)
    return sorted({a["ask"]: a for a in got}.values(), key=lambda a: a["ask"])


def _plain(answer):
    """Without which parameters the service had on record: the tests give it others than a fresh install; the console does not read them."""
    return {k: v for k, v in answer.items() if k not in ("paramsSha256", "paramsSource")}


def write():
    from datetime import datetime, timezone
    ANSWERS.write_text(json.dumps(record(datetime.now(timezone.utc)), ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _plain_file(path):
    """A regular file with no other name: not a symbolic link, not a hard link, not a folder or a pipe."""
    got = path.lstat()
    return stat.S_ISREG(got.st_mode) and got.st_nlink == 1


def folder(data_dir, hub, out):
    """Where the demonstration goes: never inside the pack's data or the hub; a new or empty folder, or one the demonstration made (MARK)."""
    data_dir = Path(data_dir).expanduser().resolve()
    there = Path(out or data_dir.parent / "meta-demo").expanduser().resolve()          # a linked folder is judged, and written, where it really is
    for name, own in ((tr("本岗位的数据文件夹"), data_dir), (tr("交接目录"), Path(hub).expanduser().resolve() if hub else None)):
        if own and (there == own or own in there.parents or there in own.parents):
            raise Refusal("demo_folder", tr("演示不能放在{name}里面或它的上层（{there}）", name=name, there=there), tr("openmax-meta demo --out 一个单独的空文件夹"))
    if there.is_dir() and (others := sorted(p.name for p in there.iterdir() if p.name not in NAMES)):
        raise Refusal("demo_folder", tr("{there} 里已经有别的文件（{list}），演示不往里写", there=there, list=tr('、').join(others[:3])), tr("openmax-meta demo --out 一个单独的空文件夹"))
    if there.is_dir() and (odd := sorted(p.name for p in there.iterdir() if not _plain_file(p))):          # writing would follow a link out of the folder
        raise Refusal("demo_folder", tr("{there} 里的 {list} 是链接或不是普通文件，演示不覆盖", there=there, list=tr('、').join(odd[:3])), tr("openmax-meta demo --out 一个单独的空文件夹"))
    if there.is_dir() and any(there.iterdir()) and not (there / MARK).is_file():          # the same names are not proof that they are ours
        raise Refusal("demo_folder", tr("{there} 不是演示建的文件夹，里面已经有文件，演示不覆盖", there=there), tr("openmax-meta demo --out 一个单独的空文件夹"))
    return there
