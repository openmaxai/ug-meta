#!/usr/bin/env python3
"""contract_check.py — the contract layer (protocol 第 12 节): the shared contracts of the base, and a pack's receive/provide list.

    python3 tools/contract_check.py                              this repo's contracts/: schemas, examples, packs.yaml, INDEX.md
    python3 tools/contract_check.py --write-index                rewrite contracts/INDEX.md (its only writer)
    python3 <copy>/tools/contract_check.py --pack-root <包根>    a pack: its [contracts] list against the vendored contracts/
    python3 tools/contract_check.py --card <能力仓>... --role <岗位仓>...    print capability cards (12.25, capability_card.py)

The shared contracts live once, in contracts/ of the protocol repo (D6: contract schemas stay in the base), and travel with the
vendored copy (`<包>/<copy>/contracts/`), so a pack checks its list against the bytes it vendored. Which pack writes and which reads a
contract is said once, in the schema (`x-producer`, `x-consumers`); a pack's `skill-pack.toml` `[contracts]` says the same from its
side (`provides`, `accepts`, D7), and this tool holds the two to each other. INDEX.md (the role × capability view: what each role
receives from and provides to each capability) is generated from the schemas and contracts/packs.yaml.

Repo checks (R): packs.yaml validates against packs-1.schema.json (JSON Schema 2020-12), and (v0.5.5) a pack's repo is under the
group of its kind (role ug/roles/, capability ug/capabilities/, base ug/base/ or ug/core/) (R1); per schema: its name, `$schema` is 2020-12,
the keywords it may use, a description on every property, the x- keys, the pack names against packs.yaml, `x-file` and a window
contract's row key (`x-row-key`, protocol 3.5), (v0.5.5) no pack named is retired in packs.yaml, with or without :planned (R4), an agreed or in-use contract has a real producer and a real consumer, a retired one
has neither (empty lists) and its $comment names the commit that stopped it, the personal-data mark (x-personal-data none |
pseudonymous, the pseudonym's fields, no property named like a person's email, phone, name, address or a tool's person id); per
example: the first line is the contract's mark and the document validates against the schema; INDEX.md is what --write-index writes
(a retired contract in its own section, never as an edge); (v0.5.0) every vocab/<name>.jsonld is a SKOS scheme of the protocol's one
JSON-LD profile (vocab/skos-vocab-1.schema.json), its maintainer and readers are packs of packs.yaml that are not retired (v0.5.5),
and every x-vocabulary pointer vocab/<name>.jsonld[#<collection>] resolves (R7).
Pack checks (P): [contracts] kind/short against packs.yaml, and (v0.5.5) the short is not retired there ("retired pack: archive the
repo") (P1); every listed contract exists; a local schema is used by this pack only and
never copies a shared one; provides/accepts agree with x-producer/x-consumers both ways and never list a retired contract; the kind's
shape (a capability has no machine/ or processes/ and keeps params/<short>.params-1.schema.json; a role has at least one processes/*.bpmn); the business
parameters (protocol 12.5): a capability's params schema (P7), a role's overrides params/<capability>.yaml (P7); in processes/*.bpmn
(v0.4.0, protocol 12.6): every <ug:capability ref contract> step names a contract here whose one side is that capability and the other
this pack, or (v0.5.0) one step carries two capabilities on the two sides of the same contract, a hand-over this role schedules (P8);
a marker's mode is read (the default) or run, and a run marker is the one role packs.yaml registers under that capability's `runs` for
that contract (P8); every capability contract a role accepts is read through at least one such step (P9), every callActivity calls a
process of this pack (P10); (v0.5.0, protocol 12.7) every directory holding a VENDORED file is a copy of another capability's library
declared in [deps] with its source commit (P11); (v0.5.0, protocol 12.1) every file under schemas/ is the JSON Schema 2020-12 of one of
the pack's internal file formats, in the keywords of 12.2 with a description on every property (P12). evals/ is not checked.
packs.yaml `runs` names a contract that capability provides and a role (R1); (v0.5.5) neither the capability nor the role is retired (R1).
Whether packs.yaml matches GitLab (a project, archived or empty, its skill-pack.toml) is not checked here, offline: the protocol repo's
tools/registry_check.py does it (R8–R10), and is not vendored.
v0.8.55: a process that starts on a timer or a condition has something in host.json that opens it (P31); a warning when a library
dependency on a capability is marked on no process step (P32).
v0.9.0: <ug:core tool> on a step names the core tool it hands its decision to; the format is checked (P33), the name is left to review.
v0.9.14: an `id` stands once in a .bpmn file (P34).
v0.9.34: P35 warns when a role handoff has no [contracts.without] entry.
After v0.9.38: P36 warns on a role's features.yml (protocol 12.26): its format, its evidence there, every verb and process claimed.
v0.6.0 keeps these two series only (R1–R7, P1–P14). The dependency-direction warnings W1–W4, and the checks this tool used to run
alongside on a pack (step_check P15/P16, debt_check L1–L10, facts_check L11–L13, server_check S1–S5) and P18, P20, P21 are removed
(CHANGELOG 0.6.0). A parameter whose default is in server/data/params.defaults.json is not required (P7, 12.22).

Exit: 0 clean; 1 a finding (each printed as `FAIL <code> <where>: <why>`); 2 usage or PyYAML missing. Standard library plus PyYAML
(`pip install pyyaml`; packs.yaml and a role's overrides are YAML, read with a yaml.SafeLoader that refuses a repeated key).
"""

from __future__ import annotations

import argparse
import datetime
import functools
import json
import math
import pathlib
import re
import sys
import tomllib
import xml.etree.ElementTree as ET

try:
    import yaml
except ImportError:  # reported when a YAML file is read, so --help and the JSON-only paths still work
    yaml = None
YAMLError = yaml.YAMLError if yaml else ValueError

HERE = pathlib.Path(__file__).resolve().parents[1]
CONTRACTS = HERE / "contracts"
VOCAB_SCHEMA = "skos-vocab-1.schema.json"   # vocab/: the shared SKOS vocabularies (v0.5.0), beside contracts/
VOCAB_NS = "https://git.coco.xyz/ug/ns/vocab/"
VOCAB_REF = re.compile(r"^vocab/([a-z][a-z0-9-]*)\.jsonld(?:#([a-z][a-z0-9_]*))?$")
INDEX = "INDEX.md"

FILE_NAME = re.compile(r"^([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*)-([1-9][0-9]*)\.schema\.json$")
CONTRACT_ID = re.compile(r"^([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*)/([1-9][0-9]*)$")
PACK_REF = re.compile(r"^([a-z][a-z0-9-]*)(:planned)?$")
STATUSES = ("in-use", "agreed", "draft", "retired")
RETIRED = "retired"   # no pack writes or reads it any more; the schema stays as the record, so the name is never reused
STOPPED_AT = re.compile(r"[^@\s]+@[0-9a-f]{7,40}")   # <repo>@<commit> in a retired contract's $comment
KINDS = ("role", "capability", "base")
# kind -> the GitLab groups its repo lives under (protocol 12.1, v0.5.5, R1)
REPO_PREFIX = {"role": ("ug/roles/",), "capability": ("ug/capabilities/",), "base": ("ug/base/", "ug/core/")}
# A pack's status in packs.yaml (v0.5.5): planned | active | retired. A retired pack keeps its row as the record (the short name
# is never reused); no contract, vocabulary or runs entry names it, and a pack whose short is retired fails P1.
PACK_RETIRED = "retired"
PACK_KINDS = ("role", "capability")
JSON_SCHEMA = "https://json-schema.org/draft/2020-12/schema"
PACKS = "packs.yaml"
PACKS_SCHEMA = "packs-1.schema.json"   # the definition of packs.yaml, not a contract: load_schemas leaves it out
CARD_SCHEMA = "host-card-1.schema.json"   # schemas/: the card field of a capability's host.json (12.25)
FEATURES = "features.yml"                   # a role's feature list at its root (12.26, P36)
FEATURES_SCHEMA = "features-1.schema.json"  # schemas/: its format
# A capability's business parameters (protocol 12.5): params/<short>.params-1.schema.json, one property per parameter.
PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
PARAM_TOP = {"$schema", "$id", "$comment", "title", "description", "x-contract", "type", "properties", "required",
             "additionalProperties", "$defs"}
PARAM_X = {"x-roles", "x-where", "x-issue", "x-unit", "x-default"}
CORE_DEFAULT = "core"   # x-default: the default is in the pack's module of ug/base/mcp-server; says that there is one, not its value
CORE_DECL = "ug-mcp-decl-"   # the dependency that brings such a module's declaration
PARAM_KIND = "kind"   # a parameter's own key besides 12.2's keywords and PARAM_X: only "duration"
# kind: duration (v0.5.62): a wait or a deadline, seen in when the next step happens, so its default may stay
# public (as a parameter a BPMN timer names). A duration is a number with a UCUM time unit, or an
# ISO 8601 duration string (type string, format duration).
DURATION_UNITS = {"s", "min", "h", "d", "wk", "mo", "a"}
ISO_DURATION = re.compile(r"^P(?=\d|T\d)(\d+(\.\d+)?Y)?(\d+(\.\d+)?M)?(\d+(\.\d+)?W)?(\d+(\.\d+)?D)?"
                          r"(T(?=\d)(\d+(\.\d+)?H)?(\d+(\.\d+)?M)?(\d+(\.\d+)?S)?)?$")


def duration_errors(sub: dict) -> list[str]:
    """What is wrong with a parameter's kind (empty when it has none, or a well-formed kind: duration)."""
    if PARAM_KIND not in sub:
        return []
    if sub[PARAM_KIND] != "duration":
        return [f"kind: {sub[PARAM_KIND]!r} is not a kind of parameter (only duration)"]
    types = sub.get("type") if isinstance(sub.get("type"), list) else [sub.get("type")]
    numeric = set(types) <= {"number", "integer"} and sub.get("x-unit") in DURATION_UNITS
    iso = types == ["string"] and sub.get("format") == "duration"
    if not (numeric or iso):
        return ["kind: duration is a number with a time unit (x-unit " + ", ".join(sorted(DURATION_UNITS)) + ") or type string "
                "with format duration (ISO 8601)"]
    if iso:   # format is only an annotation (12.2): the values themselves must be ISO 8601 durations
        values = ([sub["default"]] if "default" in sub else []) + (sub["enum"] if isinstance(sub.get("enum"), list) else [])
        bad = [v for v in values if not (isinstance(v, str) and ISO_DURATION.match(v))]
        if bad:
            return [f"kind: duration with format duration: {bad[0]!r} is not an ISO 8601 duration (P14D, PT36H, P1W…)"]
    return []


def is_duration(sub: object) -> bool:
    """A parameter marked kind: duration and shaped as one."""
    return isinstance(sub, dict) and PARAM_KIND in sub and not duration_errors(sub)
WHERE = re.compile(r"^(new|[^@\s]+@[0-9a-f]{7,40}:[^:\s]+:[1-9][0-9]*)$")
BPMN = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
UGNS = "{https://git.coco.xyz/ug/ns/ug/1}"
STEP_TAGS = {"task", "userTask", "serviceTask"}
CALL_REF = re.compile(r"^([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*)@([1-9][0-9]*)$")
# A copy of another capability's library (protocol 12.7): a directory of the pack holding VENDORED, declared in [deps].
VENDORED = "VENDORED"
COMMIT = re.compile(r"^[0-9a-f]{40}$")
PUBLIC_VERBS = ("export", "import", "pull", "apply", "doctor")   # protocol 12.9; a pack's own verbs are listed in [contracts] verbs (P14)
ENGINE_VERBS = ("start", "wake", "asks", "answer", "settle", "submit", "runs", "show", "facts", "status")   # agent-flow's own: no feature claims them (P36)
VERB = re.compile(r"^[a-z][a-z0-9-]*$")   # the same form as invocation/result-1.schema.json `verb`
LIBRARY = "library"   # <ug:capability mode>: the step runs code of the capability's package, a pyproject.toml dependency; no contract, not in `uses`
MODES = ("read", "run", "apply")   # <ug:capability mode>: read what the capability has provided (default), make it run and provide, or hand it a change plan to apply (12.6)

# The JSON Schema keywords a contract may use (protocol 12.2). A validator below checks every one that constrains; format is an
# annotation only (2020-12 default) and is not checked.
ANNOTATIONS = {"title", "description", "$id", "$comment", "$schema", "format", "examples", "default"}
CONSTRAINTS = {"type", "properties", "required", "items", "enum", "const", "pattern", "minLength", "maxLength", "minItems",
               "maxItems", "minimum", "maximum", "exclusiveMinimum", "minProperties", "additionalProperties", "$ref", "$defs",
               "anyOf", "allOf", "oneOf", "if", "then", "else"}
