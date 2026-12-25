"""The video generation gateway's customer API (`/v1`), spoken to over HTTP: hand it files, ask for a task, wait, fetch the output.

Nobody rents or starts a machine: the gateway queues the task and bills a made video by the second (`billed`). Where it is and the customer key
are this install's own settings, VIDEO_GATEWAY_URL and VIDEO_GATEWAY_KEY, and where a door stands in front of it
the two of ACCESS; none goes into a message, a record or a file.

A task is asked for with an idempotency key the caller has written down first: the same request with the same key is the same task,
so a lost answer is asked for again and never made or billed twice. A task that failed is asked for again under a new key. An answer the gateway itself calls retryable is asked again after the wait it
names, and one lost on the way (the network, a proxy's 5xx) after a growing wait, a few times before it is passed on; requests are
spaced so that one key stays under the rate the gateway asks for.

From the gateway's OpenAPI file (cws-video-gateway customer API, version 1, 94e15e92) and its integration guide (接入指南 of 2026-12-15, the
gateway at e2204b8).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from videolib import errors
from videolib.limits import limit

NAMES = ("VIDEO_GATEWAY_URL", "VIDEO_GATEWAY_KEY")
ACCESS = ("VIDEO_GATEWAY_ACCESS_ID", "VIDEO_GATEWAY_ACCESS_SECRET")      # only where the gateway stands behind Cloudflare Access
AGENT = "openmax-video"                              # said to the gateway: Cloudflare refuses Python's own name (error 1010)
TALKING = "video.talking_locked"                    # a person of one picture saying one recording
FRAMES = "video.from_frames"                        # a clip that starts as one picture and goes on as the words say
LOOPBACK = ("127.0.0.1", "::1", "localhost")
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".wav": "audio/wav"}
DONE = ("succeeded", "failed", "canceled")
MISSES = 3                                          # answers missed in a row before the gateway counts as gone
NOT_TAKEN = ("capability_unavailable", "server_busy")        # said instead of queueing the task: nothing is billed for it
MIN_BILLED_S = 6                                    # what one video is billed at least. A task says its own (`least_billed`), but only
                                                    # once it is asked for: this is for what is set aside and quoted before that


class GatewayError(errors.ProviderError):
    """What the gateway, or asking it, came to; one of the four below."""


class Unset(GatewayError, errors.Unset):
    """This install does not say where the gateway is, or says it wrongly: a person sets it."""


class Later(GatewayError, errors.Later):
    """The gateway cannot be used now, or the task is not done: nothing is lost, the same key is asked again later."""

    wait_s: float | None = None                     # the gateway said it may be asked again after so long
    lost = False                                    # no answer of the gateway's own came back: asked again after a growing wait


class Barred(GatewayError, errors.Barred):
    """The account may not have this: the key, the month's cap, the SKU or its price. A person settles it; asking again is no use."""


class Failed(GatewayError, errors.Failed):
    """This request or task made nothing. Another try needs a new key."""


def _words(text: object) -> str:
    """What the gateway says went wrong, short and with no address in it."""
    return re.sub(r"(https?://|/v1/)\S+", "<address>", " ".join(str(text).split()))[:200]


def is_set() -> bool:
    """Whether this install says anything of a gateway: without one the pack works, it only makes no speaking piece."""
    return any(os.environ.get(n, "").strip() for n in NAMES)


def _door(status: int, kind: str) -> None:
    """The gateway may stand behind a door of its own (Cloudflare Access), which answers with a login page or a page that is not JSON."""
    if 300 <= status < 400 or (status == 403 and "json" not in kind):
        raise Barred("gateway_door", f"the door in front of the video gateway turned this install away (HTTP {status}): "
                                     f"check {' and '.join(ACCESS)}")


_last_sent = 0.0                                    # of this process, whichever Gateway sent it


