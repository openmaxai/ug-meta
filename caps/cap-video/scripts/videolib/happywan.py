"""HappyWan (Wan video) through the apiflow gateway, spoken to over HTTP: ask for a generated clip, wait, fetch it.

A clip is made from words and, where the order gives them, pictures: references the words call 「图1」, 「图2」…, or one first frame. The gateway queues the task and bills it by the second of video made; a reference task is charged
REFERENCE_HELD_S up front and the difference given back when it ends. Where it is and the key are this install's own settings,
APIFLOW_BASE_URL and APIFLOW_API_KEY; none goes into a message, a record or a file.

The gateway takes no idempotency key: a request whose answer was lost may have become a task there, and asking again could make and
bill a second one. So a request is sent once only; one whose answer was lost is not sent again (clips.py says it is unsettled).

From apiflow's HappyWan document (POST /wan_video/api/v1/services/aigc/video-generation/video-synthesis, GET /wan_video/api/v1/tasks/{id}).
"""

from __future__ import annotations

import base64
import json
import math
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from videolib import errors
from videolib.limits import limit

NAMES = ("APIFLOW_BASE_URL", "APIFLOW_API_KEY")
PRICE = "HAPPYWAN_CNY_PER_S"                        # what a made second costs on this account: the client's own contract
RESOLUTION = "HAPPYWAN_RESOLUTION"
DEFAULT_PRICE = {"480P": 0.3, "720P": 0.6}          # apiflow's list price, used while the install says none
AGENT = "openmax-video"
MODELS = ("happywan", "happywan-prime")
CREATE = "/wan_video/api/v1/services/aigc/video-generation/video-synthesis"
TASK = "/wan_video/api/v1/tasks/"
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
DONE = ("SUCCEEDED", "FAILED", "CANCELED")
LOST = "UNKNOWN"                                    # the gateway no longer knows the task: what it made and billed cannot be read any more
MISSES = 3
MIN_S, MAX_S = 2, 45                                # what one task may ask for
REFERENCE_HELD_S = 15                               # what a reference task is charged up front, given back as it ends
MAX_PICTURES = 50                                   # references one task takes
MAX_PICTURE_BYTES = 30 * 1024 * 1024
LOOPBACK = ("127.0.0.1", "::1", "localhost")


class WanError(errors.ProviderError):
    """What the gateway, or asking it, came to; one of the four below."""


class Unset(WanError, errors.Unset):
    """This install does not say where the gateway is, or says it wrongly: a person sets it."""


class Later(WanError, errors.Later):
    """The gateway cannot be used now, or the task is not done: nothing is lost, the same task is asked about again later."""


class NotTaken(Later, errors.NotTaken):
    """The request surely did not become a task (too many at once, or no connection was made): the same one may be sent again later."""


class Barred(WanError, errors.Barred):
    """The account may not have this: the key, the balance, the model. A person settles it; asking again is no use."""


class Failed(WanError, errors.Failed):
    """This request or task made nothing. Another try is a new request."""


def _words(text: object) -> str:
    """What the gateway says went wrong, short and with no address in it."""
    return re.sub(r"https?://\S+", "<address>", " ".join(str(text).split()))[:200]


def is_set() -> bool:
    return all(os.environ.get(n, "").strip() for n in NAMES)


def resolution() -> str:
    said = os.environ.get(RESOLUTION, "").strip().upper() or "720P"
    if said not in DEFAULT_PRICE and said != "1080P":
        raise Unset("happywan_unset", f"{RESOLUTION} is 480P, 720P or 1080P")
    return said


def unit_amount() -> float | None:
    """What a made second costs in CNY on this account; None when nothing says it (1080P has no list price here)."""
    said = os.environ.get(PRICE, "").strip()
    if said:
        try:
            amount = float(said)
        except ValueError:
            raise Unset("happywan_unset", f"{PRICE} is a number of CNY a second") from None
        if not math.isfinite(amount) or amount <= 0:
            raise Unset("happywan_unset", f"{PRICE} is a number of CNY a second, more than 0")
        return amount
    return DEFAULT_PRICE.get(resolution())


