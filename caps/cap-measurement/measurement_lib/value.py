"""The rules of customer value, with no file or database access. Every number is per customer and carries its 95% interval; a
number resting on fewer events than `value_min_events` is `thin`.

  repurchase    per market and horizon H: of the new customers whose first order is at least H days old (`eligible`), the share
                who ordered again within H days (Wilson interval). Only first-order months in the lookback count.
  gap           the median days from a first order to the second, from first-order months at least a year old (younger months
                only show the quick returns); weeks are read at their middle day.
  value         what a new customer brings within H days, first order included: the mean over eligible customers, its interval
                from the sum of squares (none without spread, never a zero-width interval). On margin (1 less the goods share of
                the costed lines, less the client's confirmed variable cost share) when the costed lines carry at least
                `cost_coverage_min` of the revenue, otherwise on revenue, which is an upper bound and never a payback line.
  payback line  for 30, 90 and 180 days and `payback_days_main`: the new-customer cost at which the customer pays back.

Ported from measurement-skill-pack@8a69fb0:scripts/_lib/value.py.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta

Z = 1.959963984540054
ALL = "all"
PAYBACK_DAYS = (30, 90, 180)
FIELDS = ("eligible", "repeat", "third", "revenue", "revenue_sq", "revenue_costed", "cost")


def wilson(k: float, n: float) -> tuple[float, float] | None:
    if not n or k < 0 or k > n:
        return None
    p, d = k / n, 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def _r(x, nd=4):
    return None if x is None else round(x, nd)


def months_back(to: date, months: int) -> str:
    y, m = to.year, to.month - months
    while m <= 0:
        y, m = y - 1, m + 12
    return f"{y:04d}-{m:02d}"


def markets(cohorts: list[dict]) -> list[str]:
    """Every market, the most customers first, then `all`."""
    size: dict[str, int] = defaultdict(int)
    for c in cohorts:
        size[c["market"]] += c["customers"]
    return sorted(size, key=lambda m: (-size[m], m)) + [ALL]


def _one(cohorts: list[dict], gaps: dict[int, int], *, k: dict, variable_cost_share: float | None) -> dict:
    floor, main = k["value_min_events"], k["payback_days_main"]
    by_h: dict[int, dict] = defaultdict(lambda: dict.fromkeys(FIELDS, 0.0))
    for c in cohorts:
        for days, x in c["horizons"].items():
            for f in FIELDS:
                by_h[int(days)][f] += x[f]
    rep, val = [], []
    for h in sorted(by_h):
        x = by_h[h]
        n, rp = int(x["eligible"]), int(x["repeat"])
        ci = wilson(rp, n)
        rep.append({"days": h, "eligible": n, "repeat": rp, "share": _r(rp / n) if n else None,
                    "low": _r(ci[0]) if ci else None, "high": _r(ci[1]) if ci else None, "thin": rp < floor})
        if not n:
            val.append({"days": h, "state": "not_old_enough", "eligible": 0, "thin": True})
            continue
        mean = x["revenue"] / n
        var = max(0.0, (x["revenue_sq"] - n * mean * mean) / (n - 1)) if n > 1 else 0.0
        se = math.sqrt(var / n)
        spread = n > 1 and var > 0      # no spread (one customer, or all the same): a zero-width interval would read as certain
        coverage = x["revenue_costed"] / x["revenue"] if x["revenue"] > 0 else 0.0
        goods = x["cost"] / x["revenue_costed"] if x["revenue_costed"] > 0 else None
        margin = goods is not None and coverage >= k["cost_coverage_min"]
        rate = (1 - goods - (variable_cost_share or 0.0)) if margin else 1.0
        low, high = sorted((max(0.0, mean - Z * se) * rate, (mean + Z * se) * rate))   # a negative margin flips the two ends
        val.append({"days": h, "state": "read", "eligible": n, "basis": "margin" if margin else "revenue",
                    "value": _r(mean * rate, 2), "low": _r(low, 2) if spread else None, "high": _r(high, 2) if spread else None,
                    "revenue_per_customer": _r(mean, 2), "margin_rate": _r(rate) if margin else None, "goods_share": _r(goods),
                    "cost_coverage": _r(coverage), "variable_cost_share": variable_cost_share if margin else None,
                    "thin": rp < floor or n < floor,
                    "interval": "ok" if spread else "none_no_spread"})
    total, gap, run = sum(gaps.values()), None, 0
    for w in sorted(gaps):
        run += gaps[w]
        if total and run * 2 >= total:
            gap = 7 * w + 3
            break
    line = [{"days": v["days"], "state": v["state"], "value": v.get("value"), "low": v.get("low"), "high": v.get("high"),
             "basis": v.get("basis"), "is_line": v.get("basis") == "margin", "thin": v["thin"], "interval": v.get("interval"),
             "main": v["days"] == main}
            for v in val if v["days"] in {*PAYBACK_DAYS, main}]
    return {"repurchase": rep, "gap": {"median_days": gap, "customers": total, "thin": total < floor}, "value": val,
            "payback_line": line}


def value(cohorts: list[dict], to: date, *, k: dict, variable_cost_share: float | None) -> dict:
    """{markets [{market, repurchase, gap, value, payback_line}], since_month} from the cohort rows of a shop.cohorts/1;
    `k` the thresholds in force."""
    since = months_back(to, k["value_lookback_months"])
    year_old = (to - timedelta(days=364)).isoformat()[:7]     # a month counts when its last day is a year before `to`
    recent = [c for c in cohorts if c["month"] >= since]      # a market with no first order in the lookback is not listed
    out = []
    for mk in markets(recent) if recent else []:
        mine = [c for c in recent if mk == ALL or c["market"] == mk]
        gaps: dict[int, int] = defaultdict(int)
        for c in mine:
            if c["month"] < year_old:
                for week, n in enumerate(c["second_weeks"]):
                    if n:
                        gaps[week] += n
        out.append({"market": mk, **_one(mine, gaps, k=k, variable_cost_share=variable_cost_share)})
    return {"markets": out, "since_month": since}


def notes(found: list[dict], *, min_events: int, variable_cost_share: float | None) -> list[tuple[str, str, dict]]:
    """(code, sentence, params) of what a reader should know about the figures."""
    out = []
    if variable_cost_share is None:
        out.append(("value_goods_cost_only", "the margin takes off the goods cost only: shipping, payment fees and returns wait "
                    "for the client's confirmed share (variable_cost_share)", {"state": "none"}))
    for m in found:
        main = next((x for x in m["payback_line"] if x["main"]), None)
        if main is None or main["state"] != "read":
            continue
        if not main["is_line"]:
            out.append(("value_revenue_basis", f"{m['market']}: the goods cost is known for too little of the revenue, so the "
                        "value is on revenue, an upper bound and not a payback line", {"market": m["market"]}))
        if main["thin"]:
            out.append(("value_thin", f"{m['market']}: the {main['days']}-day line rests on fewer than {min_events} returning "
                        "customers; read its interval, not its middle",
                        {"market": m["market"], "days": main["days"], "floor": min_events}))
    return out
