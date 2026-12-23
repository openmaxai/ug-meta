"""`import ads.library/1`: other advertisers' public image ads, kept for the layouts they share.

Kept of an ad: ids, a hash of the advertiser (only to count advertisers), the medium, the days seen, the public link and the
client's own call on it. The words of an ad are never stored. A picture is the file `media/<sha256>` beside the library file,
taken only when its bytes match its name.

From ug/shared/image-creatives-skill-pack@6a40c8b7:scripts/ingest_library.py and :scripts/_lib/ref_library.py
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from lib import contracts, db

CONTRACT = "ads.library/1"
PICTURES = ("single_image", "carousel")
LINK = re.compile(r"^https://[^?#\s]+$")
SHA = re.compile(r"^[0-9a-f]{64}$")


def picture_path(sha: str) -> Path:
    return db.data_dir() / "library" / sha


def _keep(sha: str, beside: Path) -> bool:
    dst = picture_path(sha)
    if dst.is_file():
        return True
    try:
        data = (beside / "media" / sha).read_bytes()
    except OSError:
        return False
    if hashlib.sha256(data).hexdigest() != sha:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    return True


def take(path: Path) -> dict:
    body, sha = contracts.read(path, CONTRACT)
    kept, without_picture = 0, 0
    with db.session() as con:
        for ad in body["ads"]:
            if ad["format"] not in PICTURES:
                continue
            media = next((m["sha256"] for m in ad.get("media", []) if m["kind"] == "image" and SHA.match(m["sha256"])), None)
            if media is None or not _keep(media, path.parent):
                without_picture += 1
                continue
            advertiser = hashlib.sha256((ad.get("advertiser_id") or ad["advertiser"]).encode()).hexdigest()[:16]
            link = ad["source_url"] if LINK.match(ad["source_url"]) else None
            con.execute("INSERT OR REPLACE INTO library_ads VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (ad["source"], ad["ad_id"], ad["market"], advertiser, ad["medium"], ad["first_seen"], ad["last_seen"],
                         link, ad.get("reference"), media))
            kept += 1
    return {"file": {"path": str(path), "sha256": sha}, "ads": len(body["ads"]), "kept": kept, "without_picture": without_picture}


def references(con) -> list:
    """The client's verdicts present in the library, each once (None: nobody confirmed one). Which of them are taken apart is the
    core's `library_take` (protocol 12.22)."""
    found = {r["reference"] for r in con.execute("SELECT DISTINCT reference FROM library_ads")}
    return sorted(found, key=lambda v: (v is not None, v or ""))


def rows(con, taken: list) -> dict[str, dict]:
    """{picture sha256: {link, advertiser, medium, first_seen, last_seen}} of the ads whose verdict is in `taken`."""
    named = sorted({v for v in taken if v is not None})
    where = " OR ".join(([f"reference IN ({', '.join('?' * len(named))})"] if named else [])
                        + (["reference IS NULL"] if None in taken else [])) or "0"
    out: dict[str, dict] = {}
    for r in con.execute(f"SELECT * FROM library_ads WHERE {where} ORDER BY sha256, source, ad_id, market", named):
        out.setdefault(r["sha256"], dict(r))
    return out
