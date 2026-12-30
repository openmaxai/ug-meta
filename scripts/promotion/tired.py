"""Creatives people are tired of (flow 3 C9, flow 16 A4). Read in the morning, judged by the core, shown to the client; no ad is stopped for it."""

from datetime import timedelta

from adrun import ads, week
from adrun.words import tr
from ug_meta_api import insights

from . import dates

WEEKS = 26


def read(meta, state, s, day):
    """The ads that run now and whose best week is well behind them: [{"ad", "name", "country", "best", "now", "times"}]."""
    out, first = [], day - timedelta(days=7 * WEEKS)
    for cc in s["countries"]:
        if not (camp := (state["campaigns"].get(cc) or {}).get("id")) or cc in s["stopped"]:
            continue
        on = {a["id"]: a["name"] for a in meta.all(camp + "/ads", fields="id,name,effective_status") if a.get("effective_status", ads.ACTIVE) == ads.ACTIVE}
        weeks = insights.ad_weeks(meta, {camp}, first, day - timedelta(days=1))
        if not (rows := [{"adId": i, "weeks": [{"startDate": x["start"], "impressions": x["impressions"], "linkClicks": x["link_clicks"], "frequency": float(x["frequency"])} for x in weeks[i]]} for i in on if i in weeks]):
            continue
        got = week.core("meta_select_tired_ads", {"ads": rows, "saleDates": dates(state, s, cc, day)})
        out += [{"ad": x["adId"], "name": on[x["adId"]], "country": cc, "best": x["clickRateBest"], "now": x["clickRateNow"], "times": x["frequencyNow"]} for x in got["tiredAds"]]
    return out


def blocks(b):
    """For the console's page of creatives, from a board.Board. Nothing when none is tired."""
    if "tired" not in b.data:
        return []
    if b.data["tired"] is None:
        return [{"type": "note", "text": tr("哪些素材看腻了，这次没有读到，明早再读。")}]
    if not (rows := b.data["tired"]):
        return []
    return [{"type": "lead", "text": tr("**{n} 条在投的广告看腻了**：点的人比最好的那周明显少，同一个人看到的次数也多了。该换新素材了；程序不会因为这个停它们。", n=len(rows))},
            {"type": "table", "title": tr("看腻了的广告"), "head": [tr("广告"), tr("国家"), tr("最好那周，每 100 次展示点几下"), tr("最近一周"), tr("最近一周每人看到几次")],
             "rows": [[x["name"].split(" | ")[0].removeprefix(x["country"] + " ")[:60], x["country"], f"{100 * x['best']:.2f}", f"{100 * x['now']:.2f}", f"{x['times']:.1f}"] for x in rows]}]
