"""The files a person saves from Ads Manager, read into the rows insights gives. Only reads bytes; no file is opened and nothing is sent.

Column names are Meta's English ones. A column not read here is kept under `unread`. Amounts are whole minor units of the currency the header
names; a day is a day of the ad account's time zone. The settings export says no time zone, so the caller gives the account's offset."""

import csv
import io
import re
from datetime import date, datetime

from .graph import Unknown
from .insights import minor

LEAD_RESULTS = ("Meta leads", "Leads (form)")         # both names Ads Reporting gives a lead
SPEND = re.compile(r"^Amount spent \(([A-Z]{3})\)$")
NAMED = ("Campaign ID", "Campaign name", "Ad set ID", "Ad set name", "Ad ID", "Ad name", "Day", "Week", "Impressions", "Link clicks",
         "Result type", "Results")
FORM = re.compile(r"Lead (Gen )?Form ID")
SETTINGS = ("Campaign ID", "Campaign Name", "Campaign Status", "Campaign Objective", "Campaign Start Time", "Ad Set ID", "Ad Set Run Status",
            "Ad ID", "Ad Status", "Countries", "Locales", "Optimization Goal", "Optimized Event")
# The English names Ads Manager gives a locale, without the region in brackets.
LANGUAGES = dict(x.split(":") for x in (
    "Afrikaans:af Albanian:sq Arabic:ar Armenian:hy Azerbaijani:az Bengali:bn Bosnian:bs Bulgarian:bg Catalan:ca Croatian:hr Czech:cs "
    "Danish:da Dutch:nl English:en Estonian:et Filipino:tl Finnish:fi French:fr Georgian:ka German:de Greek:el Gujarati:gu Hebrew:he Hindi:hi "
    "Hungarian:hu Icelandic:is Indonesian:id Italian:it Japanese:ja Kannada:kn Kazakh:kk Khmer:km Korean:ko Latvian:lv Lithuanian:lt "
    "Macedonian:mk Malay:ms Malayalam:ml Marathi:mr Mongolian:mn Nepali:ne Norwegian:no Persian:fa Polish:pl Portuguese:pt Punjabi:pa "
    "Romanian:ro Russian:ru Serbian:sr Sinhala:si Slovak:sk Slovenian:sl Spanish:es Swahili:sw Swedish:sv Tamil:ta Telugu:te Thai:th "
    "Turkish:tr Ukrainian:uk Urdu:ur Uzbek:uz Vietnamese:vi").split())
LANGUAGES.update({"Simplified Chinese": "zh", "Traditional Chinese": "zh", "Chinese": "zh"})


class BadExport(ValueError):
    """The file is not the export it should be. Nothing of it is used."""


def _table(data):
    """(header, rows as dicts) of a UTF-8 or UTF-16 file, separated by commas or tabs."""
    try:
        text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
        first = text.split("\n", 1)[0]
        reader = csv.DictReader(io.StringIO(text, newline=""), delimiter="\t" if "\t" in first else ",", strict=True)
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error) as e:
        raise BadExport(f"not a readable CSV ({type(e).__name__})") from None
    if any(None in r for r in rows):
        raise BadExport("a row has more cells than the header")
    return list(reader.fieldnames or ()), rows


def _need(header, *columns):
    if missing := [c for c in columns if c not in header]:
        raise BadExport("columns missing: " + ", ".join(missing))


def _count(row, column, at):
    """A whole number, None when the cell is empty or the column is not there."""
    v = (row.get(column) or "").replace(",", "").strip()
    if v and not (v.isascii() and v.isdigit()):
        raise BadExport(f"line {at}: {column} is not a whole number")
    return int(v) if v else None


def _day(v, at):
    try:
        return date.fromisoformat(v.strip()).isoformat()
    except (ValueError, AttributeError):
        raise BadExport(f"line {at}: a date is not written as YYYY-MM-DD") from None


