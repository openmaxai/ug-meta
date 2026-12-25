"""The entry: the one way a pack's code reaches its core (docs/design.md chapter 9; protocol 12.22 server_call, taken over here).

    from ug_mcp_server import call as server_call
    core = server_call.connect(PACK, role="image-creative", params=role_params)   # PACK/skill-pack.toml [core]
    out = core.call("image_classify_pictures", {...})   # the same writing, result and errors in both modes

skill-pack.toml:

    [core]
    mode = "local"                 # or "remote": nothing more is needed, ug-mcp-call carries int's and prod's endpoints (ENDPOINTS)
    modules = ["image", "spend"]   # the modules this pack calls; a name in another namespace is no_tool
    # endpoint = "http://127.0.0.1:<port>/mcp"   remote, tests and development: an endpoint on this machine (or [core.endpoints])

The environment and the endpoint (docs/hosting.md 4.4, 5.2; choose()): the host sets only this installation's key, whose prefix
names its environment: ugmk_live_ prod, ugmk_test_ int; an old-format ugmk_ key without an environment in it is int's (int accepts
it until v0.9.0; v0.7.0's prod server refuses it). UG_MCP_ENV=int|prod is an assertion (config when it disagrees with the key), and
so is the environment the pack names (named_env: [core] env, or the host of its only endpoint when that is one environment's): a
pack that writes env = "prod" with an old-format key is config, nothing sent. Without a key (an endpoint on this machine) UG_MCP_ENV
chooses, else the pack's env (the two disagreeing is config), unset or empty: int (DEFAULT_ENV). Only a live key goes to prod's
hosts. The endpoint is the environment's built-in one (ENDPOINTS: one fixed address each, path /ug/mcp, no release in it), or UG_MCP_URL (this
machine or a preview: config unless it is this machine or one of the environment's hosts), or the endpoint the pack writes for that
environment ([core.endpoints] int / prod, or the single [core] endpoint) when it is this machine. A pack endpoint anywhere else is
never used, even on the environment's hosts (the built-in one is): `core.ignored` names them, `core.key_kind` says test / live /
old (doctor reports these with `core.mode`, `core.env`, `core.endpoint`; an old key is to be replaced). UG_MCP_MODE=local runs the installed modules here whatever [core] mode says (no
other value; config when a module is not installed, as on a host whose release has no ug-mcp-mod-*). Empty variables are unset.

A key goes only to its environment's hosts, decided at connect with nothing sent (only the key's prefix is looked at before): int's
hosts are this machine, INT_HOSTS and the exact names UG_MCP_INT_HOSTS lists; prod's PROD_HOSTS and the exact names
UG_MCP_PROD_HOSTS lists, and this machine only for a keyless test double (a live key never goes to this machine). A host named in
both lists, any endpoint with userinfo, a key that is not ugmk_, and UG_MCP_ENV or the pack's environment against the key are
config, before the key itself is taken (installation_key).

Both modes: the tool is looked up in the installed declarations (decl/<namespace>/tools.json, bundled, 4.5); optional nulls are left
out (4.4.1); the arguments go through JSON (allow_nan=False) and are measured (maxArgumentsBytes, chapter 9) and validated against
the declaration before anything is sent; the result goes through JSON and is validated against the outputSchema. Local mode loads
the installed module (modules/<namespace>/, its MANIFEST.sha256 checked) and runs it in this process; remote mode sends one
stateless MCP tools/call (2026-07-28). Errors: CoreError(code, message, detail) with code one of CODES (5.2):

  config      [core] is wrong, a module or a declaration is missing or broken, MANIFEST.sha256 does not match, role params refused
  no_tool     the name is not in the declarations of [core] modules (nothing is sent)
  bad_args    the arguments are not JSON, too large, or do not validate (detail None, nothing sent); a module's cross-field check or
              a stricter server: detail INVALID_INPUT
  bad_result  the result is not I-JSON (not JSON, or an integer beyond +-(2^53-1)) or does not validate against the outputSchema
              (remote: -32603 INVALID_OUTPUT too)
  failed      the tool failed (detail SERVER_INTERNAL), or another tool-level outcome (detail: STILL_RUNNING, IDEMPOTENCY_CONFLICT,
              UPSTREAM_FAILED, VERSION_RETIRED, ...)
  transport   remote only: unreachable, HTTP 401/403/413/429/503 or any redirect (detail HTTP_<code>; a redirect is never
              followed), a JSON-RPC error other than the above (detail its data.code, or None)

Remote mode with credentials (docs/hosting.md 5.1, 5.5): the key of this installation, from UG_MCP_KEY_<INSTALL> (the pack's
[contracts] short name, upper case, `-` -> `_`; never a machine-wide UG_MCP_KEY), goes as `Authorization: Bearer`; an endpoint that
is not this machine gets nothing without it (config at connect). The role goes as _meta ug/role, and the server checks it against
the key. A JSON-RPC error answered under another HTTP status is read by its JSON-RPC layer (engine#99). Retries, only for a tool
that declares idempotentHint: a connection refused, a name that does not resolve or a TLS handshake that fails (the request never
reached the server), and HTTP 503 with a Retry-After of at most RETRY_AFTER_CAP seconds (1 s when none): at most RETRIES times,
with up to half a second of jitter. Never after a request was sent and its answer timed out; never a fallback to local mode.

Every executed call (not a no_tool or bad_args refused before sending) gives one metering record (chapter 7) to `recorder`
(default: dropped). `transport` and `layout` are for tests only; pack code leaves them out. Standard library plus
rfc8785 (through schema.py; pure Python, AGENTS.md "Environment").

The pack-side checks (chapter 13, Q12), which a pack's CI runs from its own environment (standard library only):

    python3 -m ug_mcp_server.call check-pack .

one FAIL line per problem and exit 1 on any; see check_pack().
"""

from __future__ import annotations

import argparse
import ast
import datetime as _dt
import email.utils
import hashlib
import http.client
import importlib
import importlib.machinery
import importlib.util
import itertools
import json
import os
import pathlib
import random
import re
import secrets
import socket
import ssl
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from typing import Callable

from . import DECL, META_SCHEMA, MODULES, money, schema, state

CODES = ("config", "no_tool", "bad_args", "bad_result", "failed", "transport")
MODES = ("local", "remote")
MCP_VERSION = "2026-07-28"
MAX_ARGUMENTS_BYTES = 1 << 20  # maxArgumentsBytes (chapter 17): JCS UTF-8 bytes of the arguments
TIMEOUT = 120.0  # seconds; above the server's sync_wait_cap (45 s), so STILL_RUNNING arrives as an answer
LOOPBACK = ("127.0.0.1", "localhost", "::1")
RETRIES = 2  # remote: at most this many retries of an idempotent tool (hosting.md 5.5, chapter 13)
RETRY_AFTER_CAP = 10.0  # retry_after_cap: a 503 asking for longer is reported at once
RETRY_JITTER = 0.5  # up to this many seconds added to each wait
KEY_VARIABLE = "UG_MCP_KEY_{}"  # one key per installation (hosting.md 5.1)
# the host's switches (hosting.md 4.4, 6.4): read by choose(), cleared by tests, refused by the conformance runner
SWITCHES = ("UG_MCP_MODE", "UG_MCP_ENV", "UG_MCP_URL")
# What a key's prefix says (hosting.md 5.2): ugmk_live_ keys are prod's, ugmk_test_ keys int's; any other ugmk_ key is of the old
# format, without an environment in it, and int's (accepted by int until v0.9.0, refused by v0.7.0's prod server).
KEY_KINDS = {"test": "int", "live": "prod", "old": "int"}
ENVS = ("int", "prod")  # the environments UG_MCP_ENV chooses and [core.endpoints] may name (hosting.md 4.4)
DEFAULT_ENV = "int"  # without a key, when neither UG_MCP_ENV nor the pack names one (hosting.md 4.4); only a live key is prod
_REMOTE_URL = "an https:// URL (http:// only to this machine)"
_DISTRIBUTION = "ug-mcp-call"