def _space() -> None:
    """Keeps one request `gateway_gap_s` after the one before it: the gateway asks for no more than 5 a second from a key."""
    global _last_sent
    early = _last_sent + limit("gateway_gap_s") - time.monotonic()
    if early > 0:
        time.sleep(early)
    _last_sent = time.monotonic()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The key is never carried to another address: a 3xx is the answer."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Gateway:
    def __init__(self, url: str, key: str, access: tuple[str, str] = ("", "")):
        self.poll_s, self.patience_s = limit("gateway_poll_s"), limit("gateway_patience_s")
        url, key = url.strip().rstrip("/").removesuffix("/v1"), key.strip()
        access = tuple(v.strip() for v in access)
        missing = " and ".join(n for n, v in zip(NAMES, (url, key)) if not v)
        if missing:
            raise Unset("gateway_unset", f"this install does not say how to reach the video gateway: set {missing}")
        try:
            at = urllib.parse.urlparse(url)
            host = (at.hostname or "").lower()
        except ValueError:
            host = ""
        if not host or not (at.scheme == "https" or (at.scheme == "http" and host in LOOPBACK)):
            raise Unset("gateway_unset", f"{NAMES[0]} must be https://, or http:// to this machine only")
        if not (key.isascii() and key.isprintable()):
            raise Unset("gateway_unset", f"{NAMES[1]} has a character that cannot be sent in a header (a newline inside it?)")
        if any(access) and not all(access):
            raise Unset("gateway_unset", f"{' and '.join(ACCESS)} go together: set both, or neither")
        if not all(v.isascii() and v.isprintable() for v in access):
            raise Unset("gateway_unset", f"{' or '.join(ACCESS)} has a character that cannot be sent in a header")
        self._url = url
        self._own = {"User-Agent": AGENT, "Authorization": f"Bearer {key}",
                     **(dict(zip(("CF-Access-Client-Id", "CF-Access-Client-Secret"), access)) if all(access) else {})}
        own = [urllib.request.ProxyHandler({})] if host in LOOPBACK else []
        self._opener = urllib.request.build_opener(_NoRedirect(), *own)

    # ---- the wire ----

    def _send(self, method: str, path: str, data: bytes | None, headers: dict, timeout: float) -> tuple[int, bytes]:
        request = urllib.request.Request(self._url + path, data=data, method=method,
                                         headers={**headers, **self._own})
        _space()
        try:
            try:
                with self._opener.open(request, timeout=timeout) as answer:
                    raw, length = answer.read(), answer.headers.get("Content-Length")
                    if length is not None and int(length) != len(raw):
                        raise ValueError("cut short")
                    return answer.status, raw
            except urllib.error.HTTPError as e:
                with e:
                    _door(e.code, e.headers.get("Content-Type") or "")
                    return e.code, e.read()
        except Barred:
            raise
        except Exception as e:                      # URLError, a timeout, http.client's errors on a cut or garbled answer
            raise Later("gateway_unreachable", f"the video gateway cannot be reached ({type(e).__name__})") from None

    def _call(self, method: str, path: str, *, data: bytes | None = None, headers: dict | None = None, timeout: float = 60) -> dict:
        """The answer. One the gateway calls retryable is asked again, the same bytes, after the wait it names (a submit keeps its
        idempotency key). Of several refusals the one passed on is the first after which the request may have been taken."""
        unsure = None
        for n in range(MISSES):
            try:
                return self._once(method, path, data, headers, timeout)
            except Later as e:
                unsure = unsure or (None if e.code in NOT_TAKEN else e)
                wait = limit("gateway_retry_s") * 2 ** n if e.lost else e.wait_s
                if n == MISSES - 1 or wait is None or wait > limit("gateway_retry_max_s"):
                    raise unsure or e
                time.sleep(wait)
            except GatewayError as e:
                raise unsure or e

    def _once(self, method: str, path: str, data: bytes | None, headers: dict | None, timeout: float) -> dict:
        try:
            status, raw = self._send(method, path, data, headers or {}, timeout)
        except Later as e:
            e.lost = True
            raise
        if status == 413:                           # the proxy in front says it with a page, not with the gateway's JSON
            raise Failed("invalid_input", "the video gateway takes nothing this large (HTTP 413)")
        try:
            doc = json.loads(raw)
            if not isinstance(doc, dict):
                raise ValueError
        except ValueError:
            e = Later("gateway_unreachable", f"what answers for the video gateway is not it (HTTP {status})")
            e.lost = status >= 500 or status == 429
            raise e from None
        if status in (200, 201):
            return doc
        self._refuse(status, doc)

    @staticmethod
    def _refuse(status: int, doc: dict) -> None:
        code = str(doc.get("code") or f"http_{status}")
        details = doc.get("details") if isinstance(doc.get("details"), dict) else {}
        where = f" ({details['field']})" if details.get("field") else ""
        why = f"the video gateway said {code}{where}: {_words(doc.get('message', ''))}"
        if status in (401, 402, 403):
            raise Barred(code, why)
        if doc.get("retryable") or status >= 500 or status == 429:
            later = Later(code, why)
            says = doc.get("retry_after_s")
            if doc.get("retryable") and isinstance(says, int) and not isinstance(says, bool) and says >= 0:
                later.wait_s = says
            raise later
        raise Failed(code, why)

    # ---- what it does ----

    def usage(self) -> dict:
        """This month's use and cap, and `skus`: what may be asked for and what a generated second of each costs."""
        return self._call("GET", "/v1/usage")

    def put(self, path: Path) -> str:
        """The file, kept there by its bytes: what a request names it by. Asked before every submit (a kept file runs out)."""
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        self._call("POST", "/v1/files", data=data, headers={"Content-Type": TYPES[path.suffix.lower()], "X-Content-SHA256": sha}, timeout=300)
        return f"sha256:{sha}"

    def submit(self, body: dict) -> dict:
        """The task of that request; the one already there when its `idempotency_key` was asked before."""
        task = self._call("POST", "/v1/tasks", data=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers={"Content-Type": "application/json"})
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", str(task.get("task_id"))):
            raise Later("gateway_unreachable", "what answers for the video gateway named no task")
        return task

    def task(self, task_id: str) -> dict:
        """Asked once: `wait`, which polls, has its own count of missed answers."""
        return self._once("GET", f"/v1/tasks/{urllib.parse.quote(task_id, safe='')}", None, None, 60)

    def cancel(self, task_id: str) -> dict:
        """The task after it was called off; one that has ended already, as it ended."""
        try:
            return self._call("POST", f"/v1/tasks/{urllib.parse.quote(task_id, safe='')}/cancel", data=b"")
        except Failed:
            return self.task(task_id)

    def wait(self, task_id: str) -> dict:
        """The finished task, whatever its end (`status`). Later when it is not done in `patience_s` or the gateway stops answering:
        the task goes on there and is asked about again."""
        start, misses = time.monotonic(), 0
        while True:
            try:
                task, misses = self.task(task_id), 0
            except Later:
                misses += 1
                if misses >= MISSES:
                    raise
                task = {}
            if task.get("status") in DONE:
                return task
            if time.monotonic() - start >= self.patience_s:
                raise Later("gateway_slow", f"the video gateway has not finished the task yet ({task.get('status') or 'no answer'})")
            time.sleep(self.poll_s)

    def fetch(self, task: dict) -> bytes:
        """The first output of a succeeded task, its bytes checked against the sha256 the gateway gave."""
        out = next(iter(task.get("outputs") or []), None)
        if not out:
            raise Failed("no_output", "the video gateway says the task is done and names no output")
        want = str(out.get("sha256", "")).removeprefix("sha256:").lower()
        for left in range(MISSES - 1, -1, -1):
            try:
                status, raw = self._send("GET", f"/v1/tasks/{urllib.parse.quote(task['task_id'], safe='')}/outputs/0", None, {}, 300)
            except Later:
                if not left:
                    raise
            else:
                if status == 200 and hashlib.sha256(raw).hexdigest() == want:
                    return raw
                if status != 200:
                    try:
                        doc = json.loads(raw)
                    except ValueError:
                        doc = {}
                    self._refuse(status, doc if isinstance(doc, dict) else {})
            if left:
                time.sleep(min(self.poll_s, 5))
        raise Later("output_damaged", "the output came through damaged every time")


