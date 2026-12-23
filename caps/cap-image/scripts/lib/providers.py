"""The paid providers this capability can call, with the price each is paid at and the one call to each. The one at the video gateway
is scripts/lib/frames.py's: its price is this account's own, read there every time.

A provider is callable only with a confirmed price: `unit_amount` with its `price_source` and `checked_at`.
Without them it is listed so a person sees it, and nothing is paid to it.

The call is from ug/shared/video-creatives-skill-pack@34b95fbe:vidc/cast.py (make_still); the price row from the same
repository's ssot/provider_prices.tsv."""

from __future__ import annotations

import base64
import http.client
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

QWEN_URL = "https://www.autodl.art/api/v1/images/generations"
ARK_URL = "https://ark.cn-beijing.volces.com/api/v3/images/generations"


class ProviderError(Exception):
    """A call that made no picture. `charged`: False only when the provider surely billed nothing."""

    def __init__(self, why: str, *, charged: bool = True):
        super().__init__(why)
        self.why, self.charged = why, charged


@dataclass(frozen=True)
class Provider:
    id: str
    model: str
    currency: str
    billed_on_failure: bool
    key_env: str | None = None
    make: Callable[[dict, str], bytes] | None = field(default=None, repr=False)     # (request, key) -> the picture's bytes
    unit_amount: float | None = None
    price_source: str | None = None
    checked_at: str | None = None
    work: str = "text_to_image"
    unit: str = "image"
    references: int = 0                 # the most reference pictures one call takes; 0: it draws from words only
    unit_reference: float = 0           # what each of them adds; `unit_amount` is the price with all of them
    pixels: tuple[int, int] | None = None       # the least and the most it draws

    def price(self, references: int) -> float:
        """What one picture drawn from that many costs."""
        return round(self.unit_amount - self.unit_reference * (self.references - references), 6)

    def public(self) -> dict:
        """What a price report says of it."""
        out = {"id": self.id, "work": self.work, "unit": self.unit, "currency": self.currency,
               "billed_on_failure": self.billed_on_failure}
        if self.unit_amount and self.price_source and self.checked_at:
            out |= {"unit_amount": self.unit_amount, "price_source": self.price_source, "checked_at": self.checked_at}
        return out


def qwen_image(request: dict, key: str) -> bytes:
    """One Qwen-Image call on autodl.art."""
    body = {"model": "Qwen-Image", "prompt": request["prompt"]}
    if request.get("negative_prompt"):
        body["negative_prompt"] = request["negative_prompt"]
    return _autodl(body, request, key)


def seedream_flash(request: dict, key: str) -> bytes:
    """One Seedream 5.0 Flash call on autodl.art, from words only. Unasked it writes a mark on the picture."""
    avoid = request.get("negative_prompt", "").strip()
    return _autodl({"model": "doubao-seedream-5-0-flash", "prompt": request["prompt"] + (f"\n画面里不要出现：{avoid}" if avoid else ""),
                    "watermark": False}, request, key)


