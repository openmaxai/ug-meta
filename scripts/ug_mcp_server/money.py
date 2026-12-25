"""Money (docs/design.md 4.4.2): an amount in a currency's major unit plus its ISO 4217 code, turned into an integer of the minor unit
exactly, from the number's decimal text, never through binary floating point.

    to_minor(0.29, "CNY")   -> 29         Decimal(repr(0.29)) * 10**2; int(0.29 * 100) would give 28
    from_minor(115, "CNY")  -> 1.15
    check({"amount": 5.1, "currency": "CNY"}) -> []      the three checks of 4.4.2 (1)-(3), as public messages

A price or the amount of one call may be finer than the currency's minor unit (speech is priced by the character): a MoneyPrecise,
at most six decimals, turned into an integer of 10**-6 of the major unit.

    to_micros(0.0014, "CNY")  -> 1400
    check_precise({"amount": 0.0014, "currency": "CNY"}) -> []

The rules (4.4.2):
  (1) the number's decimal text: Decimal(repr(x)) for a float, Decimal(x) for an int (a bool is not a number); the decimals are
      checked on that value: d * 10**minor must be a whole number (5.10 and 100.0 pass);
  (2) the minor-unit integer is below 10**15 (so the shortest float text is the number written, and it is below 2**53 - 1);
  (3) the currency is in the pinned ISO 4217 table below; a code the table lacks, or whose minor unit is N.A. (XAU, XDR, XXX), is
      refused. A JSON number past 17 significant digits is already rounded when it is parsed into a float; that rounded value is the
      one checked (0.2900000000000000001 is 0.29).

This is the one piece of this repository's code a module may import (M1, 4.4.2 (6)): the gateway and the registry only validate,
the arithmetic (sums, comparisons, ceil of price x time) happens in the module, on the integers this gives. Standard library only.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from decimal import Decimal, InvalidOperation

PRECISE_DECIMALS = 6  # a MoneyPrecise has at most this many, whatever the currency (4.4.2 (7)); no currency's minor unit is finer
LIMIT = 10**15  # the minor-unit integer of any amount is below this (4.4.2 (2)); Money.amount's schema maximum is LIMIT - 1

# ISO 4217 List One as published by its maintenance agency (SIX), with each code's minor unit; None = "N.A." (no minor unit: refused).
# Pinned: upgrading it is a reviewed change of this table and of PUBLISHED (docs/design.md chapter 17).
PUBLISHED = "2026-09-17"
MINOR_UNITS: dict[str, int | None] = {
    "AED": 2,
    "AFN": 2,
    "ALL": 2,
    "AMD": 2,
    "AOA": 2,
    "ARS": 2,
    "AUD": 2,
    "AWG": 2,
    "AZN": 2,
    "BAM": 2,
    "BBD": 2,
    "BDT": 2,
    "BHD": 3,
    "BIF": 0,
    "BMD": 2,
    "BND": 2,
    "BOB": 2,
    "BOV": 2,
    "BRL": 2,
    "BSD": 2,
    "BTN": 2,
    "BWP": 2,
    "BYN": 2,
    "BZD": 2,
    "CAD": 2,
    "CDF": 2,
    "CHE": 2,
    "CHF": 2,
    "CHW": 2,
    "CLF": 4,
    "CLP": 0,
    "CNY": 2,
    "COP": 2,
    "COU": 2,
    "CRC": 2,
    "CUP": 2,
    "CVE": 2,
    "CZK": 2,
    "DJF": 0,
    "DKK": 2,
    "DOP": 2,
    "DZD": 2,
    "EGP": 2,
    "ERN": 2,
    "ETB": 2,
    "EUR": 2,
    "FJD": 2,
    "FKP": 2,
    "GBP": 2,
    "GEL": 2,
    "GHS": 2,
    "GIP": 2,
    "GMD": 2,
    "GNF": 0,
    "GTQ": 2,
    "GYD": 2,
    "HKD": 2,
    "HNL": 2,
    "HTG": 2,
    "HUF": 2,
    "IDR": 2,
    "ILS": 2,
    "INR": 2,
    "IQD": 3,
    "IRR": 2,
    "ISK": 0,
    "JMD": 2,
    "JOD": 3,
    "JPY": 0,
    "KES": 2,
    "KGS": 2,
    "KHR": 2,
    "KMF": 0,
    "KPW": 2,
    "KRW": 0,
    "KWD": 3,
    "KYD": 2,
    "KZT": 2,
    "LAK": 2,
    "LBP": 2,
    "LKR": 2,
    "LRD": 2,
    "LSL": 2,
    "LYD": 3,
    "MAD": 2,
    "MDL": 2,
    "MGA": 2,
    "MKD": 2,
    "MMK": 2,
    "MNT": 2,
    "MOP": 2,
    "MRU": 2,
    "MUR": 2,
    "MVR": 2,
    "MWK": 2,
    "MXN": 2,
    "MXV": 2,
    "MYR": 2,
    "MZN": 2,
    "NAD": 2,
    "NGN": 2,
    "NIO": 2,
    "NOK": 2,
    "NPR": 2,
    "NZD": 2,
    "OMR": 3,
    "PAB": 2,
    "PEN": 2,
    "PGK": 2,
    "PHP": 2,
    "PKR": 2,
    "PLN": 2,
    "PYG": 0,
    "QAR": 2,
    "RON": 2,
    "RSD": 2,
    "RUB": 2,
    "RWF": 0,
    "SAR": 2,
    "SBD": 2,
    "SCR": 2,
    "SDG": 2,
    "SEK": 2,
    "SGD": 2,
    "SHP": 2,
    "SLE": 2,
    "SOS": 2,
    "SRD": 2,
    "SSP": 2,
    "STN": 2,
    "SVC": 2,
    "SYP": 2,
    "SZL": 2,
    "THB": 2,
    "TJS": 2,
    "TMT": 2,
    "TND": 3,
    "TOP": 2,
    "TRY": 2,
    "TTD": 2,
    "TWD": 2,
    "TZS": 2,
    "UAH": 2,
    "UGX": 0,
    "USD": 2,
    "USN": 2,
    "UYI": 0,
    "UYU": 2,
    "UYW": 4,
    "UZS": 2,
    "VED": 2,
    "VES": 2,
    "VND": 0,
    "VUV": 0,
    "WST": 2,
    "XAD": 2,
    "XAF": 0,
    "XAG": None,
    "XAU": None,
    "XBA": None,
    "XBB": None,
    "XBC": None,
    "XBD": None,
    "XCD": 2,
    "XCG": 2,
    "XDR": None,
    "XOF": 0,
    "XPD": None,
    "XPF": 0,
    "XPT": None,
    "XSU": None,
    "XTS": None,
    "XUA": None,
    "XXX": None,
    "YER": 2,
    "ZAR": 2,
    "ZMW": 2,
    "ZWG": 2,
}


class InvalidInput(ValueError):
    """Raised by a module for an input the schema cannot refuse (a cross-field check, 5.2 E3): the entry and the server answer
    INVALID_INPUT (bad_args / INVALID_INPUT) in both modes. str(e) is a public message: what to change, no internals."""


class MoneyError(InvalidInput):
    """An amount that fails 4.4.2 (1)-(3); an InvalidInput, so a module that converts a contract's amount answers INVALID_INPUT."""