def connect() -> Gateway:
    """The gateway this install names. Nothing is sent yet."""
    url, key, *access = (os.environ.get(n, "") for n in NAMES + ACCESS)
    return Gateway(url, key, tuple(access))


def why_failed(task: dict) -> str:
    """Why a task ended without an output, in the gateway's words."""
    error = task.get("error") or {}
    details = error.get("details") or {}
    more = "; ".join(str(details[k]) for k in ("field", "reason", "hint") if details.get(k))
    return f"{error.get('code') or task.get('status')}: {_words(error.get('message', ''))}" + (f" ({_words(more)})" if more else "")


def billed(seconds: float) -> int:
    """What a video of so many seconds is expected to be billed, before it is asked for: whole seconds, rounded up, never less than
    MIN_BILLED_S. Of the seconds asked for (of `video.talking_locked`, its audio's) it is the most the gateway bills."""
    return max(MIN_BILLED_S, math.ceil(round(seconds, 3)))


def _cost(task: dict, name: str) -> float | None:
    says = (task.get("cost") or {}).get(name)
    return says if isinstance(says, (int, float)) and not isinstance(says, bool) else None


def least_billed(task: dict) -> float:
    """The least this task is billed once made, as the gateway says when it takes it; 0 when it does not say."""
    return _cost(task, "min_billed_s") or 0


