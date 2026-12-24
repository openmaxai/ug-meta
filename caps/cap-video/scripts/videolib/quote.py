"""`export spend.quote/1`: what this pack can call that costs money: a speaking piece, by the second, from the video gateway, and a
generated scene, by the second made (MiniMax H3 at the video gateway, HappyWan through apiflow); one row of each per frame it is made in. The price is the one the client's own account is given there now. An account with no price
for a frame has its row without one, and nothing is paid for it; an install with no gateway has no row.

The verb's answer (not the contract file) also says `speaks`: whether this install makes `scenes[].speaks` now. A role asks before it
orders one; a version that does not say it would show the still. And `min_billed_s`: a take is billed whole seconds, rounded up, never
less than this, so an estimate of a piece is max(min_billed_s, ceil(its seconds)) a take. `generators`: the models that make
`scenes[].generate` here, in the order they are taken: a scene goes to the first whose `media`, `sizes`, `kinds` (of picture
file), `least_s` and `max_s` it fits; its price is the row `<id>-<size>`, and a take is set aside at max(`held_s` of its media, ceil(its seconds)).

New code, from protocol/contracts/spend.quote-1.schema.json (v0.5.79).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

from videolib import contracts, gateway, happywan, makers, money
from videolib.takes import SIZES

CONTRACT = "spend.quote/1"
EMPTY = "video-no-paid-provider"


def rows(usage: dict) -> list[dict]:
    """A row per frame the account may have made, priced where a price is set. The gateway does not bill a failed or canceled
    task (its SettleVideo, main@8c7afe7)."""
    found = []
    for size, resolution in SIZES.items():
        offer = gateway.price(usage, gateway.TALKING, resolution)
        if offer is not None:
            priced = {"unit_amount": offer[1], "price_source": "client_contract"} if offer[1] else {}
            found.append({"id": f"cws-talking-{size}", "work": "talking_video", "unit": "second", "currency": money.CURRENCY,
                          "billed_on_failure": False, "traits": [size, "speaks"], **priced})
    return found


def h3_rows(usage: dict) -> list[dict]:
    """A row per frame H3 makes a clip in. It has no trait `generates`: that one says any `generate` scene can be made, and H3 makes
    only those that start as a picture (traits `first_frame`, `first_last_frame`)."""
    found = []
    for size, resolution in makers.H3.ratios.items():
        offer = gateway.price(usage, gateway.FRAMES, resolution)
        if offer is not None:
            priced = {"unit_amount": offer[1], "price_source": "client_contract"} if offer[1] else {}
            found.append({"id": f"{makers.H3.id}-{size}", "work": "generated_video", "unit": "second", "currency": money.CURRENCY,
                          "billed_on_failure": False, "traits": sorted([size, *makers.H3.media]), **priced})
    return found


def generated_rows() -> list[dict]:
    """A row per frame HappyWan makes, at this account's price a second (HAPPYWAN_CNY_PER_S, else apiflow's list price); none
    when HappyWan is not set. A failed task is not billed: what it charged up front is given back."""
    if not happywan.is_set():
        return []
    try:
        price = happywan.unit_amount()
    except happywan.WanError:
        price = None
    priced = {"unit_amount": price, "price_source": "client_contract"} if price else {}
    return [{"id": f"apiflow-happywan-{size}", "work": "generated_video", "unit": "second", "currency": money.CURRENCY,
             "billed_on_failure": False, "traits": sorted([size, "generates", *makers.HappyWan.media]), **priced}
            for size in makers.HappyWan.ratios]


def export(*, out: Path | None, hub: Path | None) -> dict:
    usage = gateway.connect().usage() if gateway.is_set() else {}
    providers = rows(usage) + h3_rows(usage) + generated_rows()
    priced = {row["id"] for row in providers if "unit_amount" in row}
    sizes = {m: [size for size in m.ratios if f"{m.id}-{size}" in priced] for m in makers.ALL}
    # one number names one content: the same prices are the same quote, and the same file all day
    number = "video-" + hashlib.sha256(json.dumps(providers, sort_keys=True).encode("utf-8")).hexdigest()[:12] if providers else EMPTY
    today = dt.datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    doc = {"contract": CONTRACT, "producer": contracts.PACK, "produced_at": today, "quote": number,
           "providers": [{**row, **({"checked_at": today} if "unit_amount" in row else {})} for row in providers]}
    return {"files": contracts.deliver(CONTRACT, doc, out=out, hub=hub), "quote": number, "providers": doc["providers"],
            "speaks": any("unit_amount" in row and "speaks" in row["traits"] for row in providers),
            "generates": any("unit_amount" in row and "generates" in row["traits"] for row in providers),
            "min_billed_s": gateway.MIN_BILLED_S, "generate_held_s": happywan.REFERENCE_HELD_S,
            "generators": [{"id": m.id, "name": m.name, "media": list(m.media), "sizes": sizes[m], "kinds": list(m.kinds),
                            "least_s": m.least_s, "max_s": m.max_s, "held_s": {mode: m.held_s(m.min_s, mode) for mode in m.media}}
                           for m in makers.ALL if sizes[m]]}
