"""The Meta Graph API over plain HTTPS: one call at a time, paced, the token only in a header."""

import base64
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

API = "https://graph.facebook.com/v26.0/"
THROTTLE = {4, 17, 32, 613} | set(range(80000, 80015))
FATAL = {10, 102, 190, 200, 368}      # token, permission or a blocked account: nothing after it can work
PICTURE = 40_000                      # bytes of one thumbnail on the console
NO_CARD = 1359188                     # no payment method: no ad can be made, in whatever form


class MetaError(Exception):
    """Meta answered and said no."""

    def __init__(self, status, err):
        self.status, self.code, self.subcode, self.reset = status, err.get("code"), err.get("error_subcode"), 0
        self.text = (err.get("error_user_msg") or err.get("message") or "no message")[:300]
        super().__init__(f"Meta {self.code}/{self.subcode}: {self.text}")

    @property
    def fatal(self):
        return self.code in FATAL or 200 < (self.code or 0) < 300 or self.subcode == NO_CARD

    @property
    def throttled(self):
        return self.code in THROTTLE

    @property
    def gone(self):
        return self.code == 100 and self.subcode == 33      # no such object, or not ours to see


class OutOfTime(Exception):
    """The round's time is used up; the next one goes on."""


class Unknown(Exception):
    """No answer came. A write may or may not have happened; the next listing tells."""


def _enc(v):
    return v if isinstance(v, str) else json.dumps(v, separators=(",", ":"))


