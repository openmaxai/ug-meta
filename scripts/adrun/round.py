"""One round: read Meta, the shop and the creatives from scratch, and do only the difference. Money first, because it needs nothing but
Meta. Then what may be sold. Then the ads that are missing. Each country, product and ad fails alone. What was done is written down before
the next thing is tried."""

import contextlib
import functools
import itertools
import os
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import promotion
from ug_meta_api import creative, edit, insights, listing, structure, upload
from ug_meta_api.graph import MetaError, OutOfTime, Unknown
from ug_meta_api.media import film

from . import Refusal, Unclear, ads, catalog, fit, gate, kinds, money, shelf, standard, texts, tracking, week
from .ads import ACTIVE, PAUSED
from .words import theirs, tr

MAX_ADS, IN_A_ROW, PERSON_DAYS = 50, 5, 7       # ads Meta takes in one ad set; refusals before a country waits; days a person's yes holds
JUDGED, ENOUGH = 14, 3                          # days an ad's return is judged by; orders' worth of money it must have spent before
FAILED = (MetaError, Unknown, OSError, LookupError, TypeError, ValueError, AttributeError)         # the last four: an answer or a file in a shape nobody expected
STAGE = {**dict.fromkeys(("switch", "set", "full"), "goods"), **dict.fromkeys(("ad", "row"), "ads"), "tracking": "tracking"}      # the part of a round that looks at a problem again; else the money


def said(e):
    why = theirs(str(e))
    return why if isinstance(e, (MetaError, Refusal, Unknown)) else tr("没料到的情况（{name}：{e}）", name=type(e).__name__, e=why)


def ad_set_body(s, cc, title, campaign, sid):
    """What a new ad set of this country is made of; doctor asks Meta about the same."""
    extra = dict(s["countries"][cc].get("extra") or {})
    counted = {**({"product_set_id": sid} if sid else {"pixel_id": s["pixel_id"]}), "custom_event_type": "PURCHASE"}
    return structure.ad_set(title, campaign, "OFFSITE_CONVERSIONS", [cc], counted, destination="WEBSITE", click_days=1, targeting=extra.pop("targeting", None), status=ACTIVE, extra=extra)


