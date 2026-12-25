"""verify-prod-ready: a pack that calls the ug MCP server remotely releases only once PROD serves what it
calls: the server answers at PROD's one address and lists the pack's tools there (deploy the server first, smoke it, then release).

Applies when skill-pack.toml `[core] mode = "remote"`; any other pack passes with one line, except a mode that is neither "local"
nor "remote" (the entry refuses it, so it fails). The ug MCP server's PROD address is one fixed address, https://openmax.com/ug/mcp
(PROD_URL; the gateway routes it to the current release, and server changes stay backward-compatible); the per-minor
paths /vX.Y/mcp are being retired. ug-mcp-call has PROD_URL built in from mcp-server v0.7.1 on (ENTRY_FROM).
The entry is the release tag uv.lock resolves ug-mcp-call to (`tag` or `rev`;
every mcp-server distribution when ug-mcp-call is not in uv.lock, the oldest one counting), and it must be v0.7.1 or later: an
older one does not have PROD_URL built in (v0.7.0 connects to its built-in /v0.7/mcp, which PROD no longer serves; v0.5.4-v0.6.x
to the address the pack writes in [core.endpoints], which this check skips; older ones reach no PROD). Below it a tag pipeline
fails, anywhere else it is a warning and the check stops there (the steps below are the v0.7.1 entry's). Off mainline (a trial
branch) a distribution locked at any other ref is a note and the check stops there; on mainline it fails.

The deployed release is not compared by number: the server's serverInfo.version (server/discover) is the ug-mcp-server
distribution's own version (0.3.0 in release v0.7.0), which uv.lock does not lock (it would take reading mcp-server at the locked
tag). Step 2 compares the tools instead: tools/list shows each tool's inputSchema and outputSchema as its declaration has them
(mcp-server bundle.public_tool), so every top-level property the installed declaration (the locked tag's) names must be on PROD
too: a server older than the locked release fails when that release added a tool or a top-level input or output field. Changes
below the top level, enum values and `required` are not compared; without an installed declaration only one tool per module is.

0. The environment and endpoint the pack's entry (ug_mcp_server.call.choose) picks on a user's host, before any request
   (endpoint_problem). A malformed [core.endpoints], endpoint or env (not "int" / "prod") fails anywhere, and so does what the entry
   refuses as config at connect in any environment: its reading of [core] (read_core: a key other than mode, modules, endpoint,
   env, endpoints; a module name that is not lowercase letters and digits; an empty [core.endpoints] or one naming another
   environment, an address neither https:// nor http:// to this machine, endpoint and [core.endpoints] both, an env without an
   address in [core.endpoints], env with the single endpoint). An address with a user name or password fails anywhere too:
   remote_key refuses it (config) in the environment that chooses it. The key's prefix chooses the environment (ugmk_live_ prod) and
   the entry connects to that environment's built-in address (PROD's is PROD_URL); a pack endpoint off this machine is not used.
   [core] env, when written, is a cross-check against the key, and so is the host of the pack's only endpoint when it is int's or
   prod's (named_env).
   - A prod address off this machine ([core.endpoints] prod, or the only endpoint on prod's host) that is not PROD_URL fails
     anywhere: PROD keeps no other address (a /vX.Y/mcp path being retired is the usual case).
   - A pack endpoint off this machine fails a tag pipeline (the release writes none) and is a warning elsewhere; on a tag a single
     endpoint or [core.endpoints] prod on this machine fails too (a live key never goes there), and env must be written as "prod":
     until every prod host has a ugmk_live_ key, an old prod key meets it as config instead of going to int (mcp-server v0.7.0
     CHANGELOG, deploy order 2). The environment itself is the host's: the prod key it installs; this step guarantees the pack does
     not override it.
1. No key: a JSON-RPC tools/list to PROD_URL with no Authorization. 401 = the server is deployed there (it asks for a key); 404 =
   not: a tag pipeline fails, anywhere else it is a warning (a pack developed against int is not held up; its release is). Any
   other status fails with it.
2. With the key: when UG_MCP_KEY_RELEASE_CHECK is set (a protected group CI variable holding a PROD key), tools/list with it, every
   page, and every tool of the pack's [core] modules must be listed: the exact names of the installed declaration
   (ug_mcp_server/decl/<module>/tools.json), each with every top-level input and output property it declares, when it is installed
   (a malformed one fails), else at least one `<module>_` tool per module. A tool or a declared field missing fails a tag pipeline
   and is a warning elsewhere (like 404); so does a declared tool PROD no longer lists (retired): the pack then bumps its mcp-server
   dependency instead. Without the variable a tag pipeline fails (the tools cannot be confirmed); elsewhere only step 1 runs. PROD takes ugmk_live_ keys only: another key is not sent, and fails a tag
   pipeline (a warning elsewhere).

No usable answer (no HTTP answer, or HTTP 5xx / 429; after one retry; TIMEOUT bounds each socket operation, not a whole request) fails a tag pipeline and is a warning anywhere else: an MR or a
local `make ci` is not held up by PROD being unreachable, a release is. The key is never printed: no message carries it, a header or
what the server sent back.

The requests follow ug_mcp_server.call.RemoteTransport.post (MCP Streamable HTTP 2026-07-28: protocol version header and _meta,
Mcp-Method, a named User-Agent since Cloudflare in front of openmax.com answers urllib's default with 403 / 1010, no redirect
followed). It is not imported: the template and a pack's CI environment need not have ug-mcp-call installed for this check to run,
and the check needs the raw HTTP status, which RemoteTransport turns into a CoreError.
"""

