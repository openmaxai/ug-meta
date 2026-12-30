"""Put a drawn page on the host's page service (zylos pages): register it once, open a link with a password, read it back.

    publish(uri, title, file, book, now_ms, duration="7d") -> {"ok", "unchecked", "link", "issue"}

`uri` and `title` name the page, `file` is the HTML the role wrote, `book` a JSON file of the role's own that remembers the registration and
the link (mode 0600: it holds the password). The page is registered once and later only its file is overwritten, so the address stays: registering
again would make a new page and end every old link, and nothing here unregisters. One `book` is for one `uri` and one `file`: a book of another
`uri` is refused, and a page whose file moves to another path needs a book of its own. `duration`: "7d" (renewed when less than 2 days are left) or
"permanent".

    ok         the link may be handed to people: it answered, or the check itself was turned away (then `unchecked` is true: a proxy said 403 / 429)
    link       {"url", "password", "expires_at": ms | None} when ok, else None
    issue      None, or {"key", "text"} for whoever installed the host, in Chinese, without the link or the password. Keys: pages_unavailable,
               book_other_page, pages_failed, link_not_https, link_unreadable, link_unchecked

It runs the component's own command line (`<zylos>/.claude/skills/pages/src/cli/pages.js`) with an argument list, no shell. Not imported by
`ug_console` itself: drawing a page needs none of this."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

TIMEOUT = 120
DAY_MS = 86_400_000
RENEW_DAYS = 2                      # 链接还剩不到这些天就换新的
DURATION, PERMANENT = "7d", "permanent"
PASSWORD_HEADER = "X-Zylos-Share-Password"
READ_TIMEOUT = 15.0
# urllib 自己的 `Python-urllib/3.x` 会被 CDN 的机器人规则用 403 挡掉，所以读回像浏览器一样报名字
READ_AGENT = "Mozilla/5.0 (compatible; link check)"
HTTPS_BASE = re.compile(r"^https://[^\s/]+(/[^\s]*)?$")
REFUSED = (403, 429)                # 前面的代理、CDN 规则或限流挡了这次自检：不说明浏览器看到了什么
TOKEN = re.compile(r"/s/([0-9a-f]{32})")


class PagesError(Exception):
    """页面服务说不行。文字里没有密码，可以原样告诉装机的人。"""


def _words(text: object, limit: int = 300) -> str:
    return " ".join(str(text).split())[:limit]


class Pages:
    def __init__(self, cli: tuple[str, ...], config: Path, cwd: Path | None = None, timeout: float = TIMEOUT):
        self.cli, self.config, self.cwd, self.timeout = tuple(cli), Path(config), cwd, timeout

    @classmethod
    def here(cls, env: dict | None = None) -> "Pages":
        """这台主机上的组件：`$ZYLOS_DIR`（缺省 ~/zylos）下的 .claude/skills/pages 和 components/pages。"""
        env = os.environ if env is None else env
        home = Path(env.get("ZYLOS_DIR") or Path(env.get("HOME") or Path.home()) / "zylos")
        skill = Path(env.get("ZYLOS_PAGES_DIR") or home / ".claude" / "skills" / "pages")
        data = Path(env.get("ZYLOS_PAGES_DATA_DIR") or home / "components" / "pages")
        cli = skill / "src" / "cli" / "pages.js"
        try:
            cli = cli.resolve(strict=True)           # 组件的命令行经符号链接启动会什么也不打印
        except OSError:
            pass
        return cls((shutil.which("node") or "node", str(cli)), data / "config.json", skill)

    def _config(self) -> dict | None:
        try:
            doc = json.loads(self.config.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return doc if isinstance(doc, dict) else None

    def public_base(self) -> str:
        base = (self._config() or {}).get("publicBaseUrl")
        return base.strip().rstrip("/") if isinstance(base, str) else ""

    def status(self) -> list[str]:
        problems = []
        if not Path(self.cli[-1]).is_file():
            problems.append("主机上没装 zylos-pages 组件，或找不到它的命令行")
        if self._config() is None:
            problems.append("组件的 config.json 读不到（没跑过它的安装后步骤）")
        elif not self.public_base():
            problems.append("组件的 config.json 里没设 publicBaseUrl（对外能打开的 https 地址）")
        elif not HTTPS_BASE.match(self.public_base()):
            problems.append("组件的 publicBaseUrl 不是 https 地址：分享链接只在 https 下能用")
        return problems

    def _run(self, args: list[str]) -> dict:
        try:
            p = subprocess.run([*self.cli, *args, "--json"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=self.timeout,
                               cwd=self.cwd, check=False)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise PagesError(f"页面服务没有应答（{type(e).__name__}）") from None
        try:
            doc = json.loads(p.stdout)
        except ValueError:
            doc = None
        if not (isinstance(doc, dict) and doc.get("ok")):
            said = (doc or {}).get("error") or (doc or {}).get("message") or (p.stderr.strip().splitlines() or ["没有说原因"])[-1]
            raise PagesError(_words(said))
        return doc

    def register(self, uri: str, file: Path, title: str) -> None:
        file = Path(file).resolve()
        folder = file.parent
        try:
            self._run(["allow-root", "add", str(folder), "--name", "r-" + hashlib.sha256(str(folder).encode()).hexdigest()[:10]])
        except PagesError as e:
            if not re.search(r"already|exists|duplicate", str(e), re.I):
                raise PagesError(f"允许页面所在的文件夹时：{e}") from None
        self._run(["register", "--source", str(file), "--uri", uri, "--title", title])

    def share(self, uri: str, duration: str = DURATION) -> dict:
        base = self.public_base()
        if not base:
            raise PagesError("组件的 config.json 里没设 publicBaseUrl")
        doc = self._run(["share", uri, "--duration", duration, "--password"])
        token = doc.get("tokenId") or (TOKEN.search(str(doc.get("shortUrl") or "")) or [None, None])[1]
        password = (doc.get("protection") or {}).get("password")
        expires = doc.get("expiresAt")
        if duration == PERMANENT:
            expires = None
        elif not isinstance(expires, (int, float)):
            raise PagesError("页面服务交回的分享没有到期时间")
        if not (token and password):
            raise PagesError("页面服务交回的分享没有链接标识或密码")
        return {"url": f"{base}/s/{token}", "token": token, "password": password, "expires_at": None if expires is None else int(expires)}


def origin(url: str) -> str | None:
    """scheme://主机[:端口]，和浏览器比的写法一样（默认端口省掉）；不是 http(s) 地址是 None。"""
    try:
        u = urlsplit(url)
        port = u.port
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or not u.hostname:
        return None
    host = f"[{u.hostname}]" if ":" in u.hostname else u.hostname
    return f"{u.scheme}://{host}" + ("" if port in (None, {"http": 80, "https": 443}[u.scheme]) else f":{port}")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):      # 密码头不跟着跳转走
        return None