class Meta:
    def __init__(self, token, account, *, sleep=time.sleep, now=time.time, opener=urllib.request.urlopen, deadline=None):
        self.token, self.account = token, account if account.startswith("act_") else "act_" + account
        self.sleep, self.now, self.opener, self.deadline = sleep, now, opener, deadline
        self.full, self.used, self.next_at = False, 0.0, 0.0

    def _pace(self, points):
        """The lower access tier allows 60 points in 300 s (a read is 1, a write 3); the full tier is hardly slowed."""
        if self.deadline and max(self.now(), self.next_at) > self.deadline:
            raise OutOfTime("这一轮的时间用完了，下一轮接着做")
        if self.next_at > self.now():
            self.sleep(self.next_at - self.now())
        gap = (0.3 if self.full else 5.5) * points
        self.next_at = self.now() + (max(gap, 60) if self.used >= 75 else gap)

    def _headers(self, h):
        try:
            use = json.loads(h.get("X-Ad-Account-Usage") or "{}")
            self.used = float(use.get("acc_id_util_pct") or 0)
            self.full = use.get("ads_api_access_tier", "standard_access" if self.full else "") == "standard_access"
            return float(use.get("reset_time_duration") or 0)
        except (ValueError, AttributeError, TypeError):
            return 0

    def _once(self, method, path, params, files):
        url, data, headers = API + path, None, {"Authorization": "Bearer " + self.token}
        if method == "GET":
            url += "?" + urllib.parse.urlencode({k: _enc(v) for k, v in params.items()})
        elif files:
            mark = uuid.uuid4().hex
            head = f"--{mark}\r\nContent-Disposition: form-data; name="
            parts = [f'{head}"{k}"\r\n\r\n{_enc(v)}\r\n'.encode() for k, v in params.items()]
            for k, (name, raw, ctype) in files.items():
                parts += [f'{head}"{k}"; filename="{name}"\r\nContent-Type: {ctype}\r\n\r\n'.encode(), raw, b"\r\n"]
            data = b"".join(parts) + f"--{mark}--\r\n".encode()
            headers["Content-Type"] = "multipart/form-data; boundary=" + mark
        else:
            data = urllib.parse.urlencode({k: _enc(v) for k, v in params.items()}).encode()
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with self.opener(req, timeout=600 if files else 90) as r:
                self._headers(r.headers)
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            reset = self._headers(e.headers)
            try:
                err = json.loads(e.read()).get("error") or {}
            except (ValueError, AttributeError):
                err = {}
            x = MetaError(e.code, err)
            x.reset = reset
            raise x from None

    def call(self, method, path, params=None, files=None):
        write = method != "GET"
        for attempt in range(4):
            self._pace(3 if write else 1)
            try:
                return self._once(method, path, params or {}, files)
            except MetaError as e:
                if e.throttled and attempt < 3:
                    self.next_at = self.now() + min(max(e.reset, 300), 900)
                elif not write and attempt < 3 and (e.code in (1, 2) or e.status >= 500):
                    self.next_at = self.now() + 15 * (attempt + 1)
                elif write and not (e.fatal or e.throttled) and (e.code in (1, 2) or e.status >= 500):      # it may have been done all the same
                    raise Unknown(f"Meta 没给出结果（{e.status}），下一轮会查清楚") from None
                else:
                    raise
            except (OSError, ValueError, http.client.HTTPException) as e:
                if write or attempt == 3:
                    raise Unknown(f"Meta 没有回应（{type(e).__name__}），下一轮会查清楚") from None
                self.next_at = self.now() + 10 * (attempt + 1)
        raise AssertionError("unreachable")

    def get(self, path, **params):
        return self.call("GET", path, params)

    def post(self, path, body, files=None):
        return self.call("POST", path, body, files)

    def all(self, path, **params):
        rows, params = [], {"limit": 200, **params}
        while True:
            page = self.get(path, **params)
            if not isinstance(page.get("data"), list):
                raise Unknown("Meta 给的列表不完整，下一轮再读")
            rows += page["data"]
            paging = page.get("paging") or {}
            after = (paging.get("cursors") or {}).get("after")
            if not after or not paging.get("next"):
                return rows
            params["after"] = after

    def picture(self, url):
        """(type, bytes) of a small picture Meta points to, None when it cannot be had. It lies on another host: no token goes with it."""
        if not str(url).startswith("https://"):
            return None
        try:
            with self.opener(urllib.request.Request(url), timeout=20) as r:
                kind, raw = (r.headers.get("Content-Type") or "").split(";")[0], r.read(PICTURE + 1)
        except (OSError, ValueError, http.client.HTTPException):
            return None
        return (kind, raw) if kind in ("image/jpeg", "image/png", "image/webp", "image/gif") and len(raw) <= PICTURE else None

    def upload_image(self, raw):
        got = self.post(self.account + "/adimages", {"bytes": base64.b64encode(raw).decode()}).get("images") or {}
        return next(iter(got.values()))["hash"]

    def upload_video(self, raw, name):
        ctype = "video/quicktime" if name.endswith(".mov") else "video/mp4"
        return str(self.post(self.account + "/advideos", {"title": name}, {"source": (name, raw, ctype)})["id"])

    def video_cover(self, video):
        """The address of the frame Meta prefers, or None while it still works on the video."""
        state = (self.get(video, fields="status").get("status") or {}).get("video_status")
        if state == "error":
            raise MetaError(400, {"code": 0, "message": "Meta 处理不了这个视频"})
        if state != "ready":
            return None
        rows = self.get(video + "/thumbnails", fields="uri,is_preferred").get("data") or []
        best = [r for r in rows if r.get("is_preferred")] or rows
        return best[0]["uri"] if best else None


def mute(meta):
    """From here on nothing is written: a write is answered as if it had been done. Returns the list of what would have been sent."""
    ask, sent = meta.call, []

    def call(method, path, params=None, files=None):
        if method == "GET" and not path.startswith("dry"):
            return ask(method, path, params, files)
        if method == "GET":                         # of something that was never made
            return {"status": {"video_status": "ready"}, "data": [{"uri": "dry"}] if path.endswith("/thumbnails") else []}
        sent.append(path)
        return {"id": f"dry{len(sent)}", "images": {"dry": {"hash": "dry"}}}
    meta.call = call
    return sent