def seconds_billed(task: dict, set_aside: float) -> float:
    """What a finished task is billed, as the gateway says. While it does not say: nothing for one that failed or was canceled, and
    what was set aside, the most it can be, for a made one."""
    says = _cost(task, "billed_s")
    return says if says is not None else set_aside if task.get("status") == "succeeded" else 0


def amount_billed(task: dict) -> float | None:
    """What a finished task cost in CNY, as the gateway settled it; None while it does not say."""
    says = (task.get("cost") or {}).get("amount_cny")
    try:
        amount = float(says)
    except (TypeError, ValueError):
        return None
    return amount if math.isfinite(amount) and amount >= 0 else None


def short(usage: dict, need: float) -> Barred | None:
    """Why `need` CNY more cannot be asked for this month, as the gateway's own count of the month says; None when it can, or no cap is set."""
    quota = usage.get("quota") or {}
    try:
        cap, taken = float(quota["limit_cny"]), float(quota.get("used_cny") or 0) + float(quota.get("reserved_cny") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    if need <= cap - taken + 1e-6:
        return None
    return Barred("gateway_quota_short", f"what is still to be made needs {need:.2f} CNY and the video gateway has {max(0.0, cap - taken):.2f} CNY "
                                         f"left of this month's {cap:.2f}: nothing more was asked for. Have the cap raised, or make fewer")


def price(usage: dict, capability: str, resolution: str) -> tuple[str, float | None] | None:
    """(the SKU to name, what a generated second of it costs in CNY, None when no price is set); None when no enabled SKU is there.
    The SKU the gateway calls the default, else the cheapest priced one. A row for exactly this capability and resolution says
    more than one that leaves either out."""
    found = []
    for sku in usage.get("skus") or []:
        rows = [(r.get("capability") == capability, r.get("resolution") == resolution, float(r["price_cny_per_s"])) for r in sku.get("prices") or []
                if r.get("capability") in (None, capability) and r.get("resolution") in (None, resolution)]
        amount = max(rows, key=lambda r: r[:2])[2] if rows else None
        found.append((not sku.get("default"), amount is None or amount <= 0, amount or 0, sku["sku"]))
    if not found:
        return None
    _, unpriced, amount, name = min(found)
    return name, None if unpriced else amount