def _version() -> str:
    """The ug-mcp-call distribution's version (chapter 8), from the installed metadata or, in a checkout,
    packaging/call/pyproject.toml (the same lookup as ug_mcp_server.server.version, which this module may not import)."""
    from importlib import metadata

    try:
        return metadata.version(_DISTRIBUTION)
    except metadata.PackageNotFoundError:
        p = pathlib.Path(__file__).resolve().parents[1] / "packaging" / "call" / "pyproject.toml"
        try:
            return tomllib.loads(p.read_text(encoding="utf-8"))["project"]["version"]
        except (OSError, KeyError, ValueError):
            return "0.0.0"


# int (hosting.md 4.4): this installation's static key goes only to this machine or to int's hosts, never to a host that could be
# prod or anyone else's; a host adds a further int host only by naming it exactly in UG_MCP_INT_HOSTS (comma-separated).
# cws-int.coco.xyz carries int's built-in endpoint; ug-mcp-int.coco.xyz (int's former host) stays int's while its per-minor
# routes are retired, so UG_MCP_URL may still name it.
INT_HOSTS = ("cws-int.coco.xyz", "ug-mcp-int.coco.xyz")
INT_HOSTS_VARIABLE = "UG_MCP_INT_HOSTS"
# prod (hosting.md 4.4, 5.3, P2): the same with prod's hosts, but never this machine (choose() refuses a live key there):
# openmax.com (prod's entry point https://openmax.com/ug/mcp); a host adds a further prod host only by naming it exactly
# in UG_MCP_PROD_HOSTS (comma-separated). A name may not be in both lists: int's key never goes to prod's host, nor prod's to int's.
PROD_HOSTS = ("openmax.com",)
PROD_HOSTS_VARIABLE = "UG_MCP_PROD_HOSTS"
# The built-in endpoints (hosting.md 4.2, 4.4): one fixed address per environment, the same in every release (changes are
# backward compatible; only a breaking change would get a major path such as /ug/v1/mcp). `make verify-version` checks that each is
# on its environment's own hosts and its path is exactly /ug/mcp. These, a pack's endpoint on this machine, UG_MCP_URL on the chosen environment's own
# hosts and UG_MCP_URL on this machine (test and old-format keys only; a live key never goes to this machine) are the only
# addresses a key goes to.
ENDPOINTS = {"int": f"https://{INT_HOSTS[0]}/ug/mcp", "prod": f"https://{PROD_HOSTS[0]}/ug/mcp"}
_HOST_NAME = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)*")
BEARER = re.compile(r"[A-Za-z0-9._~+/-]+=*")  # RFC 6750 2.1 b64token: nothing that could end or add a header
HTTP_AS_IS = (401, 403, 429, 503)  # authentication, authorisation, quota, not ready: the HTTP status is the answer (5.2)
MANIFEST = "MANIFEST.sha256"
PARAMS_SCHEMA = "params.schema.json"
PARAMS_DEFAULTS = "params.defaults.json"
CALL_USAGE = [{"unit": "call", "quantity": 1}]
# Every `outcome` a metering record may carry: the codes and outcomes of registry/error-codes.json, nothing else (5.2's last note;
# verify-error-codes keeps this set and the table equal). A failed call's outcome is chosen by record_outcome(), the one place.
OUTCOMES = frozenset(
    (
        "no_tool",
        "-32602",
        "INVALID_INPUT",
        "INVALID_OUTPUT",
        "SERVER_INTERNAL",
        "OUTPUT_BLOCKED",
        "WORKER_RESTARTED",
        "-32600",
        "-32020",
        "-32022",
        "-32601",
        "-32700",
        "HTTP_413",
        "HTTP_401",
        "HTTP_403",
        "HTTP_503",
        "HTTP_429",
        "HTTP_404",
        "HTTP_405",
        "STILL_RUNNING",
        "UPSTREAM_FAILED",
        "IDEMPOTENCY_CONFLICT",
        "NEEDS_HUMAN_INPUT",
        "RATE_LIMITED",
        "QUOTA_EXCEEDED",
        "INSUFFICIENT_CREDIT",
        "PAUSED",
        "SCOPE_CAPPED",
        "VERSION_RETIRED",
        "config",
        "OK",
        "CANCELLED",
        "CANCELLED_INCURRED",
        "UNREACHABLE",
        "UNKNOWN_ANSWER",
    )
)
REGISTRY_FIELDS = ("ruleSet", "paramsSha256", "paramsSource")  # added to every result by the registry (4.6, 4.7)
_SKIP = ("__pycache__",)


