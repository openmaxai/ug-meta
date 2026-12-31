"""Money for approval cards. The report rows use Meta's minor units."""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from ug_meta_api.insights import WHOLE

# ISO 4217 currencies with precision other than the usual two decimal places.
ISO_WHOLE = frozenset("BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF".split())
ISO_THREE = frozenset("BHD IQD JOD KWD LYD OMR TND".split())
ISO_FOUR = frozenset(("CLF", "UYW"))


def iso_minor(amount, currency):
    """Convert Meta units to the units the approval contract expects."""
    precision = 0 if currency in ISO_WHOLE else 3 if currency in ISO_THREE else 4 if currency in ISO_FOUR else 2
    meta_precision = 0 if currency in WHOLE else 2
    return int(Decimal(amount).scaleb(precision - meta_precision).to_integral_value(rounding=ROUND_HALF_UP))


def keep(state, rows, day, account, currency):
    """Keep the last seven complete account days from the successful morning read."""
    first = (day - timedelta(days=7)).isoformat()
    last = (day - timedelta(days=1)).isoformat()
    state["approval_spend"] = {
        "through": last, "account": account, "currency": currency,
        "rows": [[r["day"], r["ad"], r["set"], r["spend"]] for r in rows if first <= r["day"] <= last],
    }


def seven_days(cache, day, account, currency, *, ad=None, adset=None):
    """Read a covered seven-day total. A missing day leaves the total unknown."""
    if ad is None and adset is None:
        return None
    expected = {(day - timedelta(days=n)).isoformat() for n in range(1, 8)}
    if (cache.get("through"), cache.get("account"), cache.get("currency")) != (max(expected), account, currency):
        return None
    totals = {}
    for stamp, ad_id, set_id, spent in cache["rows"]:
        if stamp in expected and (ad_id == ad if ad is not None else set_id == adset):
            totals[stamp] = totals.get(stamp, 0) + spent
    return sum(totals.values()) if totals.keys() == expected else None


def stopping_cost(spend):
    return -int((Decimal(spend) / 7).to_integral_value(rounding=ROUND_HALF_UP))