ROOT_ONLY_X = {"x-contract", "x-status", "x-format", "x-producer", "x-consumers", "x-columns", "x-rules", "x-evidence", "x-file",
               "x-row-key", "x-personal-data", "x-personal-fields",
               "x-label"}
FILES = ("snapshot", "window")  # x-file (protocol 3.5): absent = snapshot
ROW_KEY = re.compile(r"^(?:([a-z_][a-z0-9_]*)\[\]\.)?([a-z_][a-z0-9_]*)$")  # <array>[].<field> (JSON) or <column> (TSV)
# Personal data in a contract (protocol 12.2): at most a pseudonym that holds within one installation; nothing
# that names a person. v0.5.0 has no `direct`.
PERSONAL = ("none", "pseudonymous")
FIELD_PATH = re.compile(r"^[a-z_][a-z0-9_]*(\[\])?(\.[a-z_][a-z0-9_]*(\[\])?)*$")
# A property of these names (any depth, any case) identifies a person directly, so no contract has one. A closed list, kept short so
# it never hits a business's own data: a bare `address`, `name` or `handle` is left out (a shop's address, a message's name, a
# brand's handle).
DIRECT_NAMES = {"email", "email_address", "phone", "phone_number", "mobile", "first_name", "last_name", "full_name", "given_name",
                "family_name", "street_address", "home_address", "postal_address", "billing_address", "shipping_address", "ip",
                "ip_address", "customer_id", "person_id", "user_id", "profile_id"}
ANYWHERE_X = {"x-vocabulary"}  # the words a field usually holds (a list, or a pointer into vocab/, R7); a word outside a list is kept
# A pack's internal file formats (protocol 12.1, v0.5.0): schemas/<name>-<version>.schema.json, read by P12 with the keywords above.
INTERNAL = "schemas"
INTERNAL_X = {"x-rules"}  # the cross-field rules the keywords cannot say; no x-producer / x-consumers: one pack writes and reads it


class Findings:
    def __init__(self) -> None:
        self.items: list[tuple[str, str, str]] = []
        self.warnings: list[tuple[str, str, str]] = []   # WARN lines are printed and do not affect the exit code

    def add(self, code: str, where: str, why: str) -> None:
        self.items.append((code, where, why))

    def warn(self, code: str, where: str, why: str) -> None:
        if (code, where, why) not in self.warnings:
            self.warnings.append((code, where, why))

    def print(self) -> int:
        for code, where, why in self.warnings:
            print(f"WARN {code} {where}: {why}")
        for code, where, why in self.items:
            print(f"FAIL {code} {where}: {why}")
        return 1 if self.items else 0


# ---------------------------------------------------------------- reading

def read_yaml(path: pathlib.Path) -> object:
    """yaml.SafeLoader (repeated key refused) read of the file; exits 2 when PyYAML is not installed (a missing reader is not a clean check)."""
    if yaml is None:
        print("contract_check.py needs PyYAML to read " + path.name + ": pip install pyyaml", file=sys.stderr)
        sys.exit(2)
    return yaml.load(path.read_text(encoding="utf-8"), Loader=_unique_loader())


def _unique_loader():
    """yaml.SafeLoader that refuses a repeated key in one mapping (PyYAML keeps the last one without a word; a repeated short name in
    packs.yaml would silently replace the first)."""
    class Loader(yaml.SafeLoader):
        pass

    def flatten_mapping(loader, node):
        # PyYAML flattens an anchored node in place, possibly before its own turn (when another mapping merges it): remember the keys
        # written in the node before the first flatten
        if not hasattr(node, "_written_keys"):
            node._written_keys = [k for k, _ in node.value if k.tag != "tag:yaml.org,2002:merge"]
        yaml.SafeLoader.flatten_mapping(loader, node)

    Loader.flatten_mapping = flatten_mapping

    def mapping(loader, node, deep=False):
        # only the keys written in THIS mapping count: a key written here may override one merged in by <<: *anchor
        loader.flatten_mapping(node)   # resolve the merge keys, as SafeLoader does; records the written keys on the first call
        written = node._written_keys
        seen = set()
        for key_node in written:
            key = loader.construct_object(key_node, deep=True)
            try:
                hash(key)
            except TypeError:
                raise yaml.constructor.ConstructorError(None, None, "a mapping key must be a scalar", key_node.start_mark)
            if key in seen:
                raise yaml.constructor.ConstructorError(None, None, f"duplicate key {key!r}", key_node.start_mark)
            seen.add(key)
        return yaml.SafeLoader.construct_mapping(loader, node, deep)

    Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    return Loader


def load_packs(contracts: pathlib.Path = CONTRACTS) -> tuple[object, str]:
    """(the packs.yaml document, "") or (None, why it could not be read)."""
    path = contracts / PACKS
    if not path.is_file():
        return None, f"no {PACKS}"
    try:
        return read_yaml(path), ""
    except (OSError, YAMLError) as e:
        return None, f"not YAML: {e}"


def read_packs(contracts: pathlib.Path = CONTRACTS) -> dict[str, dict]:
    """{short: {kind, repo, status, was, note, runs}} from packs.yaml; {} when it does not read (R1 says why)."""
    doc, _ = load_packs(contracts)
    packs = doc.get("packs") if isinstance(doc, dict) else None
    return {k: v for k, v in packs.items() if isinstance(v, dict)} if isinstance(packs, dict) else {}


def load_schemas(contracts: pathlib.Path = CONTRACTS) -> dict[str, tuple[pathlib.Path, dict | None, str]]:
    """{contract id: (path, schema or None, error)} for every *.schema.json in the folder."""
    out: dict[str, tuple[pathlib.Path, dict | None, str]] = {}
    for p in sorted(contracts.glob("*.schema.json")):
        if p.name == PACKS_SCHEMA:
            continue
        m = FILE_NAME.match(p.name)
        cid = f"{m.group(1)}/{m.group(2)}" if m else p.name
        try:
            out[cid] = (p, json.loads(p.read_text(encoding="utf-8")), "")
        except (OSError, ValueError) as e:
            out[cid] = (p, None, str(e))
    return out


def pack_refs(value: object) -> list[tuple[str, bool]]:
    """x-producer / x-consumers → [(short, planned)]; [] when not a list of strings."""
    if not isinstance(value, list):
        return []
    out = []
    for v in value:
        m = PACK_REF.match(v) if isinstance(v, str) else None
        if m:
            out.append((m.group(1), bool(m.group(2))))
    return out


def hands_over(schema: object, giver: str, taker: str) -> bool:
    """True when `giver` and `taker` are two packs on the two sides of this contract: `giver` in its x-producer, `taker` in its
    x-consumers (`:planned` or not). A capability-to-capability pair (12.6) is two markers whose capabilities stand so; P8 accepts the
    pair in either order."""
    if giver == taker or not isinstance(schema, dict):
        return False
    return (giver in {x for x, _ in pack_refs(schema.get("x-producer"))}
            and taker in {x for x, _ in pack_refs(schema.get("x-consumers"))})


# ---------------------------------------------------------------- the validator (the keyword subset of 12.2)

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
        return isinstance(value, int) and not isinstance(value, bool) or (isinstance(value, float) and value.is_integer())
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return False


def _resolve(ref: str, root: dict) -> dict | None:
    if not ref.startswith("#/"):
        return None
    node: object = root
    for part in ref[2:].split("/"):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, dict) else None


@functools.lru_cache(maxsize=None)
def ecma_end(pattern: str) -> str:
    """The pattern with each `$` that is an anchor written `\\Z`: Python's `$` also matches before a final newline, ECMA's does not."""
    out, in_class, i = [], False, 0
    while i < len(pattern):
        c = pattern[i]
        if c == "\\":
            out.append(pattern[i:i + 2])
            i += 2
            continue
        if c == "[":
            in_class = True
        elif c == "]":
            in_class = False
        out.append("\\Z" if c == "$" and not in_class else c)
        i += 1
    return "".join(out)