from __future__ import annotations

import http.client
import importlib.util
import json
import os
import re
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .common import Finding, mainline, read
from .repo import RELEASE, git_source, lock_entries

PROD_URL = "https://openmax.com/ug/mcp"   # PROD's one address, built into ug-mcp-call from ENTRY_FROM on
PROD_HOST = "openmax.com"                  # ug_mcp_server.call.PROD_HOSTS
INT_HOSTS = ("ug-mcp-int.coco.xyz", "cws-int.coco.xyz")   # ug_mcp_server.call.INT_HOSTS (v0.7.0) and int's fixed address's host
ENTRY_FROM = (0, 7, 1)   # the first mcp-server release whose ug-mcp-call has PROD_URL built in
LOOPBACK = ("127.0.0.1", "localhost", "::1")                 # ug_mcp_server.call.LOOPBACK: this machine
ENVS = ("int", "prod")                                       # ug_mcp_server.call.ENVS
MODES = ("local", "remote")                                  # ug_mcp_server.call.MODES
CORE_KEYS = ("mode", "modules", "endpoint", "env", "endpoints")   # the keys ug_mcp_server.call.read_core knows
LIVE = "ugmk_live_"      # from v0.7 the prefix of a prod key (ug_mcp_server.call.key_kind): PROD's server takes no other
ENDPOINT = PROD_URL                                          # where the probes go (a stub in the tests)
MCP_SERVER = "/ug/base/mcp-server.git"   # the path of its git URL, whatever the host
KEY_VARIABLE = "UG_MCP_KEY_RELEASE_CHECK"
MCP_VERSION = "2026-07-28"   # ug_mcp_server.call.MCP_VERSION
USER_AGENT = "ug-pack-standards-verify-prod-ready/1"
BEARER = re.compile(r"[A-Za-z0-9._~+/-]+=*")   # RFC 6750 2.1 b64token (ug_mcp_server.call.BEARER): nothing that could add a header
TIMEOUT = 10.0     # seconds per socket operation (connect, each read): not a deadline for a whole request
ATTEMPTS = 2       # no usable answer (network error, 5xx, 429) is retried once
MAX_BODY = 8 << 20  # bytes read from one answer
MAX_PAGES = 100     # tools/list pages followed
_sleep = time.sleep


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """No redirect is followed: urllib would send Authorization to wherever Location points. A 3xx stays an HTTP status."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102 - urllib's hook
        return None


class _Unreachable(Exception):
    """No usable answer: refused, unresolved, TLS, timed out, hung up, or HTTP 5xx / 429."""


class _BadDeclaration(Exception):
    """An installed tools.json that does not list its tools' names."""


def _busy(status: int) -> bool:
    """PROD answered but not usefully (an outage or a rate limit): treated like no answer."""
    return status >= 500 or status == 429


