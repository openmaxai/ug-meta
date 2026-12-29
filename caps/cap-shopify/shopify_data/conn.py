"""The shop's read transport: the host's connector, behind one command: the one `SHOPIFY_READ_CMD` names (split like a shell line,
no shell), else the pack's own connector.py. The action is its last argument, the parameters one JSON object on stdin, and it prints one JSON object:
`{"status_code": 200, "headers": {...}, "body": {...}}`. The pack never sees the shop's credential.

Read only by a closed table: `ACTIONS` lists what may be asked and the parameters each takes; anything else is refused before the
command runs. Nothing that passes through here is printed.

Ported from shopify-skill-pack@5924212:scripts/_lib/shopify_conn.py.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

from . import connector
from .errors import Refusal

ENV = "SHOPIFY_READ_CMD"
TIMEOUT = 180.0
SLOW_AT, SLOW_S = 0.8, 2.0          # past this share of the call bucket the next call waits
RETRIES_429, RETRIES_FAILED, FAILED_WAIT_S = 3, 2, 3.0
PAGE, PAGE_MIN = 250, 50

ACTIONS: dict[str, frozenset[str]] = {
    "shopify-access-scopes/list": frozenset(),
    "shopify-shop/get": frozenset(("fields",)),
    "shopify-shop/list-locations": frozenset(),
    "shopify-products/list": frozenset(("limit", "page_info")),
    "shopify-inventory/list-items": frozenset(("ids", "limit")),
    "shopify-inventory/list-levels": frozenset(("inventory_item_ids", "limit")),     # no page cursor
    "shopify-price-rules/list": frozenset(("limit", "page_info")),
    "shopify-orders/list": frozenset(("status", "created_at_min", "limit", "page_info")),
    "shopify-reports/list-shopifyql": frozenset(("query",)),                         # one fixed read-only GraphQL document
    "shopify-delivery/list-profiles": frozenset(("after",)),                         # one fixed read-only GraphQL document
}
NEXT = re.compile(r'<([^>]+)>\s*;\s*rel="?next"?')

Run = Callable[[list[str], str, float], tuple[int, str, str]]


def _run(argv: list[str], stdin: str, timeout: float) -> tuple[int, str, str]:
    try:
        p = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as e:
        return 127, "", str(e)
    except subprocess.TimeoutExpired:
        return 124, "", f"no answer within {int(timeout)} s"
    return p.returncode, p.stdout or "", p.stderr or ""


def command() -> list[str]:
    own = (os.environ.get(ENV) or "").strip()
    try:
        argv = shlex.split(own)
    except ValueError as e:
        raise Refusal("conn_failed", f"{ENV} cannot be read as a command: {e}", ["openmax-shopify doctor"]) from None
    if not own and connector.command_line():
        argv = [sys.executable, connector.__file__]
    if not argv:
        raise Refusal("conn_no_command", f"No command reads the shop: this host has no OpenMax connector CLI and {ENV} is not set",
                      [f"install the openmax skill on this host and connect Shopify there (or set {connector.CLI_ENV} to its connector command)",
                       "openmax-shopify doctor"])
    return argv


def _cut(text: Any, n: int = 200) -> str:
    s = " ".join((text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _header(headers: dict, name: str):
    return next((v for k, v in (headers or {}).items() if k.lower() == name), None)


def next_page(headers: dict) -> str | None:
    m = NEXT.search(str(_header(headers, "link") or ""))
    if not m:
        return None
    return (urllib.parse.parse_qs(urllib.parse.urlsplit(m.group(1)).query).get("page_info") or [None])[0]


@dataclass
class Conn:
    run: Run = _run
    sleep: Callable[[float], None] = time.sleep
    argv: list[str] | None = None
    _slow: bool = field(default=False, repr=False)

    def get(self, action: str, params: dict | None = None) -> tuple[Any, dict]:
        """(body, headers) of one read; a refusal on anything but a 200 with a JSON object."""
        takes = ACTIONS.get(action)
        params = {k: v for k, v in (params or {}).items() if v is not None}
        if takes is None or set(params) - takes:
            raise Refusal("conn_action_refused", f"{action} with {sorted(params)} is not a read this pack makes", action=action)
        if self.argv is None:
            self.argv = command()
        failed = limited = 0
        while True:
            if self._slow:
                self.sleep(SLOW_S)
            code, out, err = self.run([*self.argv, action], json.dumps(params), TIMEOUT)
            if code != 0 and not out.strip():
                if failed < RETRIES_FAILED:          # every action is a read, so a second try changes nothing
                    failed += 1
                    self.sleep(FAILED_WAIT_S)
                    continue
                raise Refusal("conn_failed", f"The connector command exited {code} on {action}: {_cut(err) or '(no message)'}", ["openmax-shopify doctor"], action=action)
            try:
                doc = json.loads(out)
            except ValueError:
                doc = None
            if not isinstance(doc, dict) or "status_code" not in doc:
                raise Refusal("conn_bad_answer", f"The connector command printed no {{status_code, headers, body}} object for {action}", action=action)
            status, headers, body = doc.get("status_code"), doc.get("headers") or {}, doc.get("body")
            if isinstance(body, str):
                try:
                    body = json.loads(body)
                except ValueError:
                    pass
            m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", str(_header(headers, "x-shopify-shop-api-call-limit") or ""))
            if m and int(m.group(2)):
                self._slow = int(m.group(1)) / int(m.group(2)) >= SLOW_AT
            if status == 429 and limited < RETRIES_429:
                limited += 1
                try:
                    self.sleep(max(1.0, float(_header(headers, "retry-after"))))
                except (TypeError, ValueError):
                    self.sleep(SLOW_S)
                continue
            if status != 200 or not isinstance(body, dict):
                said = body.get("errors") if isinstance(body, dict) and status != 200 else None     # the body may hold the shop's data
                raise Refusal("conn_http_error", f"Shopify answered {status} to {action}: {_cut(said) or '(no body)'}",
                              ["check the connection's scopes on the host"] if status in (401, 403) else [], action=action, status=status)
            return body, headers

    def listing(self, body: dict, key: str, action: str) -> list[dict]:
        items = body.get(key)
        if not isinstance(items, list):
            raise Refusal("conn_bad_answer", f"The answer to {action} has no {key} list", action=action)
        return items

    def one(self, action: str, params: dict, key: str) -> tuple[list[dict], bool]:
        """(items, whether the page filled) of a list that has no cursor."""
        body, headers = self.get(action, {"limit": PAGE, **params})
        items = self.listing(body, key, action)
        return items, len(items) >= PAGE or next_page(headers) is not None

    def pages(self, action: str, params: dict, key: str) -> Iterator[dict]:
        """Every item of a paged list. The next call carries the cursor and `limit` only (Shopify refuses a filter beside a cursor)."""
        params = {"limit": PAGE, **params}
        while True:
            try:
                body, headers = self.get(action, params)
            except Refusal as e:
                if e.code != "conn_failed" or params["limit"] <= PAGE_MIN:
                    raise
                params = {**params, "limit": max(PAGE_MIN, params["limit"] // 2)}      # a big page the connector drops: same cursor, smaller
                continue
            yield from self.listing(body, key, action)
            cursor = next_page(headers)
            if not cursor:
                return
            params = {"limit": params["limit"], "page_info": cursor}
