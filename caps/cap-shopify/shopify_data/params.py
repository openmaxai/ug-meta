"""The business parameters (protocol 12.5): the defaults are read from the params schema, the only place they are written;
a caller overrides one with `--param NAME=VALUE`."""

from __future__ import annotations

import json
from pathlib import Path

from .errors import Refusal

SCHEMA = Path(__file__).resolve().parent.parent / "params" / "shopify.params-1.schema.json"
TYPES = {"integer": int, "number": (int, float), "string": str, "boolean": bool}


def load(overrides: list[str] | None = None) -> dict:
    props = json.loads(SCHEMA.read_text(encoding="utf-8"))["properties"]
    values = {k: v["default"] for k, v in props.items() if "default" in v}
    for pair in overrides or []:
        name, eq, text = pair.partition("=")
        spec = props.get(name)
        if not eq or spec is None:
            raise Refusal("param_unknown", f"--param {pair!r} is not NAME=VALUE with a name of {SCHEMA.name}", names=sorted(props))
        try:
            value = json.loads(text)
        except ValueError:
            value = text
        wrong = (not isinstance(value, TYPES[spec["type"]]) or (isinstance(value, bool) and spec["type"] != "boolean")
                 or ("minimum" in spec and value < spec["minimum"]) or ("maximum" in spec and value > spec["maximum"]))
        if wrong:
            raise Refusal("param_invalid", f"{name}={text!r} does not fit its schema ({spec['type']}, {spec.get('minimum')}..{spec.get('maximum')})", name=name)
        values[name] = value
    return values
