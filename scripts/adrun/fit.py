"""Whether a creative fits where Meta shows ads: this role's table (placements.json), judged by the pack cap-meta-api's media check."""

import json
from pathlib import Path

from ug_meta_api import media

from .words import theirs, tr

SIZES = ("4:5", "9:16")        # with both, every placement has a file that fits
TABLE = Path(__file__).with_name("placements.json")


def judge(c):
    """What media.judge says of one creative, its file and the 9:16 beside it, and lacks: the sizes with neither a file nor a verdict. One whose files cannot be read is Meta's to judge. full: a 9:16 file alone, for Stories and Reels only, so where it would be cut it is off."""
    got = theirs(media.judge([f["path"] for f in (c, c.get("tall")) if f], json.loads(TABLE.read_text("utf-8")), SIZES))
    got["full"] = got["absent"] == ["4:5"] and not c.get("tall")
    got["lacks"] = [s for s in SIZES if c["sizes"].get(s) != "none" and (s in got["absent"] or c["fitted"] and s not in c["sizes"])]
    got["missing"] = [tr("{placement}（{list}）", placement=m['placement'], list=tr('，').join(m['reasons'])) for m in got["missing"]]
    got["places"] = [p | ({"how": "off"} if got["full"] and p["how"] == "cut" else {}) for p in got["places"]]
    return got
