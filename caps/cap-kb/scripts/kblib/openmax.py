"""The one way this pack talks to the client's knowledge base: the openmax skill's kb command, run as the host's own agent. This pack
holds no token and reads none.

Every call passes the kit's write guard first: the kill switch (KB_KILL) and a STOP file in the data folder stop reads and writes;
a write also needs KB_ALLOW_WRITES=1 and has to be one of the calls below with exactly those fields. Nothing that deletes is among them.
The client program puts an id into the request's path as it is, so an id (of a knowledge base, a node, a page, an org) is one plain
segment or the call is not made: anything else could turn an allowed call into another one.
A call that was answered 429 was not done and is sent again after a wait; anything else is sent once."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
from pathlib import Path

from kit import write_guard
from kit.contract import SkillPackError

from kblib.core import Refusal, data_dir

ROOT = Path(__file__).resolve().parents[2]
CLI = Path.home() / "zylos" / ".claude" / "skills" / "openmax" / "src" / "cli" / "kb.js"
READS = ("kb.list", "kb.node_get", "kb.node_breadcrumb", "kb.node_children", "kb.tree_roots", "kb.page_get", "kb.page_content", "kb.file_download")
WRITE_FIELDS = {
    "kb.folder_create": ("kbId", "parentId", "name"),
    "kb.upload": ("filePath", "parentId", "filename"),
    "kb.node_move": ("kbId", "nodeId", "parentId"),
    "kb.node_rename": ("kbId", "nodeId", "name"),
    "kb.page_create": ("kbId", "parentId", "title", "format", "body", "message"),
    "kb.page_content_write": ("pageId", "body", "baseRevisionId", "message"),
}
ALSO = {"kb.folder_create": (("kbId", "name"),)}      # a folder at the top of a knowledge base that is itself the root: no parent
ALLOWED = {("POST", f"/{command}"): write_guard.Endpoint("json", None, tuple(write_guard.shape(*f) for f in (fields, *ALSO.get(command, ()))))
           for command, fields in WRITE_FIELDS.items()}
IDS = ("kbId", "nodeId", "parentId", "pageId")
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
WAIT_429 = 60.0          # seconds: the client prints no Retry-After, and page writes are limited per minute
TRIES_429 = 3
PAGE_SPACING = 1.25      # seconds between page writes: under 50 a minute
TIMEOUT = 600
STOPPED = ("write_killed", "write_stop_file", "write_stop_unchecked")


class KbError(Exception):
    """The knowledge base (or the client program) did not do what was asked. `status` is None when no answer came."""

    def __init__(self, command: str, status: int | None, message: str):
        super().__init__(f"{command}: {status or 'no answer'} {message}".strip())
        self.command, self.status = command, status


def wait(seconds: float) -> None:
    time.sleep(seconds * float(os.environ.get("KB_WAIT_SCALE", "1")))


def plain_id(value) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def bad_id(command: str, field: str) -> Refusal:
    return Refusal("write_value_refused", f"{command}: {field} is not an id (letters, digits, '-' and '_'); nothing was sent", command=command)


def command_line() -> list[str]:
    own = os.environ.get("KB_OPENMAX_CLI")
    return shlex.split(own) if own else ["node", str(CLI)]


def _last_json(text: str):
    """The JSON document at the end of what the client printed (log lines may come first); None when there is none."""
    lines = text.strip().splitlines()
    for n, line in enumerate(lines):
        if line.startswith(("{", "[")) or line in ("null", "undefined"):
            rest = "\n".join(lines[n:])
            if rest == "undefined":
                return {}
            try:
                return json.loads(rest)
            except ValueError:
                continue
    return None


def _guard() -> write_guard.Guard:
    os.environ["KIT_SKILL_PACK_ROOT"] = str(ROOT)          # the kit reads this pack's table, whoever started us
    os.environ["KB_DATA_DIR"] = str(data_dir())            # it takes the folder only as an absolute path
    return write_guard.Guard(ALLOWED, validators={k: plain_id for k in IDS}, kill_env="KB_KILL", opt_in_env="KB_ALLOW_WRITES")


def switches() -> tuple[str | None, str | None]:
    """(code, words) of why no write goes out now; (None, None) when writes are on."""
    why = _guard().refusal()
    return (None, None) if why is None else (why.code, str(why))


class Client:
    def __init__(self, org: str | None = None):
        if org is not None and not plain_id(org):
            raise bad_id("kb", "org")
        self.org = org
        self.guard = _guard()
        self.writer = write_guard.Writer(self.guard, self._send)
        self._last_page_write = 0.0

    def ensure_not_stopped(self) -> None:
        why = self.guard.refusal()
        if why is not None and why.code in STOPPED:
            raise Refusal(why.code, str(why), ["openmax-kb doctor"])

    def _run(self, command: str, params: dict) -> tuple[int, object]:
        env = {**os.environ, "COCO_RPC_LOG": "0"}
        body = {**params, **({"org": self.org} if self.org else {})}
        try:
            got = subprocess.run([*command_line(), command, json.dumps(body, ensure_ascii=False)], capture_output=True, text=True,
                                 timeout=TIMEOUT, env=env, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise KbError(command, None, type(e).__name__) from None
        if got.returncode == 0:
            out = _last_json(got.stdout)
            if out is None:
                raise KbError(command, None, "the reply was not JSON")
            return 200, out
        error = _last_json(got.stderr) or {}
        status = error.get("status") if isinstance(error, dict) else None
        if not isinstance(status, int):
            raise KbError(command, None, "no status in the error")
        return status, error

    def _send(self, method: str, path: str, body: dict, media: str) -> tuple[int, object]:
        return self._run(path[1:], body)

    def read(self, command: str, **params):
        if command not in READS:
            raise Refusal("write_not_allowed", f"{command} is not one of the calls this pack reads with", command=command)
        for field, value in params.items():                 # a read takes ids and nothing else
            if field not in IDS or not plain_id(value):
                raise bad_id(command, field)
        self.ensure_not_stopped()
        for attempt in range(TRIES_429):
            status, out = self._run(command, params)
            if status != 429 or attempt == TRIES_429 - 1:
                break
            wait(WAIT_429)
        if status >= 400:
            raise KbError(command, status, str(out.get("error", ""))[:200])
        return out

    def write(self, command: str, **params):
        if command.startswith("kb.page_"):
            since = time.monotonic() - self._last_page_write
            if since < PAGE_SPACING:
                wait(PAGE_SPACING - since)
        for attempt in range(TRIES_429):
            try:
                status, out = self.writer.call("POST", f"/{command}", params)
            except write_guard.WriteFailed as e:           # sent, no answer: never sent again
                raise KbError(command, None, str(e)[:200]) from None
            except SkillPackError as e:
                why = e.args[0] if e.args else e
                raise Refusal(getattr(why, "code", "write_refused"), str(why), ["openmax-kb doctor"], command=command) from None
            if status != 429 or attempt == TRIES_429 - 1:
                break
            wait(WAIT_429)
        if command.startswith("kb.page_"):
            self._last_page_write = time.monotonic()
        if status >= 400:
            raise KbError(command, status, str(out.get("error", ""))[:200])
        return out
