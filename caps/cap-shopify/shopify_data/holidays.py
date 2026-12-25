"""The public days most markets share, as candidates a person keeps or strikes: a candidate is a proposal, never a fact that the
client runs a sale on it. A date is `fixed`, computed by a `rule`, or read from a short `table` (moves with the moon); a year
outside a table gives no candidate, never a guess. A name is the same every year, so a strike by name stays.

Ported from skill-pack-playbook@3b521aba:kit/event_catalogue.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

ALL = "*"
LUNAR_NEW_YEAR = {2026: date(2026, 2, 17), 2027: date(2027, 2, 6), 2028: date(2028, 1, 26), 2029: date(2029, 2, 13), 2030: date(2030, 2, 3)}
HARI_RAYA_PUASA = {2026: date(2026, 3, 21), 2027: date(2027, 3, 10)}       # Singapore's published public holidays
HARI_RAYA_HAJI = {2026: date(2026, 5, 27), 2027: date(2027, 5, 17)}
DEEPAVALI = {2026: date(2026, 11, 8), 2027: date(2027, 10, 28)}
MON, THU, SUN = 0, 3, 6
SEA = "ID MY PH SG TH VN TW"
RUN_UP = 28                      # the days before a feast that its season starts


@dataclass(frozen=True)
class Candidate:
    day: date
    end: date
    name: str
    kind: str                    # holiday | gifting | sale | season
    basis: str                   # fixed | rule | table


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def easter(year: int) -> date:
    """Easter Sunday by the Gregorian computus."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    el = (32 + 2 * e + 2 * i - h - k) % 7
    month, day = divmod(h + el - 7 * ((a + 11 * h + 22 * el) // 451) + 114, 31)
    return date(year, month, day + 1)


def _black_friday(y: int) -> date:
    return nth_weekday(y, 11, THU, 4) + timedelta(days=1)


def _on(month: int, day: int):
    return lambda y: date(y, month, day)


EVENTS = [          # (name, kind, basis, markets, the day in a year or None)
    ("new_year", "holiday", "fixed", ALL, _on(1, 1)),
    ("lunar_new_year", "holiday", "table", "CN TW HK SG MY VN KR", LUNAR_NEW_YEAR.get),
    ("hari_raya_puasa", "holiday", "table", "SG", HARI_RAYA_PUASA.get),
    ("valentines_day", "gifting", "fixed", ALL, _on(2, 14)),
    ("womens_day", "gifting", "fixed", "CN TW", _on(3, 8)),
    ("white_day", "gifting", "fixed", "JP KR TW", _on(3, 14)),
    ("easter", "holiday", "rule", "US CA GB AU NZ DE FR IT ES", easter),
    ("mothering_sunday", "gifting", "rule", "GB IE", lambda y: easter(y) - timedelta(days=21)),
    ("hari_raya_haji", "holiday", "table", "SG", HARI_RAYA_HAJI.get),
    ("mothers_day", "gifting", "rule", "US CA AU NZ JP CN TW HK IN DE SG", lambda y: nth_weekday(y, 5, SUN, 2)),
    ("fathers_day", "gifting", "rule", "US CA GB IN", lambda y: nth_weekday(y, 6, SUN, 3)),
    ("fathers_day", "gifting", "rule", "AU NZ", lambda y: nth_weekday(y, 9, SUN, 1)),
    ("six_eighteen", "sale", "fixed", "CN", _on(6, 18)),
    ("singapore_national_day", "holiday", "fixed", "SG", _on(8, 9)),
    ("thanksgiving", "holiday", "rule", "US", lambda y: nth_weekday(y, 11, THU, 4)),
    ("thanksgiving", "holiday", "rule", "CA", lambda y: nth_weekday(y, 10, MON, 2)),
    ("singles_day", "sale", "fixed", "CN TW HK SG MY", _on(11, 11)),
    ("deepavali", "holiday", "table", "SG", DEEPAVALI.get),
    ("black_friday", "sale", "rule", ALL, _black_friday),
    ("cyber_monday", "sale", "rule", ALL, lambda y: _black_friday(y) + timedelta(days=3)),
    ("double_twelve", "sale", "fixed", "CN " + SEA, _on(12, 12)),
    ("christmas", "holiday", "fixed", ALL, _on(12, 25)),
    ("boxing_day", "sale", "fixed", "GB CA AU NZ", _on(12, 26)),
    *[(name, "sale", "fixed", SEA, _on(m, m)) for m, name in ((3, "three_three"), (4, "four_four"), (5, "five_five"), (6, "six_six"),
                                                             (7, "seven_seven"), (8, "eight_eight"), (9, "nine_nine"), (10, "ten_ten"))],
]
SEASONS = [         # the weeks before a feast: (name, markets, the feast's table)
    ("lunar_new_year_run_up", "CN TW HK SG MY VN KR", LUNAR_NEW_YEAR),
    ("hari_raya_puasa_run_up", "SG", HARI_RAYA_PUASA),
]


def candidates(market: str, year: int) -> list[Candidate]:
    """The candidates of one market (an ISO country) in a year, in date order."""
    out: dict[tuple, Candidate] = {}
    for name, kind, basis, markets, rule in EVENTS:
        day = rule(year) if markets == ALL or market in markets.split() else None
        if day:
            out[(name, day)] = Candidate(day, day, name, kind, basis)
    for name, markets, table in SEASONS:
        if market in markets.split() and year in table:
            day = table[year] - timedelta(days=RUN_UP)
            out[(name, day)] = Candidate(day, table[year] - timedelta(days=1), name, "season", "table")
    return sorted(out.values(), key=lambda c: (c.day, c.name))