def _post(endpoint: str, method: str, params: dict, rid: int, key: str | None) -> tuple[int, str, bytes]:
    """(status, content type, body) of one JSON-RPC POST; _Unreachable after ATTEMPTS tries without a usable answer."""
    message = {
        "jsonrpc": "2.0",
        "id": rid,
        "method": method,
        "params": {
            **params,
            "_meta": {"io.modelcontextprotocol/protocolVersion": MCP_VERSION, "io.modelcontextprotocol/clientCapabilities": {}},
        },
    }
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": MCP_VERSION,
        "Mcp-Method": method,
        "User-Agent": USER_AGENT,
    }
    if key:
        headers["Authorization"] = f"Bearer {key}"
    opener = urllib.request.build_opener(_NoRedirect)
    data = json.dumps(message).encode("utf-8")
    for attempt in range(ATTEMPTS):
        req = urllib.request.Request(endpoint, data=data, headers=headers, method="POST")
        try:
            with opener.open(req, timeout=TIMEOUT) as resp:
                return resp.status, resp.headers.get_content_type(), resp.read(MAX_BODY)
        except urllib.error.HTTPError as e:
            try:
                body = e.read(MAX_BODY)
            except OSError:
                body = b""
            finally:
                e.close()
            if not _busy(e.code):
                return e.code, (e.headers.get_content_type() if e.headers else ""), body
            reason = f"HTTP {e.code}"   # the status only: never what the server sent back
        except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
            reason = type(getattr(e, "reason", e)).__name__   # the kind only: never a header, never the request
        if attempt + 1 == ATTEMPTS:
            raise _Unreachable(reason) from None
        _sleep(2.0)
    raise AssertionError("unreachable")


def _answer(kind: str, body: bytes, rid: int) -> dict | None:
    """The JSON-RPC response to `rid` in a JSON or event-stream body, else None."""
    try:
        text = body.decode("utf-8")
        if kind == "text/event-stream":
            events, lines = [], []
            for line in text.splitlines() + [""]:
                if line == "":
                    if lines:
                        events.append("\n".join(lines))
                    lines = []
                elif line.startswith("data:"):
                    lines.append(line[6:] if line.startswith("data: ") else line[5:])
            docs = [json.loads(e) for e in events if e.strip()]
        else:
            docs = [json.loads(text)]
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    return next((d for d in docs if isinstance(d, dict) and d.get("id") == rid), None)


def server_releases(root: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """([(distribution, "X.Y.Z")] of every uv.lock entry of an mcp-server distribution at a release tag (`tag` or `rev`: what uv.lock
    resolved, not what pyproject.toml asks for), [distributions with an entry at anything else]). Every entry counts: uv.lock lists a
    distribution once per resolution when it forks on markers."""
    releases, other = [], []
    for pkg in sorted(lock_entries(root), key=lambda p: p["name"]):
        g = git_source(pkg)
        if not g or urllib.parse.urlsplit(g[0]).path != MCP_SERVER:
            continue
        ref = g[1].get("tag") or g[1].get("rev") or g[1].get("branch") or ""
        if RELEASE.fullmatch(ref):
            releases.append((pkg["name"], ref[1:]))
        elif pkg["name"] not in other:
            other.append(pkg["name"])
    return releases, other


def _version(release: str) -> tuple[int, ...]:
    return tuple(int(n) for n in release.split("."))


def _properties(tool: dict, schema: str) -> set[str] | None:
    """The top-level property names of a tool's inputSchema / outputSchema (none written: empty), or None when it is not an object
    schema with a properties table."""
    doc = tool.get(schema, {})
    if not isinstance(doc, dict):
        return None
    props = doc.get("properties", {})
    return set(props) if isinstance(props, dict) else None


def declared_tools(module: str) -> dict[str, tuple[set[str], set[str]]] | None:
    """{tool name: (input property names, output property names)} of the installed declaration ug_mcp_server/decl/<module>/tools.json
    (ug-mcp-decl-<module>), or None when it is not installed. _BadDeclaration when it is installed but does not name every tool or a
    schema is not an object with a properties table: a weaker check is not silently used instead."""
    try:
        spec = importlib.util.find_spec("ug_mcp_server")
    except (ImportError, ValueError):
        return None
    for base in (spec.submodule_search_locations or []) if spec else []:
        p = Path(base) / "decl" / module / "tools.json"
        if not p.exists():
            continue
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            raise _BadDeclaration(str(p)) from None
        tools = doc.get("tools") if isinstance(doc, dict) else None
        if not isinstance(tools, list) or not tools or \
                not all(isinstance(t, dict) and isinstance(t.get("name"), str) and t["name"] for t in tools):
            raise _BadDeclaration(str(p))
        out = {}
        for t in tools:
            inputs, outputs = _properties(t, "inputSchema"), _properties(t, "outputSchema")
            if inputs is None or outputs is None:
                raise _BadDeclaration(str(p))
            out[t["name"]] = (inputs, outputs)
        return out
    return None


def _remote_url(url: str) -> bool:
    """https://, or http:// to this machine only (ug_mcp_server.call._remote_url)."""
    try:
        parts = urllib.parse.urlsplit(url)
        return bool(parts.hostname) and (parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOOPBACK))
    except ValueError:
        return False


