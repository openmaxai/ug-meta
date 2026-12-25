"""The pack's own connector, run by conn.py when `SHOPIFY_READ_CMD` is not set. It takes the action as its argument and the parameters
as one JSON object on stdin, asks the host's OpenMax connector CLI (`… conn.invoke '{"app", "action", "params"}'`) and prints the one
object `{"status_code", "headers", "body"}` out of what the CLI prints around it. It holds no credential (the connector injects it) and
refuses an action that is not a Shopify read, a second lock behind conn.py's closed table. Stdlib only: it runs as a script."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

APP_ENV, APP = "SHOPIFY_CONN_APP", "shopify-oauth"
CLI_ENV = "SHOPIFY_OPENMAX_CLI"
CLI = ".claude/skills/openmax/src/cli/conn.js"          # under the host agent's folder, `ZYLOS_DIR` or ~/zylos
READ = re.compile(r"^shopify-[a-z-]+/(get|get-[a-z-]+|list|list-[a-z-]+|count)$")


def command_line() -> list[str] | None:
    """The host's connector CLI without its invoke word; None when the host has none."""
    own = (os.environ.get(CLI_ENV) or "").strip()
    if own:
        try:
            return shlex.split(own)
        except ValueError:
            return None
    path = Path(os.environ.get("ZYLOS_DIR") or Path.home() / "zylos") / CLI
    return ["node", str(path)] if path.is_file() else None


def app() -> str:
    return (os.environ.get(APP_ENV) or "").strip() or APP


def answer(text: str) -> dict:
    """The first line from which a JSON object decodes wins. A proxied connection answers `{"data": {"status_code", "body"}}`, a
    direct one the object itself."""
    lines = text.splitlines()
    for i in range(len(lines)):
        try:
            doc, _ = json.JSONDecoder(strict=False).raw_decode("\n".join(lines[i:]))
        except ValueError:
            continue
        if isinstance(doc, dict):
            inner = doc.get("data")
            return inner if isinstance(inner, dict) and "status_code" in inner else doc
    return {"status_code": 0, "headers": {}, "body": {"errors": "the connector CLI printed no JSON object"}}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: connector.py <action>   (parameters as one JSON object on stdin)", file=sys.stderr)
        return 2
    if not READ.fullmatch(argv[0]):
        print(f"refused: {argv[0]} is not a Shopify read action", file=sys.stderr)
        return 2
    cli = command_line()
    if not cli:
        print(f"no OpenMax connector CLI on this host ({CLI_ENV} names one)", file=sys.stderr)
        return 2
    try:
        params = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        print("the parameters on stdin are not one JSON object", file=sys.stderr)
        return 2
    payload = {"app": app(), "action": argv[0], "params": params}
    try:
        proc = subprocess.run([*cli, "conn.invoke", json.dumps(payload)], capture_output=True, text=True, check=False)
    except FileNotFoundError as e:
        print(str(e)[:300], file=sys.stderr)
        return 127
    if proc.returncode != 0 and not (proc.stdout or "").strip():
        err = [ln for ln in (proc.stderr or "").splitlines() if ln.strip()]
        said = next((ln for ln in reversed(err) if ln.lstrip().startswith("{")), err[-1] if err else "")   # the CLI's own error is one JSON line
        print(said.strip()[:400], file=sys.stderr)
        return proc.returncode or 1
    doc = answer(proc.stdout or "")
    print(json.dumps({"status_code": doc.get("status_code"), "headers": doc.get("headers") or {}, "body": doc.get("body")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
