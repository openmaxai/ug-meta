"""The one way to a change on Meta (flow 2 "照客户选的档和动作的类，定先做还是先问", flow 18, R62). Each shop is at a level: `suggest` (nothing is written, only said),
`ask` (by the class of the change: made first and told, or asked first), `act` (what `ask` asks about is made too, within what the shop allowed, and told), or `auto`, as every client was before there were levels. Whoever wants to write
asks for a pass; without one the change is kept as an ask with a number. What was written is kept with how it was before, so that it can be taken back (undo.py). The lock lies on the connection itself, so a write that asked nobody does not leave this host."""

import copy
from datetime import date, timedelta

from ug_meta_api import edit, insights, listing
from ug_meta_api.graph import MetaError, OutOfTime, Unknown

from . import money, say
from .words import theirs, tr

SUGGEST, ASK, ACT, AUTO = "suggest", "ask", "act", "auto"
WRITES = (ASK, ACT)                      # the levels a client chose at which we write
NAMES = {SUGGEST: "只给建议", ASK: "花钱先问", ACT: "直接做", AUTO: "照原来的方式自动改"}
QUIET, WORSE, OFFER = 7, 1.5, 14        # days a no holds; unless this many times the money went for nothing; days on `suggest` before the client is asked once
MADE = ("first", "always", "act")               # by whose word it was made: nobody was asked just now, so the client is told, and only what was read back
FIRST, MAY = "first", "may"             # made first and told; asked, and the client may say "always". A kind that is not here is asked every time
CLASS = {"waste": FIRST, "stock": FIRST, "down": FIRST, "catalog": FIRST, "ad": FIRST, "catalog_ad": FIRST, "week": MAY, "open": MAY, "back": MAY}
SAY = {"waste": "停白花钱的广告", "stock": "停断货商品的广告", "down": "降每天的预算", "catalog": "换目录广告里的商品", "ad": "建新广告（不打开）", "catalog_ad": "建目录广告（不打开）",
       "week": "加每天的预算", "open": "第一次打开新广告", "back": "货回来了重新打开广告"}