def results(data):
    """One row per ad and day of an Ads Reporting export broken down by day, or per ad and week of one broken down by week (which carries no
    campaign or ad set number: they are ""). `day` to `until` are the days the row is about. `leads` is Results where Result type is a lead."""
    header, table = _table(data)
    money = [(c, m[1]) for c in header if (m := SPEND.match(c))]
    if len(money) != 1:
        raise BadExport("one column 'Amount spent (XXX)' is needed")
    spend_column, currency = money[0]
    _need(header, "Ad ID")
    if "Day" not in header and "Week" not in header:
        raise BadExport("columns missing: Day or Week")
    out = []
    for at, r in enumerate(table, 2):
        if not (r["Ad ID"] or "").strip():
            raise BadExport(f"line {at}: no Ad ID (a total line, or not an export by ad)")
        if "Day" in header:
            day = until = _day(r["Day"], at)
        else:
            day, _, until = (r["Week"] or "").partition(" - ")
            day, until = _day(day, at), _day(until, at)
        try:
            spend = minor(r[spend_column] or 0, currency)
        except Unknown:
            raise BadExport(f"line {at}: {spend_column} is not an amount") from None
        kind, found = r.get("Result type") or "", _count(r, "Results", at)
        out.append({"day": day, "until": until, "campaign_id": r.get("Campaign ID") or "", "campaign_name": r.get("Campaign name") or "",
                    "adset_id": r.get("Ad set ID") or "", "set_name": r.get("Ad set name") or "", "ad_id": r["Ad ID"].strip(),
                    "ad_name": r.get("Ad name") or "", "spend": spend, "currency": currency,
                    "leads": (found or 0) if kind in LEAD_RESULTS else 0, "impressions": _count(r, "Impressions", at),
                    "clicks": _count(r, "Link clicks", at), "result_type": kind, "results": found,
                    "unread": {c: v for c, v in r.items() if v and c not in NAMED and c != spend_column}})
    return out


def _number(v):
    """An id of the settings export without the letters Ads Manager puts before it ("cg:123" -> "123")."""
    return re.sub(r"^[a-z]+:?", "", (v or "").strip())


def _list(v):
    return [x.strip() for x in (v or "").split(",") if x.strip()]


def _moment(v, offset, at):
    try:
        return datetime.strptime(v.strip(), "%m/%d/%Y %I:%M:%S %p").isoformat() + offset
    except ValueError:
        raise BadExport(f"line {at}: a time is not written as MM/DD/YYYY H:MM:SS am") from None


def campaigns(data, *, offset):
    """One row per campaign of an Ads Manager settings export (one line per ad). `offset`: the account's offset from UTC, as "+08:00".

    `active`: the campaign, one of its ad sets and one of that set's ads are all on. `countries`, `languages`, `form_ids`, `goals`, `events`:
    everything any of its lines names. `language`: the one language of them all, None for none, several, or a locale not known here.
    `unread`: {column: the different values the campaign's lines hold}."""
    if not re.fullmatch(r"[+-](0\d|1[0-4]):[0-5]\d", offset):
        raise ValueError('offset is written as "+08:00"')
    header, table = _table(data)
    _need(header, "Campaign ID", "Campaign Name", "Campaign Status", "Ad Set Run Status", "Ad Status")
    forms = [c for c in header if FORM.search(c)]
    grouped = {}
    for at, r in enumerate(table, 2):
        if not (number := _number(r["Campaign ID"])):
            raise BadExport(f"line {at}: no Campaign ID")
        grouped.setdefault(number, []).append((at, r))
    out = []
    for number, lines in grouped.items():
        rows = [r for _, r in lines]

        def said(column):
            return sorted({x for r in rows for x in _list(r.get(column))})

        names = {re.sub(r"\s*\(.*\)$", "", x) for x in said("Locales")}
        languages = sorted({LANGUAGES[n] for n in names if n in LANGUAGES})
        unknown = names - set(LANGUAGES)
        unread = {c: got for c in header if c not in SETTINGS and c not in forms and (got := sorted({r[c] for r in rows if r[c]}))}
        if unknown:
            unread["Locales"] = sorted({r["Locales"] for r in rows if r.get("Locales")})
        objective = (rows[0].get("Campaign Objective") or "").strip().upper().replace(" ", "_")
        starts = [_moment(r["Campaign Start Time"], offset, at) for at, r in lines if r.get("Campaign Start Time")]
        out.append({"campaign_id": number, "name": rows[0]["Campaign Name"] or "", "objective": objective or None,
                    "countries": said("Countries"), "language": languages[0] if len(languages) == 1 and not unknown else None,
                    "languages": languages,
                    "form_ids": sorted({_number(r[c]) for r in rows for c in forms if r[c]}),
                    # the line of a campaign or ad set without ads has the ad cells empty: nothing of it runs
                    "active": any(all(r[c] == "ACTIVE" for c in ("Campaign Status", "Ad Set Run Status", "Ad Status")) for r in rows),
                    "goals": said("Optimization Goal"), "events": said("Optimized Event"), "start": min(starts, default=None), "unread": unread})
    return out
