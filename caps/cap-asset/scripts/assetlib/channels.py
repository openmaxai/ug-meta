"""`import channels/1`: the placements a channel role runs. The sizes and limits a creative is judged by are the role's, never this pack's."""

from __future__ import annotations

from assetlib import exchange, store
from assetlib.core import Refusal

CONTRACT = "channels/1"


def import_channels(path: str) -> dict:
    doc, file = exchange.read(path, CONTRACT)
    seen = set()
    for row in doc["channels"]:
        key = (row["channel"], row["size"])
        if key in seen:
            raise Refusal("channels_invalid", f"{path}: {key[0]} {key[1]} appears twice", file=path)
        seen.add(key)
    con = store.open_db()
    with con:
        store.keep_import(con, CONTRACT, file["sha256"], doc)
    con.close()
    return file


def rows(con) -> list[dict]:
    """Every imported placement row, each producer's newest file."""
    return [row for doc in store.latest_imports(con, CONTRACT) for row in doc["channels"]]


def ratio(text: str) -> float | None:
    """width / height of "W:H" or "WxH"."""
    parts = text.lower().replace("x", ":").split(":")
    try:
        w, h = float(parts[0]), float(parts[1])
    except (ValueError, IndexError):
        return None
    return w / h if len(parts) == 2 and w > 0 and h > 0 else None


def destination(channel: str) -> str:
    """A channel id is <platform>_<placement>; the destination a creative is ready for is the platform."""
    return channel.replace("-", "_").split("_", 1)[0]
