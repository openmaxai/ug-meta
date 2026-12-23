"""Money: whole minor units only. The month's cap, the day's amount, what an ad spent and what it brought."""

import calendar
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from ug_meta_api.insights import WHOLE

from . import Refusal

SUMS = ("spend", "orders", "sales", "cart", "checkout")          # what is added up of an ad, in this order


def amount(text, currency):
    """An amount a person wrote: 5000, 5,000 or 5000.50. "5.000" is refused: it may mean five or five thousand."""
    if not re.fullmatch(r"(\d+|\d{1,3}(,\d{3})+)(\.\d{1,2})?", str(text).strip()):
        raise Refusal("bad_amount", f"看不懂金额「{text}」，写成 5000 或 5,000.50", "openmax-meta status")
    if currency in WHOLE and "." in str(text):
        raise Refusal("bad_amount", f"{currency} 没有小数，「{text}」请写成整数", "openmax-meta status")
    return minor(text, currency)


def minor(amount, currency):
    """An amount as written ("1,200.50", 1200) in the currency's smallest unit. Refuses what is no amount."""
    try:
        d = Decimal(str(amount).replace(",", "").strip())
        if not d.is_finite() or d < 0:
            raise InvalidOperation
    except InvalidOperation:
        raise Refusal("bad_amount", f"「{amount}」不是一个金额", "换成数字再来一次，例如 3000") from None
    return int((d * (1 if currency in WHOLE else 100)).to_integral_value(ROUND_HALF_UP))


def shown(n, currency):
    return f"{currency} {n:,}" if currency in WHOLE else f"{currency} {n // 100:,}.{n % 100:02d}"


def plain(n, currency):
    """The amount as the contract files write it."""
    return None if n is None else format((Decimal(n) / (1 if currency in WHOLE else 100)).normalize(), "f")


def daily(monthly, day):
    """An even day of the month: so much every day is never more than the month's in all."""
    return monthly // calendar.monthrange(day.year, day.month)[1]


def target(settings):
    """What 1 spent should bring back: the line a country's money goes up and down by. Never under `stop_roas`, the line an ad is stopped at."""
    return Decimal(settings.get("target_roas") or max("2", settings.get("stop_roas") or "2", key=Decimal))


def ratio(sales, spend):
    return str((Decimal(sales) / spend).quantize(Decimal("0.01"))) if spend else "—"


def total(rows):
    return {k: sum(r[k] for r in rows) for k in SUMS}


def order_value(past, country, few=20):
    """What one order brings on average, in minor units: the country's own when it has enough orders, else the whole account's. None: too few."""
    for days in (past.get(country, {}).values(), [r for d in past.values() for r in d.values()]):
        if (n := sum(r["orders"] for r in days)) >= few:
            return sum(r["sales"] for r in days) // n
    return None