class CoreError(Exception):
    """A call that gave no result. `code` is one of CODES, `detail` the remote code when there is one, `correlation_id` the key that
    finds this call in the server's log and in the metering record."""

    def __init__(self, code: str, message: str, detail: str | None = None, correlation_id: str | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.detail = detail
        self.correlation_id = correlation_id
        self.outcome: str | None = None  # the code the metering record carries (5.2's last note); set where it differs


def record_outcome(e: CoreError) -> str:
    """The metering outcome of a call that failed with `e`: always one of OUTCOMES. The remote code when the table has it; else
    the table's code for the entry's own refusal; else UNKNOWN_ANSWER (a server answered with a code this table does not have: an
    HTTP status, a JSON-RPC error, an isError without a known code). An unreachable endpoint is UNREACHABLE, set where it is raised."""
    for c in (e.outcome, e.detail):
        if c in OUTCOMES:
            return c
    return {"bad_result": "INVALID_OUTPUT", "bad_args": "INVALID_INPUT", "config": "config"}.get(e.code, "UNKNOWN_ANSWER")


# ------------------------------------------------------------------------------------------------------- declarations, modules


@dataclass
class Layout:
    """Where declarations and modules are found: the installed ones by default; tests point it at their own directories."""

    decl: tuple[pathlib.Path, ...] = (DECL,)
    modules: tuple[pathlib.Path, ...] = (MODULES,)

    def find(self, kind: str, namespace: str) -> pathlib.Path | None:
        for base in self.decl if kind == "decl" else self.modules:
            path = pathlib.Path(base) / namespace
            if path.is_dir():
                return path
        return None


def _wire(value: object, code: str, what: str) -> object:
    """`value` as the other end of a JSON wire sees it; CoreError(code) when it is not I-JSON: not JSON (a set, NaN, a date), or
    a value JCS cannot carry (an integer beyond +-(2^53-1), RFC 8785 3.2.2.3), which would otherwise fail later in a hash."""
    try:
        out = json.loads(json.dumps(value, allow_nan=False))
        schema.jcs(out)
        return out
    except (TypeError, ValueError, RecursionError) as e:
        raise CoreError(code, f"{what} is not I-JSON: {e}") from None


def declaration_errors(doc: object) -> list[str]:
    """A declaration against the meta schema (M3's first half)."""
    meta = json.loads(META_SCHEMA.read_text(encoding="utf-8"))
    return schema.validate(doc, meta, meta)


def load_declaration(path: pathlib.Path) -> dict:
    """A bundled declaration decl/<namespace>/tools.json, checked against the meta schema; CoreError("config") otherwise."""
    try:
        doc = json.loads((path / "tools.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CoreError("config", f"no declaration for module {path.name!r} (is its ug-mcp-decl distribution installed?)") from None
    except (OSError, ValueError) as e:
        raise CoreError("config", f"declaration of module {path.name!r}: {e}") from None
    errors = declaration_errors(doc)
    if errors:
        raise CoreError("config", f"declaration of module {path.name!r}: " + "; ".join(errors[:5]))
    return doc


def manifest_text(directory: pathlib.Path) -> str:
    """MANIFEST.sha256 of a module directory: '<sha256>  <path>' per file, sorted, the manifest itself and caches left out."""
    lines = []
    for p in sorted(directory.rglob("*")):
        rel = p.relative_to(directory).as_posix()
        if not p.is_file() or rel == MANIFEST or any(part in _SKIP for part in p.relative_to(directory).parts) or rel.endswith(".pyc"):
            continue
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}")
    return "\n".join(lines) + "\n"


def manifest_problems(directory: pathlib.Path) -> list[str]:
    """Why a module directory does not match its MANIFEST.sha256 ([] when it does)."""
    path = directory / MANIFEST
    if not path.is_file():
        return [f"module {directory.name!r} has no {MANIFEST}"]
    if path.read_text(encoding="utf-8") != manifest_text(directory):
        return [f"module {directory.name!r} does not match its {MANIFEST}"]
    return []


_loaded: dict[str, object] = {}


def load_entry(directory: pathlib.Path, entry: str) -> Callable:
    """run() of `entry` in the module at `directory`, imported under a private package name (two copies never meet in sys.modules);
    CoreError("config") when it does not import or has no run."""
    package = "_ug_mcp_mod_" + hashlib.sha256(str(directory.resolve()).encode("utf-8")).hexdigest()[:16]
    if package not in sys.modules:
        spec = importlib.machinery.ModuleSpec(package, None, is_package=True)
        module = importlib.util.module_from_spec(spec)
        module.__path__ = [str(directory)]
        sys.modules[package] = module
    try:
        mod = importlib.import_module(f"{package}.{entry}")
    except (Exception, SystemExit) as e:
        raise CoreError("config", f"module {directory.name!r}: {entry} does not import: {type(e).__name__}: {e}") from None
    fn = getattr(mod, "run", None)
    if not callable(fn):
        raise CoreError("config", f"module {directory.name!r}: {entry} has no run(args)")
    return fn


# ------------------------------------------------------------------------------------------------------------------ role params


@dataclass
class Params:
    """A module's role parameters (4.7): its schema and defaults, and what one connection's role gave."""

    schema: dict = field(default_factory=lambda: {"type": "object", "properties": {}})
    defaults: dict = field(default_factory=dict)
    given: dict = field(default_factory=dict)
    role: str | None = None

    @property
    def merged(self) -> dict:
        return {**self.defaults, **self.given}

    @property
    def sha256(self) -> str:
        return schema.sha256_jcs(self.merged)

    def source(self, used: list[str]) -> dict:
        """paramsSource (protocol 12.5 echo): the parameters this tool uses that the role gave, {name: {value, source}}."""
        return {n: {"value": self.given[n], "source": self.role} for n in used if n in self.given}


def read_params(directory: pathlib.Path | None) -> Params:
    """The module's params schema and defaults ({} and no names for a module without them)."""
    if directory is None or not (directory / PARAMS_SCHEMA).is_file():
        return Params()
    try:
        sch = json.loads((directory / PARAMS_SCHEMA).read_text(encoding="utf-8"))
        defaults = json.loads((directory / PARAMS_DEFAULTS).read_text(encoding="utf-8")) if (directory / PARAMS_DEFAULTS).is_file() else {}
        schema.jcs(defaults)  # I-JSON: paramsSha256 hashes the defaults on every call
    except (OSError, ValueError, RecursionError) as e:
        raise CoreError("config", f"module {directory.name!r}: role parameters: {e}") from None
    return Params(schema=sch, defaults=defaults)


def check_role_params(p: Params, role: str | None, given: dict) -> list[str]:
    """Why a role's parameters are refused (4.7): an unknown name, a value outside the schema, a role x-roles does not list."""
    props = p.schema.get("properties", {})
    out = []
    for name, value in given.items():
        sub = props.get(name)
        if sub is None:
            out.append(f"{name!r} is not a parameter of this module")
            continue
        roles = sub.get("x-roles", [])
        if role is None or role not in roles:
            out.append(f"role {role!r} may not set {name!r}")
        clean = {k: v for k, v in sub.items() if not k.startswith("x-") and k != "kind"}
        out += [f"{name}: {e.split(': ', 1)[-1]}" for e in schema.validate(value, clean, p.schema)]
        try:
            schema.jcs(value)  # I-JSON, as paramsSha256 hashes it on every call: an integer beyond +-(2^53-1) is refused here
        except (ValueError, RecursionError) as e:
            out.append(f"{name}: not I-JSON: {e}")
    return out


# ------------------------------------------------------------------------------------------------------------------- metering


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_correlation_id() -> str:
    return "c_" + secrets.token_hex(16)


def metering_record(**fields: object) -> dict:
    """One metering record (chapter 7) with every field present (None when it has no value). `authentication` (how the caller
    authenticated) is the server's to write: the entry authenticates nobody, so its records (local mode's, and its own of a remote
    call) leave it None."""
    keys = (
        "requestId",
        "requestIdGenerated",
        "time",
        "durationMs",
        "tenant",
        "client",
        "authentication",
        "tool",
        "ruleSet",
        "paramsSha256",
        "outcome",
        "usage",
        "inputSha256",
        "outputSha256",
        "mode",
        "correlationId",
        "traceId",
        "spanId",
        "deprecated",
        "replay",
    )
    rec = {k: fields.get(k) for k in keys}
    unknown = set(fields) - set(keys)
    if unknown:
        raise KeyError(f"not a metering field: {sorted(unknown)}")
    return rec


# ---------------------------------------------------------------------------------------------------------------- transports


class LocalTransport:
    """The module in this process (the installed modules/<namespace>/, its MANIFEST.sha256 checked once)."""

    def __init__(self, layout: Layout) -> None:
        self.layout = layout
        self.checked: set[pathlib.Path] = set()
        self.sealer = state.LocalSealer()

    def module_dir(self, namespace: str) -> pathlib.Path:
        directory = self.layout.find("modules", namespace)
        if directory is None:
            raise CoreError("config", f"mode local and module {namespace!r} is not installed (its ug-mcp-mod distribution)")
        if directory not in self.checked:
            problems = manifest_problems(directory)
            if problems:
                raise CoreError("config", "; ".join(problems))
            self.checked.add(directory)
        return directory

    def run(self, tool: dict, namespace: str, args: dict, params: Params, has_params: bool) -> dict:
        fn = load_entry(self.module_dir(namespace), tool["entry"])
        spec = tool.get("_meta", {}).get("ug/state")  # the module sees the payload of a sealed `state`, never the text (4.6)
        try:
            args = state.open_arguments(self.sealer, spec, args)
            out = fn(args, params=params.merged) if has_params else fn(args)
            return state.seal_result(self.sealer, spec, out)
        except money.InvalidInput as e:  # the module's cross-field check (5.2 E3)
            raise CoreError("bad_args", f"{tool['name']}: {e}", "INVALID_INPUT") from None
        except (Exception, SystemExit) as e:  # the tool's own failure (5.2 E4); remotely -32603 SERVER_INTERNAL
            raise CoreError("failed", f"{tool['name']}: {type(e).__name__}: {e}", "SERVER_INTERNAL") from None


def _sse_data(body: str) -> list[str]:
    out: list[str] = []
    lines: list[str] = []
    for line in body.splitlines() + [""]:
        if line == "":
            if lines and "".join(lines).strip():
                out.append("\n".join(lines))
            lines = []
        elif line.startswith("data:"):
            lines.append(line[6:] if line.startswith("data: ") else line[5:])
    return out


# How a transport error names the other end: never its address, a pack may show the message to its client. The address in use is
# `core.endpoint`.
_REMOTE = "the remote core"
# OpenSSL's verify codes for a certificate of another host (62) or IP address (64): the two whose text in CPython's ssl names the
# host, as the URL writes it or in its IDNA form.
_CERTIFICATE_NAMES_HOST = (62, 64)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """No redirect is ever followed (hosting.md 5.1): urllib's default would send every header, Authorization too, to wherever
    Location points (another host, https -> http). The 3xx stays an HTTPError, answered as transport / HTTP_3xx."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102 - urllib's hook
        return None


def _retry_after(value: object, now: float) -> float | None:
    """The seconds a 503's Retry-After asks for (delay-seconds or an HTTP-date, RFC 9110 10.2.3); 1 when absent; None when it cannot
    be read."""
    if value is None:
        return 1.0
    text = str(value).strip()
    if text.isdigit():
        return float(text)
    try:
        when = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when is None or when.tzinfo is None:
        return None
    return max(0.0, when.timestamp() - now)


def _never_reached(e: urllib.error.URLError) -> bool:
    """The request never reached a server: refused, the name did not resolve, the TLS handshake failed (hosting.md 5.5). A timeout
    is not one of them: the request may have been sent."""
    reason = getattr(e, "reason", None)
    return isinstance(reason, (ConnectionRefusedError, socket.gaierror, ssl.SSLError))


class RemoteTransport:
    """An MCP server over Streamable HTTP, 2026-07-28: stateless, one tools/call per call, version and capabilities in _meta, the
    Mcp-Method / Mcp-Name / MCP-Protocol-Version headers, `Authorization: Bearer <key>` when there is a key, no redirect followed.
    Returns (structuredContent, result _meta, correlationId). `sleep`, `jitter` and `now` are replaced by tests."""

    def __init__(self, endpoint: str, timeout: float = TIMEOUT, key: str | None = None) -> None:
        self.endpoint = endpoint
        self.timeout = timeout
        self.ids = itertools.count(1)
        host = urllib.parse.urlsplit(endpoint).hostname
        self.loopback = host in LOOPBACK
        self._authorization = f"Bearer {key}" if key else None
        self._user_agent = f"{_DISTRIBUTION}/{_version()}"
        # no proxy for this machine's own endpoint (the key would cross a proxy in clear over http://)
        handlers = [_NoRedirect] + ([urllib.request.ProxyHandler({})] if self.loopback else [])
        self._opener = urllib.request.build_opener(*handlers)
        self.sleep: Callable[[float], None] = time.sleep
        self.jitter: Callable[[], float] = lambda: random.uniform(0, RETRY_JITTER)
        self.now: Callable[[], float] = time.time
        self.key_id: str | None = None  # Ug-Key-Id of the last authenticated answer: which key the server took (never the key)

    def __repr__(self) -> str:
        return f"RemoteTransport({self.endpoint!r})"

    def post(self, method: str, params: dict, meta: dict | None = None, retry: bool = False) -> tuple[dict, str | None]:
        rid = next(self.ids)
        message = {
            "jsonrpc": "2.0",
            "id": rid,
            "method": method,
            "params": {
                **params,
                "_meta": {
                    "io.modelcontextprotocol/protocolVersion": MCP_VERSION,
                    "io.modelcontextprotocol/clientCapabilities": {},
                    **(meta or {}),
                },
            },
        }
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": MCP_VERSION,
            "Mcp-Method": method,
            # named, never urllib's default `Python-urllib/3.x`: Cloudflare in front of openmax.com answers that with 403 / 1010
            "User-Agent": self._user_agent,
        }
        if method == "tools/call":
            headers["Mcp-Name"] = params["name"]
        if self._authorization:
            headers["Authorization"] = self._authorization
        # UTF-8 and no padding, as the arguments were measured (JCS UTF-8 bytes, chapter 9): a CJK character is its 3 bytes, not a
        # 6-byte `\uXXXX`, and no `", "` after each element, either of which made arguments under maxArgumentsBytes a body over
        # max_request_bytes (#36). Not the JCS text itself: it writes a float from 2^53 up to 10^21 as an integer, which the server reads
        # as one beyond I-JSON's range and refuses, where local mode took the float. A float stays Python's text, up to 5 bytes longer
        # than its JCS form (`1.0` for 1, `1e-07` for 1e-7, `2.3307437841435344e+16` for 23307437841435344).
        try:
            data = json.dumps(message, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        except ValueError as e:  # the arguments are I-JSON already (_wire): what is left is the role, the pack's own setting
            raise CoreError("config", f"{params.get('name', method)}: the request is not UTF-8 text (is the role?): {e}") from None
        for attempt in range(RETRIES + 1):
            last = attempt == RETRIES or not retry
            req = urllib.request.Request(self.endpoint, data=data, headers=headers, method="POST")
            try:
                with self._opener.open(req, timeout=self.timeout) as resp:
                    body = resp.read().decode("utf-8")
                    kind = resp.headers.get_content_type()
                    cid = resp.headers.get("X-Request-Id")
                    self.key_id = resp.headers.get("Ug-Key-Id") or self.key_id
                break
            except urllib.error.HTTPError as e:
                cid = e.headers.get("X-Request-Id") if e.headers else None
                try:
                    raw = e.read(MAX_ARGUMENTS_BYTES)
                except OSError:
                    raw = b""
                finally:
                    e.close()
                if e.code == 503 and not last:
                    wait = _retry_after(e.headers.get("Retry-After") if e.headers else None, self.now())
                    if wait is not None and wait <= RETRY_AFTER_CAP:
                        self.sleep(wait + self.jitter())
                        continue
                if e.code not in HTTP_AS_IS and not 300 <= e.code < 400:
                    got = _json_rpc_error(raw, rid)
                    if got is not None:  # engine#99: a JSON-RPC error under another status is read by its own layer
                        return got, cid
                # the reason phrase only: never Location, never a header of the request
                raise CoreError("transport", f"{_REMOTE}: HTTP {e.code} {e.reason}", f"HTTP_{e.code}", cid) from None
            except urllib.error.URLError as e:
                if not last and _never_reached(e):
                    self.sleep(1.0 + self.jitter())
                    continue
                raise self._unreachable(e) from None
            except (OSError, ValueError, http.client.HTTPException) as e:
                raise self._unreachable(e) from None
        try:
            if kind == "text/event-stream":
                got = next((g for g in map(json.loads, _sse_data(body)) if isinstance(g, dict) and g.get("id") == rid), None)
                if got is None:
                    raise ValueError("no answer to the request in the event stream")
            else:
                got = json.loads(body)
        except ValueError as e:
            raise CoreError("transport", f"{_REMOTE}: {e}", None, cid) from None
        if not isinstance(got, dict) or got.get("id") != rid:
            raise CoreError("transport", f"{_REMOTE}: the answer is not the response to the request", None, cid)
        return got, cid

    def _unreachable(self, e: Exception) -> CoreError:
        reason = getattr(e, "reason", e)
        said = f": {reason}"
        if isinstance(reason, ssl.SSLCertVerificationError) and getattr(reason, "verify_code", None) in _CERTIFICATE_NAMES_HOST:
            said = ": the certificate is not valid for the host"
        elif isinstance(reason, http.client.HTTPException) and not isinstance(reason, OSError):
            said = ""  # InvalidURL quotes the path, BadStatusLine the answer: the type alone
        err = CoreError("transport", f"{_REMOTE}: {type(reason).__name__}{said}")
        err.outcome = "UNREACHABLE"  # no answer at all: unreachable, refused, timed out
        return err

    def run(self, tool: dict, args: dict, meta: dict) -> tuple[dict, dict, str | None]:
        name = tool["name"]
        retry = tool.get("annotations", {}).get("idempotentHint") is True  # only a tool that says so is called again (5.5)
        got, cid = self.post("tools/call", {"name": name, "arguments": args}, meta, retry=retry)
        if "error" in got:
            err = got["error"] if isinstance(got["error"], dict) else {}
            data = err.get("data") if isinstance(err.get("data"), dict) else {}
            detail = data.get("code") if isinstance(data.get("code"), str) else None
            cid = data.get("correlationId") or cid
            said = f"{name}: JSON-RPC {err.get('code')}: {err.get('message', '')}" + (f" ({detail})" if detail else "")
            outcome = detail or str(err.get("code"))
            if err.get("code") == -32603 and detail == "SERVER_INTERNAL":
                e = CoreError("failed", said, detail, cid)
            elif err.get("code") == -32603 and detail == "INVALID_OUTPUT":
                e = CoreError("bad_result", said, None, cid)
            else:
                e = CoreError("transport", said, detail, cid)
            e.outcome = outcome
            raise e
        result = got.get("result")
        if not isinstance(result, dict) or result.get("resultType", "complete") != "complete":
            raise CoreError("transport", f"{name}: tools/call gave no complete result", None, cid)
        rmeta = result.get("_meta") if isinstance(result.get("_meta"), dict) else {}
        if result.get("isError"):
            sc = result.get("structuredContent") if isinstance(result.get("structuredContent"), dict) else {}
            code = sc.get("code") if isinstance(sc.get("code"), str) else None
            text = sc.get("message") or "isError"
            raise CoreError("bad_args" if code == "INVALID_INPUT" else "failed", f"{name}: {text}", code, cid)
        if "structuredContent" not in result:
            raise CoreError("bad_result", f"{name}: no structuredContent", None, cid)
        return result["structuredContent"], rmeta, cid


def _json_rpc_error(raw: bytes, rid: int) -> dict | None:
    """A JSON-RPC error response to request `rid` (or to an unknown id: null) in a body, else None."""
    try:
        got = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if isinstance(got, dict) and got.get("jsonrpc") == "2.0" and isinstance(got.get("error"), dict) and got.get("id") in (rid, None):
        return got
    return None


# ------------------------------------------------------------------------------------------------------------------------ core


def _remote_url(value: object) -> bool:
    url = urllib.parse.urlsplit(value) if isinstance(value, str) else None
    host = url.hostname if url else None
    return bool(url and host and (url.scheme == "https" or (url.scheme == "http" and host in LOOPBACK)))


def read_core(pack: pathlib.Path) -> dict:
    """skill-pack.toml [core]: mode, modules, endpoint or env + [core.endpoints]; CoreError("config") when it is wrong. The file
    only: UG_MCP_MODE / UG_MCP_ENV are applied by choose()."""
    path = pack / "skill-pack.toml"
    try:
        conf = tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise CoreError("config", f"skill-pack.toml: {e}") from None
    sec = conf.get("core")
    if not isinstance(sec, dict):
        raise CoreError("config", "skill-pack.toml has no [core] table")
    keys = ("mode", "modules", "endpoint", "env", "endpoints")
    errors = [f"{k!r} is not a key of [core] ({', '.join(keys)})" for k in sec if k not in keys]
    mode = sec.get("mode", "local")
    if mode not in MODES:
        errors.append(f"mode {mode!r} is not local or remote")
    modules = sec.get("modules")
    if not isinstance(modules, list) or not modules or not all(isinstance(m, str) and m.isalnum() and m.islower() for m in modules):
        errors.append('modules is a list of module namespaces, e.g. ["image", "spend"]')
    endpoint, env, endpoints = sec.get("endpoint"), sec.get("env"), sec.get("endpoints")
    if endpoints is not None:
        if not isinstance(endpoints, dict):
            errors.append("endpoints is the table [core.endpoints] (int = ..., prod = ...)")
            endpoints = None
        elif not endpoints:
            errors.append("[core.endpoints] names no endpoint (int = ..., prod = ...)")
        else:
            errors += [f"[core.endpoints] names the environments int and prod only, not {k!r}" for k in endpoints if k not in ENVS]
            errors += [f"[core.endpoints] {k}: {_REMOTE_URL}" for k, v in endpoints.items() if k in ENVS and not _remote_url(v)]
        if endpoint is not None:
            errors.append("write endpoint (one endpoint) or [core.endpoints], not both")
    if env is not None:
        if env not in ENVS:
            errors.append(f"env {env!r} is int or prod")
        elif endpoint is not None:
            errors.append("write env alone or with [core.endpoints], not with endpoint (one endpoint without an environment)")
        elif isinstance(endpoints, dict) and endpoints and env not in endpoints:
            errors.append(f"env {env!r} has no endpoint in [core.endpoints]")
    if endpoint is not None and not _remote_url(endpoint):
        errors.append(f"endpoint is {_REMOTE_URL}")
    if errors:
        raise CoreError("config", "skill-pack.toml [core]: " + "; ".join(errors))
    contracts = conf.get("contracts")
    short = contracts.get("short") if isinstance(contracts, dict) else None
    return {"mode": mode, "modules": list(modules), "endpoint": endpoint, "env": env, "endpoints": endpoints, "short": short}


def key_variable(short: object) -> str | None:
    """UG_MCP_KEY_<INSTALL> of an installation short name ([contracts] short), or None when it is not one."""
    if not (isinstance(short, str) and re.fullmatch(r"[a-z0-9-]{1,40}", short)):
        return None
    return KEY_VARIABLE.format(short.upper().replace("-", "_"))


def key_kind(key: str) -> str | None:
    """test, live or old (a ugmk_ key without an environment in it): KEY_KINDS; None when it is no ug MCP key at all. Only
    ugmk_test_ / ugmk_live_ with the underscore name an environment: a bare ugmk_live is old."""
    if not key.startswith("ugmk_"):
        return None
    kind = key[5:].split("_", 1)[0]
    return kind if kind in ("test", "live") and key[5 + len(kind) :].startswith("_") else "old"


def choose(conf: dict, layout: Layout, *, env: str | None = None, url: str | None = None) -> tuple[str, str | None, str | None]:
    """(mode, environment, endpoint) from [core], the host's UG_MCP_MODE / UG_MCP_ENV / UG_MCP_URL and the prefix of this
    installation's key (hosting.md 4.4, 5.2, 6.4; module docstring). Local mode has neither environment nor endpoint. Remote:

      environment  the key's: ugmk_live_ prod, ugmk_test_ and an old-format key int (KEY_KINDS). UG_MCP_ENV and the environment
                   the pack names (named_env: [core] env, or the host of its only endpoint) are checks: each, when set, must agree
                   with the key (config otherwise). Without a key, UG_MCP_ENV's, else the pack's (the two disagreeing is
                   config), else DEFAULT_ENV. A key that is not ugmk_ at all is config.
      endpoint     UG_MCP_URL when set (config unless it is this machine or one of the environment's hosts: remote_key);
                   else the pack's for that environment ([core.endpoints] <env>, or the single [core] endpoint) when it is this
                   machine or carries userinfo (which remote_key refuses); else ENDPOINTS[env]. A pack's endpoint elsewhere is
                   never used, even on the environment's hosts (ignored() names it). A live key goes only to prod's hosts,
                   never to this machine (config).

    Only the key's prefix is looked at here (the key itself is taken by installation_key, after remote_key's host check); a
    message never repeats the key. `env` and `url` are the conformance runner's --env and --endpoint, in place of UG_MCP_ENV and
    UG_MCP_URL; a pack file never reaches them."""
    forced, chosen, given = (os.environ.get(name) or None for name in SWITCHES)
    if forced is not None and forced != "local":
        raise CoreError("config", "UG_MCP_MODE is local or unset (it only switches a pack to its installed modules)")
    if forced:
        missing = [ns for ns in conf["modules"] if layout.find("modules", ns) is None]
        if missing:
            raise CoreError("config", f"UG_MCP_MODE=local and module(s) {missing} are not installed (their ug-mcp-mod distributions)")
    if forced or conf["mode"] == "local":
        return "local", None, None
    how = "the runner's environment" if env is not None else "UG_MCP_ENV"
    asked = env if env is not None else chosen
    if asked is not None and asked not in ENVS:
        raise CoreError("config", f"{how} is int or prod (unset: {DEFAULT_ENV}), not {asked!r}")
    named = named_env(conf)
    var = key_variable(conf.get("short"))
    key = os.environ.get(var) if var else None
    kind = key_kind(key) if key else None
    if key and kind is None:
        raise CoreError("config", f"{var} is not a ug MCP key (ugmk_test_... for int, ugmk_live_... for prod)")
    if kind is not None:
        env = KEY_KINDS[kind]
        what = "an old-format key, int's (prod takes a ugmk_live_ key)" if kind == "old" else f"ugmk_{kind}_, {env}'s"
        if asked is not None and asked != env:
            raise CoreError("config", f"{how} says {asked}, but the key in {var} is {what}")
        if named is not None and named[0] != env:
            raise CoreError("config", f"{named[1]} names {named[0]}, but the key in {var} is {what}")
    else:
        if asked is not None and named is not None and asked != named[0]:
            raise CoreError("config", f"{how} says {asked}, but {named[1]} names {named[0]}")
        env = asked or (named[0] if named else None) or DEFAULT_ENV
    url = url if url is not None else given
    if url is not None:
        if not _remote_url(url):
            raise CoreError("config", f"UG_MCP_URL is {_REMOTE_URL}")
        endpoint = url
    else:
        written = _written(conf).get(env)
        endpoint = written if written is not None and _honoured(written) else ENDPOINTS[env]
    if kind == "live" and urllib.parse.urlsplit(endpoint).hostname in LOOPBACK:
        raise CoreError("config", f"the key in {var} is live (prod's): it goes only to prod's hosts, never to this machine")
    return "remote", env, endpoint


def _pack_endpoints(conf: dict) -> list[tuple[str, str]]:
    """(name, URL) of each endpoint the pack writes: [core.endpoints] <env>, or the single [core] endpoint."""
    if conf["endpoints"] is not None:
        return [(f"[core.endpoints] {k}", v) for k, v in conf["endpoints"].items()]
    return [("[core] endpoint", conf["endpoint"])] if conf["endpoint"] is not None else []


def _written(conf: dict) -> dict[str, str]:
    """The endpoint the pack writes for each environment: [core.endpoints], or the single [core] endpoint for both."""
    if conf["endpoints"] is not None:
        return dict(conf["endpoints"])
    return {e: conf["endpoint"] for e in ENVS} if conf["endpoint"] is not None else {}


def named_env(conf: dict) -> tuple[str, str] | None:
    """(environment, where the pack names it), or None: [core] env; else, when the pack writes exactly one endpoint and its host is
    one of an environment's hosts (int_hosts(), prod_hosts()), that environment (pinned to prod's host, it can only be meant for
    prod: with an int key it is config, not silently int). choose() checks it against the key as it does UG_MCP_ENV. The host lists are read here, so a bad
    UG_MCP_*_HOSTS is config before any key is read."""
    if conf.get("env") is not None:
        return conf["env"], "[core] env"
    written = _pack_endpoints(conf)
    if len(written) != 1:
        return None
    name, url = written[0]
    host = _normal_host(urllib.parse.urlsplit(url).hostname or "")
    for e, hosts in (("int", int_hosts()), ("prod", prod_hosts())):
        if host in hosts:
            return e, f"{name} (on {e}'s host {host})"
    return None


def _honoured(url: str) -> bool:
    """A pack's endpoint is used only when it is this machine (tests, development); one with userinfo is kept too, so that
    remote_key refuses it (config) rather than it being dropped silently. Any other, even on the environment's own hosts, is
    replaced by the built-in endpoint: a key goes only to addresses that ship with the entry (or UG_MCP_URL), and an older pack
    pinned to /v0.5/mcp would talk to an older server than its declarations."""
    parts = urllib.parse.urlsplit(url)
    return (parts.hostname or "") in LOOPBACK or "@" in parts.netloc


def ignored(conf: dict, endpoint: str | None) -> tuple[str, ...]:
    """What of the pack's [core] chose nothing for this connection (doctor reports it, so authors can delete it): each endpoint
    written off this machine, never used (the built-in endpoint or UG_MCP_URL is). Local mode: nothing."""
    if endpoint is None:
        return ()
    return tuple(name for name, url in _pack_endpoints(conf) if urllib.parse.urlsplit(url).hostname not in LOOPBACK)


def _short(pack: pathlib.Path) -> object:
    """The pack's [contracts] short (the installation's name), or None when skill-pack.toml does not give one."""
    try:
        return tomllib.loads((pack / "skill-pack.toml").read_text(encoding="utf-8")).get("contracts", {}).get("short")
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, AttributeError):
        return None


def installation_key(pack: pathlib.Path, endpoint: str) -> str | None:
    """This installation's key for a remote endpoint (hosting.md 5.1): UG_MCP_KEY_<INSTALL>, INSTALL the pack's [contracts] short
    name in upper case with `-` as `_`. An endpoint that is not this machine without it is config (nothing is sent: it could only be
    401); a value that is not a bearer token is config too, and the message never repeats it."""
    loopback = urllib.parse.urlsplit(endpoint).hostname in LOOPBACK
    var = key_variable(_short(pack))
    if var is None:
        if loopback:
            return None
        raise CoreError("config", "skill-pack.toml [contracts] short names this installation, whose key mode remote sends")
    key = os.environ.get(var)
    if not key:
        if loopback:
            return None
        also = "; UG_MCP_KEY is not read (each installation has its own key)" if os.environ.get("UG_MCP_KEY") else ""
        raise CoreError("config", f"mode remote needs this installation's key in {var}{also}")
    if not BEARER.fullmatch(key):
        raise CoreError("config", f"{var} is not a bearer token (letters, digits and -._~+/ only, = at the end)")
    return key


def _normal_host(host: str) -> str | None:
    """A host name as compared with int's hosts: lower case, no trailing dot, IDNA (ASCII) form; None when it cannot be one (a `%`,
    a name IDNA refuses), which matches nothing."""
    if "%" in host:
        return None
    try:
        name = host.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    return name if _HOST_NAME.fullmatch(name) else None


def _hosts(defaults: tuple[str, ...], variable: str) -> set[str]:
    """`defaults` and the exact host names `variable` adds (empty items ignored); config for an item that is not a host name."""
    out = set(defaults)
    for item in (os.environ.get(variable) or "").split(","):
        item = item.strip()
        if not item:
            continue
        name = _normal_host(item) if item.isascii() else None
        if name is None or name != item.lower().rstrip("."):
            raise CoreError("config", f"{variable} lists exact host names (comma-separated, no wildcard, port or scheme)")
        out.add(name)
    return out


def int_hosts() -> set[str]:
    """INT_HOSTS and the exact host names UG_MCP_INT_HOSTS adds; config for an item that is not a host name."""
    return _hosts(INT_HOSTS, INT_HOSTS_VARIABLE)


def prod_hosts() -> set[str]:
    """PROD_HOSTS and the exact host names UG_MCP_PROD_HOSTS adds; config for an item that is not a host name."""
    return _hosts(PROD_HOSTS, PROD_HOSTS_VARIABLE)


def remote_key(pack: pathlib.Path, env: str | None, endpoint: str) -> str | None:
    """The credential remote mode sends to `endpoint` of environment `env` (choose(); hosting.md 4.4), decided before the key is
    taken (installation_key) and with nothing sent: an endpoint with userinfo (user@host) is config; a host named both as int's and
    as prod's is config; an int endpoint that is not this machine must be one of int's hosts (int_hosts()), else config (env None,
    a caller naming no environment, is held to int's); a prod endpoint that is not this machine must be one of prod's hosts
    (prod_hosts()), else config (this machine is for a keyless test double: choose() refuses a live key there); otherwise this
    installation's key (installation_key), which must itself be of `env` (KEY_KINDS; env None is int) and, when live, not go to
    this machine: choose() checks both, and this repeats them on the key actually taken, so a caller that skips choose() cannot send
    one environment's key to the other's endpoint (config, nothing returned; the message never repeats the key)."""
    url = urllib.parse.urlsplit(endpoint)
    if "@" in url.netloc:
        raise CoreError("config", "the endpoint has a user name or password before its host (user@host): write the host alone")
    host = url.hostname or ""
    if host not in LOOPBACK:
        ints, prods = int_hosts(), prod_hosts()
        both = ints & prods
        if both:
            raise CoreError(
                "config",
                f"{', '.join(sorted(both))} is named as both int's and prod's host ({INT_HOSTS_VARIABLE}, {PROD_HOSTS_VARIABLE}): "
                "a host is one environment's, so one environment's key never goes to the other",
            )
        if env == "prod" and _normal_host(host) not in prods:
            raise CoreError(
                "config",
                f"prod sends this installation's key only to prod's hosts ({', '.join(sorted(prods))}); "
                f"{host!r} is not one (a further prod host is named exactly in {PROD_HOSTS_VARIABLE})",
            )
        if env in ("int", None) and _normal_host(host) not in ints:
            raise CoreError(
                "config",
                f"int sends this installation's key only to this machine or int's hosts ({', '.join(sorted(ints))}); "
                f"{host!r} is not one (a further int host is named exactly in {INT_HOSTS_VARIABLE})",
            )
    key = installation_key(pack, endpoint)
    if key is None:
        return None
    var = key_variable(_short(pack))
    kind = key_kind(key)
    wanted = env or "int"
    if kind is None or KEY_KINDS[kind] != wanted:
        what = "not a ug MCP key" if kind is None else f"{KEY_KINDS[kind]}'s"
        raise CoreError("config", f"the key in {var} is {what}, and this endpoint is {wanted}'s: it is not sent")
    if kind == "live" and host in LOOPBACK:
        raise CoreError("config", f"the key in {var} is live (prod's): it goes only to prod's hosts, never to this machine")
    return key


class Core:
    """A pack's core, local or remote as skill-pack.toml [core] says. Make one with connect()."""

    def __init__(
        self,
        pack: pathlib.Path,
        role: str | None,
        params: dict | None,
        transport: object | None,
        recorder: Callable[[dict], None] | None,
        layout: Layout | None,
        max_arguments_bytes: int,
    ) -> None:
        self.pack = pathlib.Path(pack).resolve()
        conf = read_core(self.pack)
        self.layout = layout or Layout()
        self.mode, self.env, self.endpoint = choose(conf, self.layout)
        self.ignored = ignored(conf, self.endpoint)  # the pack's endpoints never used (doctor reports them with mode, env, endpoint)
        var = key_variable(conf.get("short")) if self.mode == "remote" else None
        key = os.environ.get(var) if var else None
        # test / live / old (doctor: replace an old-format key, int accepts it until v0.9.0) / None; never the key
        self.key_kind = key_kind(key) if key else None
        self.recorder = recorder
        self.role = role
        self.max_arguments_bytes = max_arguments_bytes
        if self.mode == "remote" and params is not None:
            raise CoreError("config", "role parameters live on the server in remote mode; connect without params (4.7)")
        self.tools: dict[str, tuple[str, dict]] = {}
        self.retired: dict[str, str] = {}
        self.decls: dict[str, dict] = {}
        self.params: dict[str, Params] = {}
        self.has_params: dict[str, bool] = {}
        for ns in conf["modules"]:
            path = self.layout.find("decl", ns)
            if path is None:
                raise CoreError("config", f"module {ns!r} has no declaration installed (its ug-mcp-decl distribution)")
            doc = load_declaration(path)
            if doc["namespace"] != ns:
                raise CoreError("config", f"declaration at {ns!r} is for namespace {doc['namespace']!r}")
            self.decls[ns] = doc
            for t in doc["tools"]:
                self.tools[t["name"]] = (ns, t)
            for r in doc.get("retired", []):
                self.retired[r["name"]] = r["replacement"]
            if self.mode == "local":
                p = read_params(self.layout.find("modules", ns))
                self.has_params[ns] = bool(p.schema.get("properties"))
                names = p.schema.get("properties", {})
                given = {k: v for k, v in (params or {}).items() if k in names}
                problems = check_role_params(p, role, given)
                if problems:
                    raise CoreError("config", f"role parameters for module {ns!r}: " + "; ".join(problems))
                p.given, p.role = given, role
                self.params[ns] = p
        if self.mode == "local" and params:
            known = {k for p in self.params.values() for k in p.schema.get("properties", {})}
            unknown = sorted(set(params) - known)
            if unknown:
                raise CoreError("config", f"role parameters {unknown} are not parameters of the modules this pack uses")
        if transport is not None:
            self.transport = transport
        elif self.mode == "local":
            self.transport = LocalTransport(self.layout)
        else:
            self.transport = RemoteTransport(self.endpoint, key=remote_key(self.pack, self.env, self.endpoint))

    def _record(self, **fields: object) -> None:
        if self.recorder is None:
            return
        try:
            self.recorder(metering_record(mode=self.mode, time=utc_now(), tenant=None, client=None, **fields))
        except Exception:  # observation degrades, the call does not fail (chapter 7)
            pass

    def call(self, name: str, args: dict) -> dict:
        """The result of tool `name` on `args`, validated both ways; CoreError otherwise (see the module's docstring)."""
        found = self.tools.get(name)
        if found is None and name not in self.retired:
            raise CoreError("no_tool", f"{name!r} is not a tool of the modules this pack uses")
        wire = _wire(args, "bad_args", f"{name}: the arguments")
        if not isinstance(wire, dict):
            raise CoreError("bad_args", f"{name}: the arguments are not an object")
        if found is None:
            return self._retired(name, wire)
        ns, tool = found
        wire = schema.drop_optional_nulls(wire, tool["inputSchema"])
        try:
            size = schema.arguments_bytes(wire)
        except ValueError as e:
            raise CoreError("bad_args", f"{name}: the arguments are not JSON: {e}") from None
        if size > self.max_arguments_bytes:
            raise CoreError("bad_args", f"{name}: the arguments are {size} bytes, more than {self.max_arguments_bytes}")
        errors = schema.validate(wire, tool["inputSchema"], tool["inputSchema"])
        if errors:
            raise CoreError("bad_args", f"{name}: " + "; ".join(errors[:5]))
        return self._remote(ns, tool, wire) if self.mode == "remote" else self._local(ns, tool, wire)

    def _common(self, tool: dict, wire: dict) -> dict:
        rid = wire.get("requestId")
        return {
            "tool": tool["name"],
            "requestId": rid or str(_uuid4()),
            "requestIdGenerated": rid is None,
            "inputSha256": schema.input_sha256(wire, tool["inputSchema"]),
            "deprecated": True if "ug/deprecated" in tool.get("_meta", {}) else None,
        }

    def _retired(self, name: str, wire: dict) -> dict:
        if self.mode == "remote":
            tool = {"name": name}
            try:
                self.transport.run(tool, wire, self._meta())
            except CoreError as e:
                self._record(
                    tool=name,
                    requestId=wire.get("requestId") or str(_uuid4()),
                    requestIdGenerated="requestId" not in wire,
                    outcome=record_outcome(e),
                    correlationId=e.correlation_id,
                    durationMs=0,
                )
                raise
            raise CoreError("transport", f"{name}: the server answered a retired tool")
        cid = new_correlation_id()
        self._record(
            tool=name,
            requestId=wire.get("requestId") or str(_uuid4()),
            requestIdGenerated="requestId" not in wire,
            outcome="VERSION_RETIRED",
            correlationId=cid,
            durationMs=0,
            inputSha256=schema.input_sha256(wire),
        )
        raise CoreError("failed", f"{name} is retired; use {self.retired[name]}", "VERSION_RETIRED", cid)

    def _meta(self) -> dict:
        # the role this connection works for, in both remote forms: the server checks it against the key's roles (hosting.md 5.1)
        return {"ug/role": self.role} if self.role else {}

    def _local(self, ns: str, tool: dict, wire: dict) -> dict:
        cid = new_correlation_id()
        common = self._common(tool, wire)
        params = self.params[ns]
        start = time.monotonic()
        base = {**common, "ruleSet": self.decls[ns]["ruleSet"], "paramsSha256": params.sha256, "correlationId": cid}
        try:
            raw = self.transport.run(tool, ns, wire, params, self.has_params.get(ns, False))
            out = _wire(raw, "bad_result", f"{tool['name']}: the result")
            if not isinstance(out, dict):
                raise CoreError("bad_result", f"{tool['name']}: the result is not an object")
            out.update(
                {
                    "ruleSet": self.decls[ns]["ruleSet"],
                    "paramsSha256": params.sha256,
                    "paramsSource": params.source(tool["_meta"].get("ug/paramsUsed", [])),
                }
            )
            errors = schema.validate(out, tool["outputSchema"], tool["outputSchema"])
            if errors:
                raise CoreError("bad_result", f"{tool['name']}: " + "; ".join(errors[:5]))
        except CoreError as e:
            e.correlation_id = cid
            outcome = record_outcome(e)
            usage = CALL_USAGE if e.code != "config" else None
            self._record(**base, outcome=outcome, usage=usage, durationMs=_ms(start))
            raise
        self._record(**base, outcome="OK", usage=CALL_USAGE, outputSha256=schema.sha256_jcs(out), durationMs=_ms(start))
        return out

    def _remote(self, ns: str, tool: dict, wire: dict) -> dict:
        common = self._common(tool, wire)
        start = time.monotonic()
        cid = None
        try:
            out, rmeta, cid = self.transport.run(tool, wire, self._meta())
            out = _wire(out, "bad_result", f"{tool['name']}: the result")
            errors = schema.validate(out, tool["outputSchema"], tool["outputSchema"]) if isinstance(out, dict) else ["not an object"]
            if errors:
                raise CoreError("bad_result", f"{tool['name']}: " + "; ".join(errors[:5]), None, cid)
        except CoreError as e:
            outcome = record_outcome(e)
            self._record(
                **common,
                ruleSet=self.decls[ns]["ruleSet"],
                outcome=outcome,
                usage=CALL_USAGE,
                correlationId=e.correlation_id,
                durationMs=_ms(start),
            )
            raise
        self._record(
            **common,
            ruleSet=out.get("ruleSet"),
            paramsSha256=out.get("paramsSha256"),
            outcome="OK",
            usage=rmeta.get("ug/usage", CALL_USAGE),
            outputSha256=schema.sha256_jcs(out),
            correlationId=cid,
            durationMs=_ms(start),
        )
        return out


def _ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)


