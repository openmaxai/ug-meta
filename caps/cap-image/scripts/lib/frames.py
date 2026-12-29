"""The `cws-h3-frame` route: a picture is one frame of a short clip the video gateway makes (scripts/lib/gateway.py), from words, or from a
picture it starts as: one pasted together (the image-edit capability's `place`) comes out as if photographed. Paid by
the second the gateway bills (a clip this short costs its least, not 2 s). Here are the clip that is asked for, what a picture costs on this account, the record of what was asked
and the frame; the money is scripts/lib/draw.py's.

Where the gateway is and the customer key are this install's own settings, VIDEO_GATEWAY_URL and VIDEO_GATEWAY_KEY: the ones the video pack has, one key a client.

The route, 2 s of a person sitting still and a frame at 0.8 s, is from
ug/shared/video-creatives-skill-pack@0d4fefe2:vidc/cast.py."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from lib import contracts, db, gateway, reader
from lib.providers import Provider, ProviderError

ID = "cws-h3-frame"
SETTINGS = ("VIDEO_GATEWAY_URL", "VIDEO_GATEWAY_KEY")
WORDS, PICTURE, RESOLUTION = "video.from_text", "video.from_frames", "768x1344"
SECONDS, FRAME_AT = {WORDS: 2, PICTURE: 5}, {WORDS: 0.8, PICTURE: 1.75}      # from a picture: late enough that pasted edges have become
                                                    # the picture's own, early enough that the product has not drifted
KINDS = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}       # what the gateway takes
POLL_S, PATIENCE_S = 30, 1500                       # PATIENCE_S is the whole run's, under the 1800 s a role gives the command; what is
                                                    # not done by then is collected by the next run
WORKER, NEED = Path(__file__).resolve().parent / "frame_worker.py", ("cv2",)


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


class Route:
    """The gateway as one run uses it: what this account pays there is read once. A gateway.GatewayError when it cannot be used."""

    def __init__(self):
        url, key, *access = (os.environ.get(name, "") for name in SETTINGS + gateway.ACCESS)
        self.until = time.monotonic() + PATIENCE_S
        self.gateway = gateway.Gateway(url, key, SETTINGS, access=tuple(access), poll_s=POLL_S)
        usage = self.gateway.usage()
        self.skus = {c: gateway.price(usage, c, RESOLUTION) or (None, None) for c in (WORDS, PICTURE)}

    def left(self) -> float:
        """The seconds this run may still take; gateway.Later when there are none."""
        left = self.until - time.monotonic()
        if left <= 0:
            raise gateway.Later("gateway_slow", "the video gateway has not finished this order's pictures yet and this run's time is up")
        return left

    def wait(self, task_id: str) -> dict:
        self.gateway.patience_s = self.left()
        return self.gateway.wait(task_id)

    def price(self, capability: str) -> float | None:
        """What one picture made that way is expected to cost at most; None when the account has no price for it."""
        second = self.skus[capability][1]
        return round(gateway.billed(SECONDS[capability]) * second, 6) if second else None

    def provider(self) -> Provider | None:
        """What a price report says of it: the dearer of its two ways. None when no SKU of this account makes either clip."""
        if not any(sku for sku, _ in self.skus.values()):
            return None
        known = [p for p in map(self.price, SECONDS) if p]
        return Provider(id=ID, model="MiniMax H3, one frame of a clip", currency="CNY", billed_on_failure=False,
                        unit_amount=max(known, default=None), references=1, price_source="client_contract", checked_at=_now())


def offered() -> dict[str, Provider]:
    """The route for a price report: {} when this install names no gateway (neither setting) or its account has no SKU for it. One set up
    by half or wrongly is a gateway.Unset, as when drawing: a quote does not leave the route out without saying."""
    if not any(os.environ.get(name, "").strip() for name in SETTINGS):
        return {}
    provider = Route().provider()
    return {ID: provider} if provider else {}


# ---- what was asked: one file per picture, its newest try ----

def _file(key: str) -> Path:
    return db.data_dir() / "asked" / f"{key}.json"


def asked(key: str) -> dict | None:
    """The newest try at that picture: {attempt, second (its price), task (its id, null until the gateway named it), body}."""
    path = _file(key)
    return json.loads(path.read_text("utf-8")) if path.is_file() else None


def write_down(key: str, doc: dict) -> None:
    contracts.put(_file(key), json.dumps(doc, ensure_ascii=False).encode("utf-8"))


def way_of(item: dict) -> str:
    return PICTURE if item.get("references") else WORDS


def kind(data: bytes) -> str | None:
    return next((k for head, k in KINDS.items() if data.startswith(head)), None)


def ask(key: str, prompt: str, route: Route, first: str | None = None) -> None:
    """Writes the whole request down before it is sent, under an idempotency key no earlier try at the picture had.
    `first`: the sha256 of the picture the clip starts as."""
    capability = PICTURE if first else WORDS
    sku, second = route.skus[capability]
    attempt = (asked(key) or {"attempt": 0})["attempt"] + 1
    write_down(key, {"attempt": attempt, "second": second, "task": None, "body": {
        "capability": capability, "idempotency_key": f"image-{key}-{attempt}", "sku": sku,
        "inputs": {**({"first_frame": f"sha256:{first}"} if first else {}), "prompt": prompt},
        "params": {"duration_s": SECONDS[capability], "resolution": RESOLUTION, "seed": seed_of(key)}}})


# ---- the picture ----

def seed_of(key: str) -> int:
    """The same order, item and take is the same picture."""
    return int(hashlib.sha256(key.encode()).hexdigest()[:7], 16)


def frame(video: bytes, size: dict, at: float) -> bytes:
    """The frame at that second as a PNG of exactly that size: scaled to cover it and cropped in the middle."""
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d) / "take.mp4", Path(d) / "still.png"
        src.write_bytes(video)
        try:
            r = subprocess.run([reader.python(), "-I", str(WORKER), str(src), str(out), str(at), str(size["width"]), str(size["height"])],
                               capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ProviderError(f"no frame could be taken from the video: {type(e).__name__}") from None
        if r.returncode != 0 or not out.is_file():
            why = (r.stderr.strip().splitlines() or [f"exit {r.returncode}"])[-1][:200]
            raise ProviderError(f"no frame could be taken from the video: {why}")
        return out.read_bytes()
