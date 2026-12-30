"""The one way to a change on Meta (flow 2 "照客户选的档处理要改的", flow 18, R55). Each shop is at a level: `suggest` (nothing is written, the client gets the
steps), `ask` (what the client said yes to is written), or `auto`, as every client was before there were levels. Whoever wants to write asks for a pass; without one
the change is kept as an ask with a number. The lock lies on the connection itself, so a write that asked nobody does not leave this host."""

import copy
from datetime import date, timedelta

from ug_meta_api.graph import Unknown

from . import say
from .words import tr

SUGGEST, ASK, AUTO = "suggest", "ask", "auto"
NAMES = {SUGGEST: "只给建议", ASK: "批了才改", AUTO: "照原来的方式自动改"}
QUIET, WORSE, OFFER = 7, 1.5, 14        # days a no holds; unless this many times the money went for nothing; days on `suggest` before the client is asked once
FIRST = {"waste", "stock"}              # what `stop_first` lets happen before it is told
PART = {"cap": "money", "week": "money", "country": "money", "waste": "money", "poor": "money", "sale": "money", "campaign": "ads", "stock": "goods", "back": "goods", "goods": "goods",
        "withdrawn": "goods", "catalog": "goods", "catalog_ad": "ads", "ad": "ads"}          # the part of a round that looks at it again


class Unasked(Exception):
    """A write that holds no pass: a mistake of ours, and nothing was sent."""


def level(s):
    """A client whose ads ran before there were levels goes on as before, until they say otherwise."""
    return s.get("level") or (AUTO if s.get("started") else SUGGEST)


def lock(meta):
    """From here on the connection writes only inside a pass."""
    ask, meta.passes = meta.call, 0

    def call(method, path, params=None, files=None):
        if method != "GET" and not meta.passes and (params or {}).get("execution_options") != ["validate_only"]:
            raise Unasked(f"{method} {path}")
        return ask(method, path, params, files)
    meta.call = call
    return meta


class Pass:
    """Holds the way open while the change it was given for is made. `checks`: what must be read back after an approved one."""

    def __init__(self, meta, done, failed=lambda lost: None):
        self.meta, self.done, self.failed, self.checks = meta, done, failed, []

    def __enter__(self):
        self.meta.passes = getattr(self.meta, "passes", 0) + 1
        return self

    def __exit__(self, kind, _e, _t):
        self.meta.passes -= 1
        if kind is None:
            self.done(self)
        else:
            self.failed(issubclass(kind, Unknown))

    def then(self, thing, **want):
        """These fields of this thing are to read so afterwards."""
        self.checks.append(lambda: all(str((got := self.meta.get(thing, fields=",".join(want))).get(k) or 0) == str(v) for k, v in want.items()))


class Gate:
    """`only`: the one ask the client said yes to; nothing else is then written, not even what is free. `look`: nothing is written at all (the morning's reading)."""

    def __init__(self, r, only=None, look=False):
        self.r, self.level, self.only, self.look = r, level(r.s), only, look
        self.seen, self.given, self.lost, self.old = set(), {}, set(), {}          # lost: Meta may have done it and did not say; old: the asks as they were before this round

    def ask(self, kind, cc, what, why="", key="", free=False, cost=0, how="", urgent=False, part=None, **more):
        """A pass, or None: then the change is not made. free: the client's own word or a plan they said yes to. cost: the money the yes is good for. part: one of several alike under one number."""
        key, one, part = f"{kind}:{cc}" + (f":{key}" if key else ""), isinstance(part, str), [part] if isinstance(part, str) else part or []
        if self.level == AUTO and not self.look:
            return self._pass(None)
        if self.only is not None:
            if self.level == ASK and key == self.only["key"] and within({"cost": cost, "parts": part, **more}, self.only):
                return self._pass(key)
        elif self.level == ASK and (free or kind in FIRST and self.r.s.get("stop_first")):
            return None if self.look else self._pass(key)
        if self.level != AUTO and not (free and self.level == ASK):
            self._keep(key, {"kind": kind, "country": cc, "what": what, "why": why, "cost": cost, "how": how, "urgent": urgent, **more}, part, one)
        return None

    def _pass(self, key):
        def done(p):
            if key:
                self.given.setdefault(key, []).extend(p.checks)
                if self.only is None or (self.r.state["asks"].get(key) or self.only)["no"] == self.only["no"]:          # another number is another matter: it came up in this same round
                    self.r.state["asks"].pop(key, None)

        def failed(lost):                           # what did not go through is asked again under the same number
            self.seen.add(key)
            self.lost |= {key} if lost else set()
        return Pass(self.r.meta, done, failed)

    def own(self):
        """A pass for just what the client said in so many words, or None where nothing is written."""
        return Pass(self.r.meta, lambda p: None) if self.level != SUGGEST and self.only is None and not self.look else None

    def stops_first(self):
        return self.level == ASK and bool(self.r.s.get("stop_first"))

    def waits(self, key):
        """Is this with the client: asked, or answered with a no?"""
        return key in self.r.state["asks"] or key in self.r.state["declined"]

    def still(self, key, part):
        """One part of an ask that this round does not get to: it stays with the client."""
        if (had := self.r.state["asks"].get(key)) and part in _shown(self.old.setdefault(key, copy.deepcopy(had))):
            had["parts"] = sorted({part, *(had["parts"] if key in self.seen else ())})
            self.seen.add(key)

    def _keep(self, key, new, part, one):
        """One ask for one matter. More money or more parts than the client was shown: another number, so that an old yes does not reach it. one: the parts come one by one, and each no holds for its own."""
        asks, today, no = self.r.state["asks"], self.r.day.isoformat(), self.r.state["declined"].get(key)
        if no and (self.r.day - date.fromisoformat(no["day"])).days < QUIET and set(part) <= set(no["parts"]) and not (no.get("spent") and new.get("spent", 0) > WORSE * no["spent"]):
            return
        had, again = asks.get(key), key in self.seen
        old = self.old.setdefault(key, copy.deepcopy(had))
        new["parts"] = sorted({*(had["parts"] if had and again and one else ()), *part})
        self.seen.add(key)
        if had and old and had["no"] == old["no"] and within(new, old):
            new = {**new, **{k: old[k] for k in ("cost", "days", "no", "given", "since", "sent", "told") if k in old}, "shown": sorted(_shown(old))}
        else:                                       # a number given in this round was shown to nobody yet
            new = {**new, "no": had["no"] if had and again and not (old and had["no"] == old["no"]) else self.number(), "given": today, "since": had["since"] if had else today, "sent": "", "told": False, "shown": []}
        if again and had and had["how"]:
            new["how"] = had["how"] if new["how"] in had["how"] else had["how"] + "\n" + new["how"]
        asks[key] = {**new, "key": key, "at": self.r.now.isoformat()}

    def number(self):
        return number(self.r.state)

    def settle(self, clean, found):
        """An ask whose reason is gone goes too; one whose part nobody could look at stays."""
        for key, x in list(self.r.state["asks"].items()):
            cc, part = x["country"], PART[x["kind"]]
            wrong = part == "money" and any(f"{cc}:{k}" in found for k in ("read", "promo", "waste", "poor", "week"))
            if key not in self.seen and (f"{cc}:{part}" in clean and not wrong or cc not in self.r.s["countries"]):
                del self.r.state["asks"][key]
        self.r.state["declined"] = {k: x for k, x in self.r.state["declined"].items() if (self.r.day - date.fromisoformat(x["day"])).days < QUIET}