def _uuid4() -> str:
    return str(uuid.uuid4())


def connect(
    pack: pathlib.Path | str,
    *,
    role: str | None = None,
    params: dict | None = None,
    recorder: Callable[[dict], None] | None = None,
    transport: object | None = None,
    layout: Layout | None = None,
    max_arguments_bytes: int = MAX_ARGUMENTS_BYTES,
) -> Core:
    """The pack's core. `role` is the role this connection works for and `params` the values it gives the modules' role parameters
    ({"rank_shrink_k": 2.5}; each name belongs to the module whose params schema has it), local mode only (4.7). `recorder` receives one metering record per executed call.
    `transport`, `layout` and `max_arguments_bytes` are for tests only: pack code leaves them out."""
    return Core(pathlib.Path(pack), role, params, transport, recorder, layout, max_arguments_bytes)


# ------------------------------------------------------------------------------------------------------------------ check-pack

REPOSITORY = "/ug/base/mcp-server"  # its path in a pack's uv.lock git source; this file ships to clients' hosts, so no internal host here
_NOT_PACK_CODE = ("__pycache__", "node_modules", "site-packages")  # directories that are never the pack's own code
_IMPORTERS = ("import_module", "__import__")


def _from_this_repository(source: object) -> bool:
    """A uv.lock `source` that is a git dependency on this repository (its path, with or without .git; any host)."""
    git = source.get("git") if isinstance(source, dict) else None
    if not isinstance(git, str):
        return False
    url = urllib.parse.urlsplit(git.split("#", 1)[0])
    return url.path.removesuffix("/").removesuffix(".git") == REPOSITORY


