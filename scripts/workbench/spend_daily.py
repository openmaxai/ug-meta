"""Read and reconcile closed days for the workbench's account spend snapshots."""

from calendar import monthrange
from datetime import timedelta

from adrun.words import tr
from ug_meta_api import insights

CLICK = "1d_click"
METRICS = ("spend", "purchases", "purchase_value")
# ISO 4217 uses two decimal places for these currencies. The Meta reader uses whole units.
RESCALE = {"COP", "CRC", "HUF", "IDR", "TWD"}
# Shop order amounts enter the console in cents for these zero-decimal ISO 4217 currencies.
SHOP_ZERO_DECIMALS = {"BIF", "DJF", "GNF", "KMF", "RWF", "UGX", "VUV", "XAF", "XOF", "XPF"}
THREE_DECIMALS = {"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"}


def read(meta, currency, zone, now):
    """Return ({month: days}, {month: reason}). A failed query propagates before any snapshot is returned."""
    today = now.astimezone(zone).date()
    this_month = today.replace(day=1)
    last_month_end = this_month - timedelta(days=1)
    yesterday = today - timedelta(days=1)
    spans = [(last_month_end.replace(day=1), last_month_end)]
    if today.day > 1:
        spans.append((this_month, yesterday))
    if currency in THREE_DECIMALS:
        reason = tr("{currency} 需要三位小数，Meta 取数只保留两位", currency=currency)
        return {}, {f"{start:%Y-%m}": reason for start, _ in spans}

    since = spans[0][0]
    factor = 100 if currency in RESCALE else 1
    for _ in range(2):
        daily = insights.counted(meta, "account", since, yesterday, currency, [CLICK], each="day")
        family = daily[0]["family"] if daily else None
        monthly = insights.counted(meta, "account", since, yesterday, currency, [CLICK], each="month", family=family)
        good, skipped = _reconcile(spans, daily, monthly, factor)
        if not skipped:
            break
    return good, skipped


def _metrics(row):
    returns = row["by"][CLICK]
    return {"spend": row["spend"], "purchases": returns["orders"], "purchase_value": returns["sales"]}


def _reconcile(spans, daily, monthly, factor):
    by_month = {row["start"]: row for row in monthly}
    good, skipped = {}, {}
    for first, last in spans:
        month = f"{first:%Y-%m}"
        start, end = first.isoformat(), last.isoformat()
        total = by_month.get(start)
        if total is None or total["until"] != end:
            skipped[month] = tr("Meta 没有给这个月所查日期的账户合计")
            continue

        by_date = {row["start"]: _metrics(row) for row in daily if row["start"].startswith(month)}

        totals = _metrics(total)
        tolerance = monthrange(first.year, first.month)[1]
        differences = []
        for metric in METRICS:
            delta = (totals[metric] or 0) - sum(row[metric] or 0 for row in by_date.values())
            if abs(delta) > (0 if metric == "purchases" else tolerance):
                differences.append(f"{metric}={delta}")
        if differences:
            skipped[month] = tr("Meta 的每日合计和月合计不一致（月合计减每日合计） {diff}", diff=", ".join(differences))
            continue

        reported = {metric for metric in METRICS
                    if totals[metric] is not None or any(row[metric] is not None for row in by_date.values())}
        zeros = dict.fromkeys(METRICS)
        zeros.update(dict.fromkeys(reported, 0))
        days = []
        for offset in range((last - first).days + 1):
            day = (first + timedelta(days=offset)).isoformat()
            amounts = by_date.get(day, zeros).copy()
            for metric in ("spend", "purchase_value"):
                if amounts[metric] is not None:
                    amounts[metric] *= factor
            days.append({"date": day, **amounts})
        good[month] = days
    return good, skipped
