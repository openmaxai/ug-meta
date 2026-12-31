"""The business parameters (protocol 12.5): the defaults are written only in the params schema; a role overrides one with
`--param NAME=VALUE --role ROLE`, and the document says whose value it used."""

from __future__ import annotations

import json

import contract_check

from . import ROOT
from .errors import Refused

SCHEMA = ROOT / "params" / "measurement.params-1.schema.json"


def load(overrides: list[str] | None = None, role: str | None = None) -> dict[str, dict]:
    """{name: {"value", "source"}}."""
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    props = schema["properties"]
    out = {k: {"value": v["default"], "source": "default"} for k, v in props.items()}
    for pair in overrides or []:
        name, eq, text = pair.partition("=")
        if not eq or name not in props:
            raise Refused("param_unknown", f"{pair} is not NAME=VALUE with a name of {SCHEMA.name}",
                          [f"--param NAME=VALUE, NAME one of {', '.join(sorted(props))}"], param=name)
        if role not in props[name]["x-roles"]:
            raise Refused("param_role", f"{name} may be overridden by {', '.join(props[name]['x-roles'])}: say which with --role",
                          [f"--role {props[name]['x-roles'][0]}"], param=name)
        try:
            value = json.loads(text)
        except ValueError:
            value = text
        problems = contract_check.validate(value, props[name], schema, name)
        if problems:
            raise Refused("param_invalid", problems[0], [f"see {SCHEMA.name}"], param=name)
        out[name] = {"value": value, "source": role}
    return out
