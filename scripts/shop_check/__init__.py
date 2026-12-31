"""Meta's purchases against the shop's own orders (flow 3, R61). Once a morning the capability `measurement` holds the purchases of a week
against the shop's orders: this package hands over Meta's number and reads what it said. A wide gap is told on the console, and while Meta
reports too many the morning check (review.py) raises no country. Whether Meta's count can be believed by itself is tracking.py. Nothing is
written to Meta."""

import json
from datetime import timedelta

from adrun.store import put
from adrun.words import tr
from ug_meta_api import insights
from ug_meta_api.graph import MetaError

from . import capability

ASKED, CHECK = "tracking.purchases/1", "tracking.orders_check/1"
WEEK, CLICKED, OURS = 7, "7d_click", [{"tag": "utm_source", "values": ["facebook", "instagram"]}, {"tag": "utm_medium", "values": ["paid"]}]     # days held against the shop's orders; the sales Meta is asked for; the marks of its ads' links (ads.URL_TAGS): a link of the client's own page is no ad


def compare(r):
    """The purchases Meta reports for the whole account against the shop's orders, for the week that ended the day before yesterday: Meta may
    still lack some of yesterday's. `measurement` counts the orders and judges (R61). Kept in the state once a day. Returns what to say when
    the two were not compared, else None."""
    t, today = r.state.setdefault("tracking", {"quality": {}}), r.day.isoformat()
    if (t.get("shop") or {}).get("day") == today:
        return None
    try:
        asked = _purchases(r, (r.day - timedelta(days=WEEK + 1)).isoformat(), (r.day - timedelta(days=2)).isoformat())
    except MetaError:
        return tr("Meta 的购买数没有读到，今天没有拿它和店铺订单对")
    try:
        out = capability.run(r.hub, capability.MEASUREMENT, "export", CHECK, "--inputs", asked, "--hub", r.hub)
        x = _document(out["files"][0]["path"])
        kept = None if x["state"] == "not_compared" else {"day": today, "from": x["from"], "to": x["to"], "state": x["state"], "reported": x["reported"], "orders": x["online"] + x["unplaced"], "tagged": x["tagged"], "unsure": x["unplaced"]}
    except (OSError, ValueError, KeyError, IndexError, TypeError):          # it said ok, and what it made cannot be read
        return tr("效果衡量能力交来的结论读不懂，今天没有拿 Meta 的购买数和店铺订单对")
    except capability.Refused as e:
        if e.code == "core_unavailable" and (e.params.get("reason") == "config" or e.params.get("detail") in ("HTTP_401", "HTTP_403")):      # stays so until somebody sets it up
            return tr("效果衡量能力的钥匙没有配好，要请运维配上，今天没有拿 Meta 的购买数和店铺订单对")
        return {"not_installed": tr("这台主机没有装效果衡量能力，今天没有拿 Meta 的购买数和店铺订单对"),
                "core_unavailable": tr("判断服务没有答，今天没有拿 Meta 的购买数和店铺订单对")}.get(e.code) or tr("效果衡量能力没有给出结论（{code}），今天没有拿 Meta 的购买数和店铺订单对", code=e.code)
    if not kept:                                    # not kept: asked again when the report runs again today
        return tr("没有读到店铺的订单，今天没有拿 Meta 的购买数和它对") if x.get("reason") == "orders_missing" else tr("店铺的订单没有盖住要对的 7 天，今天没有拿 Meta 的购买数和它对")
    t["shop"] = kept
    return None


def _purchases(r, since, until):
    """The file of what Meta reports (tracking.purchases/1). One handed over today for the same days is used again; another of a day goes beside the first."""
    top, day, n = r.hub / "exchange" / "tracking.purchases" / "1", f"{r.now.astimezone():%Y-%m-%d}", 1
    while (to := top / ("meta" if n == 1 else f"meta-r{n:02d}") / f"{day}.json").exists():
        if ((had := _document(to))["from"], had["to"]) == (since, until):
            return to
        n += 1
    rows = r.meta.all(r.meta.account + "/insights", time_range={"since": since, "until": until}, level="account", fields="actions",
                      action_attribution_windows=[CLICKED], action_report_time="conversion")       # on the day of the order, not of the click
    put(to, f"# {ASKED}\n" + json.dumps({"contract": ASKED, "producer": "meta", "produced_at": r.now.isoformat(timespec="seconds"), "platform": "meta", "zone": r.s["zone"], "window": CLICKED, "from": since, "to": until,
        "purchases": sum(int(insights.events(x.get("actions"), CLICKED).get("purchase", 0)) for x in rows), "link_tags": OURS}) + "\n")
    return to


def _document(path):
    with open(path, encoding="utf-8") as f:
        return json.loads(f.read().split("\n", 1)[1])


def gap(state, day):
    """This morning's comparison when Meta's number and the shop's are far apart, else None."""
    x = (state.get("tracking") or {}).get("shop") or {}
    return x if x.get("day") == day.isoformat() and x["state"] in ("over_reported", "under_reported") else None


def question(state, day):
    """What the console asks the client about it, under "for you to decide": one question, or none."""
    if not (x := gap(state, day)):
        return []
    over = x["state"] == "over_reported"
    return [{"tag": tr("查追踪"), "title": tr("Meta 报的单比店里的多，先查一下？") if over else tr("Meta 报的单比广告带来的少，先查一下？"),
             "why": tr("{since} 到 {until}，Meta 报了 {n} 单，", since=x["from"][5:], until=x["to"][5:], n=x["reported"])
             + (tr("店里网店一共才 {n} 单。多半是同一单记了两次。", n=x["orders"]) if over else tr("店里带着 Meta 广告链接标记的就有 {n} 单。多半是有的单没有传回 Meta。", n=x["tagged"]))
             + (tr("店里的单有 {n} 单分不清是不是在网店下的，都算进去了。", n=x["unsure"]) if over and x["unsure"] else ""),
             "do": tr("请看店里装了几个往 Meta 回传订单的应用，只留一个") if over else tr("请在店铺的 Meta 渠道里把数据共享设成最大，再下一个测试单，告诉 Agent 去查 Meta 收没收到")}]
