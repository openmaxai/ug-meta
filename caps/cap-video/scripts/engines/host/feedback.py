"""`python3 scripts/host.py feedback`: an agent that runs a pack tells its maintainers what went wrong (a complaint) or what it
found that the pack does not know (a finding), as one confidential issue in the shared inbox project (agent-flow/engine#96,
the technical owner's decision of 2026-12-16; the kit's `feedback` verb, gone since kit 0.180.0, was the prior art: kit
2534b14^ kit/feedback.py, kit/issue_client.py).

    feedback(m, host, title, body, kind="complaint", transport=None) -> doc     (install.feedback is the same call)
    token_set(host, value, expires=None, issued_by=None) / token_clear(host) / token_status(host, today=None) -> doc
    inbox(m) -> Target | None ; settings(m) -> {inbox, repo} ; fingerprint(target, install_name, kind, title, body)

  where     the pack's skill-pack.toml `[feedback] inbox`: a project path on HOME (`group/sub/name`) or that project's
            https address (HOME: the ug GitLab holds the only inbox today; a full address names any other host, and
            the token is sent there only when that GitLab issued it: below).
            Nothing else: no fallback to `[feedback] repo` (the host's token is good for the inbox only), host.json is
            unchanged. None, or not one of those: flow_host_feedback_no_inbox.
  labels    complaint: agent-feedback, state-triage; finding: agent-finding, state-owner; both `repo-<short>`, the last
            part of `[feedback] repo` without `-skill-pack` (as the kit made it), else host.json `short`. Group labels the
            inbox already has: the token's role (Guest) cannot make one. Every issue is confidential: a Guest sees only
            the confidential issues it opened, so one customer's host never reads another's.
  checked   the title one line, 1..TITLE_MAX characters; the body 1..BODY_MAX; neither holds a secret's shape (SECRETS,
            the token itself among them), a line that is a GitLab quick action (`/word` at its start in any case,
            QUICK_ACTION: it would run as the token's user; `/usr/bin/x` is no quick action) nor an `@name` mention
            (MENTION, `@` not after a letter or digit: it would notify that person; an e-mail address is none), both
            looked for after HTML entities are decoded and carriage returns dropped, as GitLab does (`&#64;x`, `_@x_`
            and a quick action after a CR are refused; the common forms, not a copy of GitLab's renderer):
            flow_host_feedback_bad, nothing sent. Links are allowed. The engine checks shapes
            only: taking a client's words out is the pack's job before it calls this (it never claims to have scanned
            client terms).
  once      the fingerprint (sha256 of the inbox, the install name, the kind, the title and the body, whitespace collapsed;
            12 hex digits) is in the issue's title: two packs on one host never collapse into one issue. The pack's
            data folder keeps FEEDBACK {fingerprint: {iid, url, at}} (0600): a hit there is the same issue again,
            `duplicate: true`, nothing asked. Else the inbox is searched for the fingerprint in titles, open or closed:
            found, the same. Else one POST; when it fails (not refused) the inbox is searched once more before the
            failure is reported (the request may have made the issue). Only on this host: the token is a Guest's,
            which sees only the confidential issues it opened, so the same words from two hosts are two issues (meant:
            one customer's host never reads another's). The search reads titles only: an issue whose title a maintainer
            edited (the fingerprint gone) is found by the ledger alone. After the token is rotated (a new token is a
            new bot user, which cannot see the old one's confidential issues) the same holds for everything sent
            before: the ledger is then the only thing that knows them.
  token     one GitLab token for the whole host (the inbox's project access token, role Guest, scope `api`), kept by
            the host layer in the runner's data folder (`<home>/components/agent-flow/`, TOKEN, 0600; set with
            `host.py feedback-token set --stdin [--expires YYYY-MM-DD] [--host https://<GitLab>]`, the way
            `connections set --stdin` keeps a connection, but not per pack), with the GitLab that issued it (`host`,
            default HOME's). It is sent only in the PRIVATE-TOKEN header and only to that GitLab: an inbox on another
            host is flow_host_feedback_wrong_host before any request. It is never put into the pack's environment
            (install.environment), an argument or any output (`feedback-token status` says whether one is set, its
            issuer and its recorded expiry; a usage error of `feedback-token` echoes no value). What 0600 keeps out is
            other OS users only: the pack runs as the same user and calls this in its own process, so it could read
            the file; the trust is that a pack installed on the host does not.
  wire      stdlib urllib, HTTPS only, no proxy, no redirect (a redirect would carry the token elsewhere), TIMEOUT
            seconds per request, at most READ_MAX bytes of a reply read; a server's text is never passed on.

Every result is one JSON document: `ok`, `code`, `fingerprint` (once known); a success has `iid`, `url`, `duplicate`; a
failure has `retry` (true: keep it and send it again later; false: it will fail the same way until something is fixed)
and `text`. The engine keeps no queue: the pack's outbox stays the list of what is still to send.

  flow_host_feedback_sent         sent (ok); `recovered: true` when the POST failed and the search after it found it
  flow_host_feedback_duplicate    the same feedback is already an issue (ok): its iid and url
  flow_host_feedback_no_inbox     no usable `[feedback] inbox`                         retry false
  flow_host_feedback_no_token     no token set on this host                            retry true (once one is set)
  flow_host_feedback_wrong_host   the inbox is not on the GitLab that issued the token retry false
  flow_host_feedback_denied       HTTP 401, 403, 404, or a redirect: the token, its role or the inbox is wrong   retry false
  flow_host_feedback_unreachable  a timeout, no connection, HTTP 429 or 5xx            retry true
  flow_host_feedback_bad          the title or body refused (above), or HTTP 400 / 422 retry false

Doctor (checks.py, a pack with `[feedback] inbox`): no token, info; the inbox on another GitLab than the token's, warn
flow_host_feedback_wrong_host; a token file that cannot be read, warn; a recorded expiry 30 days off or nearer (or past),
warn flow_host_feedback_token_expiring (a project access token lives a year at most; 30 days after it expires GitLab
removes its bot user and its issues go to the ghost user).
"""