def _autodl(body: dict, request: dict, key: str) -> bytes:
    """One call of autodl.art's images endpoint (raw token in Authorization)."""
    body |= {"n": 1, "size": f"{request['size']['width']}x{request['size']['height']}"}
    call = urllib.request.Request(QWEN_URL, data=json.dumps(body, ensure_ascii=False).encode(), method="POST",
                                  headers={"Authorization": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(call, timeout=300) as resp:
            item = (json.loads(resp.read()).get("data") or [{}])[0]
        if item.get("b64_json"):
            return base64.b64decode(item["b64_json"])
        with urllib.request.urlopen(item["url"], timeout=120) as got:
            return got.read()
    except urllib.error.HTTPError as e:                      # a plain 4xx refused the work before taking it
        raise ProviderError(f"HTTP {e.code}", charged=not (400 <= e.code < 500 and e.code != 408)) from None
    except (OSError, ValueError, KeyError) as e:             # no answer or no picture in it: it may have been billed
        raise ProviderError(f"{type(e).__name__}: {e}") from None


def _kind(data: bytes) -> str:
    return "jpeg" if data.startswith(b"\xff\xd8") else "webp" if data[8:12] == b"WEBP" else "png"


def seedream(request: dict, key: str) -> bytes:
    """One Seedream call on Volcengine Ark, from words and pictures (docs.volcengine.com/docs/82379/1541523, read 2026-12-17). It has no
    idempotency key, so a lost answer may have been billed; a request it refuses, and a picture it does not make, are not."""
    avoid = request.get("negative_prompt", "").strip()
    body = {"model": "doubao-seedream-5-5-261028", "prompt": request["prompt"] + (f"\n画面里不要出现：{avoid}" if avoid else ""),
            "size": f"{request['size']['width']}x{request['size']['height']}", "response_format": "b64_json", "watermark": False}
    if request.get("references"):
        body["image"] = [f"data:image/{_kind(x)};base64,{base64.b64encode(x).decode()}" for x in request["references"]]
    call = urllib.request.Request(ARK_URL, data=json.dumps(body, ensure_ascii=False).encode(), method="POST",
                                  headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(call, timeout=300) as resp:
            item = (json.loads(resp.read()).get("data") or [{}])[0]
        if item.get("error"):
            raise ProviderError(str(item["error"].get("code") or "no picture was made"), charged=False)
        picture = base64.b64decode(item["b64_json"], validate=True)
        if not picture:
            raise ProviderError("the answer holds no picture")
        return picture
    except urllib.error.HTTPError as e:
        try:
            code = str(json.loads(e.read())["error"]["code"])
        except (OSError, ValueError, KeyError, TypeError):
            code = ""
        raise ProviderError(f"HTTP {e.code} {code}".strip(), charged=not (400 <= e.code < 500 and e.code != 408)) from None
    except (OSError, http.client.HTTPException, ValueError, KeyError, AttributeError, TypeError) as e:
        raise ProviderError(f"{type(e).__name__}: {e}") from None


# autodl's price list (POST /api/v1/mllm/model/list, no login, in thousandths of CNY): Seedream 5.0 Flash 120 a picture, 108 for a member.
# It takes a model token; the token that rents machines (AUTODL_DEV_TOKEN, the gpu capability's) is refused there with HTTP 401.
# Seedream's price list: 0.13 CNY a picture of this size and 0.05 for each picture given with it (five at most here).
# autodl has no unit_amount: 0.25 CNY a picture was the old pack's own estimate, never read off a price list or confirmed
# (ssot/provider_prices.tsv, 2026-09-29), and autodl then refused this route with HTTP 503 on a ComfyUI token.
CATALOG = {p.id: p for p in (
    Provider(id="autodl-qwen-image", model="Qwen-Image", currency="CNY", billed_on_failure=True,
             key_env="AUTODL_TOKEN", make=qwen_image),
    Provider(id="autodl-seedream-5-0-flash", model="Seedream 5.0 Flash", currency="CNY", billed_on_failure=True,
             key_env="AUTODL_TOKEN", make=seedream_flash,
             unit_amount=0.12, price_source="https://www.autodl.art/app/market", checked_at="2026-12-20T22:20:00+08:00",
             work="empty_scene",         # its own word, so that no role picks it for people: only empty rooms were tried, 2304x1728
             pixels=(3_900_000, 4_050_000)),
    Provider(id="ark-seedream-5-5", model="Seedream 5.5", currency="CNY", billed_on_failure=True, key_env="ARK_API_KEY", make=seedream,
             unit_amount=0.38, price_source="https://docs.volcengine.com/docs/82379/1544106", checked_at="2026-12-17T00:00:00+08:00",
             work="image_to_image",      # a role picks the cheapest of one kind of work: what it draws from words keeps its look
             references=5, unit_reference=0.05, pixels=(921_600, 2_600_000)),
)}