class Round:
    def __init__(self, store, meta, settings, now, hub, only=None, make=True, sync=False, pacing=False, yes=None, look=False, agree=False, said=()):
        self.store, self.state, self.meta, self.s, self.now, self.hub = store, store.state, meta, settings, now, hub
        self.only, self.make, self.sync, self.pacing = only, make, sync, pacing          # sync: the catalog ads are brought up to date now, not once a day; pacing: only the money, and a sale's amount is worked out again
        self.gate = gate.Gate(self, yes, look)       # yes: the one ask the client approved; look: the money only, and nothing is written at all
        self.agree, self.said = agree, set(said)     # agree: the client just said this month's money, and with it this week's days; said: the products they just named
        self.brief = pacing or look or bool(yes) and gate.PART[yes["kind"]] == "money"
        self.here = now.astimezone(ZoneInfo(settings["zone"]))
        self.day = self.here.date()
        self.cur = settings["currency"]
        self.found, self.clean, self.row, self.mode, self.unsure = {}, set(), {}, {}, set()
        self.made, self.whole, self.queue, self.films = 0, True, set(), set()          # what there was to make; the ads that wait for a film Meta still works on
        self.past = None                            # the account's year, read when the first country needs it
        self.live = {}                              # {country: {"campaign":…, "sets": {code: …}, "ads": {key: …}}}

    # --- writing down ---
    def bad(self, scope, what, text):
        self.found[f"{scope}:{what}"] = text

    def did(self, country, text):
        self.state["journal"].append({"at": self.now.isoformat(), "country": country, "text": text})
        self.store.save()

    # --- the round ---
    def run(self):
        """True when every country was gone through."""
        countries = [c for c in self.s["countries"] if self.only is None or c in self.only]
        try:
            for cc in countries:
                try:
                    self.money(cc)
                except Refusal as e:
                    self.bad(cc, "campaign", e.text)
                except FAILED as e:
                    self._failed(cc, "read", tr("{cc}：{why}", cc=cc, why=said(e)), e)
                if f"{cc}:read" not in self.found:
                    self.clean.add(cc + ":money")
            queue = [] if self.brief else self.goods([c for c in countries if c in self.live])
            self._first(queue)
            self.clean.add("meta:late")
            if self.make and not (self.gate.only and gate.PART[self.gate.only["kind"]] != "ads"):
                self.queue = {f"{ads.code(cc, pid)} {c['key']}" for cc, pid, _p, c in queue}
                was_pending = self.state.get("approval_build_pending")
                self.state["approval_build_pending"] = True
                self.build(queue)
                if self.only is None or not was_pending:
                    self.state.pop("approval_build_pending", None)
                for cc in [c for c in self.live if c + ":goods" in self.clean]:
                    self.openings(cc)
                self.clean |= {k.replace(":goods", ":ads") for k in self.clean if k.endswith(":goods")}
        except OutOfTime:
            self.clean.add("meta:account")
            if "meta:late" not in self.clean:       # only making ads may be left for the next round
                self.whole = False
                self.bad("meta", "late", tr("这一轮的时间不够，有的国家没有看完"))
        except MetaError as e:
            self.whole = False
            self.bad("meta", "account", tr("Meta 嫌请求太多，这一轮没做完：{x}", x=theirs(e.text)) if e.throttled else tr("Meta 不让程序操作了，投放照原样跑着，程序改不了：{x}", x=theirs(e.text)))
        else:
            self.clean.add("meta:account")
        self.gate.settle(self.clean, self.found)
        self.settle()
        return self.whole

    def _first(self, queue):
        """The client's yes to begin, or to one more country, is the yes to its first batch: what there was to make when its campaign was made, and nothing that came later."""
        for cc in [c for c in self.live if c + ":goods" in self.clean]:
            rec = self.state["campaigns"].get(cc, {})
            got, again = rec.get("first"), rec.pop("again", [])           # again: a product the client wants back whose ad set was deleted
            if got is True or again:
                rec["first"] = [*(got if isinstance(got, list) else []), *(f"{ads.code(cc, pid)} {c['key']}" for land, pid, _p, c in queue if land == cc and (got is True or ads.code(cc, pid) in again))]

    def first(self, cc, key=None):
        """Is this part of the country's first batch? No key: the catalog ad, which every first batch has."""
        got = self.state["campaigns"].get(cc, {}).get("first")
        return got is True or got is not None and (key is None or key in got)

    def _failed(self, cc, what, text, e):
        """One part of a country did not go through: the round is not whole, and goes on with the next part unless Meta refuses everything."""
        self.whole = False
        self.bad(cc, what, text)
        self._stop_if_fatal(e)

    def _stop_if_fatal(self, e):
        if isinstance(e, MetaError) and (e.fatal or e.throttled):
            raise e

    def settle(self):
        """Bring the list of what is wrong up to date. A part nobody looked at this time keeps what it had."""
        open_ = self.state["problems"]
        if self.make:
            for k in [k for k in open_ if k not in self.found]:
                scope, what = k.split(":")[:2]
                if (open_[k]["last"] < self.state["reported"] if scope == "state" else              # over at once, but the morning report says it
                        {scope, f"{scope}:{what}", f"{scope}:{STAGE.get(what, 'money')}"} & self.clean):
                    del open_[k]
        for k, text in self.found.items():
            p = open_.setdefault(k, {"first": self.now.isoformat(), "told": False})
            p["text"], p["last"] = text, self.now.isoformat()
        self.store.save()

    # --- one country: what Meta holds, then its money ---
    def money(self, cc):
        c = self.campaign(cc)
        if c is None:
            return
        sets, rows, known = {}, {}, {v["id"]: k for k, v in self.state["made"].items()}
        all_sets = listing.ad_sets(self.meta, c["id"])
        all_ads = listing.ads(self.meta, c["id"])
        for many, into, parts in ((all_sets, sets, 1), (all_ads, rows, 2)):
            for a in many:
                self._ours(cc, into, a, parts, known)
        self.live[cc] = {"campaign": c, "sets": sets, "ads": rows, "all_sets": all_sets, "all_ads": all_ads}
        for step, key, what in ((lambda: promotion.step(self, cc), "promo", tr("看大促")), (lambda: self.cap(cc, c), "read", tr("写花费上限")), (lambda: self.waste(cc, c, rows), "waste", tr("停白花钱的广告")),
                                (lambda: self.poor(cc, c, rows), "poor", tr("停回报低的广告"))):
            try:                                    # each on its own: a cap Meta does not take must not let an ad burn money
                step()
            except FAILED as e:
                self._failed(cc, key, tr("{cc}：{what}没做成：{why}", cc=cc, what=what, why=said(e)), e)
        if refused := [a for a in rows.values() if a.get("effective_status") == "DISAPPROVED"]:
            self.bad(cc, "disapproved", tr("{cc}：{n} 条广告没过 Meta 的审核，例如「{name}」", cc=cc, n=len(refused), name=refused[0]['name']))

    def _ours(self, cc, into, a, parts, known):
        """Ours by the number we wrote down, else by the code in the name (the numbers are gone when the state is lost)."""
        if a["id"] in self.state["strangers"]:
            return
        k = known.get(a["id"]) or ads.key(a["name"])
        if not k or len(k.split()) != parts:
            return
        if k in into:
            self.bad(cc, "twice:" + k, tr("{cc}：有两个一样的「{name}」，程序只管先建的那个，另一个请人看一下", cc=cc, name=a['name']))
            if int(a["id"]) > int(into[k]["id"]):
                return
        into[k] = a
        rec = self.state["made"].setdefault(k, {})
        rec.update(id=a["id"], country=cc, opened=rec.get("opened", False) or a["status"] == ACTIVE)

    def campaign(self, cc):
        """The country's campaign as Meta has it; made, paused, when there is none. None when there is nothing to do with it."""
        fields = "id,name,status,daily_budget,spend_cap,created_time,promoted_object"
        rec, title, new = self.state["campaigns"].get(cc) or {}, "OpenMax " + cc, {}
        if rec.get("id"):
            c = self.meta.get(rec["id"], fields=fields)
            if c["status"] in ("DELETED", "ARCHIVED"):
                raise self._gone(cc)
            return c
        found = [x for x in listing.campaigns(self.meta, fields) if x["name"] == title] or self._renamed(cc, fields)
        if len(found) > 1:
            self.bad(cc, "campaigns", tr("有 {n} 个叫「{title}」的广告系列，程序只管最早的那个", n=len(found), title=title))
        if found:
            c = min(found, key=lambda x: int(x["id"]))
        elif not self.make or cc in self.s["stopped"]:
            return None
        else:
            for x in listing.campaigns(self.meta, fields, archived=True):
                if x["name"] == title and x["id"] not in self.state["past"]:       # our record is lost and a person put it away: what it spent still counts
                    self.state["campaigns"][cc] = {"id": x["id"]}
                    self.store.save()
                    raise self._gone(cc)
            monthly = money.minor(self.s["countries"][cc]["monthly"], self.cur)
            top = catalog.catalog_id(self)          # said now or never: a campaign takes no catalog later
            body = structure.campaign(title, "OUTCOME_SALES", categories=[], daily=money.daily(monthly, self.day), cap=monthly, promoted=top and {"product_catalog_id": top})
            ok = self.gate.ask("campaign", cc, tr("给 {cc} 建一个广告系列", cc=cc), tr("每天的预算 {day}，花费上限 {money}（一个月的钱），建出来是暂停的", day=money.shown(money.daily(monthly, self.day), self.cur), money=money.shown(monthly, self.cur)), free=True, cost=monthly, to=tr("建成后暂停"))
            if not ok:
                if self.gate.level == gate.SUGGEST and not self.pacing:       # so that the client gets the whole first batch at once: as if it were there, with nothing in it
                    self.live[cc] = {"campaign": {**body, "id": "new" + cc, "status": None}, "sets": {}, "ads": {}, "all_sets": [], "all_ads": []}
                return None
            with ok:
                c = {**body, "id": self.meta.post(self.meta.account + "/campaigns", body)["id"], "created_time": self.now.isoformat()}
            self.did(cc, tr("建了广告系列，暂停着等人打开"))
            new = {"first": True, "unopened": True} if self.gate.level in gate.WRITES else {}
        self.state["campaigns"][cc] = {"id": c["id"], **new}
        self.store.save()
        return c

    def _gone(self, cc):
        return Refusal("campaign_gone", tr("{cc} 的广告系列被人删了或归档了，程序没有再建。要重新投，请跑 resume {cc}", cc=cc))

    def _renamed(self, cc, fields):
        """A person renamed the campaign, and our record is lost: the ad sets in it still carry our codes."""
        for a in listing.ad_sets(self.meta, fields="name,campaign_id"):
            if ads.key(a["name"]) and a["name"].startswith(cc + " "):
                c = self.meta.get(a["campaign_id"], fields=fields)
                if c["status"] not in ("DELETED", "ARCHIVED"):
                    return [c]
        return []

    def spent(self, cc, c):
        """What went out this month, and on each day of this week."""
        rec, first, start, own, gone = self.state["campaigns"][cc], self.day.replace(day=1), week.begin(self.day), {}, {}
        for into, ids in ((own, [c["id"]]), (gone, [i for i, land in self.state["past"].items() if land == cc])):
            for i in ids:
                for d, n in insights.by_day(self.meta, i, min(first, start), self.day, self.cur).items():
                    into[d] = into.get(d, 0) + n["spend"]
        mine, rec["elsewhere"] = (sum(n for d, n in days.items() if d >= first.isoformat()) for days in (own, gone))
        rec["spent"] = mine + rec["elsewhere"]
        both = {d: own.get(d, 0) + gone.get(d, 0) for d in {*own, *gone}}
        rec["went"], rec["promo"] = {d: n for d, n in both.items() if d >= start.isoformat()}, promotion.went(self.s, cc, {d: n for d, n in both.items() if d >= first.isoformat()})
        rec["at"] = self.now.isoformat()

    def plan(self, cc, monthly):
        """What today gets: weekdays weighed once a week, amounts every day and at once when the month's money changes. None: the core did not say, and what Meta has stays (R35)."""
        rec, start = self.state["campaigns"][cc], week.begin(self.day).isoformat()
        if rec.get("week") != start or "order" not in rec:         # the second: a state from before orders were weighed
            try:
                if self.past is None:
                    try:
                        self.past = insights.history(self.meta, week.begin(self.day) - timedelta(days=365), week.begin(self.day) - timedelta(days=2), self.cur)          # whole weeks, up to a Sunday
                    except Exception as e:          # asked once a round, not once a country
                        self.past = e
                if isinstance(self.past, Exception):
                    raise self.past
                rec["order"] = money.order_value(self.past, cc)
                rec["weights"], rec["why"] = week.weigh(self.past.get(cc, {}), week.begin(self.day), monthly, self.cur, promotion.dates(self.state, self.s, cc, self.day))
                rec["week"] = start
            except OutOfTime:
                raise
            except Exception as e:                  # the weights are no reason to leave the day without its money
                self._stop_if_fatal(e)
                rec.setdefault("weights", week.EVEN)
                rec["why"] = tr("过去几周的成绩这次没读到，先") + (tr("照上周的比例") if "week" in rec else tr("每天一样多"))
                self.bad(cc, "week", tr("{cc}：{why}，下一轮再读：{why2}", cc=cc, why=rec['why'], why2=said(e)))
        today, ask = self.day.isoformat(), rec.get("ask") or {"day": "", "to": None}
        if rec.get("amount", [None])[0] != monthly:           # since when the month has had this amount: a raise we asked for takes one step in, any other amount is the new normal
            rec.update(step=max(rec.get("step", 0) - 1, 0) if (ask["day"][:7], ask["to"]) == (today[:7], monthly) else 0, amount=[monthly, today], level=None, last=None)
        key = [today, monthly, rec["weights"], rec.get("step", 0), *promotion.mark(self.s, cc)]
        if rec.get("plan") != key:
            if (rec.get("plan") or [None])[0] != today:
                rec["last"] = rec.get("level")      # yesterday's, however often today's amount is worked out
            kept = {d: n for d, n in rec.get("days", {}).items() if start <= d < today}
            try:
                days, rec["level"], rec["short"] = week.spread(promotion.plain(self.s, cc, rec, self.day), self.day, monthly, self.s["least"], self.cur)
            except Exception as e:                  # any: the cap and the pause come after this
                self.bad(cc, "week", tr("{cc}：今天的预算没有算出来，Meta 上的数先不动；每月上限和停广告照常，下一轮再算：{why}", cc=cc, why=said(e)))
                return promotion.after(self, cc)
            rec["days"], rec["plan"], rec["usual"] = {**kept, **days}, key, days[today]
        rec["days"][today] = promotion.amount(self, cc, rec.setdefault("usual", rec["days"][today]))
        return rec["days"][today]

    def cap(self, cc, c):
        """The month's cap and the day's amount on the campaign, and its pause when the month is used up or the client says stop."""
        self.spent(cc, c)
        rec, month = self.state["campaigns"][cc], f"{self.day:%Y-%m}"
        monthly = money.minor(self.s["countries"][cc]["monthly"], self.cur)
        if rec.get("read") != self.day.isoformat():
            born = datetime.fromisoformat(c["created_time"]).astimezone(ZoneInfo(self.s["zone"])).date()
            rec["base"] = insights.spent_before(self.meta, c["id"], born, self.day, self.cur)
            rec["read"] = self.day.isoformat()
        top = promotion.top(self.s, cc, rec, monthly, self.day)          # with the money of a sale the client pays on top; during one, to its total
        why, said_ = promotion.pause_for(self, cc, rec, monthly)
        want = rec["base"] + max(top - rec["elsewhere"], self.s["least"])       # Meta takes no smaller cap; the month's end is watched above too
        full = why == "month" and self.gate.level != gate.AUTO and rec["spent"] >= top
        ours = c["status"] == PAUSED and c["id"] in self.state["off"]          # it stays so, also when what was spent before is counted late and the cap reads as reached
        if full and not ours and 0 < int(c.get("spend_cap") or 0) <= rec["base"] + rec["spent"] - rec["elsewhere"]:          # Meta stops by the cap itself (R62): the client is only told
            self._month_gone(cc, c, tr("Meta 按上限自己停了"))
            why = None
        self.switch(cc, c, why, said_, tr("{cc} 整个国家", cc=cc), "country", own=full)
        if full and why:                            # Meta goes on: no cap there, or more than is left, because it takes none so small (R2)
            self._month_gone(cc, c)
        same = rec.get("month") == month and rec.get("monthly") == monthly
        change, day, caps, days = {}, self.plan(cc, monthly), True, None
        if int(c.get("spend_cap") or 0) != want and want > rec["base"] + rec["spent"] - rec["elsewhere"]:       # Meta takes no cap below what is spent
            touched = same and rec.get("cap") == want
            after = money.shown(want, self.cur)
            if want != top:
                after = tr("这个月 {monthly}。Meta 上写 {cap}，Meta 从这个系列建好那天开始算", monthly=money.shown(top, self.cur), cap=after)
            caps = self.gate.ask("cap", cc, tr("把 {cc} 这个月的花费上限写成 {money}", cc=cc, money=money.shown(top, self.cur)), tr("有人改过 Meta 上的花费上限，现在的数和您定的不一样") if touched else tr("这是您定的每月的钱，写上以后 Meta 花到就自己停") + (tr("。Meta 上写 {money}，Meta 从这个系列建好那天开始算", money=money.shown(want, self.cur)) if self.gate.level == gate.SUGGEST and want != top else ""),
                                 free=not touched, cost=want, urgent=True, month=rec.get("monthly"), to=after, cap_before=int(c.get("spend_cap") or 0), cap_after=want, was=tr("Meta 上的花费上限是 {money}", money=money.shown(int(c.get('spend_cap') or 0), self.cur)) if int(c.get("spend_cap") or 0) else tr("没有花费上限"))
            if caps:
                change["spend_cap"] = want
                if touched:
                    self.bad(cc, "cap", tr("{cc}：有人改过 Meta 上的花费上限，已经改回这个月的 {money}", cc=cc, money=money.shown(top, self.cur)))
        have = int(c.get("daily_budget") or 0)
        if day is not None:
            rec["hand"] = self.by_hand(cc, rec, monthly, have, day)
        if day is not None and not rec["hand"]:
            days = self._week(cc, c, rec, have, day)
        if days and have != day:
            change["daily_budget"] = day
            rec["daily"] = [have, day]              # written down first: if the answer is lost, either of the two is ours
            self.store.save()
        if change:
            with caps if "spend_cap" in change else contextlib.nullcontext(), days if "daily_budget" in change else contextlib.nullcontext():
                was = {"spend_cap": int(c.get("spend_cap") or 0), "daily_budget": have}
                if len(change) == 2 and days.by in gate.MADE:          # one write; the day's amount was not asked about, so it has its own number and is told
                    notes = [(p, p.noted(c["id"], was, {k: change[k]})) for p, k in ((days, "daily_budget"), (caps, "spend_cap"))]
                    try:
                        self.meta.post(c["id"], change)
                    except MetaError:               # Meta said no: nothing was changed
                        [p.forget(one) for p, one in notes]
                        raise
                    caps.then(c["id"], spend_cap=want)
                    days.sure()
                else:
                    (caps if "spend_cap" in change else days).write(c["id"], was, **change)          # one write, one number to take back
                    if len(change) == 2:
                        days.then(c["id"], daily_budget=day)
            c.update(change)
            self.did(cc, tr("，").join(([tr("这个月最多花 {money}", money=money.shown(top, self.cur))] if "spend_cap" in change else [])
                                  + ([tr("今天的预算写成 {money}", money=money.shown(day, self.cur))] if "daily_budget" in change else [])))
        rec.update(month=month, monthly=monthly, cap=want if caps else rec.get("cap") if same else None)
        if day is not None and not rec["hand"]:
            rec["daily"] = [day] if days or have == day else [have, day]          # not written: what stands is nobody's change, and the plan's amount may be put in by hand
        rec["real"] = {**{d: n for d, n in rec.get("real", {}).items() if d >= (week.begin(self.day) - timedelta(days=1)).isoformat()}, self.day.isoformat(): int(c["daily_budget"])}
        self.store.save()

    def _week(self, cc, c, rec, have, day):
        """The pass for today's amount. The client says yes once a week, to the highest amount of its days; the days of a sale they agreed to are theirs already."""
        if self.gate.level == gate.AUTO:
            return self.gate.ask("week", cc, "", to=money.shown(day, self.cur))
        start, today = week.begin(self.day).isoformat(), self.day.isoformat()
        left = {today: day, **{d: n for d, n in rec["days"].items() if d > today}}
        most, old = max(left.values()), rec.get("agreed") or {}
        if self.agree:                              # this month's money, said just now, goes before what they took back earlier
            for k in ("week:", "down:"):
                self.state["declined"].pop(k + cc, None)
        if old.get("down"):                         # we took it down unasked: up to where it stood is no raise, in later weeks too
            old = {**old, "week": start}
        if "first" in rec and not old or self.agree:                     # what the client was shown when they said yes to begin, or to this month's money
            old = rec["agreed"] = {"week": start, "top": most}
        free = bool(promotion.today(self.s, cc, self.day)) or day <= have and promotion.ours(self, cc, have) or old.get("week") == start and day <= old["top"] and not (old.get("down") and day < have == old["top"])          # it stands where it stood: what we took down did not take, or went back up since
        if not free and set(left.values()) == {have} or self.gate.level == gate.SUGGEST and day == have:          # on advice only each day is said when it comes
            return None
        if not free and day < have and self.gate.level in gate.WRITES:          # a day of this week that takes more is asked about when it comes
            got = self.gate.ask("down", cc, tr("{cc} 每天的预算从 {money} 降到 {money2}", cc=cc, money=money.shown(have, self.cur), money2=money.shown(day, self.cur)), tr("照这一周分好的钱，今天用不了这么多；每月上限不变"), to=money.shown(day, self.cur), was=tr("每天 {money}", money=money.shown(have, self.cur)))
            if got:
                rec["agreed"] = {"week": start, "top": have, "down": True}
            return got
        got = self.gate.ask("week", cc, tr("{cc} 这一周每天的预算：", cc=cc) + tr("、").join(f"{d[5:]} {money.shown(n, self.cur)}" for d, n in sorted(left.items())),
                            tr("现在每天 {money}，", money=money.shown(have, self.cur)) + (tr("最高的一天多花 {money}", money=money.shown(most - have, self.cur)) if most > have else tr("每天最多花 {money}，不比现在多", money=money.shown(most, self.cur))) + tr("；每月上限不变，随时能改回去"),
                            free=free, cost=most, to=tr("、").join(f"{d} {money.shown(n, self.cur)}" for d, n in sorted(left.items())), days=left, more_a_day=most - have, more=max(most - have, 0), was=tr("每天 {money}", money=money.shown(have, self.cur)))
        if got and got.by in ("always", "act") and have == day:          # nothing to write today: the day that takes more is made, numbered and told when it comes
            with got:
                return got
        if got and not free:
            rec["agreed"] = {"week": start, "top": most}
            if have == day:                         # the yes is for the week; nothing to write today
                with got:
                    pass
        return got

    def by_hand(self, cc, rec, monthly, have, day):
        """The amount somebody set in Ads Manager today: it holds today, and the client is asked whether it stays (`keep`). None otherwise."""
        if rec.get("monthly") != monthly:           # the first round, or the client's own word since
            rec.pop("asked", None)
            return None
        today, q, unit = self.day.isoformat(), rec.get("asked") or {}, 1 if self.cur in money.WHOLE else 100
        if have == day or have in (*rec["daily"], *rec["days"].values()):       # an older state still knows the week
            if q.get("day") == today:               # put back by hand: nothing is left to keep
                rec.pop("asked")
            return None
        if rec.get("hand") == have:                 # asked before: over with the day it was set on
            return have if q.get("day") == today else None
        if promotion.today(self.s, cc, self.day):   # the sale's own amounts go on tomorrow: there is nothing to keep
            rec["asked"] = {"day": today, "monthly": None, "told": True, "text": ""}
            self.did(cc, tr("大促期间有人把今天的预算改成了 {money}，今天照他的，明天回到大促的计划", money=money.shown(have, self.cur)))
            return have
        new = max(int(monthly * have * rec["level"]) // max(day, 1) // unit * unit, self.s["least"])          # with this month's money the normal day is what they set
        a, b, c, d = (money.shown(n, self.cur) for n in (day, have, monthly, new))
        rec["asked"] = {"day": today, "monthly": money.plain(new, self.cur), "told": False, "text":
                        tr("{cc}：今天有人{x}在 Meta 上把每天的预算从 {a} 改成了 {b}，今天照 {b} 花。\n要一直保持这个幅度吗？保持的话，每月上限从 {c} 变成 {d}，后面每天的预算按它重新分。\n要保持，请回复「保持」；不保持或者没有回复，明天恢复原来的计划。", cc=cc, x=tr('又改了一次，以这一条为准：') if q.get('day') == today else '', a=a, b=b, c=c, d=d)}
        self.did(cc, tr("有人把今天的预算从 {a} 改成了 {b}，今天照他的，问客户要不要保持", a=a, b=b))
        return have

    def _month_gone(self, cc, c, how=""):
        """The client is told once a month that its money is gone. That we stopped it is said only of what we stopped and Meta reads as paused: in this round or, after a lost answer, in the next."""
        key = f"{cc}:month:{self.day:%Y-%m}"
        if key in self.state["notes"]:
            return
        on = tr("自动接着投") if self.gate.level in gate.WRITES else tr("要把上限改大才接着投，到时把数给您")
        if not how and self.gate.level == gate.SUGGEST and c["status"] == ACTIVE:
            how, on = tr("Meta 上还在投，建议停掉"), tr("要把上限改大、再重新打开才接着投，到时把数给您")
        elif not how:
            if self.state["off"].get(c["id"]) != "month" or c["id"] in self.state["advised"]:          # not stopped yet, or by a person
                return
            if (now := self.meta.get(c["id"], fields="status")["status"]) == ACTIVE:
                self.bad(cc, "month", tr("{cc}：这个月的钱花完了，停投发给 Meta 了，但读回来还在投，下一轮再停", cc=cc))
            if now != PAUSED:                       # deleted meanwhile, perhaps
                return
            how = tr("程序已经停了")
        promotion.note(self.state, key, self.day, tr("{cc} 这个月的钱花完了，{how}，下个月 1 号", cc=cc, how=how) + on + tr("。要这个月接着投，请说一个新的每月上限。"))

    def switch(self, cc, thing, why, said, label, kind="goods", own=False):
        """Pause for a reason, and turn on again only what we paused. True when a person has it paused although it could run. own: the client is asking for it now; else what the shop files under another kind waits for their yes like the rest. A country's month that is used up needs no yes (R62)."""
        off = self.state["off"]
        if self.gate.level == gate.SUGGEST and thing["id"] in off:
            self._advised(thing["id"])
        if thing["status"] == ACTIVE:
            off.pop(thing["id"], None)
            if why:
                ours = why in ("client", "broken") or why in ("kind", "month") and own          # the client's own word
                ok = self.gate.ask(kind if kind == "country" else "goods" if ours or why == "kind" else "stock", cc, tr("停{label}", label=label), said + tr("，现在还在投"), key="" if kind == "country" else thing["id"], free=ours, urgent=why == "stock", stops="" if kind == "country" else thing["id"], to=tr("暂停"), was=tr("在投"))
                if not ok:
                    if self.gate.level == gate.SUGGEST:
                        off[thing["id"]] = why      # they pause it by our word, and are told when it may go on
                        self._advised(thing["id"])
                    return False
                off[thing["id"]] = why              # written down first: if the answer is lost, we still know it was us
                self._advised(thing["id"], False)
                self.store.save()
                try:
                    with ok:
                        ok.write(thing["id"], thing, status=PAUSED)
                except MetaError:
                    off.pop(thing["id"], None)
                    raise
                thing["status"] = PAUSED
                self.did(cc, tr("停了{label}：{said}", label=label, said=said))
        elif why:
            off.update({thing["id"]: why} if thing["id"] in off else {})
        elif thing["id"] in off:
            free = kind == "country" or off[thing["id"]] == "client" or off[thing["id"]] == "kind" and own
            ok = self.gate.ask(kind if kind == "country" else "goods" if free or off[thing["id"]] == "kind" else "back", cc, tr("重新打开{label}", label=label), tr("又可以投了，打开以后会花钱，不超过这个国家的预算"), key="" if kind == "country" else thing["id"], free=free, to=tr("在投"), was=tr("停着"), hand=thing["id"] in self.state["advised"])
            if not ok:
                return False
            with ok:
                ok.write(thing["id"], thing, status=ACTIVE)
            thing["status"] = ACTIVE
            off.pop(thing["id"])
            self.did(cc, tr("重新打开了{label}", label=label))
        else:
            return True
        return False

    def _advised(self, i, on=True):
        """Paused while we only advise: by a person, for a reason of their own perhaps. It is not opened again without a yes, also at `act`."""
        self.state["advised"] = sorted({*self.state["advised"], i} if on else {*self.state["advised"]} - {i})

    def waste(self, cc, c, rows):
        """Stop an ad that spent today's limit with no cart, no checkout and no order."""
        carts = None
        if f"{cc}:tracking" in self.state["problems"] and (carts := insights.happened(self.meta, self.day, "cart")):
            self.clean.add(cc + ":tracking")        # it is over only when a cart is seen again
        if c["status"] != ACTIVE or tracking.broken(self.state, self.day):
            return
        limit, by_id = self.most(cc)[0], {a["id"]: a for a in rows.values()}
        for r in self._idle(cc, c):
            if r["spend"] < limit or r["cart"] or r["checkout"] or r["orders"] or not self._may_stop(by_id.get(r["ad"])):
                continue
            carts = insights.happened(self.meta, self.day, "cart") if carts is None else carts
            if not carts:
                self.bad(cc, "tracking", tr("{cc}：整个账户 7 天没有一次加购，多半是像素坏了。这段时间白花钱的广告一条都没停，请检查像素", cc=cc))
                return
            self._stop(cc, by_id[r["ad"]], tr("{x}花了 {money}，没有加购、结账和购买", x=tr('今天') if r['since'] == self.day.isoformat() else r['since'][5:] + tr(' 到现在'), money=money.shown(r['spend'], self.cur)), "waste", r["spend"])

    def _idle(self, cc, c):
        """What each ad spent and brought today; one the client was asked about, or said no to, from that day on: the day being over does not make it a good ad."""
        since = {**{k: x["since"] for k, x in self.state["declined"].items() if (self.day - datetime.fromisoformat(x["day"]).date()).days < gate.QUIET}, **{k: x["since"] for k, x in self.state["asks"].items()}}
        since, today, got = {k.split(":")[2]: d for k, d in since.items() if k.startswith(f"waste:{cc}:")}, self.day.isoformat(), {}
        for r in insights.ads(self.meta, {c["id"]}, datetime.fromisoformat(min([today, *since.values()])).date(), self.day):
            if r["day"] >= since.get(r["ad"], today):
                got.setdefault(r["ad"], Counter()).update({k: r[k] for k in ("spend", "cart", "checkout", "orders")})
        return [{"ad": i, "since": since.get(i, today), **n} for i, n in got.items()]

    def most(self, cc):
        """(what an ad may spend in a day with nothing to show, what one order may cost). An order may cost what it brings on average
        over the return the client wants at least; a day's limit is that, and never more than half an even day, or a small country would
        never reach it. The client's own `stop_loss` goes before. The second is None while it cannot be told."""
        land, order, least = self.s["countries"][cc], self.state["campaigns"][cc].get("order"), promotion.least_return(self, cc)
        one = int(order / Decimal(least)) if order and least else None
        half = money.daily(money.minor(land["monthly"], self.cur), self.day) // 2
        return money.minor(land["stop_loss"], self.cur) if land.get("stop_loss") else max(min(one or half, half), 1), one

    def poor(self, cc, c, rows):
        """Once a day: stop an ad that brought too little for its money in the last whole days, even were there one order more."""
        rec, one, today = self.state["campaigns"][cc], self.most(cc)[1], self.day.isoformat()
        if c["status"] != ACTIVE or not one or rec.get("judged") == today or tracking.broken(self.state, self.day):
            return
        got, by_id = {}, {a["id"]: a for a in rows.values()}
        for r in insights.ads(self.meta, {c["id"]}, self.day - timedelta(days=JUDGED), self.day - timedelta(days=1)):
            got.setdefault(r["ad"], Counter()).update(spend=r["spend"], sales=r["sales"])
        least = Decimal(promotion.least_return(self, cc))
        low = [(i, n) for i, n in got.items() if n["spend"] >= ENOUGH * one and n["sales"] + rec["order"] < least * n["spend"] and self._may_stop(by_id.get(i))]
        if low and not insights.happened(self.meta, self.day, "purchase"):
            return self.bad(cc, "orders", tr("{cc}：整个账户 7 天没有一次购买，可能是像素没有把购买记下来。回报低的广告一条都没停，请先检查像素", cc=cc))
        done = [self._stop(cc, by_id[i], tr("过去 {JUDGED} 天花了 {money}，卖了 {money2}，再多算一单也不到花费的 {least} 倍", JUDGED=JUDGED, money=money.shown(n['spend'], self.cur), money2=money.shown(n['sales'], self.cur), least=least), "poor", n["spend"]) for i, n in low]
        if all(done):                               # else looked at again in the next round
            rec["judged"] = today
            self.store.save()

    def _may_stop(self, ad):
        """Ours, running, and not turned on again by a person after we stopped it."""
        was = ad and self.state["waste"].get(ad["id"])
        return bool(ad) and ad["status"] == ACTIVE and not (was and was["done"] and self.day - datetime.fromisoformat(was["day"]).date() < timedelta(days=PERSON_DAYS))

    def _stop(self, cc, ad, why, kind, spent):
        ok = self.gate.ask(kind, cc, tr("停广告「{name}」", name=ad['name']), why, key=ad["id"], urgent=kind == "waste", spent=spent, stops=ad["id"], to=tr("暂停"), was=tr("在投"))
        if not ok:
            return False
        log = self.state["waste"]
        log[ad["id"]] = {"day": self.day.isoformat(), "done": False}
        self.store.save()
        try:
            with ok:
                ok.write(ad["id"], ad, status=PAUSED)
        except FAILED as e:                         # one ad Meta does not stop must not keep the others running
            self._failed(cc, "waste:" + ad["id"], tr("{cc}：广告「{name}」该停，没停成：{why}", cc=cc, name=ad['name'], why=said(e)), e)
            return False
        ad["status"], log[ad["id"]]["done"] = PAUSED, True
        self.did(cc, tr("停了广告「{name}」：{why}", name=ad['name'], why=why))
        return True

    # --- what may be sold, and what is missing ---
    def goods(self, countries):
        """Switch the ad sets to what the shop can sell; the ads to make, each product's first creative before any second."""
        try:
            products = shelf.catalog(self.hub, self.now)
            shelf.options(self.hub, products, self.s.get("rules") or {}, self.now)
            if missing := shelf.unmatched(products, self.s.get("rules") or {}):
                raise Unclear(tr("缺货规则里的「{list}」在店铺商品里一个都没有，看商品页上选项和值怎么写，改 rules", list=tr('、').join(missing)))
            self.clean.add("shop")
            kinds.sort(self, products)
        except Unclear as e:
            self.bad("shop", "read", tr("{e}。停和开都没有动，也没有建新广告", e=e))
            products = None
        made = shelf.Creatives(self.now, self.state["hashes"], products, self.s.get("folders")).read(self.s["creatives"], self.hub, self.s.get("library"))
        self.state["hashes"] = {p: v for p, v in made.hashes.items() if os.path.exists(p)}
        self.state["codes"] = {**self.state["codes"], **{c["key"]: c["id"] for rows in made.found.values() for c in rows}}
        if products is not None:
            for k, text in made.problems.items():
                self.bad("creatives", k, text)
            with contextlib.suppress(Refusal):      # none at all: said by the ads that want them
                for i, text in texts.refused(self.words).items():
                    self.bad("creatives", "word:" + i, text)
            self.clean.add("creatives")
        queue, served = [], {g for p in (products or {}).values() for v in p["rows"] for g in v["geo"]}
        for cc in countries:
            try:
                self.unwanted(cc, made.stop)
                if served and cc not in served:     # the shop counts stock by where it is sent, and nobody said what is sent there
                    self.bad(cc, "ships", tr("{cc}：没说从哪些仓发货，库存算不出来。停和开都没有动，也没有建新广告。问客户，再写进店铺包的 SHOPIFY_SERVE", cc=cc))
                elif products is not None:
                    queue += self.country(cc, products, made.found)
                    self.clean.add(cc + ":goods")
            except FAILED as e:
                self.bad(cc, "switch", tr("{cc}：{why}", cc=cc, why=said(e)))
                self._stop_if_fatal(e)
        return [x for rows in itertools.zip_longest(*[[q for q in queue if q[0] == cc] for cc in countries]) for x in rows if x]

    def unwanted(self, cc, stop):
        keys = {shelf.short(i): why for i, why in stop.items()}
        for k, a in self.live[cc]["ads"].items():
            size = self.state["made"].get(k, {}).get("size") or [""]           # the 9:16 put on it, whose stop stops it too
            if (why := keys.get(k.split()[1]) or keys.get(shelf.short(size[0]))) and a["status"] == ACTIVE:
                if not (ok := self.gate.ask("withdrawn", cc, tr("停广告「{name}」", name=a['name']), why, key=a["id"], stops=a["id"], to=tr("暂停"), was=tr("在投"))):
                    continue
                with ok:
                    ok.write(a["id"], a, status=PAUSED)
                a["status"] = PAUSED
                self.did(cc, tr("停了广告「{name}」：{why}", name=a['name'], why=why))

    def country(self, cc, products, creatives):
        unasked = {p: why for p, x in products.items() if (why := kinds.barred(self.s, cc, x, kinds.had(self.state, p)))}          # what the client does not want, by its name or its kind
        rules, old, sets = self.s.get("rules") or {}, self.state["goods"].get(cc) or {}, self.live[cc]["sets"]
        homes, unread = {p: sets.get(ads.code(cc, p)) for p in products}, None
        low = {p for p, x in products.items() if not shelf.barred(x, cc, rules) and shelf.barred(x, cc, rules, False)}
        shown = {p for p in low if (old.get(p) or {}).get("why") is None}         # below `open_units` and not stopped the round before: may stay in the catalog ad if it is there
        try:
            shown &= catalog.shows(self, cc) if shown else shown                 # asked of Meta only when it decides something
        except MetaError as e:
            if not catalog.local(e):
                raise
            unread = e                              # the record stands in, and the catalog is not written this round
        # Running, so it stops only at the last one: its own ad set is on; without one, the catalog ad shows it. All else waits for `open_units`.
        why_not = {p: shelf.barred(x, cc, rules, homes[p]["status"] == ACTIVE if homes[p] else p in shown) for p, x in products.items()}
        sells = {p for p, why in why_not.items() if not why}
        allowed = sells - {*unasked}
        self._believe(cc, len(sells))
        if self.s.get("kinds"):                     # a shop that files its products anew is not the client's word
            self._believe(cc, len(allowed), "asked_for", tr("按分类能投的"), self.sync)
        deleted = {p for p in allowed if ads.code(cc, p) in self.state["made"] and ads.code(cc, p) not in self.live[cc]["sets"]}
        wanted = allowed - deleted                  # an ad set a person deleted: not made again, nor shown in the catalog ads, until `include`
        gate = {p for p in wanted if ads.code(cc, p) not in sets and shelf.barred(products[p], cc, rules, False)}     # a new ad set waits for `open_units`
        self._note_goods(cc, products, creatives, why_not, allowed, deleted, gate, unasked)          # before anything is switched: what failed midway is judged so next round
        codes, held = {ads.code(cc, p): p for p in products}, []
        for k, a in self.live[cc]["sets"].items():
            pid = codes.get(k)
            why = None if pid in wanted else "stock" if pid not in sells else "client" if unasked.get(pid, "client") == "client" else "kind"
            try:
                if self.switch(cc, a, why, why_not.get(pid) or tr("缺货或下架") if why == "stock" else why and kinds.why(self.s, products[pid], unasked.get(pid, "client"), kinds.had(self.state, pid)), tr("「{x}」", x=a['name'].split(' | ')[0]), own=self.sync and not self.said or pid in self.said):
                    held.append(a["name"].split(" | ")[0])
            except FAILED as e:
                self.bad(cc, "set:" + k, tr("{name}：{why}", name=a['name'], why=said(e)))
                self._stop_if_fatal(e)
        self.state["count"][cc] = {**self.state["count"][cc], "held": held, "sells": len(wanted), "left_out": dict(Counter(filter(None, why_not.values()))), "with_ads": 0,
                                   "total": len(products), **{k: sum(unasked.get(p) == code for p in sells) for k, code in (("excluded", "client"), ("by_kind", kinds.OFF), ("unclear", kinds.UNCLEAR), ("unread", kinds.UNREAD))}, "deleted": sorted(shelf.label(products[p]) for p in deleted), "with_files": sum(bool(creatives.get(p)) for p in wanted),
                                   "no_files": sorted(shelf.label(products[p]) for p in wanted if not creatives.get(p)), "no_texts": []}
        try:                                        # the products' own ads do not wait for the catalog ad
            if unread:
                raise unread
            catalog.keep(self, cc, wanted - (low - shown), products)           # its own ad set being on does not let it into the catalog ad
        except FAILED as e:
            self.bad(cc, "set:catalog", tr("{cc}：目录广告没有弄好：{why}", cc=cc, why=said(e)))
            if not catalog.local(e):
                self._stop_if_fatal(e)
        queue = []
        for pid in sorted(wanted - gate):
            code, have = ads.code(cc, pid), [k for k in self.live[cc]["ads"] if k.split()[0] == ads.code(cc, pid)]
            for c in creatives.get(pid, []):        # what file an ad shows, so that a creative filed under another name is not made twice
                self.state["made"].get(f"{code} {c['key']}", {}).setdefault("sha", c["sha"])
            mine = {k: rec for k, rec in self.state["made"].items() if k.startswith(code + " ")}
            shown = {sha for rec in mine.values() for sha in (rec.get("sha"), (rec.get("size") or [None])[-1])}
            alive = {a["id"] for a in self.live[cc]["all_ads"]}
            there = {k.split()[1] for k in (*self.live[cc]["ads"], *mine, *(k for k, i in self.state["theirs"].items() if i in alive)) if k.startswith(code + " ")}       # the last: somebody's own ad shows it
            ran = there | {shelf.short(rec["size"][0]) for rec in mine.values() if rec.get("size")}       # what a delivery `replaces` may never have been an ad: then it is one more size of the file that runs
            todo = [c for c in creatives.get(pid, []) if c["key"] not in there and (c["replaces"] and (shelf.short(c["replaces"]) in ran or not shelf.showing(mine, c)) or not (shown & (files := {c["sha"], (c.get("tall") or c)["sha"], *c["from"]}) or there & {shelf.short(sha[:12]) for sha in files}))]       # by its file too: so the pack before us named it, and one that runs is not made again in other sizes; one that replaces another is made all the same
            if len(have) + len(todo) > MAX_ADS:
                self.bad(cc, "full:" + code, tr("{cc}「{title}」已经有 {n} 条广告，一组最多 {MAX_ADS} 条，多的没有建", cc=cc, title=products[pid]['title'], n=len(have), MAX_ADS=MAX_ADS))
                todo = todo[:max(0, MAX_ADS - len(have))]
            self.state["count"][cc]["with_ads"] += bool(have)
            queue += [(n + len(have), cc, pid, products[pid], c) for n, c in enumerate(todo)]
        dpa = self.state["catalog"].get(cc, {}).get("state")
        self.state["count"][cc].update(status=self.live[cc]["campaign"]["status"], to_make=len(queue), catalog=dpa, waiting=(dpa == "waiting") + sum(
            a["status"] == PAUSED and not self.state["made"][k]["opened"] and not promotion.held(self.s, cc, k) for k, a in self.live[cc]["ads"].items()))
        self._note_goods(cc, products, creatives, why_not, allowed, deleted, gate, unasked)
        return [x[1:] for x in sorted(queue, key=lambda x: (x[0], x[2]))]

    def _note_goods(self, cc, products, creatives, why_not, allowed, deleted, gate, unasked):
        """What the console says of each product in the country."""
        sets, out, running = self.live[cc]["sets"], {}, {a.get("adset_id") for a in self.live[cc]["all_ads"] if a["status"] == ACTIVE}
        line = (self.s.get("rules") or {}).get("open_units", shelf.OPEN)
        for pid, p in products.items():
            code = ads.code(cc, pid)
            mine = [a for k, a in self.live[cc]["ads"].items() if k.split()[0] == code]
            why = "stock" if why_not.get(pid) else "deleted" if pid in deleted else None if pid in allowed else unasked.get(pid, "client")
            out[pid] = {"name": shelf.label(p), "code": code, "stock": shelf.units(p, cc), "key": shelf.key_units(p, cc, self.s.get("rules") or {}), "why": why, "short": why_not.get(pid), "low": line if line > 1 and (pid in gate or why_not.get(pid) == tr(shelf.SHORT).format(line)) else None, "ads": len(mine), "files": bool(creatives.get(pid)), "price": money.minor(shelf.price(p, cc, self.cur) or 0, self.cur),
                        "on": (home := sets.get(code) or {}).get("status") == ACTIVE and home["id"] in running}
        self.state["goods"][cc] = out
        self.state["count"][cc]["running"] = sum(g["on"] for g in out.values())      # the one reading, so that no two pages of the console differ

    def _believe(self, cc, n, key="n", what=None, told=False):
        """A shop that suddenly sells less than half is believed when the next round says so too. told: the client said it, there is nothing to wait for."""
        was = self.state["count"].get(cc) or {}
        if n < was.get(key, 0) / 2 and not was.get("low_" + key) and not told:
            self.state["count"][cc] = {**was, "low_" + key: True}
            raise Unknown(tr("{what}商品从 {x} 款一下变成 {n} 款，先不动，下一轮还是这样才照做", what=what or tr("能卖的"), x=was[key], n=n))
        self.state["count"][cc] = {**was, key: n, "low_" + key: False}

    # --- making ads ---
    words = functools.cached_property(lambda self: texts.agreed(self.hub))          # read once in a round, when the first ad wants them

    def build(self, queue):
        """Make what is missing. A video Meta still works on is tried again at the end, then by the next round."""
        later = []
        for tries, rows in ((1, queue), (8, later)):
            for cc, pid, product, c in rows:
                if self.store.asked():
                    raise OutOfTime(tr("客户的指令先做"))
                key = f"{ads.code(cc, pid)} {c['key']}"
                if cc in self.s["stopped"]:
                    continue
                if ads.code(cc, pid) in self.unsure or self.row.get(cc, 0) >= IN_A_ROW or self._resting(cc, key):
                    self.gate.still(f"ad:{cc}:{ads.code(cc, pid)}", key)
                    continue
                try:
                    if self.ad(cc, pid, product, c, key, tries):
                        self.films.discard(key)
                    else:
                        self.films.add(key)
                        later += [(cc, pid, product, c)] if tries == 1 else []
                except Refusal as e:
                    self.bad("creatives", "texts:" + shelf.short(e.text), e.text)          # said once for all it stops
                    self.state["count"][cc].setdefault("no_texts", []).extend([shelf.label(product)] if e.code == "no_texts" else [])   # the console's ask: which products wait for a text
                except FAILED as e:
                    self._refused(cc, key, product, c, e)
                    self._stop_if_fatal(e)

    def _resting(self, cc, key):
        r = self.state["refused"].get(key)
        if wait := bool(r) and datetime.fromisoformat(r["next"]) > self.now and not (self.gate.only and key in self.gate.only["parts"]):          # said yes to just now: tried at once
            self.bad(cc, "ad:" + key, r["text"])
        return wait

    def _refused(self, cc, key, product, c, e):
        text = tr("{cc}「{title}」的素材「{id}」没建成：{why}", cc=cc, title=product['title'], id=c['id'], why=said(e))
        self.bad(cc, "ad:" + key, text)
        self.row[cc] = self.row.get(cc, 0) + 1
        if self.row[cc] == IN_A_ROW:
            self.bad(cc, "row", tr("{cc}：一连 {IN_A_ROW} 条没建成，这一轮不再给这个国家建新广告", cc=cc, IN_A_ROW=IN_A_ROW))
        if isinstance(e, MetaError) and (e.fatal or e.throttled):
            return
        if isinstance(e, Unknown):                  # its ad set may be there by now: the next listing tells
            self.unsure.add(key.split()[0])
        times = self.state["refused"].get(key, {}).get("times", 0) + 1
        wait = timedelta(hours=min(2 ** times, 24)) - timedelta(minutes=30)
        self.state["refused"][key] = {"times": times, "next": (self.now + wait).isoformat(), "text": text}
        self.store.save()

    def media(self, f, tries):
        """Meta's name for a file; None while a video is still being worked on."""
        return upload.media(self.meta, f, self.state["media"], self.store.save, tries)

    def others(self, cc, sid):
        """Whether this set holds an ad the pack did not make."""
        ours = {v["id"] for v in self.state["made"].values()}
        return any(a.get("adset_id") == sid and a["id"] not in ours for a in self.live[cc]["all_ads"])

    def already(self, cc, sid, c, media):
        """An ad of this set that the pack did not make and that shows this file; None when there is none. A picture is told by the name Meta gives its bytes, the same at every upload; a video has no such name, so by its length and size."""
        if not self.others(cc, sid):
            return None                             # nothing of anybody else's there: nothing to ask Meta
        films = [x for x in (film(f["path"]) for f in (c, c.get("tall")) if f) if x] if c["kind"] == "video" else []
        return listing.showing(self.meta, sid, {m["hash"] for m in media if "hash" in m}, films, {v["id"] for v in self.state["made"].values()})

    def openings(self, cc):
        """The first time new ads run (R62): asked once for a country, with its campaign where that waits too. What an agent cut or drew is asked for apart, every time (R26, R36)."""
        if self.gate.level not in gate.WRITES or cc in self.s["stopped"]:
            return
        rec, dpa, live, wait = self.state["campaigns"][cc], self.state["catalog"].get(cc) or {}, self.live[cc], {"open": {}, "look": {}}
        on = {s["id"] for s in live["all_sets"] if s["status"] == ACTIVE}
        for k, a in live["ads"].items():
            made = self.state["made"][k]
            if a["status"] == ACTIVE or made.get("opened"):
                made.pop("ask", None)
            elif made.get("ask") and a["adset_id"] in on and a["id"] not in self.state["waste"] and a.get("effective_status") not in {*promotion.WAITS, "DISAPPROVED"} and not promotion.held(self.s, cc, k):
                wait[made["ask"]][k] = a
        if dpa.get("ask") and dpa.get("state") == "waiting":
            wait["open"].update({"catalog": a for a in live["all_ads"] if a["name"] == catalog.title(cc) and a["status"] == PAUSED and a.get("effective_status") not in {*promotion.WAITS, "DISAPPROVED"}})
        runs = any(a["status"] == ACTIVE and a["adset_id"] in on for a in live["all_ads"])
        if rec.get("unopened") and not wait["open"] and runs:
            wait["open"]["campaign"] = live["campaign"]          # its ads were made to run at once, and it keeps them still
        if live["campaign"]["status"] == ACTIVE:
            rec.pop("unopened", None)
            wait["open"].pop("campaign", None)
        groups = [*wait.items()]
        if gate.opens(self.s, cc, rec) and rec.get("unopened") and "campaign" not in wait["open"] and runs:          # what waits since before that word goes on waiting; those made after it do not wait for it
            groups.insert(0, ("open", {"campaign": live["campaign"]}))
        for kind, things in groups:
            if (no := self.state["declined"].get(f"{kind}:{cc}")) and self.gate.quiet(no):          # not wanted: the others are asked about without it
                things = {k: a for k, a in things.items() if k not in no["parts"]}
            if not things:
                continue
            theirs_too = any(x.get("done") and k.split(":")[1] == cc for k, x in self.state["declined"].items())          # "done", for ads under names of their own
            names, shut = [a["name"] for a in things.values()], {"campaign": live["campaign"]} if rec.get("unopened") else {}
            ok = self.gate.ask(kind, cc, tr("{cc} 打开整个广告系列，里面的新广告已经开着，只差它", cc=cc) if set(things) == {"campaign"} else tr("{cc} 打开 {n} 条新广告：{list}", cc=cc, n=len(names), list=tr("、").join(names[:5]) + (tr("……") if len(names) > 5 else "")),
                               (tr("尺寸是 Agent 补的，或者图是照创意单做的，请先看一眼；") if kind == "look" else tr("都过了 Meta 的审核；")) + tr("打开以后会花钱，不超过这个国家的预算") + (tr("。您说过自己也建了一份：先把那一份停掉再打开，不然两份都花钱") if theirs_too else ""), part=sorted(things), to=tr("在投"), first_daily=int(live["campaign"].get("daily_budget") or 0) if shut or set(things) == {"campaign"} else None, was=tr("停着"))
            if not ok:
                continue
            try:
                with ok:
                    for k, a in {**things, **shut}.items():          # the campaign last: nothing runs before all of them are on
                        ok.write(a["id"], a, status=ACTIVE)
                        a["status"] = ACTIVE
                        if k == "campaign":
                            rec.pop("unopened")
                        else:
                            (dpa if k == "catalog" else self.state["made"][k]).update(ask=False, opened=True)
                        self.store.save()
            except FAILED as e:
                self._failed(cc, "open", tr("{cc}：新广告没有全部打开：{why}", cc=cc, why=said(e)), e)
                continue
            self.did(cc, tr("打开了整个广告系列") if set(things) == {"campaign"} else tr("打开了 {n} 条新广告：{list}", n=len(names), list=tr("、").join(names)))

    def ad(self, cc, pid, product, c, key, tries):
        label, code, sets = shelf.label(product), ads.code(cc, pid), self.live[cc]["sets"]
        deck, said = texts.deck(self.words, product["names"], cc, label, self.s.get("brand", ""), self.day)
        if code not in sets and catalog.in_catalog_campaign(self, cc) and not catalog.set_of(self, cc) and not ((waits := self.gate.waits("catalog_ad:" + cc)) and not self.gate.only):
            self.bad(cc, "set:products", tr("{cc}：这个系列按商品目录建的，新广告组要有商品组，现在没有，新商品的广告没建。", cc=cc) + (tr("要先批「建目录广告」那一条") if waits else tr("在 setup 文件里写 catalog_id")))
            return True
        fits = fit.judge(c)
        blocked, unsaid = fits["blocked"], fits["lacks"]       # unsaid: a size with neither a file nor a verdict
        if blocked or unsaid:                       # not sent to Meta at all: the client is asked for a better file, or the size wants its verdict
            self.bad("creatives", "fit:" + c["key"], tr("「{label}」的素材「{id}」", label=label, id=c['id']) + (tr("不能投：{list}，要换合格的原片", list=tr('；').join(blocked)) if blocked else tr("没有建广告：{list} 没有结论（缺这个尺寸，或缺验收过的交付单）。按补尺寸的步骤出交付单，或向客户要这个尺寸", list=tr('、').join(unsaid))))
            return True
        files = tr("、").join(f["path"] for f in (c, c.get("tall")) if f)
        ok = self.gate.ask("ad", cc, tr("{cc}「{label}」建新广告", cc=cc, label=label), tr("建出来") + (tr("直接打开") if gate.opens(self.s, cc, self.state["campaigns"].get(cc)) else tr("是暂停的，打开才花钱")), key=code, part=key, free=self.first(cc, key) or bool(promotion.held(self.s, cc, key)),
                           to=tr("建成后打开") if gate.opens(self.s, cc, self.state["campaigns"].get(cc)) else tr("建成后暂停"), detail=tr("广告组「{x}」；广告「{x2}」（用这个名称，程序才认得出）；素材：{files}；正文：{list}；标题：{list2}；链接：{x3}；网址参数：{URL_TAGS}", x=ads.name(cc, label, code), x2=ads.name(cc, label, code, c['key']), files=files, list=' / '.join(deck['bodies']), list2=' / '.join(deck['titles']), x3=self.link(cc, product), URL_TAGS=ads.URL_TAGS))
        if not ok:
            return True
        with ok:
            return self._ad(cc, product, c, key, tries, deck, said, fits, ok)

    def _ad(self, cc, product, c, key, tries, deck, said, fits, ok):
        label, code, sets = shelf.label(product), key.split()[0], self.live[cc]["sets"]
        missing, lacks, full = (fits[k] for k in ("missing", "absent", "full"))
        media = self.media(c, tries)
        tall = self.media(c["tall"], tries) if media and c.get("tall") else None
        if media is None or (c.get("tall") and tall is None):
            return False
        if code in sets and not c["replaces"] and (other := self.already(cc, sets[code]["id"], c, [m for m in (media, tall) if m])):
            self.state["theirs"][key] = other["id"]
            self.did(cc, tr("「{label}」的素材 {id} 账户里已经有广告「{name}」在用（不是程序建的），没有再建", label=label, id=c['id'], name=other['name']))
            return True
        if code not in sets:
            sets[code] = {"id": self.ad_set(cc, ads.name(cc, label, code), catalog.set_of(self, cc)), "name": ads.name(cc, label, code), "status": ACTIVE}
            self.state["made"][code] = {"id": sets[code]["id"], "country": cc}
            self.did(cc, tr("建了「{label}」的广告组", label=label))
        title = ads.name(cc, f"{sale['name']} {label}" if (sale := promotion.held(self.s, cc, key)) else label, code, c["key"])
        on = gate.opens(self.store.settings(), cc, self.state["campaigns"].get(cc)) and not (c["unseen"] or c["replaces"] or c["ordered"] or sale)        # read for each ad: the client may say "off" meanwhile; what an agent cut and the client has not said yes to, or replaces an ad, is looked at first
        rows = creative.forms(title, c["kind"], media, deck, self.link(cc, product), self.who(), tall, ads.URL_TAGS, () if (as_is := "none" in c["sizes"].values()) else ("crop",) if on else ("crop", "expand"), full)       # what Meta draws by AI is looked at before it runs
        if as_is:                                   # a size we did not make, Meta does not make either: no form goes without the switches, one dict they share
            rows = [r for r in rows if "degrees_of_freedom_spec" in r]
            rows[0]["degrees_of_freedom_spec"]["creative_features_spec"].update({"adapt_to_placement": {"enroll_status": "OPT_OUT"}} if c["kind"] == "image" else {})
        body = {"name": title, "adset_id": sets[code]["id"], "status": ACTIVE if on else PAUSED,
                "tracking_specs": [{"action.type": ["offsite_conversion"], "fb_pixel": [self.s["pixel_id"]]}]}
        mode = c["kind"] + (" tall" if tall else "") + (" as is" if as_is else "") + (" full" if full else "")
        got, self.mode[mode] = creative.ladder(rows, self.mode.get(mode, 0), lambda form: self.meta.post(self.meta.account + "/ads", {**body, "creative": form}))
        self.state["made"][key] = {"id": got["id"], "country": cc, "sha": c["sha"], "opened": on, **({"ask": "look" if c["unseen"] or c["ordered"] else "open"} if not (on or sale or c["replaces"]) else {})}
        ok.noted(got["id"], {"status": PAUSED}, {"status": body["status"]})
        self.state["wrote"].update(said)
        self.state["refused"].pop(key, None)
        self.row[cc], self.made = 0, self.made + 1
        if tall and not (tall := tall if "asset_customization_rules" in rows[self.mode[mode]].get("asset_feed_spec", {}) else None):        # the form Meta took has the main file only
            self.bad(cc, "tall:" + key, tr("{cc}「{label}」的素材「{id}」：Meta 没收两个尺寸一起的写法，这条广告只用了一个尺寸，9:16 没有用上", cc=cc, label=label, id=c['id']))
        self.did(cc, tr("建了广告「{label}」，素材 {id}，", label=label, id=c['id']) + (gate.opened_by(self.s) if on else tr("暂停着，大促「{name}」开始时自动打开", name=sale['name']) if sale else tr("暂停着等人打开")) + (tr("，尺寸是 Agent 补的，客户还没验收，先看预览再打开") if c["unseen"] else "") + ("" if "asset_feed_spec" in rows[self.mode[mode]] else tr("；Meta 只收了一条文字")) + (tr("；素材自带提醒：") + tr("、").join(c["warnings"]) if c["warnings"] else "") + (tr("；这些版位放不了：") + tr("、").join(missing) if missing else "") + (tr("；没有 {list} 的版本", list=tr('、').join(lacks)) if lacks else "") + (tr("，只投快拍和 Reels") if full else "")
                 + (tr("；组里有别人建的广告，如果用的是同一张图，正式跑时不会建") if c["kind"] == "image" and media.get("hash") == "dry" and self.others(cc, sets[code]["id"]) else ""))
        self.as_made(cc, label, got["id"], {**body, "link": self.link(cc, product)}, (media, tall))
        return True

    def as_made(self, cc, what, i, sent, files=()):
        """Flow 6 (R32): a new ad is read back once and held against what the console's table asks, and against the switch, link and files it was
        sent with (`sent`: {"status", "link"}). What is off is told; nothing is stopped or made again for it."""
        try:
            a = None if i.startswith("dry") else edit.read(self.meta, i)
        except FAILED as e:
            return self.did(cc, tr("新广告「{what}」建好了，但没能读回来核对：{why}", what=what, why=said(e)))
        if not a:
            return
        c = a.get("creative") or {}
        same = {"status": a.get("status") == sent["status"], "link": (standard.leads_to(c) or {""}) == {sent["link"].rstrip("/")}}      # the button may lead elsewhere than the ad
        off = standard.off(self.state, creative.strays(c, ads.URL_TAGS, ("crop", "expand")), itertools.chain(*creative.words(c).values()))
        names = [tr(name) for k, (name, _want) in standard.SETUP.items() if k in off] + [name for k, name in (("status", tr("开着还是暂停")), ("link", tr("链接"))) if not same[k]]
        if names := names + [tr("素材")] * bool({m.get("hash") or m.get("video_id") for m in files if m} - set().union(*creative.shows(c))):
            self.bad("state", "made:" + i, tr("{cc}：新广告「{what}」（{i}）建好了，读回来有几项和标准不一样：{list}。请在 Ads Manager 看一下", cc=cc, what=what, i=i, list=tr('、').join(names)))

    def who(self):
        return {"page_id": self.s["page_id"], **({"instagram_user_id": self.s["instagram_id"]} if self.s.get("instagram_id") else {})}

    def ad_set(self, cc, title, sid):
        return self.meta.post(self.meta.account + "/adsets", ad_set_body(self.s, cc, title, self.live[cc]["campaign"]["id"], sid))["id"]

    def link(self, cc, product):
        path = (self.s["countries"][cc].get("path") or "").strip("/")
        host, _, rest = product["url"].partition("://")[2].partition("/")
        return f"https://{host}/" + (path + "/" if path else "") + rest
