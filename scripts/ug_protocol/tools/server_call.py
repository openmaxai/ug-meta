#!/usr/bin/env python3
"""server_call.py — the one way a pack's code reaches its core (server/): protocol 12.22 (v0.5.62).

Transition (v0.6.0): this adapter moves to ug's MCP server repository (name to be decided), with the packs' server/ cores. A pack
switches its import when it drops the protocol/ copy; a later protocol release removes this file. Until then it works here as before,
same interface. (The S1–S5 checks named below were tools/server_check.py, removed in 0.6.0; the rules stay, held by review.)

    sys.path.insert(0, str(PACK / "protocol" / "tools"))     # the vendored copy
    import server_call
    core = server_call.connect(PACK)                         # once
    out = core.call("daily_step", {"level": 120, "days": [...]})

Local or remote is said in one place, the pack's skill-pack.toml, and nowhere else:

    [core]
    mode = "local"                     # default (no [core] at all is local): server/ runs in this process
    # mode = "remote"                  # server/ runs on a hosted MCP server
    # endpoint = "https://…/mcp"       # remote only

Moving the core to a hosted MCP server changes that setting and nothing a caller wrote: `core.call(name, args)` takes and returns the
same things in both modes and raises the same errors. To make "it passed locally" mean "it passes remotely", the local mode does what
the wire does:
  * the arguments go through JSON (json.dumps with allow_nan=False, then json.loads) before the tool sees them, and so does the result
    before the caller sees it: a set, a date, a dataclass, NaN fail locally as they would on the wire; int keys come back as strings;
    the tool and the caller never share a mutable object;
  * the arguments are validated against the tool's inputSchema and the result against its outputSchema (tools.json, protocol
    schemas/server-tools-1.schema.json), with contract_check.validate, in both modes;
  * the tool is looked up in tools.json in both modes, so an unknown name fails the same way.

tools.json lives at the pack root, outside server/: it is the public face (what tools/list of the MCP server shows anyway) and stays
with the pack when server/ no longer ships (12.22, step two).

Errors: CoreError, with .code one of
  config       skill-pack.toml [core] is wrong, tools.json is missing or malformed, or (local) server/ or the entry is missing
  no_tool      the name is not in tools.json
  bad_args     the arguments are not JSON or do not validate against inputSchema; (remote) isError with code invalid_input
  bad_result   the result is not a JSON object or does not validate against outputSchema
  failed       the tool itself failed: an exception (or sys.exit) in run() locally, JSON-RPC -32603 with data.code server_internal
               remotely (engine server-mcp.md 5.3, T02) — both with .detail "server_internal" (remotely it may also be a passing
               server fault, a worker that crashed: 6.3 retries it with the same request_id); and (remote only) isError with any
               other code: still_running, insufficient_credit, needs_human_input, paused, … (.detail = that code)
  transport    (remote only) the end could not be reached or answered outside HTTP/MCP; HTTP 401/403/503; a JSON-RPC error other
               than -32603 server_internal (-32602, -32600, -32020: the pack and the server disagree), or -32603 with another
               data.code (output_blocked, worker_restarted: .detail)
and .detail the server's own code when there is one (the JSON-RPC data.code or the isError structuredContent.code), else None; a
caller branches on .code and, for remote-only outcomes, on .detail. A business outcome (refused, not enough data, a tier) is a
result in the outputSchema, never a CoreError.

Local mode: server/ is imported as a package under a private name (_ug_core_<hash of the pack path>), so two packs' server/ never meet
in sys.modules; server/ code therefore imports its own modules relatively (`from ._lib import bands`), never as `server.…` (S2).
Remote mode: MCP 2026-07-28 over Streamable HTTP, stateless: one JSON-RPC tools/call per call, with the protocol version and the
client's capabilities in _meta and the Mcp-Method / Mcp-Name / MCP-Protocol-Version headers; a JSON or an event-stream answer. The
error layers are MCP's (agent-flow/engine docs/design/server-mcp.md 5.3): -32603 with data.code server_internal is the tool's own
failure (failed, as an exception locally); any other JSON-RPC error means the pack and the server disagree or the server is in
trouble (transport); isError is a refused input (code invalid_input: bad_args) or another tool-level outcome (failed, .detail).
Numbers: JSON has one number type; a gateway that parses and re-serialises (engine 5.2, TypeScript) may give 1 for 1.0 and loses
integers past 2**53, so compare numbers by value, not by int/float type. Authorization (MCP's
OAuth 2.1) comes with step two (12.22) and changes this file only.

`connect(pack, transport=…)` takes another transport (an object with run(tool, args) -> dict) for tests only; pack code never passes
it (S1), so the mode stays in one place. Standard library only (plus contract_check.py beside this file, itself stdlib when no YAML is
read).
"""

