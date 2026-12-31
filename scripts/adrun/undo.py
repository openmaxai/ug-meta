"""Taking a change back (flow 21, R59): within seven days a word of the client brings the thing back to how it was before we wrote. What a person changed since is shown first
and not written over. Two of one kind taken back in a row, both made without asking: that kind is asked for from then on."""

import json

from ug_meta_api import creative, edit
from ug_meta_api.graph import Unknown

from . import gate, money, orders
from .ads import ACTIVE, PAUSED
from .answer import numbers
from .round import FAILED
from .words import theirs, tr

FIELDS = {"status": "开关", "daily_budget": "每天的预算", "spend_cap": "花费上限", "products": "目录广告里的商品"}


def undo(store, meta, typed, now, sure=False, admin=False):
    """One after another. sure: the client saw how it is now, or what it will cost, and still wants it back."""
    nos, out = numbers(typed), []
    with store.lock(wait=orders.CHANGE, ask=True):
        store.open(now)
        for no in nos:
            x = next((x for x in store.state["did"][::-1] if x["no"] == no), None)
            done, result = _one(store, meta, x, now, sure, admin)
            out.append({"no": no, "done": done, "what": x and x["what"], "result": result})
            store.save()
    return out


def _one(store, meta, x, now, sure, admin):
    s, state, day = store.settings(), store.state, store.day(now)
    if x is None:
        return False, tr("没有这个编号的改动。人在 Ads Manager 自己改的不在这里撤；想改成什么样，直接说")
    if x["undone"]:
        return False, tr("这一条已经撤过了")
    if (day - day.fromisoformat(x["day"])).days >= gate.QUIET:
        return False, tr("过了 7 天，不能撤了。想改成什么样，直接说")
    if x["kind"] == "goods" and x["by"] == "own":
        return False, tr("这是您点名投或不投的商品，不在这里撤：说一句投还是不投就行")
    if gate.level(s) == gate.SUGGEST:
        return False, tr("这家店是「只给建议」，程序没有改。请在 Ads Manager 里改回去：{list}", list=tr("；").join(_shown(c, "was", s) for c in x["changes"]))
    try:
        there = [gate.there(meta, c) for c in x["changes"]]
    except FAILED as e:
        return False, tr("现在的样子没读到，没有动：{e}", e=theirs(str(e)))
    todo = [(c, now_) for c, now_ in zip(x["changes"], there, strict=True) if not gate.same(now_, c["was"])]
    if moved := [(c, now_) for c, now_ in todo if not gate.same(now_, c["now"])]:
        if not sure:
            return False, tr("没有动：我们改完以后它又变过。{list}。还要退回原来的样子，请再说一次", list=tr("；").join(
                tr("{thing}：原来 {a}，我们改成 {b}，现在 {c}", thing=c["thing"], a=_say(c["was"], s), b=_say(c["now"], s), c=_say(now_, s)) for c, now_ in moved))
    if not admin and _raises(s, x, todo):
        return False, tr("没有动：撤这一条会把每月上限改回高的，只认超管说的")
    if not sure and (why := _full(s, state, x, todo)):
        return False, why
    before = len(state["journal"])
    try:
        for c, _now in todo:
            _write(store, meta, c)
        wrong = [c for c in x["changes"] if not gate.same(gate.there(meta, c), c["was"])]
    except FAILED as e:
        return False, tr("没有全部退成：{e}。可以再说一次", e=theirs(str(e)))
    if wrong:
        return False, tr("发给 Meta 了，但读回来不是原来的样子：{list}", list=tr("；").join(_shown(c, "was", s) for c in wrong))
    x["undone"] = now.isoformat()
    _remember(store, s, x, day)
    del state["journal"][before:]
    state["journal"].append({"at": now.isoformat(), "country": x["country"], "text": tr("撤销了第 {no} 条：{what}", no=x["no"], what=x["what"])})
    return True, tr("退回去了，已经读回核对：{list}", list=tr("；").join(_shown(c, "was", s) for c in x["changes"])) + _left(x) + _again(store, x)


def _write(store, meta, c):
    with gate.Pass(meta, lambda p: None):
        if c.get("ad"):
            if (got := edit.restore(meta, json.loads((store.root / c["ad"]).read_text("utf-8"))))["code"] not in ("restored", "same"):
                raise Unknown(got["why"] or got["code"])
        elif "products" in c["now"]:
            meta.post(c["thing"], {"filter": creative.in_stock(c["was"]["products"])})
        else:
            meta.post(c["thing"], c["was"])


def _raises(s, x, todo):
    """Would the month have more than now: by what Meta holds, by what the change took down, or by what the settings say, which may have changed since?"""
    for c, there in todo:
        was = int(c["was"].get("spend_cap") or 0)
        if "spend_cap" in c["was"] and any(n and (not was or was > n) for n in (int(x_.get("spend_cap") or 0) for x_ in (there, c["now"]))):
            return True
    land = s["countries"].get(x["country"])
    return x["kind"] == "cap" and bool(land and x.get("month")) and x["month"] > money.minor(land["monthly"], s["currency"])


def _full(s, state, x, todo):
    """Would it bring spending back where the month's money is used up?"""
    rec = state["campaigns"].get(x["country"]) or {}
    more = [c for c, _n in todo if c["was"].get("status") == ACTIVE or int(c["was"].get("daily_budget") or 0) > int(c["now"].get("daily_budget") or 0)]
    if more and x["country"] in s["countries"] and rec.get("spent", 0) >= money.minor(s["countries"][x["country"]]["monthly"], s["currency"]):
        return tr("没有动：{cc} 这个月的钱已经花完，退回去也不会投，除非提高每月上限。还要退，请再说一次", cc=x["country"])
    return None