def _shown(x):
    return {*x["parts"], *x["shown"]}


def within(new, x):
    """Is this no more than what the client was shown in `x`: the money, each day's money, and the parts?"""
    return new["cost"] <= x["cost"] and all(n <= x["days"].get(d, 0) for d, n in new.get("days", {}).items()) and set(new["parts"]) <= _shown(x)


def number(state):
    state["last_no"] = state["last_no"] % 999 + 1
    return state["last_no"]


def stale(x, day):
    """Has a night passed since the client was last sent this number, or since it was given when it never was sent? Then a yes to it does not hold, whether or not the morning came to give it a new one."""
    return (x["sent"] or x["given"]) < day.isoformat()


def renew(state, x, day):
    """A new number, which the client gets with the answer to the old one."""
    x.update(no=number(state), given=day.isoformat(), sent=day.isoformat(), told=True)
    return x


def find(state, no):
    return next((x for x in state["asks"].values() if x["no"] == no), None)


def rows(state):
    return sorted(state.get("asks", {}).values(), key=lambda x: (not x["urgent"], x["no"]))


def line(x):
    return tr("第 {no} 条：{what}", no=x['no'], what=x['what']) + (tr("。{why}", why=x['why']) if x["why"] else "")


def answer_with(s, no):
    """How the client answers, and what a yes brings at this shop's level."""
    return tr("回「批 {no}」，", no=no) + (tr("我把在 Meta 里一步步怎么点发给您") if level(s) == SUGGEST else tr("程序就去改")) + tr("；不要就回「{no} 不要」。不回就不改。", no=no)


def tell(s, state, day):
    """What cannot wait for the morning, as soon as it is found. Why it could not be told, or None."""
    if not (fresh := [x for x in rows(state) if x["urgent"] and not x["told"]]):
        return None
    why = say.tell(["client"], tr("有事要您批，现在还没有动：\n") + "\n".join(say.lines(line(x) for x in fresh)) + "\n" + answer_with(s, fresh[0]["no"]), about=tr("广告有事要您批"))
    for x in fresh:
        x.update(told=why is None, sent=x["sent"] if why else day.isoformat())
    return why


def morning(s, state, day, dry=False):
    """(what the morning message adds, what to write down once it was sent). What was sent on an earlier morning and has no answer gets a new number: a yes to yesterday's does not reach it."""
    now, out = day.isoformat(), []
    if answered := [tr("第 {no} 条 {what}：{result}", no=x['no'], what=x['what'], result=x['result']) for x in state["answers"] if not x["told"]]:
        out += ["", tr("您上次批的结果")] + say.lines(answered)
    for x in rows(state):
        if x["sent"] and x["sent"] < now and not dry:          # a look gives no numbers that would not hold
            x.update(no=number(state), given=now, sent="")
    if waiting := rows(state) if level(s) != AUTO else []:
        out += ["", tr("待您拍板（{n} 条）", n=len(waiting))] + say.lines((line(x) for x in waiting), 15) + [answer_with(s, waiting[0]["no"]) + tr("几条一起说也可以。")]
    offer = level(s) == SUGGEST and s.get("started") and not state["offered"] and (since := s.get("level_since")) and day - date.fromisoformat(since) >= timedelta(days=OFFER)
    if offer:
        out += ["", tr("这家店用「只给建议」已经两周了。要不要换成「批了才改」？换了以后您批一条，程序就去改一条，不用自己在 Meta 里点。要换就回「换成批了才改」，不换不用回，这件事只问这一次。")]

    def sent():
        for x in state["asks"].values():
            x.update(sent=x["sent"] or now, told=True)
        for x in state["answers"]:
            x["told"] = True
        state["answers"], state["offered"] = state["answers"][-200:], state["offered"] or (now if offer else "")
    return "\n".join(out), sent
