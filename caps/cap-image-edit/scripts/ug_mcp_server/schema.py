"""The schema layer shared by the entry (call.py) and the server, so both decide the same (docs/design.md 4.4, 5.3, chapter 9).

  validate(value, schema, root)   the errors of a value against a schema in the protocol 12.2 keyword subset of JSON Schema 2020-12,
                                  plus three asserted formats (date, date-time, uuid) and the Money checks of 4.4.2 (1)-(3) on every
                                  value reached through MONEY_REF or MONEY_PRECISE_REF
  drop_optional_nulls(v, s, root) 4.4.1: an optional key whose value is null and whose schema does not take null is left out, at every
                                  level (contract parts too), before validating and hashing
  jcs(value)                      RFC 8785 (JCS) canonical JSON text (the `rfc8785` library); ValueError for what JCS cannot carry
  input_sha256(args, schema)      5.3: drop optional nulls, drop requestId, NFC a copy, JCS, SHA-256
  arguments_bytes(args)           chapter 9 "入参大小": the UTF-8 length of the JCS text (no null dropping, no NFC)

Messages are public text (AGENTS.md "Public Description Rules"): a JSON path and what is wrong, no internals. Standard library plus `rfc8785` (pure Python, no dependencies) for JCS; the validator stays standard library
so that ug-mcp-call carries no compiled wheel (jsonschema pulls rpds-py, which the engine's release bundler refuses).
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import math
import re
import unicodedata
from decimal import Decimal

import rfc8785

from . import money

# protocol 12.2: the keywords a schema may use. CONSTRAINTS are checked; ANNOTATIONS are not (format is asserted for FORMATS only).
CONSTRAINTS = frozenset(
    {
        "type",
        "properties",
        "required",
        "items",
        "enum",
        "const",
        "pattern",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "minProperties",
        "additionalProperties",
        "$ref",
        "$defs",
        "anyOf",
        "allOf",
        "oneOf",
        "if",
        "then",
        "else",
    }
)
ANNOTATIONS = frozenset({"title", "description", "$id", "$comment", "$schema", "format", "examples", "default"})
KEYWORDS = CONSTRAINTS | ANNOTATIONS
FORMATS = ("date", "date-time", "uuid")  # asserted here, not annotations (4.4.3, chapter 19)

MONEY_REF = "#/$defs/Money"  # how a tool's own schema says "an amount of money" (4.4.2); the registry puts MONEY there
MONEY = {
    "type": "object",
    "description": "An amount of money: a decimal number in the currency's major unit and its ISO 4217 code.",
    "required": ["amount", "currency"],
    "properties": {
        "amount": {
            "type": "number",
            "minimum": 0,
            "maximum": money.LIMIT - 1,  # 999999999999999: the subset has no exclusiveMaximum (4.4.2 (2))
            "description": "The amount in the currency's major unit, with no more decimal places than the currency has.",
        },
        "currency": {
            "type": "string",
            "pattern": "^[A-Z]{3}$",
            "maxLength": 3,
            "description": "The ISO 4217 currency code, for example CNY.",
        },
    },
}

MONEY_PRECISE_REF = "#/$defs/MoneyPrecise"  # a price, or the amount of one call: may be finer than the currency's decimals (4.4.2 (7))
MONEY_PRECISE = {
    **MONEY,
    "description": "A price or the amount of a metered call: a decimal number in the currency's major unit, which may be finer than the "
    "currency's own decimals, and its ISO 4217 code.",
    "properties": {
        **MONEY["properties"],
        "amount": {
            **MONEY["properties"]["amount"],
            "description": f"The amount in the currency's major unit, with at most {money.PRECISE_DECIMALS} decimal places.",
        },
    },
}
MONEY_CHECKS = {MONEY_REF: money.check, MONEY_PRECISE_REF: money.check_precise}

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATE_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})$")
_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_TYPE_NAMES = {dict: "object", list: "array", str: "string", bool: "boolean", type(None): "null", int: "integer", float: "number"}


# ---------------------------------------------------------------------------------------------------------------------- validate


def resolve(ref: str, root: dict) -> object | None:
    """The schema a local reference (#, #/a/b with ~0 ~1 escapes) points at in `root`, or None."""
    if not isinstance(ref, str) or not ref.startswith("#"):
        return None
    node: object = root
    if ref in ("#", "#/"):
        return node
    if not ref.startswith("#/"):
        return None
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            return None
    return node


def _type_ok(value: object, t: str) -> bool:
    if t == "object":
        return isinstance(value, dict)
    if t == "array":
        return isinstance(value, list)
    if t == "string":
        return isinstance(value, str)
    if t == "boolean":
        return isinstance(value, bool)
    if t == "null":
        return value is None
    if t == "integer":
        return (isinstance(value, int) and not isinstance(value, bool)) or (isinstance(value, float) and value.is_integer())
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return False


def _json_type(value: object) -> str:
    return _TYPE_NAMES.get(type(value), type(value).__name__)


def _format_ok(value: str, fmt: str) -> bool:
    if fmt == "uuid":
        return bool(_UUID.match(value))
    if fmt == "date":
        if not _DATE.match(value):
            return False
        try:
            _dt.date.fromisoformat(value)
        except ValueError:
            return False
        return True
    if fmt == "date-time":
        if not _DATE_TIME.match(value):
            return False
        try:
            _dt.datetime.fromisoformat(value.upper().replace("Z", "+00:00"))
        except ValueError:
            return False
        return True
    return True


def _num(x: object) -> Decimal:
    """Exact comparison of JSON numbers: the decimal text of a float (as the money rule), an int as it is."""
    return Decimal(x) if isinstance(x, int) else Decimal(repr(x))


def validate(value: object, schema: object, root: dict | None = None, path: str = "$") -> list[str]:
    """The errors of `value` against `schema`, each "<JSON path>: <what is wrong>"; [] when it validates."""
    if root is None:
        root = schema if isinstance(schema, dict) else {}
    if schema is True or schema == {}:
        return []
    if schema is False:
        return [f"{path}: is not allowed here"]
    if not isinstance(schema, dict):
        return [f"{path}: the schema is not an object"]
    errs: list[str] = []
    if "$ref" in schema:
        target = resolve(schema["$ref"], root)
        if target is None:
            return [f"{path}: the schema reference does not resolve"]
        sub = validate(value, target, root, path)
        errs += sub
        if schema["$ref"] in MONEY_CHECKS and not sub:
            errs += [f"{path}: {e}" for e in MONEY_CHECKS[schema["$ref"]](value)]
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(value, t) for t in types):
            return errs + [f"{path}: is {_json_type(value)}, not {' or '.join(types)}"]
    if "enum" in schema and not any(_same(value, e) for e in schema["enum"]):
        errs.append(f"{path}: is not one of the allowed values")
    if "const" in schema and not _same(value, schema["const"]):
        errs.append(f"{path}: is not the required value")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errs.append(f"{path}: is shorter than {schema['minLength']} characters")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errs.append(f"{path}: is longer than {schema['maxLength']} characters")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errs.append(f"{path}: does not have the required form")
        if schema.get("format") in FORMATS and not _format_ok(value, schema["format"]):
            errs.append(f"{path}: is not a valid {schema['format']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and not math.isfinite(value):
            errs.append(f"{path}: is not a finite number")
        else:
            if "minimum" in schema and _num(value) < _num(schema["minimum"]):
                errs.append(f"{path}: is below {schema['minimum']}")
            if "maximum" in schema and _num(value) > _num(schema["maximum"]):
                errs.append(f"{path}: is above {schema['maximum']}")
            if "exclusiveMinimum" in schema and _num(value) <= _num(schema["exclusiveMinimum"]):
                errs.append(f"{path}: is not above {schema['exclusiveMinimum']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errs.append(f"{path}: has fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errs.append(f"{path}: has more than {schema['maxItems']} items")
        if "items" in schema:
            for i, item in enumerate(value):
                errs += validate(item, schema["items"], root, f"{path}[{i}]")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errs.append(f"{path}: is missing the required {key!r}")
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            errs.append(f"{path}: has fewer than {schema['minProperties']} keys")
        props = schema.get("properties", {})
        for key, sub in props.items():
            if key in value:
                errs += validate(value[key], sub, root, f"{path}.{key}")
        if "additionalProperties" in schema:
            for key in value:
                if key not in props:
                    if schema["additionalProperties"] is False:
                        errs.append(f"{path}: {key!r} is not a known key")
                    else:
                        errs += validate(value[key], schema["additionalProperties"], root, f"{path}.{key}")
    for sub in schema.get("allOf", []):
        errs += validate(value, sub, root, path)
    if "anyOf" in schema and not any(not validate(value, sub, root, path) for sub in schema["anyOf"]):
        errs.append(f"{path}: matches none of the allowed forms")
    if "oneOf" in schema and sum(1 for sub in schema["oneOf"] if not validate(value, sub, root, path)) != 1:
        errs.append(f"{path}: does not match exactly one of the allowed forms")
    if "if" in schema:
        branch = "then" if not validate(value, schema["if"], root, path) else "else"
        if branch in schema:
            errs += validate(value, schema[branch], root, path)
    return errs


def _same(a: object, b: object) -> bool:
    """JSON equality: numbers by value (1 == 1.0), booleans never equal to numbers."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def same(a: object, b: object) -> bool:
    """Two JSON values are the same by value (numbers by value: 1 equals 1.0; docs/design.md 9.2)."""
    return _same(a, b)


# ------------------------------------------------------------------------------------------------------------- optional nulls


def drop_optional_nulls(value: object, schema: object, root: dict | None = None) -> object:
    """A copy of `value` with every optional null left out where the property's schema does not take null (4.4.1, T54)."""
    if root is None:
        root = schema if isinstance(schema, dict) else {}
    if not isinstance(schema, dict):
        return value
    seen = 0
    while "$ref" in schema and seen < 64:
        target = resolve(schema["$ref"], root)
        if not isinstance(target, dict):
            return value
        rest = {k: v for k, v in schema.items() if k != "$ref"}
        schema = {**target, **rest} if rest else target
        seen += 1
    if isinstance(value, dict):
        props = dict(schema.get("properties", {}))
        required = set(schema.get("required", []))
        for sub in schema.get("allOf", []):
            if isinstance(sub, dict):
                sub = resolve(sub["$ref"], root) if "$ref" in sub else sub
                if isinstance(sub, dict):
                    props.update({k: v for k, v in sub.get("properties", {}).items() if k not in props})
                    required |= set(sub.get("required", []))
        out = {}
        for key, val in value.items():
            sub = props.get(key, schema.get("additionalProperties") if isinstance(schema.get("additionalProperties"), dict) else None)
            if val is None and key not in required and sub is not None and validate(None, sub, root):
                continue
            out[key] = drop_optional_nulls(val, sub, root) if sub is not None else val
        return out
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        return [drop_optional_nulls(v, schema["items"], root) for v in value]
    return value


# ------------------------------------------------------------------------------------------------------------------------ JCS


def jcs(value: object) -> str:
    """RFC 8785 canonical JSON text of a JSON value (the `rfc8785` library, pure Python); ValueError for anything JCS cannot carry
    (NaN, an infinity, an integer outside the I-JSON range, a key that is not a string, a value that is not JSON)."""
    return rfc8785.dumps(value).decode("utf-8")  # its CanonicalizationError is a ValueError


def sha256_jcs(value: object) -> str:
    """SHA-256 (hex) of the JCS text of a JSON value."""
    return hashlib.sha256(jcs(value).encode("utf-8")).hexdigest()


def _nfc(value: object) -> object:
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, list):
        return [_nfc(v) for v in value]
    if isinstance(value, dict):
        return {unicodedata.normalize("NFC", k): _nfc(v) for k, v in value.items()}
    return value


def input_sha256(args: dict, schema: dict | None = None) -> str:
    """The input hash of 5.3: optional nulls dropped (when the schema is given), requestId removed, an NFC copy, JCS, SHA-256."""
    v = drop_optional_nulls(args, schema) if schema is not None else args
    if isinstance(v, dict):
        v = {k: x for k, x in v.items() if k != "requestId"}
    return sha256_jcs(_nfc(v))


def arguments_bytes(args: object) -> int:
    """The size of the arguments as the entry and the server measure it (chapter 9): UTF-8 bytes of the JCS text."""
    return len(jcs(args).encode("utf-8"))