def _remember(store, s, x, day):
    """So that no round makes it again, nor brings it up, for seven days; and what the settings say goes along."""
    state, cc = store.state, x["country"]
    rec, no = state["campaigns"].get(cc) or {}, {"day": day.isoformat(), "parts": x["parts"], "spent": x.get("spent"), "since": x["day"], "no": x["no"], "what": x["what"], "undone": True}
    was = {k: v for c in x["changes"] for k, v in c["was"].items()}
    things = [c["thing"] for c in x["changes"]]
    if was.get("daily_budget"):
        rec["daily"], rec["hand"] = [int(was["daily_budget"])], None
        state["declined"]["week:" + cc] = state["declined"]["down:" + cc] = no
    if x["kind"] == "cap" and x.get("month") and cc in s["countries"] and x["month"] != money.minor(s["countries"][cc]["monthly"], s["currency"]):          # else the next round writes the new amount again
        with store.lock(wait=10, name="settings"):
            s = store.settings()
            s["countries"][cc]["monthly"] = money.plain(x["month"], s["currency"])
            store.save_settings(s)
        rec["monthly"], rec["cap"] = x["month"], int(was.get("spend_cap") or 0) or None
        state["declined"].pop("week:" + cc, None)
        state["declined"].pop("down:" + cc, None)
    elif x["kind"] == "country" and x["by"] == "own":
        with store.lock(wait=10, name="settings"):
            s = store.settings()
            s["stopped"] = sorted({*s["stopped"], cc} if was.get("status") == PAUSED else {*s["stopped"]} - {cc})
            store.save_settings(s)
    else:                                           # a cap somebody had changed: theirs stays, and is not asked about for a while
        state["declined"][x["key"]] = no
    if x["kind"] == "country" and was.get("status") == ACTIVE:          # stopped for a broken funnel: opened again is over, also before a round saw it paused (promotion/funnel.py, mend)
        for b in state["sales"].values():
            if (b.get("broken") or {}).get("stop") and rec.get("id") in things:
                b["broken"]["done"] = True
    if x["kind"] == "open" and rec.get("id") in things:
        rec["unopened"] = True                      # the next new ads bring it along again
    if gate.alike(x["kind"]) == "ad":               # made, and not wanted: nobody is asked to open it
        for r in (*state["made"].values(), state["catalog"].get(cc) or {}):
            if r.get("id") in things or x["kind"] == "catalog_ad" and "id" not in r:
                r.pop("ask", None)
    for i in things:
        if was.get("status") == ACTIVE:
            state["off"].pop(i, None)
            if x["kind"] in ("waste", "poor"):
                state["waste"][i] = {"day": day.isoformat(), "done": True}          # as if a person had opened it again: left alone for a week
        elif was.get("status") == PAUSED and x["kind"] in ("back", "goods", "country"):
            state["off"][i] = {"back": "stock", "goods": "kind"}.get(x["kind"], "client")
    if today := state["halted"].get(day.isoformat()):
        state["halted"] = {day.isoformat(): [i for i in today if i not in things]}


def _again(store, x):
    """Two in a row of what was made without asking: from now on it is asked for."""
    kind = gate.alike(x["kind"])
    last = [y for y in store.state["did"] if gate.alike(y["kind"]) == kind and y["by"] in gate.MADE and not y.get("counted")][-2:]
    if kind not in gate.CLASS or x not in last or len(last) < 2 or not all(y["undone"] for y in last):
        return ""
    for y in last:                                  # after an admin lets it go on, the count begins anew
        y["counted"] = True
    with store.lock(wait=10, name="settings"):
        s = store.settings()
        ran = kind == "ad" and bool(s.get("auto_open") or s.get("always", {}).get("open"))          # new ads that ran at once: that word is over too
        for k in {kind, *(["open"] if ran else [])}:
            s.get("always", {}).pop(k, None)
        s.update({"auto_open": False} if kind == "open" or ran else {}, asks_first=sorted({*s.get("asks_first", []), kind}))
        store.save_settings(s)
    return (tr("。新广告以后也不再自动打开，打开前先问您") if ran else "") + tr("。连着两次都撤了，以后「{what}」先问您再做；想恢复，请超管说一次「以后都这样」", what=tr(gate.SAY[kind]))


def _left(x):
    """What cannot be given back, and what goes on costing."""
    if x["kind"] == "stock":
        return tr("。注意：它还在给断货的商品花钱。7 天内不再自动停")
    if x["kind"] == "edit":
        return tr("。换过帖子的，赞和评论回不来")
    return tr("。已经花掉的钱退不回来；同一件事 7 天内不再提，也不自动再改")


def _shown(c, which, s):
    return f"{c['thing']} {_say(c[which], s)}"


def _say(got, s):
    def one(k, v):
        if k == "status":
            return tr("在投") if v == ACTIVE else tr("停着")
        if k in ("daily_budget", "spend_cap"):
            return tr(FIELDS[k]) + " " + (money.shown(int(v), s["currency"]) if int(v or 0) else tr("没有写"))
        return tr("{n} 款商品", n=len(v)) if k == "products" else tr("创意 {v}", v=v)
    return tr("，").join(one(k, got.get(k)) for k in got if k != "id")