def _listed_modules(pack: pathlib.Path) -> list[str] | None:
    """[core] modules when it is a list of namespaces, even if the rest of [core] is wrong (read_core reports that); else None."""
    try:
        modules = tomllib.loads((pack / "skill-pack.toml").read_text(encoding="utf-8")).get("core", {}).get("modules")
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, AttributeError):
        return None
    ok = isinstance(modules, list) and modules and all(isinstance(m, str) and m.isalnum() and m.islower() for m in modules)
    return list(modules) if ok else None


def _lock_problems(pack: pathlib.Path, modules: list[str] | None) -> list[str]:
    """uv.lock: of this repository's distributions only ug-mcp-call and the decl / mod of [core] modules; never ug-mcp-server (M10).
    `modules` None ([core] modules unreadable, already reported): only the ug-mcp-server rule, which needs no list."""
    path = pack / "uv.lock"
    try:
        lock = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ["uv.lock: missing; a pack takes ug-mcp-call and its modules as dependencies locked in uv.lock (9.1)"]
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        return [f"uv.lock: not readable: {e}"]
    allowed = {"ug-mcp-call"} | {f"ug-mcp-{kind}-{ns}" for ns in modules or [] for kind in ("decl", "mod")}
    out = []
    for pkg in lock.get("package", []):
        name = pkg.get("name") if isinstance(pkg, dict) else None
        if not isinstance(name, str) or not (name.startswith("ug-mcp-") or _from_this_repository(pkg.get("source"))):
            continue
        if name == "ug-mcp-server":
            out.append("uv.lock: ug-mcp-server is locked; no package depends on the server (M10)")
        elif modules is not None and name not in allowed:
            out.append(
                f"uv.lock: {name} is locked; of ug/base/mcp-server a pack takes only ug-mcp-call and the decl / mod of its "
                f"[core] modules {modules}"
            )
    return out