def validate(value: object, schema: object, root: dict, path: str = "$") -> list[str]:
    """The errors of `value` against `schema` (only the keywords of CONSTRAINTS; boolean schemas too)."""
    if schema is True or schema == {}:
        return []
    if schema is False:
        return [f"{path}: not allowed here"]
    if not isinstance(schema, dict):
        return [f"{path}: the schema is not an object"]
    errs: list[str] = []
    if "$ref" in schema:
        target = _resolve(schema["$ref"], root)
        if target is None:
            return [f"{path}: $ref {schema['$ref']} does not resolve in the file"]
        errs += validate(value, target, root, path)
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(value, t) for t in types):
            return errs + [f"{path}: is {type(value).__name__}, not {'/'.join(types)}"]
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path}: {value!r} is not one of {schema['enum']}")
    if "const" in schema and value != schema["const"]:
        errs.append(f"{path}: {value!r} is not {schema['const']!r}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errs.append(f"{path}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errs.append(f"{path}: longer than {schema['maxLength']}")
        if "pattern" in schema and not re.search(ecma_end(schema["pattern"]), value):
            errs.append(f"{path}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append(f"{path}: below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errs.append(f"{path}: above {schema['maximum']}")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            errs.append(f"{path}: not above {schema['exclusiveMinimum']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errs.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errs.append(f"{path}: more than {schema['maxItems']} items")
        if "items" in schema:
            for i, item in enumerate(value):
                errs += validate(item, schema["items"], root, f"{path}[{i}]")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errs.append(f"{path}: missing required {key!r}")
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            errs.append(f"{path}: fewer than {schema['minProperties']} keys")
        if "propertyNames" in schema:
            for key in value:
                errs += [f"{path}: key {key!r}: {e.split(': ', 1)[-1]}" for e in validate(key, schema["propertyNames"], root, path)]
        props = schema.get("properties", {})
        for key, sub in props.items():
            if key in value:
                errs += validate(value[key], sub, root, f"{path}.{key}")
        if "additionalProperties" in schema:
            for key in value:
                if key not in props:
                    errs += validate(value[key], schema["additionalProperties"], root, f"{path}.{key}")
    for key in ("allOf",):
        for sub in schema.get(key, []):
            errs += validate(value, sub, root, path)
    if "anyOf" in schema and not any(not validate(value, sub, root, path) for sub in schema["anyOf"]):
        errs.append(f"{path}: matches none of anyOf")
    if "oneOf" in schema and sum(1 for sub in schema["oneOf"] if not validate(value, sub, root, path)) != 1:
        errs.append(f"{path}: does not match exactly one of oneOf")
    if "if" in schema:
        branch = "then" if not validate(value, schema["if"], root, path) else "else"
        if branch in schema:
            errs += validate(value, schema[branch], root, path)
    return errs


def _walk_keywords(node: object, where: str, f: Findings, root: bool = False, closed_ok: bool = False) -> None:
    """12.2: only the listed keywords; never additionalProperties: false (unless closed_ok: a pack's internal format, P12); every
    property has a description."""
    if not isinstance(node, dict):
        if node is not True:
            f.add("R2", where, "a sub-schema is an object (or true)")
        return
    for key, val in node.items():
        if key.startswith("x-"):
            if key in ANYWHERE_X:
                continue
            if not root:
                f.add("R2", where, f"{key}: x- keys only at the top of the schema")
            elif key not in ROOT_ONLY_X:
                f.add("R2", where, f"{key}: not an x- key of the protocol ({', '.join(sorted(ROOT_ONLY_X))})")
            continue
        if key not in ANNOTATIONS | CONSTRAINTS:
            f.add("R2", where, f"keyword {key!r} is not one a contract may use (protocol 12.2)")
            continue
        if key == "additionalProperties":
            if val is False and not closed_ok:
                f.add("R2", where, "additionalProperties: false — a reader ignores keys it does not know (rule 2)")
            elif isinstance(val, dict):
                _walk_keywords(val, where + ".additionalProperties", f, closed_ok=closed_ok)
        elif key in ("properties", "$defs"):
            if not isinstance(val, dict):
                f.add("R2", where, f"{key} is not an object")
                continue
            for name, sub in val.items():
                if key == "properties" and isinstance(sub, dict) and not (sub.get("description") or sub.get("$ref")):
                    f.add("R3", f"{where}.{name}", "a property has a description of one sentence")
                _walk_keywords(sub, f"{where}.{name}", f, closed_ok=closed_ok)
        elif key in ("items", "if", "then", "else"):
            _walk_keywords(val, f"{where}.{key}", f, closed_ok=closed_ok)
        elif key in ("anyOf", "allOf", "oneOf"):
            for i, sub in enumerate(val if isinstance(val, list) else []):
                _walk_keywords(sub, f"{where}.{key}[{i}]", f, closed_ok=closed_ok)


# ---------------------------------------------------------------- personal data (12.2)

def resolve_field(schema: dict, path: str) -> bool:
    """True when `orders[].customer_key` names a property: names joined by dots from the root's properties, `[]` steps into items,
    an in-file $ref followed at every step."""
    node: object = schema
    for seg in path.split("."):
        name, arr = (seg[:-2], True) if seg.endswith("[]") else (seg, False)
        while isinstance(node, dict) and "$ref" in node and "properties" not in node:
            node = _resolve(node["$ref"], schema)
        props = node.get("properties") if isinstance(node, dict) else None
        if not isinstance(props, dict) or name not in props:
            return False
        node = props[name]
        if arr:
            while isinstance(node, dict) and "$ref" in node and "items" not in node:
                node = _resolve(node["$ref"], schema)
            if not isinstance(node, dict) or "items" not in node:
                return False
            node = node["items"]
    return True


def direct_names(node: object, where: str = "") -> list[str]:
    """The paths of the properties (and $defs) whose name is in DIRECT_NAMES."""
    out: list[str] = []
    if isinstance(node, dict):
        for key, val in node.items():
            if key in ("properties", "$defs") and isinstance(val, dict):
                for name, sub in val.items():
                    here = f"{where}.{name}" if where else name
                    if key == "properties" and name.lower() in DIRECT_NAMES:
                        out.append(here)
                    out += direct_names(sub, here if key == "properties" else f"$defs.{name}")
            elif key == "items":
                out += direct_names(val, where + "[]")
            elif isinstance(val, (dict, list)) and not key.startswith("x-"):
                out += direct_names(val, where)
    elif isinstance(node, list):
        for sub in node:
            out += direct_names(sub, where)
    return out


def check_personal(schema: dict, where: str, f: Findings) -> None:
    """x-personal-data none | pseudonymous; with pseudonymous, x-personal-fields lists the pseudonym's fields, each a property of the
    schema and each named with the word installation in an x-rules sentence; no property has a name of DIRECT_NAMES."""
    pd = schema.get("x-personal-data")
    fields = schema.get("x-personal-fields")
    if pd not in PERSONAL:
        f.add("R4", where, f"x-personal-data {pd!r} is not one of {PERSONAL} (v0.5.0 takes no direct personal data)")
    elif pd == "none" and fields is not None:
        f.add("R4", where, "x-personal-fields only beside x-personal-data pseudonymous")
    elif pd == "pseudonymous":
        if not (isinstance(fields, list) and fields and all(isinstance(x, str) for x in fields)):
            f.add("R4", where, "pseudonymous: x-personal-fields is a non-empty list of field paths (orders[].customer_key)")
        else:
            if fields != sorted(set(fields)):
                f.add("R4", where, "x-personal-fields is sorted and names a field once")
            rules = [r for r in schema.get("x-rules", []) if isinstance(r, str) and "installation" in r]
            for path in fields:
                if not FIELD_PATH.match(path):
                    f.add("R4", where, f"x-personal-fields: {path!r} is not a path like orders[].customer_key")
                elif not resolve_field(schema, path):
                    f.add("R4", where, f"x-personal-fields: {path!r} is no property of the schema")
                elif not any(f"`{path.rsplit('.', 1)[-1].removesuffix('[]')}`" in r for r in rules):
                    f.add("R4", where, f"x-personal-fields: no x-rules sentence says how `{path}` is made and that it holds "
                                       "within one installation")
    for path in direct_names(schema):
        f.add("R4", where, f"property {path}: its name identifies a person directly, and no contract carries that (12.2)")


# ---------------------------------------------------------------- examples

def example_path(contracts: pathlib.Path, cid: str, fmt: str) -> pathlib.Path:
    name, ver = cid.split("/")
    return contracts / "examples" / f"{name}-{ver}.example.{'tsv' if fmt == 'tsv' else 'json'}"


def check_document(text: str, cid: str, schema: dict) -> list[str]:
    """A contract file (its first line, then the document) against its schema."""
    first, _, rest = text.partition("\n")
    if first.rstrip("\r") != f"# {cid}":
        return [f"the first line is {first!r}, not '# {cid}' (rule 1)"]
    if schema.get("x-format") == "tsv":
        lines = [ln for ln in rest.splitlines() if ln]
        if not lines:
            return ["no header line"]
        header = lines[0].split("\t")
        cols = list(schema.get("x-columns", []))
        if header[: len(cols)] != cols:
            return [f"the header starts {header[:len(cols)]}, not x-columns {cols}"]
        extra = [h for h in header[len(cols):] if h not in schema.get("properties", {})]
        if extra:
            return [f"columns {extra} are neither in x-columns nor optional properties"]
        errs = []
        for n, line in enumerate(lines[1:], 2):
            cells = line.split("\t")
            row = {h: (cells[i] if i < len(cells) else "") for i, h in enumerate(header)}
            for key in schema.get("required", []):
                if not row.get(key):
                    errs.append(f"line {n}: {key} is blank")
            for key, sub in schema.get("properties", {}).items():
                cell = row.get(key, "")
                if not cell:
                    continue
                if isinstance(sub, dict) and "$ref" in sub:          # a column defined once in $defs
                    sub = {**(_resolve(sub["$ref"], schema) or {}), **{k: v for k, v in sub.items() if k != "$ref"}}
                kind = sub.get("type") if isinstance(sub, dict) else None
                if kind in ("number", "integer"):
                    try:
                        num = float(cell)
                    except ValueError:
                        errs.append(f"line {n}: {key} {cell!r} is not a number")
                        continue
                    errs += [f"line {n}: {e}" for e in validate(num, sub, schema, key)]
                else:
                    errs += [f"line {n}: {e}" for e in validate(cell, {k: v for k, v in sub.items() if k != "type"}, schema, key)]
        return errs
    try:
        doc = json.loads(rest)
    except ValueError as e:
        return [f"not one JSON document after the first line: {e}"]
    return validate(doc, schema, schema)


# ---------------------------------------------------------------- repo checks

def _check_window(schema: dict, fmt: object, where: str, f: Findings) -> None:
    """Protocol 3.5: x-file is snapshot (the default) or window; a window contract names its row key in x-row-key, fields every row
    must have, and one x-rules sentence names them all (a reader dedupes several days' files by it)."""
    kind = schema.get("x-file", "snapshot")
    if kind not in FILES:
        f.add("R4", where, f"x-file {kind!r} is not one of {FILES}")
        return
    keys = schema.get("x-row-key")
    if kind == "snapshot":
        if keys is not None:
            f.add("R4", where, "x-row-key belongs to a window contract (x-file: window)")
        return
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys) or len(set(keys)) != len(keys):
        f.add("R4", where, "a window contract lists its row key in x-row-key: field names, each once")
        return
    parsed = [ROW_KEY.match(k) for k in keys]
    if not all(parsed):
        f.add("R4", where, "x-row-key: each is <array>[].<field> (JSON) or <column> (TSV)")
        return
    arrays = {m.group(1) for m in parsed}
    if fmt == "tsv":
        row = schema
        if arrays != {None}:
            f.add("R4", where, "x-row-key of a TSV contract names columns")
            return
        if any(m.group(2) not in schema.get("x-columns", []) for m in parsed):
            f.add("R4", where, "x-row-key: each is in x-columns")
            return
    else:
        if len(arrays) != 1 or None in arrays:
            f.add("R4", where, "x-row-key of a JSON contract names fields of the rows of one top-level array: <array>[].<field>")
            return
        arr = schema.get("properties", {}).get(arrays.pop(), {})
        row = arr.get("items") if isinstance(arr, dict) and arr.get("type") == "array" else None
        if isinstance(row, dict) and "$ref" in row:
            row = _resolve(row["$ref"], schema)
        if not isinstance(row, dict):
            f.add("R4", where, "x-row-key: the array is a top-level property of type array with object items")
            return
    names = [m.group(2) for m in parsed]
    missing = [n for n in names if n not in row.get("properties", {}) or n not in row.get("required", [])]
    if missing:
        f.add("R4", where, f"x-row-key: {', '.join(missing)} is not a required field of the row")
        return
    rules = schema.get("x-rules") if isinstance(schema.get("x-rules"), list) else []
    if not any(isinstance(r, str) and all(f"`{n}`" in r for n in names) for r in rules):
        f.add("R4", where, "a window contract's x-rules has a sentence that names the row key: " + " + ".join(f"`{n}`" for n in names))


def check_repo(contracts: pathlib.Path = CONTRACTS) -> Findings:
    f = Findings()
    doc, err = load_packs(contracts)
    try:
        packs_schema = json.loads((contracts / PACKS_SCHEMA).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        packs_schema = None
        f.add("R1", f"contracts/{PACKS_SCHEMA}", f"the definition of {PACKS} does not read: {e}")
    if doc is None:
        f.add("R1", f"contracts/{PACKS}", err)
    elif isinstance(packs_schema, dict):
        if packs_schema.get("$schema") != JSON_SCHEMA:
            f.add("R1", f"contracts/{PACKS_SCHEMA}", f"$schema is {packs_schema.get('$schema')!r}, not {JSON_SCHEMA!r}")
        for e in validate(doc, packs_schema, packs_schema)[:8]:
            f.add("R1", f"contracts/{PACKS}", e)
    packs = read_packs(contracts)
    check_repo_paths(packs, f)
    retired_packs = {s for s, e in packs.items() if e.get("status") == PACK_RETIRED}
    schemas = load_schemas(contracts)
    if not schemas:
        f.add("R0", "contracts/", "no *.schema.json")
    check_owners(packs, f)
    check_runs(packs, schemas, f)
    for cid, (path, schema, err) in schemas.items():
        where = f"contracts/{path.name}"
        if schema is None:
            f.add("R2", where, f"not JSON: {err}")
            continue
        if not FILE_NAME.match(path.name):
            f.add("R1", where, "the file is <name>-<version>.schema.json, name lower case with dots")
            continue
        for key, want in (("$schema", JSON_SCHEMA), ("x-contract", cid), ("title", cid), ("$id", path.name)):
            if schema.get(key) != want:
                f.add("R1", where, f"{key} is {schema.get(key)!r}, not {want!r}")
        fmt = schema.get("x-format")
        if schema.get("type") != "object" and not (fmt == "json" and schema.get("type") == "array"):
            f.add("R2", where, "the top is an object (a JSON document, or one TSV row); a JSON document may be an array (markets/1)")
        _walk_keywords(schema, where, f, root=True)
        if "x-label" in schema and not (isinstance(schema["x-label"], str) and schema["x-label"].strip()):
            f.add("R4", where, "x-label is one line of text")
        if schema.get("x-status") not in STATUSES:
            f.add("R4", where, f"x-status {schema.get('x-status')!r} is not one of {STATUSES}")
        if fmt not in ("json", "tsv"):
            f.add("R4", where, f"x-format {fmt!r} is not json or tsv")
        if fmt == "tsv":
            cols = schema.get("x-columns")
            props = schema.get("properties", {})
            if not isinstance(cols, list) or not cols or any(c not in props for c in cols):
                f.add("R4", where, "a TSV contract lists its columns in x-columns, each a property")
            elif any(r not in cols for r in schema.get("required", [])):
                f.add("R4", where, "a required column is in x-columns")
        retired = schema.get("x-status") == RETIRED
        for key in ("x-producer", "x-consumers"):
            raw = schema.get(key)
            refs = pack_refs(raw)
            if retired:
                if raw != []:
                    f.add("R4", where, f"retired: {key} is an empty list (no pack writes or reads a retired contract)")
                continue
            unread = raw == [] and key == "x-consumers" and schema.get("x-status") == "draft"   # its reader is not registered yet
            if not isinstance(raw, list) or (not raw and not unread) or len(refs) != len(raw):
                f.add("R4", where, f"{key} is a non-empty list of <short> or <short>:planned")
                continue
            if raw != sorted(raw) or len({s for s, _ in refs}) != len(refs):
                f.add("R4", where, f"{key} is sorted and names a pack once")
            for short, _ in refs:
                if short not in packs:
                    f.add("R4", where, f"{key}: {short!r} is not in contracts/{PACKS}")
                elif short in retired_packs:
                    f.add("R4", where, f"{key}: {short} is retired in contracts/{PACKS}; no contract names a retired pack, "
                                       "with or without :planned")
        if schema.get("x-status") in ("agreed", "in-use"):
            real_p = [s for s, planned in pack_refs(schema.get("x-producer")) if not planned]
            real_c = [s for s, planned in pack_refs(schema.get("x-consumers")) if not planned]
            if not real_p or not real_c:
                f.add("R4", where, f"{schema.get('x-status')}: needs a producer and a consumer whose code writes and reads it today")
            if not schema.get("x-evidence"):
                f.add("R4", where, f"{schema.get('x-status')}: x-evidence names the writer and the reader the fields were checked against")
        if retired and not STOPPED_AT.search(str(schema.get("$comment", ""))):
            f.add("R4", where, "retired: $comment names the commit that stopped it (<repo>@<commit>)")
        check_personal(schema, where, f)
        if "x-rules" in schema and not (isinstance(schema["x-rules"], list) and all(isinstance(r, str) for r in schema["x-rules"])):
            f.add("R4", where, "x-rules is a list of sentences")
        _check_window(schema, fmt, where, f)
        ex = example_path(contracts, cid, fmt or "json")
        if not ex.is_file():
            f.add("R5", where, f"no example {ex.relative_to(contracts.parent)}")
        else:
            errs = check_document(ex.read_text(encoding="utf-8"), cid, schema)
            if not errs:                                        # the x-rules that are code (tools/contract_rules.py)
                errs = _example_rules(ex, cid, contracts.parent / "vocab")
            for e in errs[:8]:
                f.add("R5", f"contracts/examples/{ex.name}", e)
    for ex in sorted((contracts / "examples").glob("*.example.*")) if (contracts / "examples").is_dir() else []:
        m = re.match(r"^(.+)-([1-9][0-9]*)\.example\.(json|tsv)$", ex.name)
        if not m or f"{m.group(1)}/{m.group(2)}" not in schemas:
            f.add("R5", f"contracts/examples/{ex.name}", "an example of no schema here")
    for doc in sorted((contracts / "interim").glob("*.json")) if (contracts / "interim").is_dir() else []:
        where = f"contracts/interim/{doc.name}"
        m = re.match(r"^(.+)-([1-9][0-9]*)\.[a-z0-9-]+\.json$", doc.name)
        cid = f"{m.group(1)}/{m.group(2)}" if m else ""
        if cid not in schemas:
            f.add("R5", where, "an interim document of no schema here")
            continue
        text = doc.read_text(encoding="utf-8")
        errs = check_document(text, cid, schemas[cid][1]) or _example_rules(doc, cid, contracts.parent / "vocab")
        for e in errs[:5]:
            f.add("R5", where, e)
    vocabs = check_vocab(contracts.parent / "vocab", packs, f)
    for cid, (path, schema, _) in schemas.items():
        for ref in vocab_refs(schema):
            m = VOCAB_REF.match(ref)
            if not m:
                f.add("R7", f"contracts/{path.name}", f"x-vocabulary {ref!r} is a list of words or vocab/<name>.jsonld[#<collection>]")
            elif m.group(1) not in vocabs:
                f.add("R7", f"contracts/{path.name}", f"x-vocabulary {ref!r}: no vocab/{m.group(1)}.jsonld that reads clean")
            elif m.group(2) and m.group(2) not in vocabs[m.group(1)]:
                f.add("R7", f"contracts/{path.name}", f"x-vocabulary {ref!r}: vocab/{m.group(1)}.jsonld has no collection {m.group(2)!r}")
    index = contracts / INDEX
    want = render_index(contracts)
    if not index.is_file() or index.read_text(encoding="utf-8") != want:
        f.add("R6", f"contracts/{INDEX}", "differs from what --write-index writes (generated, never edited by hand)")
    return f


def _example_rules(path: pathlib.Path, cid: str, vocab: pathlib.Path) -> list[str]:
    """What the example breaks of the rules contract_rules.py has for this contract; [] when it has none."""
    import contract_rules

    if cid not in contract_rules.RULES or not vocab.is_dir():
        return []
    try:
        return contract_rules.problems(cid, contract_rules.load(path), vocab=vocab)
    except (OSError, ValueError, KeyError) as e:
        return [f"contract_rules could not read it or its vocabulary: {e}"]


# ---------------------------------------------------------------- vocab/ (protocol 1.1, v0.5.0: shared SKOS vocabularies)

def vocab_refs(node: object) -> list[str]:
    """The x-vocabulary pointers of a schema: every x-vocabulary that is a string, or a string value of an x-vocabulary map."""
    out: list[str] = []
    if isinstance(node, dict):
        for key, val in node.items():
            if key == "x-vocabulary":
                if isinstance(val, str):
                    out.append(val)
                elif isinstance(val, dict):
                    out += [v for v in val.values() if isinstance(v, str)]
            else:
                out += vocab_refs(val)
    elif isinstance(node, list):
        for val in node:
            out += vocab_refs(val)
    return out


def check_vocab(vocab: pathlib.Path, packs: dict, f: Findings) -> dict[str, set[str]]:
    """R7: every vocab/<name>.jsonld validates against vocab/skos-vocab-1.schema.json (one fixed JSON-LD context, SKOS terms and
    the ug: properties it defines); the scheme id is VOCAB_NS + <name>; a concept's id is <scheme>#<notation> (or <scheme>#<collection>.<notation>, then a member of it), ids once;
    deprecated comes with isReplacedBy (words in use), keeps names a concept; a collection's id is <scheme>#<name> and its members are concepts of the scheme; maintainer and readers are packs of
    packs.yaml. Returns {name: its collection names} for the files that read clean (x-vocabulary pointers resolve against it)."""
    if not vocab.is_dir():
        return {}
    try:
        schema = json.loads((vocab / VOCAB_SCHEMA).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        f.add("R7", f"vocab/{VOCAB_SCHEMA}", f"the definition of a vocabulary does not read: {e}")
        return {}
    out: dict[str, set[str]] = {}
    for path in sorted(vocab.glob("*.jsonld")):
        where = f"vocab/{path.name}"
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            f.add("R7", where, f"not JSON: {e}")
            continue
        errs = validate(doc, schema, schema)
        for e in errs[:8]:
            f.add("R7", where, e)
        if errs:
            continue
        before = len(f.items)
        sid = VOCAB_NS + path.stem
        if doc["id"] != sid:
            f.add("R7", where, f"id is {doc['id']!r}, not {sid!r} (the file name)")
        if doc["maintainer"] not in packs:
            f.add("R7", where, f"maintainer {doc['maintainer']!r} is not in contracts/{PACKS}")
        elif packs[doc["maintainer"]].get("status") == PACK_RETIRED:
            f.add("R7", where, f"maintainer {doc['maintainer']} is retired in contracts/{PACKS}")
        ids: set[str] = set()
        for c in doc["hasTopConcept"]:
            plain = f"{sid}#{c['notation']}"
            qualified = re.fullmatch(re.escape(sid) + r"#[a-z][a-z0-9_]*\." + re.escape(c["notation"]), c["id"])
            if c["id"] != plain and not qualified:
                f.add("R7", where, f"concept {c['id']!r} is not <scheme>#<notation> ({plain}) or <scheme>#<collection>.{c['notation']}")
            if c["id"] in ids:
                f.add("R7", where, f"notation {c['notation']!r} twice")
            ids.add(c["id"])
            for r in c.get("readers", []):
                if r not in packs:
                    f.add("R7", where, f"{c['notation']}: reader {r!r} is not in contracts/{PACKS}")
                elif packs[r].get("status") == PACK_RETIRED:
                    f.add("R7", where, f"{c['notation']}: reader {r} is retired in contracts/{PACKS}")
            if c.get("readers") and c["readers"] != sorted(set(c["readers"])):
                f.add("R7", where, f"{c['notation']}: readers are sorted, each once")
        names: set[str] = set()
        members: dict[str, list[str]] = {}
        notation = {c["id"]: c["notation"] for c in doc["hasTopConcept"]}
        for col in doc.get("included", []):
            name = col["id"].removeprefix(sid + "#")
            if not col["id"].startswith(sid + "#") or not re.fullmatch(r"[a-z][a-z0-9_]*", name) or col["id"] in ids or name in names:
                f.add("R7", where, f"collection {col['id']!r} is <scheme>#<name>, a name no concept or other collection has")
            names.add(name)
            members[name] = col["member"]
            for m in col["member"]:
                if m not in ids:
                    f.add("R7", where, f"collection {name}: member {m!r} is not a concept of this scheme")
            said = [notation[m] for m in col["member"] if m in notation]
            if len(said) != len(set(said)):
                f.add("R7", where, f"collection {name}: a notation twice")
        retired = {c["id"] for c in doc["hasTopConcept"] if c.get("deprecated")}
        for c in doc["hasTopConcept"]:
            local = c["id"].removeprefix(sid + "#")
            if "." in local and c["id"] not in members.get(local.split(".")[0], []):
                f.add("R7", where, f"concept {c['id']!r} is not a member of the collection {local.split('.')[0]!r} its id names")
            if bool(c.get("deprecated")) != bool(c.get("isReplacedBy")):
                f.add("R7", where, f"{local}: deprecated and isReplacedBy come together")
            for to in c.get("isReplacedBy", []):
                if to not in ids or to in retired:
                    f.add("R7", where, f"{local}: replaced by {to!r}, which is not a word in use of this scheme")
            if "keeps" in c and c["keeps"] not in ids:
                f.add("R7", where, f"{local}: keeps {c['keeps']!r} is not a concept of this scheme")
        if len(f.items) == before:
            out[path.stem] = names
    return out


def check_owners(packs: dict, f: Findings) -> None:
    """R1: `agent` stands on a role, `owner` and `about` on a capability and names a role that is not retired."""
    for short, entry in sorted(packs.items()):
        for key, kind in (("agent", "role"), ("owner", "capability"), ("about", "capability")):
            if key in entry and entry.get("kind") != kind:
                f.add("R1", f"contracts/{PACKS} {short}.{key}", f"{key} is a {kind}'s")
        role = entry.get("owner")
        if isinstance(role, str) and (packs.get(role, {}).get("kind") != "role" or packs[role].get("status") == PACK_RETIRED):
            f.add("R1", f"contracts/{PACKS} {short}.owner", f"{role!r} is not a role in use of {PACKS}")


def check_runs(packs: dict, schemas: dict, f: Findings) -> None:
    """R1 (protocol 12.6, v0.5.0): a capability's `runs` maps a contract it provides to the one role whose flow makes it run.
    The shape (keys contract ids, values short names) is packs-1.schema.json's; what the names point at is checked here."""
    for short, entry in sorted(packs.items()):
        runs = entry.get("runs")
        if runs is None:
            continue
        where = f"contracts/{PACKS} {short}.runs"
        if entry.get("kind") != "capability":
            f.add("R1", where, f"{short} is a {entry.get('kind')}: only a capability is made to run")
            continue
        if entry.get("status") == PACK_RETIRED:
            f.add("R1", where, f"{short} is retired: a retired capability runs nothing (drop its runs)")
        if not isinstance(runs, dict):
            continue   # packs-1.schema.json reports the shape
        for cid, role in sorted(runs.items(), key=str):
            if not isinstance(cid, str) or not isinstance(role, str):
                continue   # packs-1.schema.json reports the shape
            s = schemas.get(cid, (None, None, ""))[1]
            if not isinstance(s, dict):
                f.add("R1", where, f"{cid!r} is not a contract of contracts/")
            elif short not in [x for x, _ in pack_refs(s.get("x-producer"))]:
                f.add("R1", where, f"{cid}: its x-producer does not name {short}; a capability runs only what it provides")
            if packs.get(role, {}).get("kind") != "role":
                f.add("R1", where, f"{cid}: {role!r} is not a role of {PACKS}")
            elif packs[role].get("status") == PACK_RETIRED:
                f.add("R1", where, f"{cid}: {role} is retired; a retired role makes nothing run")


def check_repo_paths(packs: dict, f: Findings) -> None:
    """R1 (protocol 12.1, v0.5.5): a pack's repo is under the group of its kind: a role under ug/roles/, a capability under
    ug/capabilities/, a base under ug/base/ or ug/core/. The repo pattern itself is packs-1.schema.json's."""
    for short, entry in sorted(packs.items()):
        kind, repo = entry.get("kind"), entry.get("repo")
        if kind in REPO_PREFIX and isinstance(repo, str) and not repo.startswith(REPO_PREFIX[kind]):
            f.add("R1", f"contracts/{PACKS} {short}.repo",
                  f"{repo} is not under {' or '.join(REPO_PREFIX[kind])}: a {kind} lives there")


# ---------------------------------------------------------------- INDEX.md (the role × capability view)

def edges(contracts: pathlib.Path = CONTRACTS) -> list[tuple[str, str, str, bool, bool]]:
    """[(contract, producer, consumer, producer planned, consumer planned)] for every pair of a schema."""
    out = []
    for cid, (_, schema, _) in sorted(load_schemas(contracts).items()):
        if not schema or schema.get("x-status") == RETIRED:
            continue
        for p, pp in pack_refs(schema.get("x-producer")):
            for c, cp in pack_refs(schema.get("x-consumers")):
                if p != c:
                    out.append((cid, p, c, pp, cp))
    return out


# These shared records do not identify a handoff between two specific roles (protocol 12.3).
NON_ROLE_HANDOFFS = {"client.facts/1", "spend.grant/1"}

# Requests that can obtain a specific result directly from its producing capability (protocol 12.3).
REQUEST_RESULTS = {"company.lookup/1": {"company.profile/1"}}


def running_role(entry: dict, cid: str) -> str | None:
    runs = entry.get("runs")
    return runs.get(cid) if isinstance(runs, dict) else None


def role_producers(cid: str, schema: dict, packs: dict) -> dict[str, bool]:
    """Roles handing off this contract, directly or through a capability's runs, and their planned flags."""
    roles: dict[str, bool] = {}
    if cid in NON_ROLE_HANDOFFS or schema.get("x-status") == RETIRED:
        return roles
    for producer, planned in pack_refs(schema.get("x-producer")):
        entry = packs.get(producer, {})
        role = producer if entry.get("kind") == "role" else None
        if entry.get("kind") == "capability":
            role = running_role(entry, cid)
        if not isinstance(role, str) or packs.get(role, {}).get("kind") != "role":
            continue
        roles[role] = roles.get(role, True) and planned
    return roles


def role_edges(schemas: dict, packs: dict) -> list[tuple[str, str, str, bool, bool]]:
    """Role handoffs in the same shape as edges(), including producers registered through runs."""
    return [
        (cid, producer, consumer, producer_planned, consumer_planned)
        for cid, schema in sorted(schemas.items())
        for producer, producer_planned in sorted(role_producers(cid, schema, packs).items())
        for consumer, consumer_planned in pack_refs(schema.get("x-consumers"))
        if producer != consumer and packs.get(consumer, {}).get("kind") == "role"
    ]


def _fmt_refs(value: object) -> str:
    return ", ".join(f"`{v}`" for v in (value or []))


def render_index(contracts: pathlib.Path = CONTRACTS) -> str:
    packs = read_packs(contracts)
    schemas = load_schemas(contracts)
    kind = {s: r.get("kind", "") for s, r in packs.items()}
    lines = [
        "# 合约索引（生成，勿改）",
        "",
        "由 `python3 tools/contract_check.py --write-index` 从 `contracts/*.schema.json` 的 `x-producer` / `x-consumers` 和 `contracts/packs.yaml` 生成；",
        "`contract_check.py` 的 R6 守它和源一致。规则见协议第 12 节；状态和写法见 [README.md](README.md)。",
        "",
        "名字后面带 `:planned` 的一方：今天没有用它。不带的：能力仓和已建的岗位仓是有岗位流程步骤用到它（直接或经能力动词）；还没建的岗位沿用旧仓树上读写它的记录，画流程时再核。",
        "",
        "## 全部合约",
        "",
        "| 合约 | 状态 | 格式 | 交出方 | 收入方 |",
        "| --- | --- | --- | --- | --- |",
    ]
    retired = [(cid, path) for cid, (path, schema, _) in sorted(schemas.items()) if schema and schema.get("x-status") == RETIRED]
    if retired:
        lines[-2:-2] = ["已退役的不在这张表里，单列在下一节「已退役」。", ""]
    for cid, (path, schema, _) in sorted(schemas.items()):
        if not schema or schema.get("x-status") == RETIRED:
            continue
        lines.append(f"| [`{cid}`]({path.name}) | {schema.get('x-status', '')} | {schema.get('x-format', '')} | "
                     f"{_fmt_refs(schema.get('x-producer'))} | {_fmt_refs(schema.get('x-consumers'))} |")
    if retired:
        lines += ["", "## 已退役", "",
                  "没有任何包读写；schema 留作记录，名字不再用，哪个提交停的见它的 `$comment`。不许出现在任何包的 `provides` / `accepts` 里（P4）。", ""]
        lines += [f"- [`{cid}`]({path.name})" for cid, path in retired]
    es = edges(contracts)

    def tag(cid: str, planned: bool) -> str:
        return f"`{cid}`" + ("（planned）" if planned else "")

    handoffs = role_edges({cid: schema for cid, (_, schema, _) in schemas.items() if schema}, packs)
    lines += ["", "## 按岗位：与能力和其他岗位的交接", "",
              "岗位之间的交接含 `runs` 登记的交出方。同一方向超过 3 个对方岗位时只写数量。", ""]
    roles = sorted({c for _, p, c, _, _ in es if kind.get(c) == "role" and kind.get(p) == "capability"} |
                   {p for _, p, c, _, _ in es if kind.get(p) == "role" and kind.get(c) == "capability"} |
                   {endpoint for _, p, c, _, _ in handoffs for endpoint in (p, c)})
    for role in roles:
        lines += [f"### {role}（{packs[role].get('note', '')}）", "", "| 能力 | 岗位收入（能力交出） | 岗位交出（能力收入） |", "| --- | --- | --- |"]
        caps = sorted({p for _, p, c, _, _ in es if c == role and kind.get(p) == "capability"} |
                      {c for _, p, c, _, _ in es if p == role and kind.get(c) == "capability"})
        for cap in caps:
            got = sorted({tag(cid, pp or cp) for cid, p, c, pp, cp in es if p == cap and c == role})
            gave = sorted({tag(cid, pp or cp) for cid, p, c, pp, cp in es if p == role and c == cap})
            lines.append(f"| {cap} | {'、'.join(got) or '—'} | {'、'.join(gave) or '—'} |")
        links: dict[tuple[str, str, bool], dict[str, bool]] = {}
        for cid, producer, consumer, pp, cp in handoffs:
            if role == producer:
                links.setdefault((cid, "→", pp), {})[consumer] = cp
            elif role == consumer:
                links.setdefault((cid, "←", cp), {})[producer] = pp
        if links:
            lines += ["", "| 岗位 ↔ 岗位 |", "| --- |"]
            for (cid, arrow, local_planned), peers in sorted(links.items()):
                if len(peers) > 3:
                    planned = sum(peers.values())
                    names = f"{len(peers)} 个岗位"
                    if planned:
                        names += f"（{planned} 个规划中）"
                else:
                    names = "、".join(peer + ("（规划中）" if planned else "") for peer, planned in sorted(peers.items()))
                contract = f"`{cid}`" + ("（规划中）" if local_planned else "")
                lines.append(f"| {contract} {arrow} {names} |")
        lines.append("")
    lines += ["## 按能力：收/交清单（D7：第二个岗位用它之前，这一行必须写好）", "",
              "| 能力 | 交出 | 收入 | 用它的岗位 |", "| --- | --- | --- | --- |"]
    for cap in sorted(s for s, k in kind.items() if k == "capability"):
        gives = sorted({cid for cid, p, *_ in es if p == cap} | {cid for cid, (_, s, _) in schemas.items()
                       if s and cap in [x for x, _ in pack_refs(s.get("x-producer"))]})
        takes = sorted({cid for cid, (_, s, _) in schemas.items() if s and cap in [x for x, _ in pack_refs(s.get("x-consumers"))]})
        users = sorted({c for _, p, c, _, _ in es if p == cap and kind.get(c) == "role"} |
                       {p for _, p, c, _, _ in es if c == cap and kind.get(p) == "role"})
        if gives or takes:
            lines.append(f"| {cap} | {'、'.join(f'`{g}`' for g in gives) or '—'} | {'、'.join(f'`{t}`' for t in takes) or '—'} | "
                         f"{'、'.join(users) or '—'} |")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- pack checks

ISSUE_TEMPLATE = ".gitlab/issue_templates/agent-feedback.md"   # the feedback form vendor.py writes once into a pack (12.17)


def check_verbs(verbs: object, f: Findings) -> None:
    """P14 (protocol 12.9, v0.8.14): `[contracts] verbs` lists the pack's own verbs, sorted, each once, none of them a public one."""
    where = "[contracts] verbs"
    if not isinstance(verbs, list) or not all(isinstance(v, str) for v in verbs):
        f.add("P14", where, "a list of verb names")
        return
    if verbs != sorted(set(verbs)):
        f.add("P14", where, "sorted, each verb once")
    for v in verbs:
        if v in PUBLIC_VERBS:
            f.add("P14", where, f"{v} is a public verb (protocol 12.9): list only the pack's own")
        elif not VERB.match(v):
            f.add("P14", where, f"{v!r} is not a verb name (lower case, digits and -)")


def check_card(pack: pathlib.Path, kind: object, f: Findings) -> None:
    """P30 (protocol 12.25): the optional `card` of a capability's host.json is what schemas/host-card-1.schema.json says."""
    path = pack / "host.json"
    if not path.is_file():
        return
    try:
        host = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        f.add("P30", "host.json", f"not JSON: {e}")
        return
    if not isinstance(host, dict) or "card" not in host:
        return
    if kind != "capability":
        f.add("P30", "host.json card", "only a capability has a card")
        return
    schema = json.loads((HERE / "schemas" / CARD_SCHEMA).read_text(encoding="utf-8"))
    for e in validate(host["card"], schema, schema, "card"):
        f.add("P30", "host.json card", e)


def check_without(short: str, section: dict, lists: dict[str, list[str]], packs: dict, schemas: dict, f: Findings) -> None:
    """P35 (protocol 12.3): warn when a role does not say how it works without a role handoff."""
    uses = section.get("uses", [])
    uses = uses if isinstance(uses, list) else []
    without = section.get("without")
    without = without if isinstance(without, dict) else {}
    requested: dict[str, set[str]] = {}
    for request in lists["provides"]:
        if request not in REQUEST_RESULTS:
            continue
        request_schema = schemas.get(request, {})
        if (short, False) not in pack_refs(request_schema.get("x-producer")):
            continue
        for capability, planned in pack_refs(request_schema.get("x-consumers")):
            if not planned:
                for result in REQUEST_RESULTS[request]:
                    requested.setdefault(result, set()).add(capability)
    for cid in sorted(set(lists["accepts"])):
        schema = schemas.get(cid, {})
        if not (role_producers(cid, schema, packs).keys() - {short}):
            continue
        capabilities = [
            producer for producer, planned in pack_refs(schema.get("x-producer"))
            if not planned and packs.get(producer, {}).get("kind") == "capability"
            and packs[producer].get("status") == "active"
        ]
        if any(producer in requested.get(cid, ()) or (producer in uses and running_role(packs[producer], cid) in (None, short))
               for producer in capabilities):
            continue
        fallback = without.get(cid)
        if not isinstance(fallback, str) or not fallback.strip():
            f.warn("P35", f"[contracts] accepts {cid}", f'add a non-empty "{cid}" under [contracts.without] (protocol 12.3)')


def check_pack(pack: pathlib.Path, contracts: pathlib.Path = CONTRACTS) -> Findings:
    f = Findings()
    toml_path = pack / "skill-pack.toml"
    try:
        conf = tomllib.loads(toml_path.read_text(encoding="utf-8")) if toml_path.is_file() else {}
    except (OSError, tomllib.TOMLDecodeError) as e:
        f.add("P1", "skill-pack.toml", f"not TOML: {e}")
        return f
    sec = conf.get("contracts")
    if not isinstance(sec, dict):
        f.add("P1", "skill-pack.toml", "no [contracts] section (kind, short, provides, accepts; protocol 12.3)")
        return f
    packs = read_packs(contracts)
    kind, short = sec.get("kind"), sec.get("short")
    if kind not in PACK_KINDS:
        f.add("P1", "[contracts] kind", f"{kind!r} is not role or capability (protocol 12.1)")
    if short not in packs:
        f.add("P1", "[contracts] short", f"{short!r} is not in the vendored contracts/{PACKS}")
    elif kind in PACK_KINDS and packs[short].get("kind") != kind:
        f.add("P1", "[contracts] kind", f"{PACKS} says {short} is a {packs[short].get('kind')}, the pack says {kind}")
    if short in packs and packs[short].get("status") == PACK_RETIRED:
        f.add("P1", "[contracts] short", f"retired pack: the vendored contracts/{PACKS} says {short} is retired; archive the repo")
    shared = {cid: s for cid, (_, s, _) in load_schemas(contracts).items() if s}
    local = {cid: s for cid, (_, s, _) in load_schemas(pack / "contracts").items() if s} if (pack / "contracts").is_dir() else {}
    for cid, s in local.items():
        if cid in shared:
            f.add("P3", f"contracts/{cid.replace('/', '-')}.schema.json", "a copy of a shared contract: read the vendored one")
        others = {x for x, _ in pack_refs(s.get("x-producer")) + pack_refs(s.get("x-consumers")) if x != short}
        if others:
            f.add("P3", f"contracts/{cid.replace('/', '-')}.schema.json",
                  f"{', '.join(sorted(others))} use it too: a contract two packs use lives in the base (D6)")
    lists: dict[str, list[str]] = {}
    for key in ("provides", "accepts"):
        val = sec.get(key, [])
        if not isinstance(val, list) or not all(isinstance(v, str) for v in val):
            f.add("P2", f"[contracts] {key}", "a list of <name>/<version>")
            val = []
        if val != sorted(set(val)):
            f.add("P2", f"[contracts] {key}", "sorted, each contract once")
        lists[key] = val
        for cid in val:
            if not CONTRACT_ID.match(cid):
                f.add("P2", f"[contracts] {key}", f"{cid!r} is not <name>/<version>")
            elif cid not in shared and cid not in local:
                f.add("P2", f"[contracts] {key}", f"{cid} is neither in the vendored contracts/ nor in this pack's contracts/")
    if short in packs:
        for key, xkey in (("provides", "x-producer"), ("accepts", "x-consumers")):
            for cid in lists[key]:
                s = shared.get(cid) or local.get(cid)
                if s is not None and s.get("x-status") == RETIRED:
                    f.add("P4", f"[contracts] {key}", f"{cid} is retired: no pack provides or accepts it (protocol 12.2)")
                elif s is not None and short not in [x for x, _ in pack_refs(s.get(xkey))]:
                    f.add("P4", f"[contracts] {key}", f"{cid}: its {xkey} does not name {short} (change the schema in the base first)")
            for cid, s in sorted({**shared, **local}.items()):
                if (short, False) in pack_refs(s.get(xkey)) and cid not in lists[key]:
                    f.add("P5", f"[contracts] {key}", f"{cid}: its {xkey} names {short}, the pack's list does not")
    if kind == "capability":
        for d, glob in (("machine", "*.scxml"), ("processes", "*.bpmn")):
            if list((pack / d).glob(glob)):
                f.add("P6", f"{d}/", "a capability has no state machine and no process: when it runs is the role's flow (protocol 12.1)")
        name = params_name(short)
        if not (pack / "params" / name).is_file():
            f.add("P6", f"params/{name}", "a capability keeps its business parameters schema, empty properties at least (protocol 12.5)")
        else:
            check_params(pack / "params" / name, short, packs, f)
    elif kind == "role":
        if not list((pack / "processes").glob("*.bpmn")):
            f.add("P6", "processes/", "a role has at least one process (protocol 12.1)")
        check_overrides(pack, short, packs, f, conf.get("core"))
        check_starts(pack, f)
        check_libraries(pack, packs, f)
        check_core_marks(pack, f)
        check_bpmn_ids(pack, f)
        check_features(pack, f, packs, sec.get("uses"), isinstance(conf.get("core"), dict))
    if short in packs:
        schemas = {**shared, **local}
        check_flows(pack, short, packs, schemas, lists["accepts"], kind, f, sec.get("uses"))
        if kind == "role":
            check_without(short, sec, lists, packs, schemas, f)
    check_verbs(sec.get("verbs", []), f)
    check_card(pack, kind, f)
    check_deps(pack, short, packs, conf.get("deps"), f)
    check_internal(pack, set(shared) | set(local), f)
    return f


def node_only(manifest: str | None) -> bool:
    """Whether host.json declares Node as the pack's only runtime."""
    try:
        host = json.loads(manifest) if manifest is not None else None
    except ValueError:
        return False
    runtime = host.get("runtime") if isinstance(host, dict) else None
    return isinstance(runtime, dict) and runtime.get("has") == ["node"]


def vendored_dirs(pack: pathlib.Path) -> list[str]:
    """List VENDORED directories, skipping hidden folders, installed Node dependencies and the contents of known copies."""
    found: list[str] = []

    def walk(d: pathlib.Path) -> None:
        if (d / VENDORED).is_file():
            found.append(d.relative_to(pack).as_posix())
            return
        for sub in sorted(d.iterdir()):
            if sub.name != "node_modules" and not sub.name.startswith(".") and sub.is_dir() and not sub.is_symlink():
                walk(sub)

    walk(pack)
    return found


def vendored_commit(path: pathlib.Path) -> str | None:
    """The `commit: <sha>` line of a VENDORED file (its other lines, `source: <url>` and free text, are for people)."""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() == "commit":
            return value.strip()
    return None


def check_deps(pack: pathlib.Path, short: object, packs: dict, deps: object, f: Findings) -> None:
    """P11 (protocol 12.7): [deps.<short>] dir = "<copy>", commit = "<40 hex>" for every directory holding VENDORED; the short is a
    capability of packs.yaml and not this pack; the copy's VENDORED names the same commit. Cycles across packs are not seen here."""
    if deps is None:
        deps = {}
    if not isinstance(deps, dict):
        f.add("P11", "[deps]", "a table of [deps.<capability short>] with dir and commit (protocol 12.7)")
        deps = {}
    declared: dict[str, str] = {}
    for name, dep in deps.items():
        where = f"[deps.{name}]"
        if name == short:
            f.add("P11", where, "a pack does not depend on itself")
        elif packs.get(name, {}).get("kind") != "capability":
            f.add("P11", where, f"{name!r} is not a capability of {PACKS}")
        if not isinstance(dep, dict) or not isinstance(dep.get("dir"), str) or not isinstance(dep.get("commit"), str):
            f.add("P11", where, "dir (the copy's folder in this pack) and commit (the source commit) are strings")
            continue
        if not COMMIT.match(dep["commit"]):
            f.add("P11", where, f"commit {dep['commit']!r} is not a 40-hex commit sha")
        path = pathlib.PurePosixPath(dep["dir"])
        rel = path.as_posix()
        if path.is_absolute() or ".." in path.parts or rel == ".":
            f.add("P11", where, f"dir {rel!r} is a folder inside this pack, relative to its root")
            continue
        if rel in declared:
            f.add("P11", where, f"dir {rel!r} is also the copy of [deps.{declared[rel]}]")
        declared[rel] = name
        marker = pack / rel / VENDORED
        if not marker.is_file():
            f.add("P11", where, f"{rel}/{VENDORED} is not there: the copy carries it (source, commit; never edit)")
        elif vendored_commit(marker) != dep["commit"]:
            f.add("P11", where, f"{rel}/{VENDORED} says commit {vendored_commit(marker)!r}, [deps] says {dep['commit']!r}")
    for rel in vendored_dirs(pack):
        if rel not in declared:
            f.add("P11", f"{rel}/{VENDORED}", "a copy of another pack's library that [deps] does not declare (protocol 12.7)")


SERVER_DEFAULTS = "server/data/params.defaults.json"   # 12.22: a capability's parameter defaults kept in its core, not public


def server_defaults(pack: pathlib.Path) -> dict:
    """server/data/params.defaults.json as {name: value}; {} when it is missing or not an object."""
    try:
        got = json.loads((pack / SERVER_DEFAULTS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def pyproject(pack: pathlib.Path) -> dict:
    """pyproject.toml, {} when it is missing or not TOML."""
    try:
        return tomllib.loads((pack / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {}


def dependencies(pack: pathlib.Path) -> list[str]:
    """The names of the pack's run-time dependencies ([project] dependencies), lower case, `_` and `.` as `-`."""
    project = pyproject(pack).get("project")
    deps = project.get("dependencies") if isinstance(project, dict) else None
    names = [re.match(r"[A-Za-z0-9._-]+", d.strip()) for d in deps if isinstance(d, str)] if isinstance(deps, list) else []
    return [re.sub(r"[-_.]+", "-", m.group(0)).lower() for m in names if m]


def params_name(short: object) -> str:
    return f"{short}.params-1.schema.json"


def check_params(path: pathlib.Path, short: str, packs: dict, f: Findings) -> None:
    """P7 (protocol 12.5): a capability's business parameters, one property each, the default said once, in this schema."""
    where = f"params/{path.name}"
    try:
        s = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        f.add("P7", where, f"not JSON: {e}")
        return
    if not isinstance(s, dict):
        f.add("P7", where, "the schema is a JSON object")
        return
    for key, want in (("$schema", JSON_SCHEMA), ("x-contract", f"{short}.params/1"), ("type", "object"), ("additionalProperties", False)):
        if s.get(key) != want:
            f.add("P7", where, f"{key} is {s.get(key)!r}, not {want!r}"
                  + (" (a role's override with a misspelt name is refused, not ignored)" if key == "additionalProperties" else ""))
    if not str(s.get("$id", "")).endswith(path.name):
        f.add("P7", where, f"$id {s.get('$id')!r} does not end with {path.name}")
    for key in s:
        if key not in PARAM_TOP:
            f.add("P7", where, f"{key!r} is not a key of a params schema ({', '.join(sorted(PARAM_TOP))})")
    props = s.get("properties", {})
    if not isinstance(props, dict):
        f.add("P7", where, "properties is an object")
        return
    required = s.get("required", [])
    if not isinstance(required, list) or any(r not in props for r in required):
        f.add("P7", where, "required is a list of parameter names that are properties")
        required = []
    roles = {k for k, v in packs.items() if v.get("kind") == "role"}
    # 12.5 as of v0.5.62 (12.22): the default may live in server/data/params.defaults.json instead.
    core_file = SERVER_DEFAULTS
    core = server_defaults(path.parents[1])
    decl = any(d.startswith(CORE_DECL) for d in dependencies(path.parents[1]))
    for name, sub in props.items():
        at = f"{where} {name}"
        if not PARAM_NAME.match(name):
            f.add("P7", at, "a parameter name is [a-z][a-z0-9_]*")
        if not isinstance(sub, dict):
            f.add("P7", at, "a parameter is a schema object")
            continue
        if not sub.get("description"):
            f.add("P7", at, "a description of one sentence: what the judgement is")
        sub_f = Findings()
        _walk_keywords({k: v for k, v in sub.items() if k not in PARAM_X and k != PARAM_KIND}, at, sub_f)
        for _, w, why in sub_f.items:
            f.add("P7", w, why)
        for key in sub:
            if key.startswith("x-") and key not in PARAM_X:
                f.add("P7", at, f"{key}: not an x- key of a parameter ({', '.join(sorted(PARAM_X))})")
        xr = sub.get("x-roles")
        if not isinstance(xr, list) or not xr or xr != sorted(set(xr)):
            f.add("P7", at, "x-roles is a non-empty sorted list of the roles that may override it")
        else:
            for r in xr:
                if r not in roles:
                    f.add("P7", at, f"x-roles: {r!r} is not a role of {PACKS}")
        if not isinstance(sub.get("x-where"), str) or not WHERE.match(sub["x-where"]):
            f.add("P7", at, "x-where is <repo>@<commit>:<file>:<line> in the old-tree snapshot, or new")
        for e in duration_errors(sub):
            f.add("P7", at, e)
        issue = sub.get("x-issue")
        if issue is not None and not (isinstance(issue, str) and issue.startswith("https://")):
            f.add("P7", at, "x-issue is the URL of the issue in the role's repository")
        if "x-default" in sub:
            if sub["x-default"] != CORE_DEFAULT:
                f.add("P7", at, f"x-default is {sub['x-default']!r}: only {CORE_DEFAULT!r} (the default is in the pack's mcp-server module)")
            elif not decl:
                f.add("P7", at, f"x-default: core, but pyproject.toml depends on no {CORE_DECL}*: no module holds the default")
            if "default" in sub or name in core:
                f.add("P7", at, "x-default and a default in this repository: a default is said once")
            if name in required:
                f.add("P7", at, "its default is in the mcp-server module: not required (required = a role must give it)")
        elif "default" in sub:
            if name in required:
                f.add("P7", at, "a parameter with a default is not required (required = a role must give it)")
            for e in validate(sub["default"], sub, s, f"default of {name}")[:3]:
                f.add("P7", at, e)
        elif name in core:
            if name in required:
                f.add("P7", at, f"its default is in {core_file}: not required (required = a role must give it)")
        else:
            if name not in required:
                f.add("P7", at, f"no default (here or in {core_file}): then it is in required (a role must give the value)")
            if issue is None:
                f.add("P7", at, "no default: x-issue names the issue in the role's repository where the value is asked for")


def check_overrides(pack: pathlib.Path, short: object, packs: dict, f: Findings, core: object = None) -> None:
    """P7 (protocol 12.5): a role's overrides params/<capability>.yaml are mappings, one file per capability of packs.yaml.
    Their values are validated against the capability's params schema where the role calls it.
    A role whose algorithm is a module of ug/base/mcp-server ([core] modules) writes the values it sets differently from the module in
    params/<its own short>.yaml; the module checks the names and values when it is called, since its schema is not in this pack.
    A role's own business parameters, if it has any, are params/<short>.params-1.schema.json, held like a capability's."""
    for path in sorted((pack / "params").glob("*")) if (pack / "params").is_dir() else []:
        where = f"params/{path.name}"
        if path.name == params_name(short):
            check_params(path, str(short), packs, f)
            continue
        if path.suffix != ".yaml":
            f.add("P7", where, "a role's overrides are params/<capability short>.yaml")
            continue
        if path.stem == short:
            if not (isinstance(core, dict) and core.get("modules")):
                f.add("P7", where, "a role's overrides of its own core: skill-pack.toml has no [core] modules to override")
        elif packs.get(path.stem, {}).get("kind") != "capability":
            f.add("P7", where, f"{path.stem!r} is not a capability of {PACKS}")
        try:
            doc = read_yaml(path)
        except (OSError, YAMLError) as e:
            f.add("P7", where, f"not YAML: {e}")
            continue
        if not isinstance(doc, dict) or any(not isinstance(k, str) or not PARAM_NAME.match(k) for k in doc):
            f.add("P7", where, "a mapping of parameter name to value")


def check_starts(pack: pathlib.Path, f: Findings) -> None:
    """P31 (protocol 12.6): a process whose start event is a timer or a condition is one nobody starts by hand, so host.json must
    have something that opens it: a `schedule` trigger of its own, or a scheduled task of the pack (a wake round opens the processes that
    are due; which ones it opens is the pack's code, not seen here). A process host.json does not list has no code yet: not checked."""
    try:
        host = json.loads((pack / "host.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return   # no host.json, or not JSON: the engine's manifest check says so
    if not isinstance(host, dict) or host.get("tasks"):
        return
    listed = host.get("processes")
    listed = {p.get("id"): p for p in listed if isinstance(p, dict)} if isinstance(listed, list) else {}
    for path in sorted((pack / "processes").glob("*.bpmn")):
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            continue   # P8 says so
        for proc in root.iter(BPMN + "process"):
            entry = listed.get(proc.get("id", ""))
            if entry is None:
                continue
            triggers = entry.get("triggers") if isinstance(entry.get("triggers"), list) else []
            if any(isinstance(t, dict) and t.get("kind") == "schedule" for t in triggers):
                continue
            for el in proc.findall(BPMN + "startEvent"):
                what = next((w for d, w in (("timerEventDefinition", "a timer"), ("conditionalEventDefinition", "a condition"))
                             if el.find(BPMN + d) is not None), None)
                if what:
                    f.add("P31", f"processes/{path.name} {el.get('id', '')}",
                          f"starts on {what}, but nothing in host.json opens {proc.get('id')}: give it a schedule trigger "
                          "(or the pack a scheduled task that opens it)")


def check_bpmn_ids(pack: pathlib.Path, f: Findings) -> None:
    """P34 (protocol 12.6): an `id` stands once in a .bpmn file, the drawing included. With one twice, a line or a step takes
    another's place without a word and the process ends up somewhere else."""
    for path in sorted(p for p in (pack / "processes").glob("*.bpmn") if p.is_file()):
        try:
            ids = [el.get("id") for el in ET.parse(path).getroot().iter() if el.get("id")]
        except ET.ParseError:
            continue   # P8 says so
        for twice in sorted({i for i in ids if ids.count(i) > 1}):
            f.add("P34", f"processes/{path.name} {twice}", f"the id stands {ids.count(twice)} times in this file: give each element its own")


def _process_ids(pack: pathlib.Path) -> dict[str, str]:
    """Every id in processes/*.bpmn, element or process, mapped to the id of the process it stands in."""
    ids: dict[str, str] = {}
    for path in sorted(p for p in (pack / "processes").glob("*.bpmn") if p.is_file()):
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            continue   # P8 says so
        for proc in root.iter(BPMN + "process"):
            pid = proc.get("id")
            if not pid:
                continue
            ids[pid] = pid
            for el in proc.iter():
                if el.get("id"):
                    ids.setdefault(el.get("id"), pid)
    return ids


def _step_marks(pack: pathlib.Path) -> dict[str, tuple[set[str], bool]]:
    """{element id: (the capabilities it is marked with, whether it is marked <ug:core>)} of processes/*.bpmn, marked elements only."""
    marks: dict[str, tuple[set[str], bool]] = {}
    for path in sorted(p for p in (pack / "processes").glob("*.bpmn") if p.is_file()):
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            continue   # P8 says so
        for el in root.iter():
            at = f"{BPMN}extensionElements/{UGNS}"
            caps, core = {c.get("ref", "") for c in el.findall(at + "capability")} - {""}, bool(el.findall(at + "core"))
            if el.get("id") and (caps or core):
                marks[el.get("id")] = (caps, core)
    return marks


def _library_capabilities(pack: pathlib.Path, packs: dict) -> dict[str, str]:
    """{dependency name: short} of the capabilities this pack runs as a library: a run-time dependency whose git source packs.yaml registers as one."""
    deps = set(dependencies(pack))
    tool = pyproject(pack).get("tool")
    uv = tool.get("uv") if isinstance(tool, dict) else None
    sources = uv.get("sources") if isinstance(uv, dict) else None
    repos = {v.get("repo"): k for k, v in packs.items() if v.get("kind") == "capability" and v.get("repo")}
    found = {}
    for name, src in sorted(sources.items()) if isinstance(sources, dict) else []:
        git = src.get("git") if isinstance(src, dict) else None
        if isinstance(git, str) and re.sub(r"[-_.]+", "-", name).lower() in deps:
            if short := repos.get(re.sub(r"^https://[^/]+/|\.git$", "", git)):
                found[name] = short
    return found


def _changelog_versions(pack: pathlib.Path) -> set[str]:
    try:
        text = (pack / "CHANGELOG.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return set()
    return set(re.findall(r"^##\s*\[?v?([0-9]+\.[0-9]+\.[0-9]+)\]?", text, re.M))


def check_features(pack: pathlib.Path, f: Findings, packs: dict, uses: object = None, core: bool = False) -> None:
    """P36 (protocol 12.26, new after v0.9.38): a role's features.yml says what the role does for the client, each line backed by what is in the
    repo. Its format is schemas/features-1.schema.json; every verb, process step and test it names is there; a built or shipped line has
    a verb or a step and a test, a shipped one a version CHANGELOG.md has, a planned one an issue; every own verb of host.json and every
    process is claimed by a line. `caps` names capabilities the pack declares, with those its steps are marked with, and once a line has
    it every declared one is claimed by a built or shipped line; `core` needs [core], a step marked <ug:core> needs `core`; `ran` a version CHANGELOG.md has, not before
    `since`. What the code uses and neither diagram nor list says is not seen here. A WARN
    for now: it becomes a FAIL in a release set only once every role repo has its features.yml."""
    say = f.warn
    path = pack / FEATURES
    if not path.is_file():
        say("P36", FEATURES, "no feature list: copy templates/features.yml.tmpl and fill it (protocol 12.26)")
        return
    try:
        doc = read_yaml(path)
    except YAMLError as e:
        say("P36", FEATURES, f"not YAML: {e}")
        return
    except (OSError, UnicodeDecodeError) as e:
        say("P36", FEATURES, f"cannot be read as UTF-8 text: {e}")
        return
    schema = json.loads((HERE / "schemas" / FEATURES_SCHEMA).read_text(encoding="utf-8"))
    errors = validate(doc, schema, schema, FEATURES)
    for e in errors:
        say("P36", FEATURES, e)
    if errors:
        return
    try:
        host = json.loads((pack / "host.json").read_text(encoding="utf-8"))
        verbs = {v.get("name") for v in host.get("verbs", []) if isinstance(v, dict)}
    except (OSError, ValueError, AttributeError):
        verbs = set()
    own = verbs - set(PUBLIC_VERBS) - set(ENGINE_VERBS) - set(doc.get("plumbing", []))
    ids = _process_ids(pack)
    versions = _changelog_versions(pack)
    seen: set[str] = set()
    claimed_verbs: set[str] = set()
    claimed_procs: set[str] = set()
    marks = _step_marks(pack)
    declared = {u for u in uses if isinstance(u, str)} if isinstance(uses, list) else set()
    declared |= set(_library_capabilities(pack, packs).values())
    claimed_caps: set[str] = set()
    named: dict[str, set[str]] = {}   # {process id: the caps of the lines that name it or a step of it}, lines with `caps` only
    silent: set[str] = set()          # processes a line without `caps` names: nothing can be said of them
    for item in doc["features"]:
        fid, status = item["id"], item["status"]
        where = f"{FEATURES} {fid}"
        if fid in seen:
            say("P36", where, "the id stands twice: give each line its own")
        seen.add(fid)
        for v in item.get("verbs", []):
            if v not in verbs:
                say("P36", where, f"verb {v!r} is not in host.json")
            claimed_verbs.add(v)
        for sid in item.get("steps", []):
            if sid not in ids:
                say("P36", where, f"step {sid!r} is no process or element id of processes/*.bpmn")
            else:
                claimed_procs.add(ids[sid])
                if "caps" in item:
                    named.setdefault(ids[sid], set()).update(item["caps"])
                else:
                    silent.add(ids[sid])
            caps, asks_core = marks.get(sid, (set(), False))
            if "caps" in item:
                for c in sorted(caps - set(item["caps"])):
                    say("P36", where, f"step {sid} is marked with the capability {c}, but caps does not name it")
            if asks_core and not item.get("core"):   # with or without caps: the mark says it by itself
                say("P36", where, f"step {sid} is marked <ug:core>: write core: true")
        for c in item.get("caps", []):
            if c not in declared:
                say("P36", where, f"capability {c!r} is neither in [contracts] uses nor a library of pyproject.toml")
            if status in ("built", "shipped"):
                claimed_caps.add(c)
        if item.get("core") and not core:
            say("P36", where, "core: true, but skill-pack.toml has no [core]")
        if ran := item.get("ran"):
            try:
                datetime.date.fromisoformat(ran["last"])
            except ValueError:
                say("P36", where, f"ran last {ran['last']} is no day of the calendar")
            number = lambda v: tuple(map(int, v[1:].split(".")))
            if ran["version"][1:] not in versions:
                say("P36", where, f"ran on {ran['version']}, but CHANGELOG.md has no {ran['version'][1:]}")
            if "since" not in item:
                say("P36", where, "ran at a client, but no since: which release has it")
            elif number(ran["version"]) < number(item["since"]):
                say("P36", where, f"ran on {ran['version']}, before it was there ({item['since']})")
        for t in item.get("tests", []):
            rel, _, name = t.partition("::")
            try:
                text = (pack / rel).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                say("P36", where, f"test file {rel} is not UTF-8 text")
                continue
            except OSError:
                say("P36", where, f"test file {rel} is not there")
                continue
            if name and not re.search(rf"^\s*(async\s+)?def\s+{re.escape(name)}\s*\(", text, re.M):
                say("P36", where, f"{rel} has no function {name}")
        if status in ("built", "shipped"):
            if not item.get("verbs") and not item.get("steps"):
                say("P36", where, f"{status}: name the verb or the process step that does it")
            if not item.get("tests"):
                say("P36", where, f"{status}: name a test that shows it")
        if status == "shipped" and item["since"][1:] not in versions:
            say("P36", where, f"shipped since {item['since']}, but CHANGELOG.md has no {item['since'][1:]}")
        if status == "planned" and not item.get("issues"):
            say("P36", where, "planned: name the issue it waits in")
    for v in sorted(own - claimed_verbs):
        say("P36", f"host.json verb {v}", f"no line of {FEATURES} claims it: add it to a feature, or to plumbing when it is none")
    for pid in sorted(set(ids.values()) - claimed_procs):
        say("P36", f"process {pid}", f"no line of {FEATURES} names it or one of its steps")
    if any("caps" in item for item in doc["features"]):
        for c in sorted(declared - claimed_caps):
            say("P36", f"capability {c}", f"declared by the pack, but no built or shipped line of {FEATURES} has it in caps")
    for pid in sorted(set(named) - silent):
        there = set().union(*(caps for sid, (caps, _) in marks.items() if ids.get(sid) == pid))
        for c in sorted(there - named[pid]):   # stays a warning: a whole process does not say which line the step belongs to
            f.warn("P36", f"process {pid}", f"a step is marked with the capability {c}, but no line of {FEATURES} that names this process has it in caps")


CORE_TOOL = re.compile(r"[a-z][a-z0-9_]*")   # <ug:core tool>: a tool name of tools.json (12.22)


def check_core_marks(pack: pathlib.Path, f: Findings) -> None:
    """P33 (protocol 12.6): <ug:core tool="<name>"/> on a task says this step hands its decision to that core tool (12.22). The marker has
    one attribute, `tool`, matching [a-z][a-z0-9_]*; a step may carry several, each tool once. Only the format is checked here: that the
    tool is in the tools.json of the mcp-server module is for review, as the core is not a dependency of the protocol (no cross-repo read)."""
    for path in sorted(p for p in (pack / "processes").glob("*.bpmn") if p.is_file()):
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            continue   # P8 says so
        for el in root.iter():
            tag = el.tag.replace(BPMN, "") if isinstance(el.tag, str) else ""
            marks = el.findall(f"{BPMN}extensionElements/{UGNS}core")
            if not marks:
                continue
            where = f"processes/{path.name} {el.get('id', '')}"
            if tag not in STEP_TAGS:
                f.add("P33", where, "<ug:core> sits on a task (task / userTask / serviceTask)")
            seen: set[str] = set()
            for m in marks:
                tool = m.get("tool", "")
                if set(m.attrib) - {"tool"}:
                    f.add("P33", where, "<ug:core> has one attribute, tool: the numbers and the method stay in the core (12.22)")
                if not CORE_TOOL.fullmatch(tool):
                    f.add("P33", where, f"tool {tool!r} is a tool name of tools.json ([a-z][a-z0-9_]*)")
                elif tool in seen:
                    f.add("P33", where, f"tool {tool!r} is marked twice on one step")
                seen.add(tool)


def check_libraries(pack: pathlib.Path, packs: dict, f: Findings) -> None:
    """P32 (protocol 12.6), a warning: a capability this role depends on as a library (a git source of pyproject.toml whose
    repository packs.yaml registers as a capability) is marked on at least one process step, so the diagram shows where it is used."""
    marked: set[str] = set()
    for path in (pack / "processes").glob("*.bpmn"):
        try:
            marked |= {el.get("ref", "") for el in ET.parse(path).getroot().iter(f"{UGNS}capability")}
        except ET.ParseError:
            continue   # P8 says so
    for name, short in _library_capabilities(pack, packs).items():
        if short not in marked:
            f.warn("P32", f"pyproject.toml {name}", f"code of the capability {short}, but no process step says so: "
                                                    f"<ug:capability ref=\"{short}\" mode=\"library\"/> on the step that runs it")


def check_internal(pack: pathlib.Path, contracts: set[str], f: Findings) -> None:
    """P12 (protocol 12.1, v0.5.0): every file under schemas/ defines one internal file format of this pack, a file only this pack
    writes and reads: <name>-<version>.schema.json, JSON, `$schema` 2020-12 as the first key, the keywords of 12.2 and a description
    on every property; additionalProperties: false is allowed (the writer and the only reader are the same pack at the same version);
    no x-producer / x-consumers (nobody else reads it). Not checked: that the pack's code reads and writes only formats defined here."""
    folder = pack / INTERNAL
    if not folder.is_dir():
        return
    for path in sorted(folder.rglob("*")):
        if path.is_dir():
            continue
        where = f"{INTERNAL}/{path.relative_to(folder).as_posix()}"
        m = FILE_NAME.match(path.name)
        if path.parent != folder or not m:
            f.add("P12", where, f"{INTERNAL}/ holds only <name>-<version>.schema.json, one level (protocol 12.1)")
            continue
        if f"{m.group(1)}/{m.group(2)}" in contracts:
            f.add("P12", where, f"{m.group(1)}/{m.group(2)} is a contract: it lives in contracts/, not {INTERNAL}/")
        try:
            s = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            f.add("P12", where, f"not JSON: {e}")
            continue
        if not isinstance(s, dict):
            f.add("P12", where, "the schema is a JSON object")
            continue
        if next(iter(s), None) != "$schema" or s["$schema"] != JSON_SCHEMA:
            f.add("P12", where, f"the first key is \"$schema\": {JSON_SCHEMA!r}")
        body = {}
        for key, val in s.items():
            if key.startswith("x-") and key not in ANYWHERE_X:
                if key not in INTERNAL_X:
                    f.add("P12", where, f"{key}: an internal format has no x- key but {', '.join(sorted(INTERNAL_X | ANYWHERE_X))}"
                          + (" (nobody else reads it)" if key in ("x-producer", "x-consumers") else ""))
                continue
            body[key] = val
        found = Findings()
        _walk_keywords(body, where, found, closed_ok=True)
        for _, w, why in found.items:
            f.add("P12", w, why)



def check_flows(pack: pathlib.Path, short: str, packs: dict, schemas: dict, accepts: list[str], kind: object, f: Findings, uses: object = None) -> None:
    """P8–P10 (protocol 12.6): the capability calls (read, run, apply) and the sub-process calls of processes/*.bpmn. A marker passes P8 when this pack
    is on the other side of its contract, or when the same step carries a second marker of the same contract whose capability is on
    the other side (for example, kb exports and the role schedules asset to import).
    mode="run" (v0.5.0): this step makes the capability run and provide the contract. It passes P8 when the
    capability provides it and this pack is the role packs.yaml registers under the capability's `runs` for it; the role need not be on
    a side of the contract. For P9 a run marker counts exactly as a read marker does: only when the capability provides the contract
    to this role (a role that is no consumer cannot accept it, P4, so its run reads nothing for P9)."""
    procs: dict[str, str] = {}
    called: list[tuple[str, str, str]] = []
    read_through: set[str] = set()
    used: set[str] = set()   # capabilities the process steps call (P13)
    for path in sorted(p for p in (pack / "processes").glob("*.bpmn") if p.is_file()):
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as e:
            f.add("P8", f"processes/{path.name}", f"not XML: {e}")
            continue
        for proc in root.iter(BPMN + "process"):
            pid = proc.get("id", "")
            procs[pid] = path.name
            for el in proc.iter():
                tag = el.tag.replace(BPMN, "") if isinstance(el.tag, str) else ""
                if tag == "callActivity":
                    called.append((path.name, el.get("id", ""), el.get("calledElement", "") + "\0" + pid))
                where = f"processes/{path.name} {el.get('id', '')}"
                resolved: list[tuple[str, str, list[str], list[str]]] = []   # (ref, contract id, producers, consumers) on this step
                for cap in el.findall(f"{BPMN}extensionElements/{UGNS}capability"):
                    if tag not in STEP_TAGS:
                        f.add("P8", where, "<ug:capability> sits on a task (task / userTask / serviceTask)")
                    ref, contract, mode = cap.get("ref", ""), cap.get("contract", ""), cap.get("mode", "read")
                    if mode == LIBRARY:
                        if packs.get(ref, {}).get("kind") != "capability":
                            f.add("P8", where, f"ref {ref!r} is not a capability of {PACKS}")
                        if contract:
                            f.add("P8", where, "mode=\"library\" runs the capability's code in this pack: no contract passes, so none is named")
                        continue
                    if mode not in MODES:
                        f.add("P8", where, f"mode {mode!r} is read (the default), run, apply or library")
                        continue
                    m = CALL_REF.match(contract)
                    if not m:
                        f.add("P8", where, f"contract {contract!r} is <name>@<major> (handoff.inputs@1)")
                        continue
                    cid = f"{m.group(1)}/{m.group(2)}"
                    s = schemas.get(cid)
                    if s is None:
                        f.add("P8", where, f"{cid} is not a contract of the protocol (contracts/) nor of this pack")
                        continue
                    if packs.get(ref, {}).get("kind") != "capability":
                        f.add("P8", where, f"ref {ref!r} is not a capability of {PACKS}")
                        continue
                    used.add(ref)
                    resolved.append((ref, cid, [x for x, _ in pack_refs(s.get("x-producer"))],
                                     [x for x, _ in pack_refs(s.get("x-consumers"))], mode))
                for ref, cid, prod, cons, mode in resolved:
                    paired = any(ocid == cid and (hands_over(schemas[cid], ref, o) or hands_over(schemas[cid], o, ref))
                                 for o, ocid, _, _, _ in resolved)
                    if mode == "apply":
                        if not (ref in cons and short in prod):
                            f.add("P8", where, f"{cid}: mode=\"apply\" hands {ref} a change plan, so {short} must be in its x-producer "
                                               f"and {ref} in its x-consumers (12.6)")
                        continue
                    if mode == "run":
                        runs = packs.get(ref, {}).get("runs")
                        runner = runs.get(cid) if isinstance(runs, dict) else None
                        if ref not in prod:
                            f.add("P8", where, f"{cid}: mode=\"run\" makes {ref} provide it, but its x-producer does not name {ref}")
                        elif runner != short:
                            f.add("P8", where, f"{cid}: mode=\"run\" is for the role {PACKS} registers under {ref}.runs "
                                               f"({runner or 'none registered'}), not {short}; the others read it (12.6)")
                    if ref in prod and short in cons:
                        read_through.add(cid)
                    # A role passes on to a capability a contract another role handed it (both on the receiving side)
                    elif mode != "run" and not (ref in cons and short in prod) and not paired and not (
                            ref in cons and short in cons and any(packs.get(x, {}).get("kind") == "role" for x in prod)):
                        f.add("P8", where, f"{cid}: {ref} must provide it to {short} (x-producer / x-consumers) or receive it from "
                                           f"{short}, or the same step carries the capability on the other side of {cid} (a pair, 12.6)")
    for name, aid, packed in called:
        callee, pid = packed.split("\0")
        if callee not in procs:
            f.add("P10", f"processes/{name} {aid}", f"calledElement {callee!r} is not a <process id> of this pack's processes/")
        elif callee == pid:
            f.add("P10", f"processes/{name} {aid}", "a process does not call itself")
    if kind == "role":
        check_uses(uses, used, packs, f)
    if kind == "role" and procs:
        for cid in accepts:
            s = schemas.get(cid) or {}
            prods = pack_refs(s.get("x-producer"))
            caps = [x for x, _ in prods if packs.get(x, {}).get("kind") == "capability"]
            # v0.8.8: another role also writes it (a live role producer other than this one), so the role reads it from exchange/ like any role's handoff;
            # no capability step is required, and the host need not install the capabilities that write it too.
            by_role = any(x != short and not planned and packs.get(x, {}).get("kind") == "role" for x, planned in prods)
            if caps and not by_role and cid not in read_through:
                f.add("P9", f"[contracts] accepts {cid}",
                      f"read from {', '.join(caps)} but no process step carries <ug:capability ref contract=\"{cid.replace('/', '@')}\">")


def check_uses(declared: object, used: set[str], packs: dict, f: Findings) -> None:
    """P13 (protocol 12.3, v0.8.0): a role lists the capabilities its flow calls in `[contracts] uses`, sorted, each once, each a capability
    of packs.yaml. The list and the <ug:capability ref> of processes/*.bpmn say the same: a capability called but not listed, or listed but
    never called, fails. A host installing the role installs these capabilities with it. Absent counts as empty."""
    declared = [] if declared is None else declared
    if not isinstance(declared, list) or not all(isinstance(v, str) for v in declared):
        f.add("P13", "[contracts] uses", "a list of capability short names")
        return
    if declared != sorted(set(declared)):
        f.add("P13", "[contracts] uses", "sorted, each capability once")
    for ref in declared:
        if packs.get(ref, {}).get("kind") != "capability":
            f.add("P13", "[contracts] uses", f"{ref!r} is not a capability of {PACKS}")
    for ref in sorted(used - set(declared)):
        f.add("P13", "[contracts] uses", f"processes/ call {ref} but the list does not name it")
    for ref in sorted(set(declared) - used):
        if packs.get(ref, {}).get("kind") == "capability":
            f.add("P13", "[contracts] uses", f"{ref} is listed but no process step carries <ug:capability ref=\"{ref}\">")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="合约层检查（协议第 12 节）：底座的共享合约，和一个包的收/交清单")
    ap.add_argument("--pack-root", type=pathlib.Path, help="check a pack's [contracts] against the vendored contracts/")
    ap.add_argument("--write-index", action="store_true", help=f"rewrite contracts/{INDEX}")
    ap.add_argument("--card", type=pathlib.Path, nargs="+", metavar="PACK", help="print the card of each capability checkout (12.25)")
    ap.add_argument("--role", type=pathlib.Path, nargs="+", default=[], help="with --card: role checkouts to look for users in")
    ap.add_argument("--contracts", type=pathlib.Path, default=CONTRACTS, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.write_index:
        (args.contracts / INDEX).write_text(render_index(args.contracts), encoding="utf-8")
        print(f"wrote {args.contracts / INDEX}")
        return 0
    if args.card:
        bad = [str(p) for p in [*args.card, *args.role] if not p.is_dir()]
        if bad:
            print(f"not a folder: {', '.join(bad)}", file=sys.stderr)
            return 2
        sys.modules.setdefault("contract_check", sys.modules[__name__])   # run as a script: the card reads this module
        here = str(pathlib.Path(__file__).resolve().parent)
        if here not in sys.path:   # `python3 -I` leaves the script's folder off the path
            sys.path.insert(0, here)
        import capability_card
        try:
            print(capability_card.render(args.card, args.role, args.contracts), end="")
        except ValueError as e:   # not a capability, a card P30 refuses, or a file that does not parse
            print(e, file=sys.stderr)
            return 2
        return 0
    if args.pack_root:
        if not args.pack_root.is_dir():
            print(f"--pack-root {args.pack_root} is not a folder", file=sys.stderr)
            return 2
        found = check_pack(args.pack_root, args.contracts)
    else:
        found = check_repo(args.contracts)
    code = found.print()
    if not code:
        print("contract_check: clean")
    return code


if __name__ == "__main__":
    sys.exit(main())
