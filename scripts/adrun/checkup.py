"""Before the role takes an account on (flow 1, R48): read the last weeks of the whole account once and have the core list what is wrong,
the worst first (meta_review_account). Nothing is written to Meta and nothing is held back: the client is told, and onboarding goes on."""

from collections import Counter
from datetime import timedelta

from ug_meta_api import insights, listing

from . import money, week
from .words import tr

DAYS, LIVE = 28, "ACTIVE"
STATE = {"ACTIVE": "running", "WITH_ISSUES": "limited", "DISAPPROVED": "disapproved"}
SAID = {"LIMITED_ADS": "{n} 条广告被 Meta 限制或拒登，还花了 {m}，先修这几条：{ids}", "SPEND_WITHOUT_PURCHASE": "{n} 条广告花了 {m}，一单都没有：{ids}",
        "OLD_ADS": "投了很久的老广告还占着大头，{n} 条花了 {m}，新素材分不到钱：{ids}", "SPEND_CONCENTRATED": "钱集中在 {n} 条广告上（{m}），其中一条看腻了整个账户就跟着掉：{ids}",
        "BUDGET_UNSPENT": "在投的 {n} 个预算每天设 {d}，每天只花了 {p}：钱不是瓶颈", "BUDGET_OVERSPENT": "在投的 {n} 个预算每天设 {d}，每天花了 {p}，超出不少"}


def run(meta, day, cur):
    since, until = day - timedelta(days=DAYS), day - timedelta(days=1)
    camps = listing.campaigns(meta)
    rows = insights.ads(meta, {c["id"] for c in camps}, since, until)
    sets, got, of = listing.ad_sets(meta, fields="id,status,daily_budget,campaign_id,promoted_object"), {}, Counter()
    buying = {s["id"] for s in sets if (s.get("promoted_object") or {}).get("custom_event_type") == "PURCHASE"}   # traffic, leads, reach: not judged by orders
    for r in rows:
        of.update({r["campaign"]: r["spend"], r["set"]: r["spend"]})
        if r["set"] in buying:
            got.setdefault(r["ad"], Counter()).update(spend=r["spend"], orders=r["orders"])
    seen = {a["id"]: a for a in meta.all(meta.account + "/ads", fields="id,effective_status,created_time")}
    ads = [{"adId": i, "spend": week.cash(x["spend"], cur), "purchases": x["orders"], "delivery": STATE.get((a := seen.get(i, {})).get("effective_status") or a.get("status"), "other"),
            "firstSpendDate": (a.get("created_time") or since.isoformat())[:10]} for i, x in got.items()]
    on = {c["id"] for c in camps if c.get("status") == LIVE}          # a set left on under a campaign that is off can spend nothing
    live = [c for c in camps if c["id"] in on and int(c.get("daily_budget") or 0)]
    live += [s for s in sets if s.get("status") == LIVE and int(s.get("daily_budget") or 0) and s["campaign_id"] in on - {c["id"] for c in live}]
    v = week.core("meta_review_account", {"ads": ads, "windowDays": DAYS, "asOfDate": day.isoformat(), **({"liveBudgets": [{"dailyBudget": week.cash(int(b["daily_budget"]), cur), "spend": week.cash(of[b["id"]], cur)} for b in live]} if live else {})})
    m = lambda x: money.shown(money.minor(x["amount"], cur), cur)          # noqa: E731
    found = [{"code": f["code"], "severity": f["severity"], "ads": f.get("exampleAdIds", []), "text": tr(SAID[f["code"]], n=f.get("adCount", f.get("budgetCount")), ids=tr("、").join(f.get("exampleAdIds", [])),
                                                                                                                              **{k: m(f[x]) for k, x in (("m", "spend"), ("d", "dailyBudget"), ("p", "spendPerDay")) if x in f})} for f in v["findings"]]
    idle = any(x["reason"] == "NO_SPEND" for x in v["notChecked"])
    return {"findings": found, "not_checked": [x["check"] for x in v["notChecked"]], "text": "\n".join([f["text"] for f in found] + [tr("近 {DAYS} 天广告没花钱，看不了广告本身", DAYS=DAYS) if idle else ""]).strip() or tr("近 {DAYS} 天没看到要修的", DAYS=DAYS)}
