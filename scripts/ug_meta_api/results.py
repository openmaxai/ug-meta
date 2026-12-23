"""The contract ads.results/2: what each ad brought on each day, as one file for the makers of pictures and videos. Only writes the text down."""

import hashlib
import json
from datetime import date
from decimal import Decimal

from .insights import SETTLED, WHOLE

MARK = "# ads.results/2"
COLUMNS = ("creative_code", "platform", "account", "ref_kind", "ref_value", "unit_id", "placement", "date_from", "date_to", "nk", "exported_at",
           "complete", "settled", "restated", "currency", "spend", "impressions", "clicks", "plays", "plays_3s", "plays_complete", "conversions",
           "gmv", "net_conversions", "net_gmv", "ctr", "play_3s_rate", "completion_rate", "cpa", "roi", "stage", "verdict", "verdict_reason")
NUMBERS = ("spend", "impressions", "clicks", "plays", "plays_3s", "plays_complete", "orders", "sales")


def _ratio(a, b):
    return None if a is None or not b else f"{a / b:.6f}".rstrip("0").rstrip(".")


def _plain(minor, currency):
    return format((Decimal(minor) / (1 if currency in WHOLE else 100)).normalize(), "f")


def document(rows, account, seen, now, today):
    """(the file's text, {row: fingerprint}) of rows as insights.ads gives them, each with the `code` of the creative it shows. `seen`: the
    fingerprints of the files before, by which a number that changed since is marked as restated."""
    out, marks = [MARK, "\t".join(COLUMNS)], {}
    for r in sorted(rows, key=lambda r: (r["day"], r["ad"])):
        age = (today - date.fromisoformat(r["day"])).days
        key = ("meta", account, "ad", r["ad"], r["set"], "", r["day"], r["day"])
        nk = hashlib.sha256("\x1f".join(key).encode()).hexdigest()[:24]
        marks[nk] = hashlib.sha256(json.dumps([r[k] for k in NUMBERS]).encode()).hexdigest()[:12]
        row = dict(zip(COLUMNS[1:9], key), creative_code=r["code"], nk=nk, exported_at=f"{now:%Y-%m-%dT%H:%M:%SZ}", complete=int(age > 0),
                   settled=int(age > SETTLED), restated=int(seen.get(nk, marks[nk]) != marks[nk]), currency=r["currency"],
                   spend=_plain(r["spend"], r["currency"]), gmv=_plain(r["sales"], r["currency"]), conversions=r["orders"],
                   ctr=_ratio(r["clicks"], r["impressions"]), play_3s_rate=_ratio(r["plays_3s"], r["plays"]),
                   completion_rate=_ratio(r["plays_complete"], r["plays"]), roi=_ratio(r["sales"], r["spend"]),
                   cpa=_plain(r["spend"] // r["orders"], r["currency"]) if r["orders"] else None,
                   **{k: r[k] for k in ("impressions", "clicks", "plays", "plays_3s", "plays_complete")})
        out.append("\t".join("" if row.get(c) is None else str(row[c]) for c in COLUMNS))
    return "\n".join(out) + "\n", marks