def endpoint_problem(core: dict, release: str, tag: bool) -> tuple[str | None, list[str]]:
    """(why the environment or endpoint skill-pack.toml [core] writes fails the check before any request, or None; what it only warns
    about): step 0 of the module docstring, for the entry at `release` (v0.7.1 or later)."""
    endpoints = core.get("endpoints")
    if endpoints is not None and not isinstance(endpoints, dict):
        return "[core.endpoints] 不是一张表（写 int = \"…\"、prod = \"…\"）", []
    written = [(f"[core.endpoints] {k}", v) for k, v in (endpoints or {}).items()]
    if "endpoint" in core:
        written.append(("[core] endpoint", core["endpoint"]))
    for where, url in written:
        if not isinstance(url, str):
            return f"{where} 不是一个字符串：把地址包在 TOML 引号里", []
    env = core.get("env")
    if env is not None and env not in ENVS:
        return f"[core] env 只能是 \"int\" 或 \"prod\"，当前值 {env!r} 无效：按目标环境改成 \"int\" 或 \"prod\"", []
    single = core.get("endpoint")
    # what the entry refuses as config at connect, in any environment: its reading of [core] (ug_mcp_server.call.read_core; mode and
    # modules: prod_ready); and an endpoint with userinfo, which remote_key refuses in the environment that chooses it
    config = [f"[core] 不认识 {k!r}，删掉该键（支持 {', '.join(CORE_KEYS)}）" for k in core if k not in CORE_KEYS]
    if isinstance(endpoints, dict):
        if not endpoints:
            config.append("[core.endpoints] 为空，删掉这个表或填 int / prod 地址")
        config += [f"[core.endpoints] 只写 int、prod，不写 {k!r}" for k in endpoints if k not in ENVS]
        if single is not None:
            config.append("[core] endpoint 和 [core.endpoints] 只写一个")
    config += [f"{where} 不是有效地址，改用 https:// URL（本机可用 http://）" for where, url in written if not _remote_url(url)]
    config += [f"{where} 在主机前写了用户名或密码（user@host），只写主机" for where, url in written if "@" in _netloc(url)]
    if env is not None:
        if single is not None:
            config.append("[core] env 不和单个 [core] endpoint 一起写")
        if endpoints and env not in endpoints:
            config.append(f"[core] env = {env!r} 在 [core.endpoints] 里没有地址，补上对应的地址或删掉 env")
    if config:
        return f"mcp-server v{release} 的入口读这份 [core] 报 config，包连不上：{'；'.join(config)}", []
    off = [(where, url) for where, url in written if urllib.parse.urlsplit(url).hostname not in LOOPBACK]
    stale = [where for where, url in off if (where == "[core.endpoints] prod" or (where == "[core] endpoint" and _host(url) == PROD_HOST))
             and url != PROD_URL]
    if stale:
        return (f"{', '.join(stale)} 不是 PROD 的地址：PROD 只留 {PROD_URL}（按版本分的 /vX.Y/mcp 要下线），入口也不连包写的远程地址："
                f"删掉，或者改成 {PROD_URL}"), []
    off = [where for where, _ in off]
    if tag and off:
        return (f"tag 流水线：{', '.join(off)} 不在本机：入口按 key 的前缀选环境、连这个环境内置的地址（PROD 是 {PROD_URL}），"
                "包写的这些地址不用，发版的包不写它们：删掉"), []
    local_prod = [where for where, url in written if where != "[core.endpoints] int" and where not in off]
    if tag and local_prod:
        return (f"tag 流水线：{', '.join(local_prod)} 在本机：PROD 的 key（ugmk_live_）不发往本机，入口报 config，"
                f"发出去的包连不到 {PROD_URL}：删掉"), []
    if tag and env != "prod":
        now = "没写" if env is None else f"是 {env!r}"
        return (f"tag 流水线：[core] env {now}：发版的包写 env = \"prod\"。入口用它核对 key 的环境：每台 prod 主机"
                "都换上 ugmk_live_ 的 key 之前，旧格式的 prod key 遇到它报 config，不写的话旧 key 被当成 int 的、发往 int"
                "（mcp-server v0.7.0 CHANGELOG 部署顺序 2）"), []
    if off:
        named = _named(written) if env is None else None
        also = (f"; {named[0]} is on {named[1]}'s host, so it still names {named[1]}: a key of the other environment is config "
                f"/ 它在 {named[1]} 的主机上，仍定下环境，别的环境的 key 报 config") if named else ""
        return None, [f"{', '.join(off)} not used: the entry connects to the built-in address of the key's environment (PROD: "
                      f"{PROD_URL}); a tag pipeline fails on it / 入口不连包写的远程地址，连 key 所属环境的内置地址，发版前删掉{also}"]
    return None, []