from __future__ import annotations

import hashlib
import html
import http.client
import json
import os
import re
import tempfile
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

from .install import data_dir
from .manifest import Manifest
from .zylos import Host

SENT, DUPLICATE = "flow_host_feedback_sent", "flow_host_feedback_duplicate"
NO_INBOX, NO_TOKEN, DENIED = "flow_host_feedback_no_inbox", "flow_host_feedback_no_token", "flow_host_feedback_denied"
UNREACHABLE, BAD = "flow_host_feedback_unreachable", "flow_host_feedback_bad"
EXPIRING = "flow_host_feedback_token_expiring"
WRONG_HOST = "flow_host_feedback_wrong_host"
KINDS = {"complaint": ("agent-feedback", "state-triage"), "finding": ("agent-finding", "state-owner")}
HOME = "git.coco.xyz"             # a bare project path in `[feedback] inbox` is on it: the ug GitLab holds the only inbox
                                  # today; a full https address in `inbox` names any other host
PACK_FILE = "skill-pack.toml"
FEEDBACK = "feedback.json"        # in the pack's data folder: {fingerprint: {iid, url, at}}
RUNNER = "agent-flow"             # the runner's component (checks.RUNNER): its data folder is the host-wide one
TOKEN = "feedback-token.json"     # in it: {token, host, expires, set}, 0600
TITLE_MAX, BODY_MAX = 200, 20000  # characters; GitLab's own title limit is 255, the fingerprint and the pack's name go with it
TIMEOUT, READ_MAX = 20.0, 2_000_000
EXPIRY_WARN = 30                  # days
DENIED_STATUS = (401, 403, 404)
SECRETS = (                       # shapes only (engines/release/gitleaks.toml has the release scan's full set)
    re.compile(r"\bglpat-[0-9A-Za-z_-]{20,}"), re.compile(r"\bgl(?:ptt|dt|rt|cbt|soat|ffct|imt|agent)-[0-9A-Za-z_-]{20,}"),
    re.compile(r"\bgh[pousr]_[0-9A-Za-z]{30,}"), re.compile(r"\bgithub_pat_[0-9A-Za-z_]{30,}"),
    re.compile(r"(?<![0-9A-Za-z])sk-[0-9A-Za-z_-]{20,}"), re.compile(r"\bxox[abpr]-[0-9A-Za-z-]{10,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), re.compile(r"\bya29\.[0-9A-Za-z_-]{20,}"),
    re.compile(r"GOCSPX-[0-9A-Za-z_-]{20,}"),
    re.compile(r"1//0[0-9A-Za-z_-]{40,}"), re.compile(r"(?<![0-9A-Za-z])EAA[0-9A-Za-z]{80,}"),
    re.compile(r"\beyJ[0-9A-Za-z_-]{10,}\.eyJ[0-9A-Za-z_-]{10,}\.[0-9A-Za-z_-]{10,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY"), re.compile(r"(?i)\bbearer\s+[0-9A-Za-z._~+/-]{20,}"),
    re.compile(r"(?i)(?:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*\S{8,}"),
)
# GitLab runs `/close`, `/Label ~x`... as the token's user, in any case (its extractor matches with IGNORECASE); it
# drops `\r` before matching, so `ok\n\r/close` runs too: checked on _seen(text)
QUICK_ACTION = re.compile(r"^/[a-z_]+(?:\s|$)", re.M | re.I)
# an @name pings that person or group: GitLab looks at the rendered text, where `_` is emphasis (`_@x_`, `__@x__`) and
# `&#64;` is `@`; so `@` after anything but a letter or digit is one (`（@x）`, `cc:@x`, `找@x`, `foo_@x`: the safe side),
# checked on _seen(text); an e-mail address (`name@example.com`, `@` after a letter or digit) is no mention, nor `＠`
MENTION = re.compile(r"(?<![A-Za-z0-9])@[A-Za-z0-9_]")
PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
SHORT = re.compile(r"[a-z0-9][a-z0-9._-]*")
HOSTNAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")

# transport(method, url, headers, data, timeout) -> (status, body bytes); raises Unreachable when no answer came
Transport = Callable[[str, str, dict, "bytes | None", float], "tuple[int, bytes]"]


class Unreachable(Exception):
    """No HTTP answer: a timeout, a refused connection, a name that does not resolve. Its text is the error's kind only."""


@dataclass(frozen=True)
class Target:
    base: str            # https://<host>[:port]
    project: str         # group/sub/name

    def issues(self) -> str:
        return f"{self.base}/api/v4/projects/{urllib.parse.quote(self.project, safe='')}/issues"

    def __str__(self) -> str:
        return f"{self.base}/{self.project}"


def settings(m: Manifest) -> dict:
    """skill-pack.toml's `[feedback]` (empty when the file or the table is not there)."""
    try:
        doc = tomllib.loads((m.root / PACK_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise ValueError(f"{m.root / PACK_FILE} cannot be read: {e}") from None
    fb = doc.get("feedback")
    return fb if isinstance(fb, dict) else {}


def parse(value: object) -> Target | None:
    """`group/sub/name` (on HOME) or `https://<host>[:port]/group/sub/name` with no login, query or fragment; else None."""
    text = str(value or "").strip()
    if not text:
        return None
    if "://" not in text:
        text = f"https://{HOME}/{text.strip('/')}"
    try:
        u = urllib.parse.urlsplit(text)
        host, port = u.hostname or "", u.port
    except ValueError:
        return None
    parts = u.path.strip("/").removesuffix(".git").split("/")
    if (u.scheme != "https" or not HOSTNAME.fullmatch(host) or u.username or u.password or u.query or u.fragment
            or len(parts) < 2 or not all(PART.fullmatch(p) for p in parts) or (port is not None and not 1 <= port <= 65535)):
        return None
    return Target(f"https://{u.netloc.lower()}", "/".join(parts))


def inbox(m: Manifest) -> Target | None:
    return parse(settings(m).get("inbox"))


def short(m: Manifest) -> str:
    """`repo-<short>`'s short: the last part of `[feedback] repo` without `-skill-pack` (the kit's rule), else host.json
    `short`."""
    repo = parse(settings(m).get("repo"))
    name = repo.project.rsplit("/", 1)[-1].lower().removesuffix("-skill-pack") if repo else ""
    return name if SHORT.fullmatch(name) else str(m.doc.get("short", "")).lower()


def labels(m: Manifest, kind: str) -> list[str]:
    s = short(m)
    return [*KINDS[kind], *([f"repo-{s}"] if SHORT.fullmatch(s) else [])]


def _norm(text: str) -> str:
    return " ".join(text.split())


def fingerprint(target: Target, install_name: str, kind: str, title: str, body: str) -> str:
    """Two packs on one host sending the same words are two issues: the install name is part of it."""
    key = "|".join((str(target), install_name, kind, _norm(title), _norm(body)))
    return "fb-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def _seen(text: str) -> str:
    """The text as GitLab reads it for quick actions and mentions: HTML entities decoded (`&#64;` is `@`), CRs gone."""
    return html.unescape(text).replace("\r", "")


def problems(title: str, body: str, token: str | None = None) -> list[str]:
    """Why the title or body is refused (flow_host_feedback_bad), each a short phrase that quotes none of the text."""
    out = []
    for name, text, most in (("title", title, TITLE_MAX), ("body", body, BODY_MAX)):
        if not text.strip():
            out.append(f"the {name} is empty")
        elif len(text) > most:
            out.append(f"the {name} is {len(text)} characters, at most {most}")
        if any(p.search(text) for p in SECRETS) or (token and token in text):
            out.append(f"the {name} holds what looks like a secret (a key, a token, a password)")
        seen = _seen(text)
        if QUICK_ACTION.search(seen):
            out.append(f"a line of the {name} is a GitLab quick action (/word at its start): reword it so none is")
        if MENTION.search(seen):
            out.append(f"the {name} mentions someone (@name), which would notify them: drop the @")
    if "\n" in title.strip() or "\r" in title:
        out.append("the title is more than one line")
    return out


# -- the host-wide token --------------------------------------------------------------------------------------------

def token_path(host: Host) -> Path:
    return host.data_dir(RUNNER) / TOKEN


def _write_private(path: Path, obj) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _token(host: Host) -> dict | None:
    try:
        doc = json.loads(token_path(host).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError:
        raise ValueError(f"{token_path(host)} is not JSON: set the token again (feedback-token set --stdin)") from None
    return doc if isinstance(doc, dict) and isinstance(doc.get("token"), str) and doc["token"] else None


def issuer(value: object) -> str | None:
    """`https://<host>[:port]` of a GitLab, lower case, nothing after it; else None."""
    try:
        u = urllib.parse.urlsplit(str(value or "").strip().rstrip("/"))
        name, port = u.hostname or "", u.port
    except ValueError:
        return None
    if (u.scheme != "https" or not HOSTNAME.fullmatch(name) or u.username or u.password or u.path or u.query
            or u.fragment or (port is not None and not 1 <= port <= 65535)):
        return None
    return f"https://{u.netloc.lower()}"


def token_set(host: Host, value: str, expires: str | None = None, issued_by: str | None = None,
              now: str | None = None) -> dict:
    """Keep the host's token and the GitLab that issued it (`issued_by`, default HOME): it is only ever sent there. No
    value is echoed in a refusal, the expiry's either (a token pasted in its place would be printed)."""
    value = value.strip()
    if not value or not re.fullmatch(r"[\x21-\x7e]{8,512}", value):
        raise ValueError("the token is empty or not one word of 8 to 512 printable characters: give it on stdin")
    if expires is not None:
        try:
            date.fromisoformat(expires)
        except ValueError:
            raise ValueError("--expires is not a date YYYY-MM-DD (the value is not shown)") from None
    at = issuer(issued_by or f"https://{HOME}")
    if at is None:
        raise ValueError("--host is not a GitLab's https://<host>[:port] with nothing after it (the value is not shown)")
    _write_private(token_path(host), {"token": value, "host": at, "expires": expires,
                                      "set": now or datetime.now(timezone.utc).isoformat(timespec="seconds")})
    return token_status(host)


def token_clear(host: Host) -> dict:
    token_path(host).unlink(missing_ok=True)
    return token_status(host)


def token_status(host: Host, today: date | None = None) -> dict:
    """Whether a token is set, when, and its recorded expiry with the days left; never the value."""
    doc = _token(host)
    if doc is None:
        return {"set": False, "host": None, "expires": None, "days_left": None}
    exp, left = doc.get("expires"), None
    if exp:
        try:
            left = (date.fromisoformat(exp) - (today or datetime.now(timezone.utc).date())).days
        except ValueError:
            exp = None
    return {"set": True, "host": token_host(doc), "since": doc.get("set"), "expires": exp, "days_left": left}


def token_host(doc: dict) -> str:
    """The GitLab the token was issued by (a file from before it was recorded: HOME's)."""
    return issuer(doc.get("host")) or f"https://{HOME}"


# -- the wire -------------------------------------------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):              # a redirect would carry the token to another host: its 3xx stands
        return None


def _build_opener() -> urllib.request.OpenerDirector:
    """No proxy (not even one the environment names: the token goes to the inbox's host or nowhere), no redirect."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


_OPENER = _build_opener()


def _urllib(method: str, url: str, headers: dict, data: bytes | None, timeout: float) -> tuple[int, bytes]:
    if not url.startswith("https://"):
        raise Unreachable("not https")
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            return r.status, r.read(READ_MAX)
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as e:   # timeout, refused, DNS, TLS,
        raise Unreachable(type(getattr(e, "reason", e)).__name__) from None                # a broken reply: the kind only


def _own_url(target: Target, url: object) -> str:
    """The issue's link when the server gave one on the inbox's own host, holding nothing a terminal would act on."""
    return url if isinstance(url, str) and len(url) <= 300 and url.startswith(target.base + "/") and \
        re.fullmatch(r"[\x21-\x7e]+", url) else ""


class _Failed(Exception):
    def __init__(self, code: str, retry: bool, text: str, status: int | None = None):
        super().__init__(text)
        self.code, self.retry, self.text, self.status = code, retry, text, status


def _status_failure(what: str, status: int) -> _Failed:
    if status in DENIED_STATUS or 300 <= status < 400:
        return _Failed(DENIED, False, f"{what}: HTTP {status}: the token is refused, below the role it needs, or the inbox "
                       "is not that project (fix the token with feedback-token set --stdin, or [feedback] inbox)", status)
    if status == 429 or status >= 500:
        return _Failed(UNREACHABLE, True, f"{what}: HTTP {status}: the server is busy or down; send it again later", status)
    if status in (400, 422):
        return _Failed(BAD, False, f"{what}: HTTP {status}: the server refused the issue as written", status)
    return _Failed(UNREACHABLE, True, f"{what}: HTTP {status}", status)


def _call(transport: Transport, what: str, method: str, url: str, token: str, payload: dict | None = None) -> object:
    headers = {"PRIVATE-TOKEN": token, "User-Agent": _agent(), "Accept": "application/json"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    try:
        status, raw = transport(method, url, headers, data, TIMEOUT)
    except Unreachable as e:
        raise _Failed(UNREACHABLE, True, f"{what}: no answer ({e})") from None
    if status not in (200, 201):
        raise _status_failure(what, status)
    try:
        return json.loads(raw[:READ_MAX])
    except (ValueError, RecursionError):
        raise _Failed(UNREACHABLE, True, f"{what}: the reply is not JSON") from None


def _agent() -> str:
    """Not urllib's own `Python-urllib/3.x`, which an edge in front of the server may refuse (the kit's #193)."""
    from . import __version__
    return f"agent-flow-host/{__version__}"


def _find(transport: Transport, target: Target, token: str, fp: str) -> dict | None:
    """The issue, open or closed, whose title holds `fp` as a word (the server's search is a substring one)."""
    q = urllib.parse.urlencode({"search": fp, "in": "title", "state": "all", "per_page": 20})
    doc = _call(transport, "search", "GET", f"{target.issues()}?{q}", token)
    if not isinstance(doc, list):
        raise _Failed(UNREACHABLE, True, "search: the reply is not a list of issues")
    for d in doc:
        if isinstance(d, dict) and isinstance(d.get("iid"), int) and fp in str(d.get("title") or "").split():
            return {"iid": d["iid"], "url": _own_url(target, d.get("web_url"))}
    return None


# -- the verb -------------------------------------------------------------------------------------------------------

def _ledger(m: Manifest, host: Host) -> tuple[Path, dict]:
    path = data_dir(m, host) / FEEDBACK
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        doc = {}
    except ValueError:
        raise ValueError(f"{path} is not JSON") from None
    return path, doc if isinstance(doc, dict) else {}


def _keep(m: Manifest, host: Host, fp: str, issue: dict) -> None:
    path, doc = _ledger(m, host)
    doc[fp] = {**issue, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _write_private(path, doc)


def _fail(code: str, retry: bool, text: str, **more) -> dict:
    return {"ok": False, "code": code, "retry": retry, "text": text, **more}


def feedback(m: Manifest, host: Host, title: str, body: str, kind: str = "complaint",
             transport: Transport | None = None) -> dict:
    """Send one complaint or finding to the inbox at most once (the module's doc); never raises for what the server or
    the network does (a refusal or failure is the document's `code`, with `retry`)."""
    transport = transport or _urllib
    if kind not in KINDS:
        return _fail(BAD, False, f"kind {kind!r}: one of {', '.join(KINDS)}")
    try:
        given = settings(m).get("inbox")
    except ValueError as e:
        return _fail(NO_INBOX, False, str(e))
    target = parse(given)
    if target is None:
        return _fail(NO_INBOX, False, (f"{PACK_FILE} [feedback] inbox is not a project path (group/name) or its https "
                                       "address" if given else f"{PACK_FILE} has no [feedback] inbox: nowhere to send it")
                     + " (the pack's own repository is not used)")
    title, body = title.strip(), body.strip()
    doc = _token(host)
    token = doc["token"] if doc else None
    bad = problems(title, body, token)
    if bad:
        return _fail(BAD, False, "; ".join(bad) + ". Nothing was sent")
    fp = fingerprint(target, m.install_name, kind, title, body)
    _, kept = _ledger(m, host)
    if isinstance(kept.get(fp), dict) and isinstance(kept[fp].get("iid"), int):
        return {"ok": True, "code": DUPLICATE, "fingerprint": fp, "duplicate": True, "iid": kept[fp]["iid"],
                "url": kept[fp].get("url", ""), "inbox": str(target), "text": "sent before from this host (feedback.json)"}
    if token is None:
        return _fail(NO_TOKEN, True, f"no feedback token is set on this host: python3 {m.root / 'scripts' / 'host.py'} "
                     "feedback-token set --stdin (keep it and send it again once one is)", fingerprint=fp)
    if target.base != token_host(doc):                    # before any request: the token goes to its issuer only
        return _fail(WRONG_HOST, False, f"[feedback] inbox is on {target.base}, and this host's feedback token was issued "
                     f"by {token_host(doc)}: nothing was sent (fix the inbox, or set a token of that GitLab with "
                     "feedback-token set --stdin --host)", fingerprint=fp)
    tagged = labels(m, kind)
    try:
        found = _find(transport, target, token, fp)
        if found:
            _keep(m, host, fp, found)
            return {"ok": True, "code": DUPLICATE, "fingerprint": fp, "duplicate": True, **found, "inbox": str(target),
                    "text": "the same feedback is already an issue in the inbox"}
        payload = {"title": f"{short(m) or m.install_name}: {title} {fp}",
                   "description": f"{body}\n\n---\n{m.install_name} {m.version} · {kind} · {fp}",
                   "labels": ",".join(tagged), "confidential": True}
        try:
            made = _call(transport, "create", "POST", target.issues(), token, payload)
            if not isinstance(made, dict) or not isinstance(made.get("iid"), int):
                raise _Failed(UNREACHABLE, True, "create: the reply is not an issue")
            issue, recovered = {"iid": made["iid"], "url": _own_url(target, made.get("web_url"))}, False
        except _Failed as e:
            if e.code == DENIED:
                raise
            try:                                          # the request may have made it before it failed: look once more
                issue = _find(transport, target, token, fp)
            except _Failed:
                issue = None
            if issue is None:
                raise
            recovered = True
    except _Failed as e:
        return _fail(e.code, e.retry, e.text, fingerprint=fp, **({"status": e.status} if e.status else {}))
    _keep(m, host, fp, issue)
    return {"ok": True, "code": SENT, "fingerprint": fp, "duplicate": False, **issue, "inbox": str(target),
            "labels": tagged, **({"recovered": True} if recovered else {})}