def _module_imports(tree: ast.AST) -> list[tuple[int, str]]:
    """(line, what) for every import of ug_mcp_server.modules[.*] in a parsed file: import statements (relative ones too, which reach
    a copy bundled next to the code), and importlib.import_module / __import__ with a literal name."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [
                (node.lineno, a.name)
                for a in node.names
                if a.name == "ug_mcp_server.modules" or a.name.startswith("ug_mcp_server.modules.")
            ]
        elif isinstance(node, ast.ImportFrom) and node.module:  # relative too: from .ug_mcp_server.modules (a bundled copy)
            if node.module == "ug_mcp_server.modules" or node.module.startswith("ug_mcp_server.modules."):
                out.append((node.lineno, node.module))
            elif node.module == "ug_mcp_server" and any(a.name == "modules" for a in node.names):
                out.append((node.lineno, "ug_mcp_server.modules"))
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            f = node.func
            called = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
            name = node.args[0].value
            if called in _IMPORTERS and (name == "ug_mcp_server.modules" or name.startswith("ug_mcp_server.modules.")):
                out.append((node.lineno, name))
    return sorted(out)


def _pack_code(pack: pathlib.Path) -> list[pathlib.Path]:
    """The pack's own .py files: not in a hidden directory (.git, .venv), a virtual environment (pyvenv.cfg) or _NOT_PACK_CODE."""
    out = []
    for top, dirs, files in os.walk(pack):
        dirs[:] = sorted(
            d for d in dirs if not d.startswith(".") and d not in _NOT_PACK_CODE and not (pathlib.Path(top) / d / "pyvenv.cfg").exists()
        )
        out += [pathlib.Path(top) / f for f in sorted(files) if f.endswith(".py")]
    return out