from __future__ import annotations

import hashlib
import http.client
import importlib
import importlib.machinery
import importlib.util
import itertools
import json
import pathlib
import re
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import contract_check as cc  # noqa: E402  (validate: the 12.2 subset of JSON Schema 2020-12)

TOOLS_FILE = "tools.json"
SERVER_DIR = "server"
SCHEMA = HERE.parent / "schemas" / "server-tools-1.schema.json"
MODES = ("local", "remote")
CODES = ("config", "no_tool", "bad_args", "bad_result", "failed", "transport")
MCP_VERSION = "2026-07-28"   # stateless; the server also speaks 2025-11-25 for today's agents (engine server-mcp.md 5.2)
LOOPBACK = ("127.0.0.1", "localhost", "::1")
SERVER_INTERNAL = "server_internal"   # the JSON-RPC -32603 data.code of a tool that raised (engine 5.3); locally, an exception in run()
TIMEOUT = 120.0   # seconds; clearly above the server's sync_wait_cap (60 s, engine chapter 19), so still_running arrives as an answer


class CoreError(Exception):
    """A call that did not give a result. `code` is one of CODES; `detail` the server's own code when there is one (read only);
    the message says which tool and why."""

    def __init__(self, code: str, message: str, detail: str | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self._detail = detail

    @property
    def detail(self) -> str | None:
        return self._detail


def _wire(value: object, code: str, what: str) -> object:
    """`value` as the other end of a JSON wire sees it; CoreError(code) when it is not JSON."""
    try:
        return json.loads(json.dumps(value, allow_nan=False))
    except (TypeError, ValueError) as e:
        raise CoreError(code, f"{what} is not JSON: {e}") from None


def read_mode(pack: pathlib.Path) -> tuple[str, str | None]:
    """(mode, endpoint) from skill-pack.toml [core]; ("local", None) when there is no [core]."""
    path = pack / "skill-pack.toml"
    try:
        conf = tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise CoreError("config", f"skill-pack.toml: {e}") from None
    sec = conf.get("core", {})
    if not isinstance(sec, dict):
        raise CoreError("config", "skill-pack.toml [core] is not a table")
    errors = config_errors(sec)
    if errors:
        raise CoreError("config", "skill-pack.toml [core]: " + "; ".join(errors))
    return sec.get("mode", "local"), sec.get("endpoint")


def config_errors(sec: dict) -> list[str]:
    """What is wrong with a [core] table."""
    out = [f"{k!r} is not a key of [core] (mode, endpoint)" for k in sec if k not in ("mode", "endpoint")]
    mode = sec.get("mode", "local")
    if mode not in MODES:
        out.append(f"mode {mode!r} is not local or remote")
    endpoint = sec.get("endpoint")
    if mode == "remote" and endpoint is None:
        out.append("mode remote needs endpoint")
    if endpoint is not None:
        try:
            url = urllib.parse.urlsplit(endpoint) if isinstance(endpoint, str) else None
            host = url.hostname if url else None
        except ValueError:   # e.g. "https://[::1/mcp": an unclosed IPv6 bracket
            url = host = None
        if url is None or not (url.scheme == "https" or (url.scheme == "http" and host in LOOPBACK)) or not host:
            out.append(f"endpoint {endpoint!r} is an https:// URL (http:// only to this machine)")
    return out


def load_tools(pack: pathlib.Path) -> dict[str, dict]:
    """{name: tool} of the pack's tools.json, validated against schemas/server-tools-1.schema.json; CoreError("config") otherwise."""
    path = pack / TOOLS_FILE
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CoreError("config", f"no {TOOLS_FILE} at the pack root (protocol 12.22)") from None
    except (OSError, ValueError) as e:
        raise CoreError("config", f"{TOOLS_FILE}: {e}") from None
    errors = tools_errors(doc)
    if errors:
        raise CoreError("config", f"{TOOLS_FILE}: " + "; ".join(errors[:5]))
    return {t["name"]: t for t in doc["tools"]}


def tools_errors(doc: object) -> list[str]:
    """tools.json against its schema, and each name once."""
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    errors = cc.validate(doc, schema, schema)
    if not errors and isinstance(doc, dict):
        names = [t["name"] for t in doc["tools"]]
        errors += [f"tool {n!r} is listed twice" for n in sorted({n for n in names if names.count(n) > 1})]
        for t in doc["tools"]:
            for key in ("inputSchema", "outputSchema"):
                errors += [f"tool {t['name']!r} {key}{where}: pattern {pat!r} is not a regular expression ({e})"
                           for where, pat, e in _bad_patterns(t[key])]
    return errors


def _bad_patterns(node: object, where: str = "") -> list[tuple[str, str, str]]:
    """(where, pattern, why) for each `pattern` in a schema that re does not compile (validate would raise re.error at a call)."""
    out: list[tuple[str, str, str]] = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "pattern" and isinstance(v, str):
                try:
                    re.compile(v)
                except re.error as e:
                    out.append((where, v, str(e)))
            else:
                out += _bad_patterns(v, f"{where}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out += _bad_patterns(v, f"{where}[{i}]")
    return out


class LocalTransport:
    """server/ in this process, imported under a name of its own."""

    def __init__(self, pack: pathlib.Path) -> None:
        self.pack = pack
        self.package = "_ug_core_" + hashlib.sha256(str(pack).encode("utf-8")).hexdigest()[:12]

    def _module(self, entry: str):
        server = self.pack / SERVER_DIR
        if not server.is_dir():
            raise CoreError("config", f"mode local and no {SERVER_DIR}/ in the pack")
        if not (self.pack / entry).is_file():
            raise CoreError("config", f"{entry} is not a file of the pack")
        if self.package not in sys.modules:
            init = server / "__init__.py"
            if init.is_file():
                spec = importlib.util.spec_from_file_location(self.package, init, submodule_search_locations=[str(server)])
            else:
                spec = importlib.machinery.ModuleSpec(self.package, None, is_package=True)
            module = importlib.util.module_from_spec(spec)
            module.__path__ = [str(server)]
            sys.modules[self.package] = module
            if init.is_file():
                try:
                    spec.loader.exec_module(module)
                except (Exception, SystemExit) as e:   # sys.exit at import time ends no caller either
                    del sys.modules[self.package]
                    raise CoreError("config", f"{SERVER_DIR}/__init__.py: {type(e).__name__}: {e}") from None
        dotted = ".".join(pathlib.PurePosixPath(entry).with_suffix("").parts[1:])
        try:
            return importlib.import_module(f"{self.package}.{dotted}")
        except (Exception, SystemExit) as e:
            raise CoreError("config", f"{entry} does not import: {type(e).__name__}: {e}") from None

    def run(self, tool: dict, args: dict) -> object:
        fn = getattr(self._module(tool["entry"]), "run", None)
        if not callable(fn):
            raise CoreError("config", f"{tool['entry']} has no run(args)")
        try:
            return fn(args)
        except (Exception, SystemExit) as e:   # the tool's own failure; remotely the server answers -32603 server_internal (5.3)
            raise CoreError("failed", f"{tool['name']}: {type(e).__name__}: {e}", SERVER_INTERNAL) from None


class RemoteTransport:
    """An MCP server over Streamable HTTP, protocol version 2026-07-28: stateless (no initialize, no session), each request says its
    version and the client's capabilities in _meta and repeats method and tool name in the Mcp-Method / Mcp-Name headers."""

    def __init__(self, endpoint: str, timeout: float = TIMEOUT) -> None:
        self.endpoint = endpoint
        self.timeout = timeout
        self.ids = itertools.count(1)

    def _post(self, method: str, name: str, params: dict) -> dict:
        remote = "remote core (skill-pack.toml [core] endpoint)"
        rid = next(self.ids)
        message = {"jsonrpc": "2.0", "id": rid, "method": method,
                   "params": {**params, "_meta": {"io.modelcontextprotocol/protocolVersion": MCP_VERSION,
                                                  "io.modelcontextprotocol/clientCapabilities": {}}}}
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": MCP_VERSION, "Mcp-Method": method, "Mcp-Name": name}
        req = urllib.request.Request(self.endpoint, data=json.dumps(message).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8")
                kind = resp.headers.get_content_type()
        except urllib.error.HTTPError as e:   # 401/403 (authorization), 503 (Retry-After), …: engine 5.3's HTTP layer
            raise CoreError("transport", f"{remote}: HTTP {e.code}", f"http_{e.code}") from None
        except urllib.error.URLError as e:
            raise CoreError("transport", f"{remote}: {type(e).__name__} ({type(e.reason).__name__})") from None
        except (http.client.HTTPException, OSError, ValueError) as e:
            raise CoreError("transport", f"{remote}: {type(e).__name__}") from None
        try:
            if kind == "text/event-stream":
                for data in _sse_data(body):
                    got = json.loads(data)
                    if isinstance(got, dict) and got.get("id") == rid:
                        return got
            else:
                got = json.loads(body)
        except ValueError:
            raise CoreError("transport", f"{remote}: invalid JSON-RPC response") from None
        if kind == "text/event-stream":
            raise CoreError("transport", f"{remote}: no answer to the request in the event stream")
        if not isinstance(got, dict) or got.get("id") != rid:
            raise CoreError("transport", f"{remote}: the answer is not the JSON-RPC response to the request")
        return got

    def run(self, tool: dict, args: dict) -> object:
        got = self._post("tools/call", tool["name"], {"name": tool["name"], "arguments": args})
        if "error" in got:   # engine 5.3: -32603 server_internal is the tool's own failure; the rest is skew or the server's trouble
            err = got["error"] if isinstance(got["error"], dict) else {}
            data = err.get("data") if isinstance(err.get("data"), dict) else {}
            detail = data.get("code") if isinstance(data.get("code"), str) else None
            said = f"{tool['name']}: JSON-RPC {err.get('code')}: {err.get('message', got['error'])}" + (f" ({detail})" if detail else "")
            if err.get("code") == -32603 and detail == SERVER_INTERNAL:
                raise CoreError("failed", said, detail)
            raise CoreError("transport", said, detail)
        result = got.get("result")
        if not isinstance(result, dict) or result.get("resultType", "complete") != "complete":
            raise CoreError("transport", f"{tool['name']}: tools/call gave no complete result")
        if result.get("isError"):   # the tool's own failure; a refused input comes back as code invalid_input
            sc = result.get("structuredContent") if isinstance(result.get("structuredContent"), dict) else {}
            text = sc.get("message") or " ".join(c.get("text", "") for c in result.get("content", []) if isinstance(c, dict))
            code = sc.get("code") if isinstance(sc.get("code"), str) else None
            raise CoreError("bad_args" if code == "invalid_input" else "failed", f"{tool['name']}: {text or 'isError'}", code)
        if "structuredContent" not in result:
            raise CoreError("bad_result", f"{tool['name']}: no structuredContent (the tool declares an outputSchema)")
        return result["structuredContent"]


def _sse_data(body: str) -> list[str]:
    """The data of each event of a text/event-stream body: an event's data: lines joined with \\n (the SSE rule), events with no data
    (a priming event, a comment, a retry: line) left out."""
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


class Core:
    """A pack's core, local or remote as skill-pack.toml [core] says. Make one with connect()."""

    def __init__(self, pack: pathlib.Path, transport: object | None = None) -> None:
        self.pack = pathlib.Path(pack).resolve()
        self.mode, endpoint = read_mode(self.pack)
        self.tools = load_tools(self.pack)
        self.transport = transport or (LocalTransport(self.pack) if self.mode == "local" else RemoteTransport(endpoint))

    def call(self, name: str, args: dict) -> dict:
        """The result of tool `name` on `args`, validated both ways; CoreError otherwise (see the module's docstring)."""
        tool = self.tools.get(name)
        if tool is None:
            raise CoreError("no_tool", f"{name!r} is not in {TOOLS_FILE}")
        wire = _wire(args, "bad_args", f"{name}: the arguments")
        errors = cc.validate(wire, tool["inputSchema"], tool["inputSchema"])
        if errors:
            raise CoreError("bad_args", f"{name}: " + "; ".join(errors[:5]))
        out = _wire(self.transport.run(tool, wire), "bad_result", f"{name}: the result")
        if not isinstance(out, dict):
            raise CoreError("bad_result", f"{name}: the result is {type(out).__name__}, not an object")
        errors = cc.validate(out, tool["outputSchema"], tool["outputSchema"])
        if errors:
            raise CoreError("bad_result", f"{name}: " + "; ".join(errors[:5]))
        return out


def connect(pack: pathlib.Path | str, *, transport: object | None = None) -> Core:
    """The pack's core. `transport` is for tests only (S1): pack code leaves it out, so [core] mode alone decides."""
    return Core(pathlib.Path(pack), transport)