UNREAD = {"campaign", "ad", "catalog_ad"} # what a client makes under names of their own no round can tell: their word that it is done is taken
STOPS = {"waste", "stock"}              # half of a day's money or more is not stopped without asking
KEPT = 30                               # days a change is remembered; it can be taken back for QUIET of them
PART = {"cap": "money", "week": "money", "down": "money", "open": "ads", "look": "ads", "country": "money", "waste": "money", "poor": "money", "sale": "money", "campaign": "ads", "stock": "goods", "back": "goods", "goods": "goods",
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


def runs(s):
    """Do new ads run at once in every country, by the client's word or by the shop's level?"""
    return "open" not in s.get("asks_first", ()) and (bool(s.get("auto_open")) or level(s) == ACT)


def opens(s, cc, rec):
    """Do new ads of this country run at once? A shop at `act` said so with its level, but a person looks at the first batch and opens the campaign with it (flow 1). What was asked back goes before every other word."""
    if "open" in s.get("asks_first", ()):
        return False
    return bool(s.get("auto_open")) or cc in s.get("always", {}).get("open", {}) or level(s) == ACT and not (rec or {}).get("unopened")


def opened_by(s):
    """Why a new ad runs at once, for what is written down of it."""
    return tr("直接打开了（这家店选了「直接做」）") if level(s) == ACT and not s.get("auto_open") else tr("直接打开了（客户说过新广告自动打开）")


def alike(kind):
    """To the client a catalog ad is a new ad like the others."""
    return "ad" if kind == "catalog_ad" else kind


def there(meta, c):
    """How the thing of this change is at Meta now."""
    if c.get("ad"):
        return {"creative": (edit.read(meta, c["thing"]).get("creative") or {}).get("id")}
    if "products" in c["now"]:
        return {"products": sorted(listing.products_in(meta, c["thing"]))}
    return meta.get(c["thing"], fields=",".join(c["now"]))


def same(a, b):
    return all(a.get(k) == v if isinstance(v, list) else str(a.get(k) or 0) == str(v or 0) for k, v in b.items())


def took(meta, c):
    """Does Meta read as this change says? Kept with it once it does. Unknown when it cannot be read."""
    try:
        c["read"] = c.get("read") or getattr(meta, "dry", False) or same(there(meta, c), c["now"])
    except MetaError as e:                          # the write went through: this is no refusal of it
        raise Unknown(tr("发给 Meta 了，但没能读回来核对：{e}。下一轮会再看", e=theirs(str(e)))) from e
    return c["read"]


def read(x):
    return all(c.get("read") for c in x["changes"])


def drop(state, x, one):
    """A change that did not happen leaves the list; what the rest of its number says is put right."""
    if one in x["changes"]:
        x["changes"].remove(one)
        x["short"] = x.get("short", 0) + 1
    if not x["changes"]:
        state["did"].remove(x)


def confirm(state, meta):
    """Before a round: what an earlier one sent without asking and could not read back. What Meta has is told now; what it has not was not done, and the round looks at it anew."""
    for x in [x for x in state["did"] if x["by"] in MADE and not x["told"] and not read(x)]:
        for c in x["changes"][:]:
            try:
                if not took(meta, c):
                    drop(state, x, c)
            except (Unknown, OutOfTime):            # still not known: it stays, and nobody is told that it was done
                continue


class Pass:
    """Holds the way open while the change it was given for is made. `checks`: what must be read back after an approved one. `note`: the change as it is remembered, or None."""

    def __init__(self, meta, done, failed=lambda lost: None, note=None, by=""):
        self.meta, self.done, self.failed, self.checks, self.note, self.by, self.wrote = meta, done, failed, [], note, by, []

    def __enter__(self):
        self.meta.passes = getattr(self.meta, "passes", 0) + 1
        return self

    def __exit__(self, kind, _e, _t):
        self.meta.passes -= 1
        if kind is None:
            self.done(self)
        else:
            self.failed(issubclass(kind, Unknown))

    def write(self, thing, was, **want):
        """Change these fields of this thing. How it was is written down first: if the answer is lost, it can still be taken back."""
        one = self.noted(thing, was, want)
        try:
            self.meta.post(thing, want)
        except MetaError:                           # Meta said no: nothing was changed
            self.forget(one)
            raise
        self.then(thing, **want)
        self.sure()

    def sure(self):
        """What nobody was asked about counts as made only when Meta reads so. Else it goes the way of a lost answer: the round says so, and the next one looks again."""
        if self.by in MADE and not all([took(self.meta, c) for c in self.wrote]):
            raise Unknown(tr("发给 Meta 了，但读回来不是要改成的样子。下一轮会再看"))

    def noted(self, thing, was, now, **more):
        one = self.note and self.note({"thing": thing, "was": {k: was.get(k) for k in now}, "now": now, **more})
        self.wrote += [one] if one else []
        return one

    def forget(self, one):
        if one:
            self.wrote.remove(one)
            self.note(one, gone=True)

    def then(self, thing, **want):
        """These fields of this thing are to read so afterwards."""
        self.checks.append(lambda: all(str((got := self.meta.get(thing, fields=",".join(want))).get(k) or 0) == str(v) for k, v in want.items()))


class Gate:
    """`only`: the one ask the client said yes to; nothing else is then written, not even what is free. `look`: nothing is written at all (the morning's reading)."""

    def __init__(self, r, only=None, look=False):
        self.r, self.level, self.only, self.look = r, level(r.s), only, look
        self.rows, self.seen, self.given, self.lost, self.old = (), set(), {}, set(), {}          # lost: Meta may have done it and did not say; old: the asks as they were before this round

    def ask(self, kind, cc, what, why="", key="", free=False, cost=0, detail="", urgent=False, part=None, stops="", more_a_day=0, tell=False, hand=False, *, to, **more):
        """A pass, or None: then the change is not made. free: the client's own word or a plan they said yes to. cost: the money the yes is good for. part: one of several alike under one
        number. detail: what an ad to be made is made of. stops: the ad or ad set that stops. more_a_day: how much more a day may take. tell: free, but the client did not say it just now, so they hear of it. hand: a person
        stopped this, not we: it is asked about whatever the level."""
        key, one, part = f"{kind}:{cc}" + (f":{key}" if key else ""), isinstance(part, str), [part] if isinstance(part, str) else part or []
        new = {"kind": kind, "country": cc, "what": what, "why": why, "cost": cost, "detail": detail, "urgent": urgent, "to": to, **more}
        if self.undone(key, part) and (kind == "week" or not free):          # they took it back: neither made nor asked again for a while, whatever the level
            return None
        if self.level == AUTO and not self.look:
            return self._pass(key, new, part, "auto", stops)
        if self.only is not None:
            if self.level in WRITES and key == self.only["key"] and within({"cost": cost, "parts": part, **more}, self.only):
                return self._pass(key, new, part, "yes", stops)
        elif self.level in WRITES and free:
            self.seen |= {key} if self.look and not self.r.brief else set()          # a full reading that writes nothing (answer.done): not made yet, so not gone either
            return None if self.look else self._pass(key, new, part, "first" if tell else "own", stops)
        by = self._unasked(kind, cc, key, part, more_a_day) if self.level in WRITES and not free and not hand else None
        if by and kind in STOPS and self.half(stops):
            by, new["why"] = None, new["why"] + tr("。停了它，今天停掉的就占到这家店花费的一半以上，所以先问您") + self._an_hour(stops)
        if by and self.only is None and not self.look:
            return self._pass(key, new, part, by, stops)
        if self.level != AUTO and not (by and key not in self.r.state["asks"] or free and self.level in WRITES):          # by: a look or a yes to another one leaves it to the next round, and the number it has
            self._keep(key, new, part, one)
        return None

    def _unasked(self, kind, cc, key, part, more_a_day):
        """May this be made without asking: "first", "act", "always", or None? What they said no to is not, nor a kind they took back twice (R62)."""
        s, no = self.r.s, self.r.state["declined"].get(key)
        if not (s.get("classes") or self.r.state["classes"]) or alike(kind) in s.get("asks_first", ()) or no and self.quiet(no) and set(part) <= set(no["parts"]):
            return None
        if CLASS.get(kind) == FIRST:
            return "first"
        if kind == "open":                          # the word is for ads made afterwards, which run at once; of what waits it opens only the campaign they are in (R10)
            return "always" if opens(s, cc, self.r.state["campaigns"].get(cc)) and part == ["campaign"] else None
        if CLASS.get(kind) == MAY and self.level == ACT:          # the level takes the place of what was said of one kind; without an amount for the country more money is asked about
            return "act" if kind != "week" or more_a_day <= money.minor(s.get("a_day", {}).get(cc) or "0", self.r.cur) else None
        said = s.get("always", {}).get(kind, {}).get(cc) if CLASS.get(kind) == MAY else None
        return "always" if said is not None and more_a_day <= money.minor(said.get("more") or "0", self.r.cur) else None

    def quiet(self, no):
        return bool(no.get("done")) or (self.r.day - date.fromisoformat(no["day"])).days < QUIET          # done: they made it themselves, and no round can see it

    def undone(self, key, part=()):
        no = self.r.state["declined"].get(key)
        return bool(no and no.get("undone")) and self.quiet(no) and set(part) <= set(no["parts"])

    def _today(self):
        """What each ad of the shop took today: [(ad, ad set, money)]. None: it could not be read."""
        if self.rows == ():
            try:
                self.rows = [(x["ad"], x["set"], x["spend"]) for x in insights.ads(self.r.meta, {c["id"] for c in self.r.state["campaigns"].values()}, self.r.day, self.r.day)]
            except OutOfTime:
                raise
            except (MetaError, Unknown):
                self.rows = None
        return self.rows

    def half(self, thing):
        """Would what we stopped today, with this, be half of the shop's money of the day or more? Yes where it cannot be told."""
        if (rows := self._today()) is None:
            return True
        gone = {thing, *(self.r.state["halted"].get(self.r.day.isoformat()) or ())}
        total = sum(n for _a, _s, n in rows)
        return total > 0 and 2 * sum(n for a, s, n in rows if a in gone or s in gone) >= total

    def _an_hour(self, thing):
        went, hours = sum(n for a, s, n in self._today() or () if thing in (a, s)), self.r.here.hour + self.r.here.minute / 60
        return tr("；不停的话，每小时大约还花 {money}", money=money.shown(int(went / hours), self.r.cur)) if went and hours >= 1 else ""

    def _pass(self, key, new, part, by, stops):
        state, cc = self.r.state, new["country"]

        def note(one, gone=False):
            """One number for what is done of one matter in one round, or by one yes."""
            row = next((x for x in state["did"][::-1] if x["key"] == key and not x["undone"] and (x["at"] == self.r.now.isoformat() and (x["by"] == "yes") == (by == "yes") or by == "yes" and (x["by"], x["no"], x["day"]) == ("yes", self.only["no"], self.r.day.isoformat()))), None)          # the rest of what one yes was for goes with it
            if gone:
                if row:
                    drop(state, row, one)
                return None
            if not row:
                row = {"no": self.only["no"] if by == "yes" else self.number(), "at": self.r.now.isoformat(), "day": self.r.day.isoformat(), "key": key, "by": by, "parts": [], "changes": [], "told": by not in MADE, "listed": by not in MADE, "undone": "",
                       **{k: new.get(k) for k in ("kind", "country", "what", "why", "urgent", "spent", "month")}}
                state["did"].append(row)
            row["parts"] = sorted({*row["parts"], *part})
            row["changes"].append(one)
            self.r.store.save()
            return one

        def done(p):
            try:
                right = by not in MADE or all([took(self.r.meta, c) for c in p.wrote])
            except (Unknown, OutOfTime):
                right = False
            if not right:                           # something new that is there, and does not read as it was made: not said to be done before it does
                self.r.bad(cc, f"ad:{key}", tr("{what}：发给 Meta 了，但还没有核对上，下一轮再读", what=new["what"]))
            if stops:
                today = self.r.day.isoformat()
                state["halted"] = {today: [*state["halted"].get(today, []), stops]}
            if by != "auto":
                self.given.setdefault(key, []).extend(p.checks)
                x = state["asks"].get(key)
                if x and (x["no"] == self.only["no"] if self.only else by not in ("always", "act") or set(x["parts"]) <= set(part)):          # another number is another matter that came up in this same round; what that word does not reach waits on
                    state["asks"].pop(key, None)

        def failed(lost):                           # what did not go through is asked again under the same number
            self.seen.add(key)
            self.lost |= {key} if lost else set()
        return Pass(self.r.meta, done, failed, note, by)

    def own(self):
        """A pass for just what the client said in so many words, or None where nothing is written."""
        return Pass(self.r.meta, lambda p: None) if self.level != SUGGEST and self.only is None and not self.look else None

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
        if no and self.quiet(no) and set(part) <= set(no["parts"]) and not (no.get("spent") and new.get("spent", 0) > WORSE * no["spent"]):
            return
        had, again = asks.get(key), key in self.seen
        old = self.old.setdefault(key, copy.deepcopy(had))
        new["parts"] = sorted({*(had["parts"] if had and again and one else ()), *part})
        self.seen.add(key)
        if had and old and had["no"] == old["no"] and within(new, old):
            new = {**new, **{k: old[k] for k in ("cost", "days", "no", "given", "since", "sent", "told") if k in old}, "shown": sorted(_shown(old))}
        else:                                       # a number given in this round was shown to nobody yet
            new = {**new, "no": had["no"] if had and again and not (old and had["no"] == old["no"]) else self.number(), "given": today, "since": had["since"] if had else today, "sent": "", "told": False, "shown": []}
        if again and had and (was := had.get("detail")):
            new["detail"] = was if new["detail"] in was else was + "\n" + new["detail"]
        if had and "approval_card" in had:
            new["approval_card"] = had["approval_card"]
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
        self.r.state["declined"] = {k: x for k, x in self.r.state["declined"].items() if self.quiet(x)}
        self.r.state["did"] = [x for x in self.r.state["did"] if (self.r.day - date.fromisoformat(x["day"])).days < KEPT]


def _shown(x):
    return {*x["parts"], *x["shown"]}


def within(new, x):
    """Is this no more than what the client was shown in `x`: the money, each day's money, and the parts? New ads are opened with their campaign: a yes to them is one to it."""
    return new["cost"] <= x["cost"] and all(n <= x["days"].get(d, 0) for d, n in new.get("days", {}).items()) and set(new["parts"]) - {"campaign"} <= _shown(x)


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
    return tr("第 {no} 条：{what}", no=x['no'], what=x['what']) + (tr("。{why}", why=x['why']) if x["why"] else "") + (tr("。其中 {n} 处没有改成，不算在内", n=x["short"]) if x.get("short") and x.get("by") in MADE else "")


def answer_with(s, no):
    """How the client answers, by this shop's level."""
    if level(s) == SUGGEST:
        return tr("程序不动广告。您自己改好了就回「{no} 做好了」，不想改就回「{no} 不需要」。", no=no)
    return tr("回「批 {no}」，程序就去改；不要就回「{no} 不要」。不回就不改。", no=no)


def said(state, lands):
    """What is listed for these countries, for the answer to an order that wrote nothing."""
    return [{k: x[k] for k in ("no", "what", "why", "detail") if x.get(k)} for x in rows(state) if x["country"] in lands]


def always(s):
    """What is made without asking, and what is asked, in words: for `status`, the answers to `level` and `always`, and the console. At `act` the level says it, not what was said of one kind before."""
    given = [(k, cc, x) for k, lands in s.get("always", {}).items() for cc, x in lands.items()] if level(s) != ACT else []
    return {**({"a_day": {cc: s.get("a_day", {}).get(cc) or tr("没说过，加预算仍先问") for cc in s["countries"]}} if level(s) == ACT else {}),
            "always": [f"{cc} {tr(SAY[k])}" + (tr("，每天最多加 {more}", more=x["more"]) if x.get("more") else "") for k, cc, x in given if k not in s.get("asks_first", ())],
            "asked_first_again": [tr(SAY[k]) for k in s.get("asks_first", [])]}


def stands(s):
    """At which level the shop is, for the console; None for one that never chose."""
    if (at := level(s)) == AUTO:
        return None
    had = always(s)
    if at == SUGGEST:
        return tr("现在是「只给建议」：程序不动广告，只列出该改什么。")
    if at == ACT:
        text = tr("现在是「直接做」：改了当场告诉您，7 天内能撤销。每天最多加多少：{list}。", list=tr("；").join(f"{cc} {n}" for cc, n in had["a_day"].items()))
    else:
        every = [tr("每个国家 {what}", what=tr(SAY["open"]))] if s.get("auto_open") else []
        text = tr("现在是「花钱先问」：省钱的先做再告诉您，多花钱的先问您。") + (tr("另有几样您说过不用问：{list}；说一句就收回。", list=tr("；").join(every + had["always"])) if every + had["always"] else "")
    return text + (tr("这几样改成先问您：{list}。", list=tr("、").join(had["asked_first_again"])) if had["asked_first_again"] else "")


def three(begin=""):
    """The three classes, as they are read to the client before anything is made without asking."""
    return begin + tr("先做再告诉您，7 天内能撤销：停白花钱的广告、停断货商品的广告、停大促广告、降每天的预算、换目录广告里的商品、建好但不打开的新广告。先问您：加每天的预算、第一次打开新广告、货回来了重新打开广告；这几样也不想问，就请超管把这家店换成「直接做」。大促广告照您点过头的计划开。每次都问：提高每月上限、投新的国家、改在投广告的文字、图或链接。")


def tell(s, state, day):
    """What cannot wait for the morning, as soon as it is found: whatever was made without asking, all of a round in one message, and what is asked at once. Why it could not be told, or None."""
    fresh, did = [x for x in rows(state) if x["urgent"] and not x["told"]], [x for x in state["did"] if not x["told"] and read(x)]
    if not (fresh or did):
        return None
    out = [tr("刚刚改了，没有等您批：")] + say.lines((line(x) + whose(x) for x in did), 15) + [back_with(did[0]["no"])] if did else []
    out += [tr("有事要您看，程序没有动：") if level(s) == SUGGEST else tr("有事要您批，现在还没有动：")] + say.lines(line(x) for x in fresh) + [answer_with(s, fresh[0]["no"])] if fresh else []
    why = say.tell(["client"], "\n".join(out), about=(tr("广告有事要您看") if level(s) == SUGGEST else tr("广告有事要您批")) if fresh else tr("广告改了几处，告诉您一声"))
    for x in fresh:
        x.update(told=why is None, sent=x["sent"] if why else day.isoformat())
    for x in did:
        x["told"] = why is None
    return why


def whose(x):
    """By whose word it was made without asking."""
    return {"act": tr("（这家店选了「直接做」）"), "always": tr("（照您说的「以后都这样」）")}.get(x["by"], "")


def back_with(no):
    return tr("7 天内回「撤销 {no}」，就退回原来的样子。", no=no)


def morning(s, state, day, dry=False):
    """(what the morning message adds, what to write down once it was sent). An unanswered item from an earlier day gets a new number even if delivery failed. Yesterday's yes does not reach it."""
    now, out = day.isoformat(), []
    if answered := [tr("第 {no} 条 {what}：{result}", no=x['no'], what=x['what'], result=x['result']) for x in state["answers"] if not x["told"]]:
        out += ["", tr("您上次批的结果")] + say.lines(answered)
    for x in rows(state):
        if stale(x, day) and not dry:          # a look gives no numbers that would not hold
            x.update(no=number(state), given=now, sent="")
    if did := [x for x in state["did"] if not x.get("listed", x["told"]) and read(x)]:
        out += ["", tr("没问您就先做的（{n} 条）", n=len(did))] + say.lines((line(x) + whose(x) for x in did), 15) + [back_with(did[0]["no"])]
    if waiting := rows(state) if level(s) != AUTO else []:
        out += ["", tr("待您拍板（{n} 条）", n=len(waiting))] + say.lines((line(x) for x in waiting), 15) + [answer_with(s, waiting[0]["no"]) + tr("几条一起说也可以。")]
    if told := level(s) == ASK and not (s.get("classes") or state["classes"]):
        out += ["", three(tr("从这条消息以后，这家店的「花钱先问」分三类。"))]
    offer = level(s) == SUGGEST and s.get("started") and not state["offered"] and (since := s.get("level_since")) and day - date.fromisoformat(since) >= timedelta(days=OFFER)
    if offer:
        out += ["", tr("这家店用「只给建议」已经两周了。要不要让程序动手？「花钱先问」：停白花钱的广告这类省钱的事先做再告诉您，要多花钱的先问您。「直接做」：加预算、打开新广告也直接做，每个国家每天最多加多少由您定。都在 7 天内能撤销。要换就请超管回「换成花钱先问」或「换成直接做」，不换不用回，这件事只问这一次。")]

    def sent():
        for x in state["asks"].values():
            x.update(sent=x["sent"] or now, told=True)
        for x in state["answers"]:
            x["told"] = True
        for x in did:
            x.update(told=True, listed=True)
        state["classes"] = state["classes"] or (now if told else "")
        state["answers"], state["offered"] = state["answers"][-200:], state["offered"] or (now if offer else "")
    return "\n".join(out), sent