def check_pack(pack: pathlib.Path | str, *, layout: Layout | None = None) -> list[str]:
    """The pack-side checks (docs/design.md chapter 13, Q12), one line per problem; [] when the pack passes:

    1. every namespace in skill-pack.toml [core] modules is a module of this repository: its declaration (decl/<namespace>/tools.json)
       is installed, which both modes look tools up in;
    2. of this repository's distributions, uv.lock locks only ug-mcp-call and the decl / mod of those modules, never ug-mcp-server;
    3. no server/ directory and no tools.json at the pack's root (the tools' public side is this repository's declarations);
    4. the pack's code does not import ug_mcp_server.modules.* (a module is reached through the entry only).

    `layout` is for tests only."""
    pack = pathlib.Path(pack)
    if not pack.is_dir():
        return [f"{pack}: not a directory"]
    layout = layout or Layout()
    out: list[str] = []
    modules: list[str] | None
    try:
        modules = read_core(pack)["modules"]
    except CoreError as e:
        out.append(e.message if (pack / "skill-pack.toml").is_file() else "skill-pack.toml: missing; the pack has no [core] modules")
        modules = _listed_modules(pack)
    for ns in modules or []:
        found = layout.find("decl", ns)
        if found is None or not (found / "tools.json").is_file():
            out.append(f"skill-pack.toml [core] modules: {ns!r} is not a module of ug/base/mcp-server (no decl/{ns}/tools.json installed)")
    out += _lock_problems(pack, modules)
    if (pack / "server").is_dir():
        out.append("server/: a pack has no server/; its core is the modules of ug/base/mcp-server, reached through the entry")
    if (pack / "tools.json").exists():
        out.append("tools.json: a pack has no root tools.json; the tools' declarations come from ug/base/mcp-server")
    for path in _pack_code(pack):
        rel = path.relative_to(pack).as_posix()
        try:
            tree = ast.parse(path.read_bytes(), filename=rel)
        except (SyntaxError, ValueError, OSError) as e:
            out.append(f"{rel}: not parsable, so its imports cannot be checked: {e}")
            continue
        for line, name in _module_imports(tree):
            out.append(f"{rel}:{line}: imports {name}: pack code reaches a module through the entry only (from ug_mcp_server import call)")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m ug_mcp_server.call", description="The entry's command line: the pack-side checks.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check-pack", help="check a pack directory (docs/design.md chapter 13); exit 1 on any problem")
    c.add_argument("dir", help="the pack's directory (where skill-pack.toml is)")
    a = ap.parse_args(argv)
    problems = check_pack(a.dir)
    for p in problems:
        print(f"FAIL: {p}")
    print(f"check-pack: {len(problems)} problems ({pathlib.Path(a.dir).resolve()})")
    return 1 if problems else 0


__all__ = ["CODES", "CoreError", "Core", "Layout", "check_pack", "connect"]


if __name__ == "__main__":
    sys.exit(main())