def held_s(seconds: float, mode: str) -> int:
    """What a task of so many seconds is charged when it is asked for: whole seconds, and REFERENCE_HELD_S at least for a reference task."""
    asked = max(MIN_S, math.ceil(round(seconds, 3)))
    return max(asked, REFERENCE_HELD_S) if mode == "reference_image" else asked


def data_uri(path: Path) -> str:
    """A picture as the gateway takes it inline: no upload, no address of ours."""
    kind = TYPES.get(path.suffix.lower())
    if not kind:
        raise Failed("picture_kind", f"a {path.suffix or 'nameless'} file cannot be a HappyWan picture: png, jpg or webp")
    data = path.read_bytes()
    if len(data) > MAX_PICTURE_BYTES:
        raise Failed("picture_too_big", "the picture is over 30 MB")
    return f"data:{kind};base64," + base64.b64encode(data).decode("ascii")


def body(prompt: str, seconds: int, *, pictures: list[Path], mode: str, audio: bool, ratio: str = "9:16",
         model: str = "happywan") -> dict:
    """The request for one clip. `mode`: reference_image (the pictures are 「图1」, 「图2」… of the words, in their order), first_frame (one picture), or none."""
    if model not in MODELS:
        raise Failed("model_unknown", f"{model} is not a HappyWan model")
    if not MIN_S <= seconds <= MAX_S:
        raise Failed("clip_length", f"a HappyWan clip is {MIN_S} to {MAX_S} seconds, not {seconds}")
    media = [] if mode == "none" else [{"type": mode, "url": data_uri(p)} for p in pictures]
    return {"model": model, "input": {"prompt": prompt, **({"media": media} if media else {})},
            "parameters": {"reference_task_type": "reference" if mode == "reference_image" else "auto",
                           "resolution": resolution(), "ratio": ratio, "duration": int(seconds), "audio": bool(audio),
                           "watermark": False}}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The key is never carried to another address: a 3xx is the answer."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Wan:
    def __init__(self, url: str, key: str):
        self.poll_s, self.patience_s = limit("gateway_poll_s"), limit("gateway_patience_s")
        url, key = url.strip().rstrip("/").removesuffix("/v1"), key.strip()
        missing = " and ".join(n for n, v in zip(NAMES, (url, key)) if not v)
        if missing:
            raise Unset("happywan_unset", f"this install does not say how to reach HappyWan: set {missing}")
        try:
            at = urllib.parse.urlparse(url)
            host = (at.hostname or "").lower()
        except ValueError:
            host = ""
        if not host or not (at.scheme == "https" or (at.scheme == "http" and host in LOOPBACK)):
            raise Unset("happywan_unset", f"{NAMES[0]} must be https://, or http:// to this machine only")
        if not (key.isascii() and key.isprintable()):
            raise Unset("happywan_unset", f"{NAMES[1]} has a character that cannot be sent in a header (a newline inside it?)")
        self._url = url
        self._own = {"User-Agent": AGENT, "Authorization": f"Bearer {key}"}
        own = [urllib.request.ProxyHandler({})] if host in LOOPBACK else []
        self._opener = urllib.request.build_opener(_NoRedirect(), *own)

    def _send(self, method: str, url: str, data: bytes | None, headers: dict, timeout: float) -> tuple[int, bytes]:
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            try:
                with self._opener.open(request, timeout=timeout) as answer:
                    return answer.status, answer.read()
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, e.read()
        except Exception as e:                      # URLError, a timeout, a cut or garbled answer
            if isinstance(getattr(e, "reason", None), (ConnectionRefusedError, socket.gaierror)):      # nothing left this machine
                raise NotTaken("happywan_unreachable", "HappyWan cannot be reached (no connection)") from None
            raise Later("happywan_unreachable", f"HappyWan cannot be reached ({type(e).__name__})") from None

    def _call(self, method: str, path: str, *, data: bytes | None = None, timeout: float = 120) -> dict:
        headers = {**self._own, **({"Content-Type": "application/json"} if data is not None else {})}
        status, raw = self._send(method, self._url + path, data, headers, timeout)
        try:
            doc = json.loads(raw)
            if not isinstance(doc, dict):
                raise ValueError
        except ValueError:
            if status == 429:
                raise NotTaken("http_429", "HappyWan takes no more requests just now") from None
            if 300 <= status < 400:
                raise Barred("happywan_redirect", f"the gateway sent this install elsewhere (HTTP {status})") from None
            raise Later("happywan_unreachable", f"what answers for HappyWan is not it (HTTP {status})") from None
        if status == 200 and not doc.get("code"):
            return doc
        error = doc.get("error") if isinstance(doc.get("error"), dict) else {}
        code = str(doc.get("code") or error.get("code") or f"http_{status}")
        why = f"HappyWan said {code}: {_words(doc.get('message') or error.get('message') or '')}"
        if status in (401, 402, 403):
            raise Barred(code, why)
        if status == 429:
            raise NotTaken(code, why)
        if status >= 500:
            raise Later(code, why)
        raise Failed(code, why)

    def submit(self, request: dict) -> str:
        """The new task's id. Sent once: a lost answer is not asked again (see the module's note)."""
        doc = self._call("POST", CREATE, data=json.dumps(request, ensure_ascii=False).encode("utf-8"))
        task_id = str((doc.get("output") or {}).get("task_id") or "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", task_id):
            raise Later("happywan_unreachable", "what answers for HappyWan named no task")
        return task_id

    def task(self, task_id: str) -> dict:
        return self._call("GET", TASK + urllib.parse.quote(task_id, safe=""), timeout=60)

    def wait(self, task_id: str) -> dict:
        """The finished task, whatever its end. Later when it is not done in `patience_s` or the gateway stops answering: the task goes
        on there and is asked about again."""
        start, misses = time.monotonic(), 0
        while True:
            try:
                task, misses = self.task(task_id), 0
            except Later:
                misses += 1
                if misses >= MISSES:
                    raise
                task = {}
            if status(task) in DONE:
                return task
            if status(task) == LOST:
                raise Barred("task_unknown", f"HappyWan no longer knows task {task_id}: it may have been made and billed. Look it up in the "
                             "gateway's record before anything is asked again")
            if time.monotonic() - start >= self.patience_s:
                raise Later("happywan_slow", f"HappyWan has not finished the task yet ({status(task) or 'no answer'})")
            time.sleep(self.poll_s)

    def fetch(self, task: dict) -> bytes:
        """The made clip. Its address runs out: it is fetched as soon as the task is done. The key is not sent there."""
        url = str((task.get("output") or {}).get("video_url") or "")
        at = urllib.parse.urlparse(url)
        if not (at.scheme == "https" or (at.scheme == "http" and (at.hostname or "") in LOOPBACK)):
            raise Failed("no_output", "HappyWan says the task is done and names no clip")
        for left in range(MISSES - 1, -1, -1):
            try:
                got, raw = self._send("GET", url, None, {"User-Agent": AGENT}, 300)
            except Later:
                if not left:
                    raise
            else:
                if got == 200 and raw:
                    return raw
                if got in (403, 404):
                    raise Later("clip_expired", "the made clip's address no longer answers: the task is asked about again for a new one")
            if left:
                time.sleep(min(self.poll_s, 5))
        raise Later("clip_unreachable", "the made clip could not be fetched")


def connect() -> Wan:
    url, key = (os.environ.get(n, "") for n in NAMES)
    return Wan(url, key)


def status(task: dict) -> str:
    return str((task.get("output") or {}).get("task_status") or "").upper()


def why_failed(task: dict) -> str:
    out = task.get("output") or {}
    return f"{out.get('code') or status(task)}: {_words(out.get('message', ''))}"


def seconds_made(task: dict, set_aside: float) -> float:
    """What a finished task is billed for: the seconds made, as the gateway says; nothing for one that made nothing."""
    if status(task) != "SUCCEEDED":
        return 0
    says = (task.get("usage") or {}).get("output_video_duration", (task.get("usage") or {}).get("duration"))
    return float(says) if isinstance(says, (int, float)) and not isinstance(says, bool) and says > 0 else set_aside