def _send(url: str, headers: dict, timeout: float) -> tuple[int, dict]:
    """(状态码, {小写头名: [值…]})；网络上的错误抛 OSError。"""
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as res:
            return res.status, {k.lower(): res.headers.get_all(k) or [] for k in set(res.headers.keys())}
    except urllib.error.HTTPError as e:
        e.close()
        return e.code, {}
    except (ValueError, http.client.HTTPException) as e:
        raise OSError(type(e).__name__) from None


def read_link(url: str, password: str, timeout: float = READ_TIMEOUT, send=_send) -> dict | None:
    """None：浏览器打得开。否则 {"why": "frame_origin"|"not_read"|"refused", "detail": …}；refused（403、429）是前面的层把这次自检挡了，
    不能证明链接坏了，调用方说「没查成」，不说人打不开。只读一次、不读正文；返回里没有密码和链接。"""
    own = origin(url)
    if own is None:
        return {"why": "not_read", "detail": "链接不是 http(s) 地址"}
    try:
        status, headers = send(url, {PASSWORD_HEADER: password, "Accept": "text/html", "User-Agent": READ_AGENT}, timeout)
    except OSError as e:
        return {"why": "not_read", "detail": f"连不上（{type(e).__name__}）"}
    if status in REFUSED:
        return {"why": "refused", "detail": f"HTTP {status}"}
    if status != 200:
        return {"why": "not_read", "detail": f"HTTP {status}"}
    if headers.get("x-zylos-share-error"):
        return {"why": "not_read", "detail": "".join(c for c in headers["x-zylos-share-error"][0] if c.isalnum() or c == "_")[:40]}
    frames = [words[1:] for p in headers.get("content-security-policy", []) for d in p.split(";") if (words := d.split()) and words[0].lower() == "frame-src"]
    if not frames:
        return {"why": "not_read", "detail": "没有 frame-src：打开的不是分享页"}
    if all(any(s == "'self'" or origin(s) == own for s in sources) for sources in frames):
        return None
    return {"why": "frame_origin", "detail": "分享页的框架指向了别的地址"}


def _load(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _save(path: Path, doc: dict) -> None:
    """整份写、原子换、权限 0600（文件里有分享链接的密码）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    os.chmod(path, 0o600)


def _fail(key: str, text: str) -> dict:
    return {"ok": False, "unchecked": False, "link": None, "issue": {"key": key, "text": text}}


def publish(uri: str, title: str, file: Path, book: Path, now_ms: int, duration: str = DURATION, pages=None, read=read_link) -> dict:
    """See the top of this file. Never raises for what the page service says. `pages`, `read`: stand-ins for tests."""
    pages, book = pages or Pages.here(), Path(book)
    problems = pages.status()
    if problems:
        return _fail("pages_unavailable", "主机的页面服务现在用不了：" + "；".join(problems))
    doc = _load(book)
    if doc.get("registered") and doc.get("uri", uri) != uri:
        return _fail("book_other_page", f"这个文件记的是另一个页面（{doc['uri']}），不是 {uri}：两个页面要各用一个文件。")
    try:
        if not doc.get("registered"):
            pages.register(uri, file, title)                          # 只登记一次；覆盖文件不用再登记，也绝不注销再登记
            doc = {**doc, "uri": uri, "registered": True}
            _save(book, doc)
        link = doc.get("link")
        # 换了对外地址（装机的人改好了配置）、或只剩不到 RENEW_DAYS 天：换一条新的
        ends = (link or {}).get("expires_at")
        if not link or (ends is not None and ends <= now_ms + RENEW_DAYS * DAY_MS) or not link["url"].startswith(pages.public_base() + "/s/"):
            link = pages.share(uri, duration)
            _save(book, {**doc, "link": link})
    except PagesError as e:
        return _fail("pages_failed", f"登记或分享页面时页面服务说：{e}")
    if not HTTPS_BASE.match(link["url"]):
        return _fail("link_not_https", "页面的分享链接不是 https 地址，别人打不开：检查页面服务的 publicBaseUrl。")
    out = {"ok": True, "unchecked": False, "link": {k: link[k] for k in ("url", "password", "expires_at")}, "issue": None}
    why = read(link["url"], link["password"])
    if why is None:
        return out
    if why["why"] == "refused":
        return {**out, "unchecked": True, "issue": {"key": "link_unchecked", "text": f"读回自检被前面的层挡了（{why['detail']}），这次没查成，不知道链接坏没坏。"}}
    return _fail("link_unreadable", f"页面的分享链接用密码读不回来（{why['detail']}）。")
