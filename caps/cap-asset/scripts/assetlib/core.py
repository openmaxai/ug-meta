"""What every verb shares: the refusal, the data folder, the clock and the business parameters."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import ug_protocol  # the protocol package: scripts/ug_protocol in a release, .venv (uv.lock) in a checkout

PACK = "asset"
ROOT = Path(__file__).resolve().parents[2]
PROTOCOL = ug_protocol.ROOT
ug_protocol.tools_on_path()

import contract_check  # noqa: E402  (the protocol's validator: the one reader of its schemas)
import contract_rules  # noqa: E402  (the rules a schema cannot say)


class Refusal(Exception):
    """A refusal the caller can branch on: a message code, words for a person and the command that fixes it."""

    def __init__(self, code: str, error: str, next_: list[str] | None = None, **params):
        super().__init__(error)
        self.code, self.error, self.next, self.params = code, error, next_ or [], params


def data_dir() -> Path:
    value = os.environ.get("ASSET_DATA_DIR")
    if not value:
        raise Refusal("data_dir_unset", "ASSET_DATA_DIR is not set: the folder this capability keeps its database in",
                      ["export ASSET_DATA_DIR=<folder>"])
    path = Path(value).expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def now() -> datetime:
    """UTC now; ASSET_NOW (ISO 8601) fixes it for a replay or a test."""
    fixed = os.environ.get("ASSET_NOW")
    value = datetime.fromisoformat(fixed.replace("Z", "+00:00")) if fixed else datetime.now(timezone.utc)
    return value.astimezone(timezone.utc).replace(microsecond=0)


def stamp() -> str:
    return now().isoformat().replace("+00:00", "Z")


def _given(file: str, schema: dict) -> dict:
    try:
        text = Path(file).read_text("utf-8")
        if file.endswith(".json"):
            given = json.loads(text)
        else:
            import yaml
            given = yaml.safe_load(text) or {}
    except (OSError, ValueError, ImportError) as e:
        raise Refusal("params_unreadable", f"{file}: {e}", file=file) from e
    errors = contract_check.validate(given, schema, schema)
    if errors:
        raise Refusal("params_invalid", f"{file}: {errors[0]}", file=file)
    return given


def params(override: str | None = None) -> dict:
    """The business parameters: the defaults of params/asset.params-1.schema.json, then what a person set on this host
    (params.json in the data folder), then a role's own values (JSON or YAML)."""
    schema = json.loads((ROOT / "params" / f"{PACK}.params-1.schema.json").read_text("utf-8"))
    values = {k: v["default"] for k, v in schema["properties"].items() if "default" in v}
    own = data_dir() / "params.json"
    for file in (str(own) if own.is_file() else None, override):
        if file:
            values.update(_given(file, schema))
    return values