def _netloc(url: str) -> str:
    try:
        return urllib.parse.urlsplit(url).netloc
    except ValueError:
        return ""


def _host(url: str) -> str:
    """The host name as the entry compares it with an environment's hosts (lower case, no trailing dot)."""
    try:
        return (urllib.parse.urlsplit(url).hostname or "").rstrip(".")
    except ValueError:
        return ""


def _named(written: list[tuple[str, str]]) -> tuple[str, str] | None:
    """(where, environment) when the pack writes exactly one endpoint and it is on int's or prod's host (ug_mcp_server.call.named_env
    from v0.7): that environment is checked against the key, though the address itself is not used."""
    if len(written) != 1:
        return None
    where, url = written[0]
    env = "int" if _host(url) in INT_HOSTS else "prod" if _host(url) == PROD_HOST else None
    return (where, env) if env else None


def prod_ready(root: Path) -> list[Finding]:
    try:
        core = tomllib.loads(read(root, "skill-pack.toml") or "").get("core")
    except tomllib.TOMLDecodeError as e:
        return [Finding("skill-pack.toml", f"读不了 skill-pack.toml（{e}）：恢复文件并修正报出的 TOML 格式问题")]
    mode = core.get("mode", "local") if isinstance(core, dict) else "local"
    if mode not in MODES:   # ug_mcp_server.call.read_core: config, the pack connects nowhere
        return [Finding("skill-pack.toml", f'[core] mode 的值 {mode!r} 会让 mcp-server 入口报 config：改成 "local" 或 "remote"')]
    if mode != "remote":
        print('not remote ([core] mode is not "remote"): nothing to check / 不是远程包，不用查')
        return []
    modules = core.get("modules")
    if not isinstance(modules, list) or not modules or not all(isinstance(m, str) and m.isalnum() and m.islower() for m in modules):
        return [Finding("skill-pack.toml", '[core] modules 缺少模块或含非法名字：改成非空列表，名字只用小写字母和数字，例如 ["image"]'
                                                 "（mcp-server docs/migrating-a-pack.md；入口读到别的报 config）")]

    try:
        releases, other = server_releases(root)
    except RuntimeError:
        raise
    except Exception as e:   # a malformed uv.lock: a finding, not a traceback
        return [Finding("uv.lock", f"读不了 mcp-server 的分发包（{type(e).__name__}: {e}）：uv.lock 照 `uv lock` 重新生成")]
    if other and not mainline():
        print(f"note: {', '.join(other)} not at a release tag (a trial branch): no server version to check / 试用分支，不查")
        return []
    if other:
        return [Finding("uv.lock", f"{', '.join(other)} 没有锁在 mcp-server 的发版 tag 上：服务端版本不确定，钉 tag = \"vX.Y.Z\"")]
    if not releases:
        return [Finding("uv.lock", "[core] mode = \"remote\"，但 uv.lock 里没有 ug/base/mcp-server 的分发包（ug-mcp-call、ug-mcp-decl-*）："
                                         "在 pyproject.toml 加上 ug-mcp-call 和所用模块的 ug-mcp-decl-* 依赖，钉同一发版 tag，再跑 uv lock")]
    endpoint = ENDPOINT
    tag = bool(os.environ.get("CI_COMMIT_TAG"))
    entry = [v for n, v in releases if n == "ug-mcp-call"] or [v for _, v in releases]   # no ug-mcp-call entry: every distribution
    release = min(entry, key=_version)
    if _version(release) < ENTRY_FROM:
        floor = "v" + ".".join(map(str, ENTRY_FROM))
        if tag:
            return [Finding("uv.lock", f"uv.lock 把 ug-mcp-call 锁在 mcp-server v{release}：{floor} 以前的入口没有内置 PROD 的地址 "
                                             f"{PROD_URL}（v0.7.0 连内置的 /v0.7/mcp，PROD 已不提供；v0.5.4–v0.6.x 连包在 [core.endpoints] "
                                             f"写的地址，此检查跳过旧入口；更早的连不上 PROD）：升到 {floor} 或更新")]
        print(f"WARN verify-prod-ready: ug-mcp-call locked at mcp-server v{release}, released before {floor}, which builds in PROD's "
              f"address {PROD_URL} (v0.7.0 connects to /v0.7/mcp, which PROD no longer serves; older ones to what [core.endpoints] "
              f"writes, or no PROD at all); not checked further, a tag pipeline fails on it / {floor} 以前的入口没有内置 PROD 的地址，"
              f"不再往下查，发版前升到 {floor} 或更新")
        return []
    why, warns = endpoint_problem(core, release, tag)
    if why:
        return [Finding("skill-pack.toml", why)]
    for w in warns:
        print(f"WARN verify-prod-ready: {w}")

    def unreachable(step: str, why: str) -> list[Finding]:
        if tag:
            return [Finding("uv.lock", f"{step}：{endpoint} 没有可用的应答（{why}，重试过一次）：发版流水线确认不了服务端在 PROD 上，重跑这个作业")]
        print(f"WARN verify-prod-ready: {step}: {endpoint} gave no usable answer ({why}, retried once); only a tag pipeline fails on this "
              f"/ PROD 没有可用的应答，非 tag 流水线只提示")
        return []

    # step 1: no key
    try:
        status, _, _ = _post(endpoint, "tools/list", {}, 1, None)
    except _Unreachable as e:
        return unreachable("tools/list without a key", str(e))
    if status == 404:
        if not tag:
            print(f"WARN verify-prod-ready: the server is not on PROD yet ({endpoint} answers 404); only a tag pipeline fails on this "
                  f"/ 服务端还没上 PROD，非 tag 流水线只提示，发版前先部署、冒烟")
            return []
        return [Finding("uv.lock", f"the server is not on PROD ({endpoint} answers 404): deploy and smoke it first, then release "
                                         f"/ 服务端还没上 PROD：先部署、冒烟，再发包")]
    if status != 401:
        return [Finding("uv.lock", f"{endpoint} 不带 key 的 tools/list 回 HTTP {status}（部署了应当是 401，没部署是 404，5xx / 429 重试后只在 tag 上失败）：让服务维护者检查 tools/list 的无凭据响应，恢复到 401 后重跑")]
    print(f"the server is on PROD ({endpoint} answers 401 without a key) / 服务端在 PROD 上")

    # step 2: with the key
    key = os.environ.get(KEY_VARIABLE) or None
    if key is None:
        if tag:
            return [Finding("uv.lock", f"{KEY_VARIABLE} missing: cannot confirm tools on PROD / 没有 {KEY_VARIABLE}，确认不了工具在 PROD 上"
                                             "：在受保护的组级 CI 变量里配置有效的 PROD key")]
        print(f"note: {KEY_VARIABLE} not set: the tools of {', '.join(modules)} are checked on a tag pipeline only / 没有 key，工具只在 tag 流水线上查")
        return []
    if not BEARER.fullmatch(key):
        return [Finding("uv.lock", f"{KEY_VARIABLE} 不是一个 bearer token（RFC 6750 b64token）：改这个 CI 变量的值（这里不打印它）")]
    if not key.startswith(LIVE):
        if tag:   # PROD's server answers any other key 401 (mcp-server v0.7.0 CHANGELOG): not sent
            return [Finding("uv.lock", f"{KEY_VARIABLE} 不是 {LIVE} 开头的 PROD key：PROD 只收 {LIVE} 的 key，"
                                             f"确认不了工具在 PROD 上：换成一把 {LIVE} 的 key（这里不打印它）")]
        print(f"WARN verify-prod-ready: {KEY_VARIABLE} is not a {LIVE} key, the only kind PROD takes: not sent, "
              f"tools not checked; a tag pipeline fails on it / 不是 {LIVE} 的 key，不发，非 tag 流水线只提示")
        return []
    listed: dict[str, dict] = {}
    cursor = None
    for page in range(MAX_PAGES):
        rid = page + 2
        try:
            status, kind, body = _post(endpoint, "tools/list", {"cursor": cursor} if cursor else {}, rid, key)
        except _Unreachable as e:
            return unreachable("tools/list with the key", str(e))
        if status == 401:
            return [Finding("uv.lock", f"PROD 不认 {KEY_VARIABLE} 里的 key（HTTP 401：错了、停了或过期）：换一把有效的 PROD key")]
        if status != 200:
            return [Finding("uv.lock", f"{endpoint} 带 key 的 tools/list 回 HTTP {status}：让服务维护者检查该请求的服务端日志，恢复 HTTP 200 后重跑")]
        got = _answer(kind, body, rid)
        if got is None:
            return [Finding("uv.lock", f"{endpoint} 带 key 的 tools/list 回的不是对这次请求的 JSON-RPC 应答：让服务维护者返回合法的 JSON-RPC 2.0 应答并带上请求的 id")]
        if "error" in got:
            code = got["error"].get("code") if isinstance(got["error"], dict) else None
            code = code if isinstance(code, int) and not isinstance(code, bool) else "?"   # the number only: never the server's text
            return [Finding("uv.lock", f"{endpoint} 带 key 的 tools/list 回 JSON-RPC 错误 {code}：让服务维护者按错误码查服务端日志，恢复 tools/list 成功应答后重跑")]
        result = got.get("result") if isinstance(got.get("result"), dict) else {}
        tools = result.get("tools") if isinstance(result.get("tools"), list) else []
        listed |= {t["name"]: t for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)}
        cursor = result.get("nextCursor") if isinstance(result.get("nextCursor"), str) else None
        if not cursor:
            break
    else:
        return [Finding("uv.lock", f"{endpoint} 的 tools/list 超过 {MAX_PAGES} 页还没完：让服务维护者检查 nextCursor，最后一页停止返回游标，再重跑")]

    missing: list[str] = []
    for m in modules:
        try:
            declared = declared_tools(m)
        except _BadDeclaration as e:
            return [Finding("uv.lock", f"装着的模块 {m} 的声明 {e} 没有列出每支工具的名字和参数表（tools 是非空列表，每项有非空的 "
                                             "name，inputSchema / outputSchema 是带 properties 表的对象）："
                                             f"按它查不了工具，重装 ug-mcp-decl-{m}（uv sync）")]
        if declared is not None:
            for name, (inputs, outputs) in sorted(declared.items()):
                if name not in listed:
                    missing.append(name)
                    continue
                # an older server than the locked declaration: a property it names that PROD's tool does not have
                lacks = sorted(inputs - (_properties(listed[name], "inputSchema") or set())) + \
                    sorted(outputs - (_properties(listed[name], "outputSchema") or set()))
                if lacks:
                    missing.append(f"{name}（少 {', '.join(lacks)}）")
        elif not any(n.startswith(f"{m}_") for n in listed):
            missing.append(f"{m}_*（模块 {m} 一支工具都没有）")
    if missing and not tag:
        print(f"WARN verify-prod-ready: the server on PROD does not list {', '.join(missing)} yet; only a tag pipeline fails on this "
              f"/ PROD 上还没有这些工具，非 tag 流水线只提示，发版前先部署、冒烟")
        return []
    if missing:
        return [Finding("skill-pack.toml", f"PROD 上的服务端没有列出 [core] modules 的这些工具或参数：{', '.join(missing)}。"
                                                 "先把带这些工具的服务端部署到 PROD、冒烟，再发包；或者给这把 key 开通这些模块；PROD 已下线的工具，把 mcp-server 依赖升到 PROD 上的版本")]
    print(f"every tool of {', '.join(modules)} is listed on PROD / 工具都在 PROD 上")
    return []