def minor_unit(currency: object) -> int:
    """The currency's minor unit (decimals) from the pinned table; MoneyError for a code the table lacks or marks N.A."""
    if not isinstance(currency, str) or currency not in MINOR_UNITS:
        raise MoneyError(f"currency {currency!r} is not an ISO 4217 code this service accepts")
    unit = MINOR_UNITS[currency]
    if unit is None:
        raise MoneyError(f"currency {currency!r} has no minor unit and is not accepted for money")
    return unit


def decimal_of(amount: object) -> Decimal:
    """The amount's decimal text as a Decimal (rule (1)); MoneyError for a non-number, a bool, NaN or an infinity."""
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        raise MoneyError("amount is not a number")
    if isinstance(amount, float) and not math.isfinite(amount):
        raise MoneyError("amount is not a finite number")
    try:
        return Decimal(amount) if isinstance(amount, int) else Decimal(repr(amount))
    except InvalidOperation:  # pragma: no cover - repr of a finite float always parses
        raise MoneyError("amount is not a number") from None


def to_minor(amount: object, currency: object) -> int:
    """The amount as an integer of the currency's minor unit; MoneyError when it breaks 4.4.2 (1)-(3) or is negative."""
    unit = minor_unit(currency)
    d = decimal_of(amount)
    if d < 0:
        raise MoneyError("amount is negative")
    scaled = d.scaleb(unit)
    if scaled != scaled.to_integral_value():
        raise MoneyError(f"amount has more decimal places than {currency} allows ({unit})")
    minor = int(scaled)
    if minor >= LIMIT:
        raise MoneyError(f"amount is too large for {currency}")
    return minor


def to_micros(amount: object, currency: object) -> int:
    """The amount as an integer of 10**-6 of the major unit (4.4.2 (7)); MoneyError when it is negative, has more than six decimals, or
    is too large: every amount Money takes is taken, and a finer one while the integer is below 10**15."""
    unit = minor_unit(currency)
    d = decimal_of(amount)
    if d < 0:
        raise MoneyError("amount is negative")
    scaled = d.scaleb(PRECISE_DECIMALS)
    if scaled != scaled.to_integral_value():
        raise MoneyError(f"amount has more than {PRECISE_DECIMALS} decimal places")
    minor = d.scaleb(unit)
    if (minor if minor == minor.to_integral_value() else scaled) >= LIMIT:
        raise MoneyError(f"amount is too large for {currency}")
    return int(scaled)


def from_minor(minor: int, currency: str) -> int | float:
    """The major-unit amount of a minor-unit integer, for a result (an int for a currency with no decimals)."""
    if isinstance(minor, bool) or not isinstance(minor, int) or minor < 0 or minor >= LIMIT:
        raise MoneyError("amount is out of range")
    unit = minor_unit(currency)
    return minor if unit == 0 else float(Decimal(minor).scaleb(-unit))


def check(value: object) -> list[str]:
    """The 4.4.2 (1)-(3) problems of one Money object {amount, currency}, as public messages ([] when it is fine)."""
    return _problems(value, to_minor)


def check_precise(value: object) -> list[str]:
    """The same for one MoneyPrecise object (4.4.2 (7))."""
    return _problems(value, to_micros)


def _problems(value: object, convert: Callable[[object, object], int]) -> list[str]:
    if not isinstance(value, dict) or "amount" not in value or "currency" not in value:
        return ["is not an amount of money {amount, currency}"]
    try:
        convert(value["amount"], value["currency"])
    except MoneyError as e:
        return [str(e)]
    return []


def ceil_div(numerator: int, denominator: int) -> int:
    """ceil(numerator / denominator) on integers (4.4.2 (5): computed amounts round up), no float on the way."""
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    return -((-numerator) // denominator)
