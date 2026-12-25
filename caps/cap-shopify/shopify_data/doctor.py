"""`doctor`: the protocol package holds this pack's contracts, the data folder is writable and the cache is not a newer release's. A connector not set
up yet and a shop not read yet are warnings, not failures: a fresh install is healthy."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import ug_protocol

from . import cache, conn, connector, contract, store
from .errors import Refusal, warning

ROOT = Path(__file__).resolve().parent.parent
ENTRY = ROOT / "bin/openmax-shopify"
PROVIDES = ("catalog/1", "onboard.reads/1", "promo.calendar/1", "shop.cohorts/1", "shop.connection/1", "shop.costs/1", "shop.funnel/1", "shop.orders/1", "stock.verdict/1")


def _protocol() -> tuple[bool, str]:
    unread = []
    for cid in PROVIDES:
        try:
            contract.schema(cid)
        except (OSError, ValueError):
            unread.append(cid)
    return not unread, f"ug-protocol {ug_protocol.__version__}" + (f", unreadable: {', '.join(unread)}" if unread else "")


def _entry() -> tuple[bool, str]:
    return (True, "executable") if os.access(ENTRY, os.X_OK) else (False, f"{ENTRY} is not executable")


def _data() -> tuple[bool, str]:
    try:
        folder = store.data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
    except (Refusal, OSError) as e:
        return False, str(e)
    return True, "writable"


def _command(warnings: list) -> tuple[bool, str]:
    if (os.environ.get(conn.ENV) or "").strip():
        return True, "set"
    if connector.command_line():
        return True, f"the pack's own connector, app {connector.app()}"
    warnings.append(warning("conn_no_command", f"No OpenMax connector CLI here and {conn.ENV} is not set: the shop cannot be read"))
    return True, "none"


def _reading(warnings: list) -> tuple[bool, str]:
    try:
        cache.check_layout()
        return True, f"the shop as read {cache.Cache().info['pulled_at']}"
    except Refusal as e:
        if e.code != "no_reading":
            return False, f"{e.code}: {e.error}"
        warnings.append(warning(e.code, f"{e.error}: run `openmax-shopify pull shop --all`"))
        return True, "none yet"


def run() -> tuple[list[dict], list[dict]]:
    """(the checks, the warnings)."""
    warnings: list[dict] = []
    checks = (("protocol", _protocol), ("command", _entry), ("data_dir", _data), ("read_command", lambda: _command(warnings)),
              ("shop_reading", lambda: _reading(warnings)))
    return [{"id": name, "ok": ok, "detail": detail} for name, (ok, detail) in ((n, f()) for n, f in checks)], warnings
