"""What a person confirmed about the client, kept by the role, asked once (protocol 12.15, v0.5.37 rulings R7 and R8).

12.15: the agent asks only a fact that has no record; the record is a `client.facts/1` entry (key, value, confirmed_by,
confirmed_at, basis, and the entry's kind, entity and market). The records live in
their own file, `facts.db`, in the role's data folder beside flow.db (a run's state may be rebuilt, a person's word may not);
the engine owns its tables and its writes; the role's `migrations/` are run by the engine (backed up first, in order,
re-runnable, restored on failure), called by the host after an upgrade and checked again before every verb. The engine
writes no file outside the data folder: since v0.5.0 it does not export the set as `client.facts/1` to
the exchange folder; the host layer hands the current set to the pack's own `on_facts_changed(entries, now)` hook
(engines/host/role.py) when it changed, and the pack writes what it shares itself.

  facts.db     fact_records (append-only, a human table): every confirmation and every move a migration made, never
               changed or deleted; the current record of (key, entity, market) is its newest row that is not a drop.
               fact_migrations: each migration file applied, its sha256 and when.
  asked        the Step of a userTask that asks facts (12.15 L11: the keys its <ug:fact> marks, which the pack names): DONE
               at once with the recorded values when every key has a record (never asked again); else WAITING until a
               person answers (engines/flow/asks.py), then each asked key in the answer is recorded, confirmed by who
               answered, and the step is DONE with the values. The answer is checked first (an asks.Checked: the host's
               `answer` passes the check): it gives every asked key that has no record, and each value it gives fits the
               key's shape when the pack declared one (`shapes`: its facts.yaml `shape`, a JSON Schema of protocol 12.2's
               keywords). An answer that does not is refused (flow_answer_refused, the keys and places named), nothing is
               recorded and the ask stays open under the same code. One recorded without the check (a caller that passed
               none) is not taken either: the step says why and goes on WAITING, never failing the run. Its `answer` (asks.answer_of) is the asked keys with their shapes: a step that
               asks one key whose shape is an `enum` is sent as a card where the host can.
  problems     why a value does not fit a shape (protocol 12.2's keywords: type, enum, const, pattern, minLength, maxLength,
               minimum, maximum, exclusiveMinimum, required, properties, additionalProperties, minProperties, items,
               minItems, maxItems, anyOf, allOf, oneOf, if/then/else, $ref into the shape's own $defs; title, description,
               $id, $comment, format, examples, default and x- keys are words for people). Two readings are the
               engine's own, not jsonschema's: `integer` is a number written without a fraction (100.0 is not one), as
               the engine reads whole numbers (`type(v) is int`); `$` in a `pattern` ends the text, as in ECMA-262
               (Python's also matches before a final newline); the rest of a pattern reads as Python's re.
  check_shape  a shape with any other keyword, a keyword's value not of its kind (`minLength: "3"`, `enum: "abc"`), a
               `pattern` that does not compile or a $ref that comes back to itself for the same value is refused when
               the step is made (ValueError naming the place), never found at an answer.
  migrations   migrations/<4 digits>-<words>.yaml (schemas/migration-1.schema.json: changes [{from, to, why}], `to` a key,
               the same key (wording only) or null (dropped)). Read by a strict reader of that one shape (the engine has no
               YAML library); anything else is refused naming the file and line, never guessed.
  migrate      backs facts.db up (kit.db.backup_database), applies each file not yet applied in order, one transaction
               each: a record under `from` moves to `to` (a newer record already under `to` wins and the old one is
               dropped), or is dropped; the file's sha256 is kept. Re-runnable: an applied file is skipped. A file applied
               before whose bytes changed (12.15: a released migration is never edited) is refused. On any failure the
               backup is put back and the refusal names it.
  ensure       the per-verb backstop: nothing to do when every file is applied; else migrate; a failure refuses the verb
               (flow_facts_not_migrated), so nothing runs on records that were not brought forward.

    FILE = "facts.db"
    path_beside(flow_db) -> Path
    record(path, key, value, by, at, basis, kind="fact", entity=None, market=None, by_kind="person") -> entry
    current(path) -> [entry]                        get(path, key, entity=None, market=None) -> entry | None
    asked(flow_db, keys, by_kind="person", shapes=None) -> asks.Checked (a runner.Step)
    problems(shape, value, where="$") -> [why]       check_shape(shape, where="$") -> None (ValueError)
    read_migration(file) -> [{from, to, why}]       migration_files(pack_root, folder="migrations") -> [(seq, file)]
    pending(path, pack_root, folder="migrations") -> [seq]
    migrate(path, pack_root, now, folder="migrations") -> {applied, moved, dropped, backup}
    ensure(path, pack_root, now, folder="migrations") -> {applied, ...} | None

Refusals: flow_facts_bad (a record not in the entry's shape), flow_facts_migration_bad (a file that does not read as
migration/1, with file and line), flow_facts_migration_changed (an applied file whose bytes changed),
flow_facts_migration_gap (two files with one number), flow_facts_not_migrated (ensure: migrate failed, backup restored).
Test: tests/test_flow_facts.py.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Mapping

from kit import db
from kit.db import transaction

from .executor import Outcome
from .refusal import Refused
from .runner import Answer, Call, Step

FILE = "facts.db"
CONTRACT = "client.facts/1"
VERSION = 1
KEY = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?$")
MIGRATION = re.compile(r"^([0-9]{4})-[a-z0-9][a-z0-9-]*\.yaml$")
NONE = ""                       # entity / market absent: stored as "" so the triple is a key; given back as absent

SPEC = db.SchemaSpec(
    tables={
        "fact_records": {
            "columns": {"id": "INTEGER", "key": "TEXT", "entity": "TEXT", "market": "TEXT", "kind": "TEXT",
                        "value": "TEXT", "by_kind": "TEXT", "by_name": "TEXT", "confirmed_at": "TEXT", "basis": "TEXT",
                        "action": "TEXT", "migration": "INTEGER", "at": "TEXT"},
            "pk": ("id",),
            "not_null": ("key", "entity", "market", "kind", "action", "at"),
            "doc": "a confirmation (confirm), a record a migration moved here (moved) or took away (drop); append-only",
        },
        "fact_migrations": {
            "columns": {"seq": "INTEGER", "file": "TEXT", "sha256": "TEXT", "at": "TEXT"},
            "pk": ("seq",),
            "not_null": ("file", "sha256", "at"),
            "doc": "a migration file applied: its number, name, sha256 and when",
        },
    },
    human_tables=("fact_records",),
    version=VERSION,
    append_only={"fact_records": ("UPDATE", "DELETE")},
)


def path_beside(flow_db: str | Path) -> Path:
    """facts.db in the same data folder as flow.db."""
    return Path(flow_db).parent / FILE


def _connect(path: str | Path, read_only: bool = False) -> sqlite3.Connection | None:
    path = Path(path)
    if read_only:
        if not path.is_file():
            return None
        return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, isolation_level=None)
    con.execute("PRAGMA busy_timeout = 10000")
    found = con.execute("PRAGMA user_version").fetchone()[0]
    if found > VERSION:
        con.close()
        raise Refused("flow_facts_bad", f"{path} is facts.db version {found}; this engine knows up to {VERSION}",
                      {"found": found})
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
    work = [db.table_sql(SPEC, t) for t in SPEC.tables if t not in have]
    work += [sql for name, sql in db.triggers(SPEC).items() if name not in have]
    if work or found != VERSION:
        with transaction(con):
            for sql in work:
                con.execute(sql)
            con.execute(f"PRAGMA user_version = {VERSION}")
    return con


_COLS = "key, entity, market, kind, value, by_kind, by_name, confirmed_at, basis"
_CURRENT = (f"SELECT {_COLS}, action FROM fact_records r WHERE id = (SELECT MAX(id) FROM fact_records x WHERE "
            "x.key=r.key AND x.entity=r.entity AND x.market=r.market)")


def _entry(row) -> dict:
    key, entity, market, kind, value, by_kind, by_name, at, basis = row[:9]
    e = {"key": key, "kind": kind, "value": json.loads(value),
         "confirmed_by": {"kind": by_kind, "name": by_name}, "confirmed_at": at, "basis": basis}
    if entity:
        e["entity"] = entity
    if market:
        e["market"] = market
    return e


def current(path: str | Path) -> list[dict]:
    """The current record of every (key, entity, market), by key."""
    con = _connect(path, read_only=True)
    if con is None:
        return []
    try:
        rows = con.execute(_CURRENT + " ORDER BY key, entity, market").fetchall()
    finally:
        con.close()
    return [_entry(r) for r in rows if r[9] != "drop"]


def get(path: str | Path, key: str, entity: str | None = None, market: str | None = None) -> dict | None:
    return next((e for e in current(path) if e["key"] == key and e.get("entity") == entity
                 and e.get("market") == market), None)


def _check(key, value, by, at, basis, kind, entity, market, by_kind) -> None:
    def bad(what: str) -> Refused:
        return Refused("flow_facts_bad", f"a record of {key!r}: {what}", {"key": key, "field": what.split()[0]})
    if not isinstance(key, str) or not KEY.match(key):
        raise bad("key is lower-case words joined by _ with at most one dot")
    if kind not in ("fact", "decision"):
        raise bad("kind is fact or decision")
    if kind == "decision" and (not entity or by_kind != "person"):
        raise bad("decision names its entity and is confirmed by a person")
    if by_kind not in ("person", "agent"):
        raise bad("by_kind is person or agent")
    for what, v in (("by", by), ("at", at), ("basis", basis)):
        if not isinstance(v, str) or not v.strip():
            raise bad(f"{what} is given")
    for what, v in (("entity", entity), ("market", market)):
        if v is not None and (not isinstance(v, str) or not v.strip() or any(c.isspace() for c in v)):
            raise bad(f"{what} is one word when given")
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        raise bad("value is JSON") from None


def record(path: str | Path, key: str, value: Any, by: str, at: str, basis: str, kind: str = "fact",
           entity: str | None = None, market: str | None = None, by_kind: str = "person") -> dict:
    """Record a confirmation; it is the key's current record from now on."""
    _check(key, value, by, at, basis, kind, entity, market, by_kind)
    con = _connect(path)
    try:
        with transaction(con):
            con.execute(f"INSERT INTO fact_records ({_COLS}, action, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirm', ?)",
                        (key, entity or NONE, market or NONE, kind, json.dumps(value, ensure_ascii=False, sort_keys=True),
                         by_kind, by.strip(), at, basis.strip(), at))
    finally:
        con.close()
    return get(path, key, entity, market)


# ---- a fact's declared shape: protocol 12.2's keywords (the pack's facts.yaml `shape`, protocol 12.15)

SHAPE_WORDS = frozenset({"type", "enum", "const", "pattern", "minLength", "maxLength", "minimum", "maximum",
                         "exclusiveMinimum", "required", "properties", "additionalProperties", "minProperties", "items",
                         "minItems", "maxItems", "anyOf", "allOf", "oneOf", "if", "then", "else", "$ref", "$defs"})
SHAPE_NOTES = frozenset({"$schema", "$id", "$comment", "title", "description", "format", "examples", "default"})
TYPES = ("object", "array", "string", "integer", "number", "boolean", "null")


_COUNTS = ("minLength", "maxLength", "minProperties", "minItems", "maxItems")
_BOUNDS = ("minimum", "maximum", "exclusiveMinimum")
_SHAPES = ("items", "additionalProperties", "if", "then", "else")
_LISTS = ("anyOf", "allOf", "oneOf")


def _shape_ok(node: object, root: Mapping, where: str) -> None:
    """ValueError naming the place when `node` is not a shape of protocol 12.2's keywords with values of their kind, a
    `pattern` does not compile, or a $ref does not resolve (told when the step is made, never at an
    answer)."""
    if isinstance(node, bool):
        return
    if not isinstance(node, Mapping):
        raise ValueError(f"{where}: a shape is a JSON Schema object, not {type(node).__name__}")
    for k, v in node.items():
        if not isinstance(k, str):
            raise ValueError(f"{where}: a keyword is a string, not {k!r}")
        if k in SHAPE_NOTES or k.startswith("x-"):
            continue
        if k not in SHAPE_WORDS:
            raise ValueError(f"{where}: {k!r} is not a keyword of protocol 12.2; this engine does not guess what it means")
        if k == "type":
            names = [v] if isinstance(v, str) else v
            if not isinstance(names, list) or not names or not all(isinstance(t, str) and t in TYPES for t in names):
                raise ValueError(f"{where}: type {v!r} is one of {', '.join(TYPES)}, or a list of them")
        elif k == "enum":
            if not isinstance(v, list) or not v:
                raise ValueError(f"{where}: enum is a list of values, not {v!r}")
        elif k == "required":
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v) or len(set(v)) != len(v):
                raise ValueError(f"{where}: required is a list of field names, each once, not {v!r}")
        elif k in _COUNTS:
            if type(v) is not int or v < 0:
                raise ValueError(f"{where}: {k} is a whole number 0 or more, not {v!r}")
        elif k in _BOUNDS:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"{where}: {k} is a number, not {v!r}")
        elif k == "pattern":
            if not isinstance(v, str):
                raise ValueError(f"{where}: pattern is a string, not {v!r}")
            try:
                re.compile(_ecma(v))
            except re.error as e:
                raise ValueError(f"{where}: pattern {v!r} does not compile: {e}") from None
        elif k == "$ref":
            defs = root.get("$defs", {})
            if not (isinstance(v, str) and v.startswith("#/$defs/") and isinstance(defs, Mapping) and v[8:] in defs):
                raise ValueError(f"{where}: $ref {v!r} is not one of the shape's own $defs")
        elif k == "$defs" or k == "properties":
            if not isinstance(v, Mapping):
                raise ValueError(f"{where}: {k} is an object of shapes")
            for name, sub in v.items():
                _shape_ok(sub, root, f"{where}.{k}.{name}")
        elif k in _LISTS:
            if not isinstance(v, list) or not v:
                raise ValueError(f"{where}: {k} is a list of shapes")
            for i, sub in enumerate(v):
                _shape_ok(sub, root, f"{where}.{k}[{i}]")
        elif k in _SHAPES:
            _shape_ok(v, root, f"{where}.{k}")


def _refs_here(node: object) -> Iterable[str]:
    """The $defs names `node` refers to for the same value (not for a field or an item of it)."""
    if not isinstance(node, Mapping):
        return
    if "$ref" in node:
        yield node["$ref"][8:]
    for k in _LISTS:
        for sub in node.get(k, ()):
            yield from _refs_here(sub)
    for k in ("if", "then", "else"):
        if k in node:
            yield from _refs_here(node[k])


def check_shape(shape: object, where: str = "$") -> None:
    """ValueError naming the place when `shape` is not one `problems` reads: protocol 12.2's keywords with values of their
    kind, each `pattern` compiles, each $ref is one of its own $defs, and no $ref comes back to itself for the same value
    (that would never end)."""
    _shape_ok(shape, shape if isinstance(shape, Mapping) else {}, where)
    if not isinstance(shape, Mapping):
        return
    defs = shape.get("$defs", {})
    for start in [None, *defs]:
        seen, todo = set(), [(name, [name]) for name in _refs_here(shape if start is None else defs[start])]
        while todo:
            name, path = todo.pop()
            if name == start:
                raise ValueError(f"{where}: $ref {' -> '.join(['#/$defs/' + start] + ['#/$defs/' + n for n in path])} "
                                 "comes back to itself for the same value")
            if name in seen:
                continue
            seen.add(name)
            todo += [(n, path + [n]) for n in _refs_here(defs[name])]


def _is(value: object, t: str) -> bool:
    """A JSON value's type; `integer` is a whole number written without a fraction, as the engine reads whole numbers
    (`type(v) is int`), so 100.0 and true are not integers."""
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
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if t == "integer":
        return isinstance(value, int)
    return t == "number"


def _same(a: object, b: object) -> bool:
    """JSON equality: a boolean is never a number, numbers by value, lists in order, objects key by key."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def _ecma(pattern: str) -> str:
    """`pattern` for Python's re with ECMA-262's `$`: every `$` outside a character class ends the text (Python's `$` also
    matches before a final newline, so `^[A-Z]{2}$` would take "US\\n"); an escaped `\\$` stays a dollar sign. The rest
    reads as Python's re does."""
    out, i, in_class = [], 0, False
    while i < len(pattern):
        c = pattern[i]
        if c == "\\":
            out.append(pattern[i:i + 2])
            i += 2
            continue
        if in_class:
            if c == "]" and not (out and out[-1] in ("[", "[^")):
                in_class = False
            out.append(c)
        elif c == "[":
            in_class = True
            if pattern.startswith("[^", i):
                out.append("[^")
                i += 2
                continue
            out.append("[")
        else:
            out.append(r"\Z" if c == "$" else c)
        i += 1
    return "".join(out)


def _show(value: object) -> str:
    """`value`, as JSON when it is JSON-native (as every value `main` passes is today); else `str(value)` (a datetime, bytes
    or set, say: shape-valid but not JSON), so a reason is shown, not a crash. Either
    way, at most 40 characters."""
    try:
        shown = json.dumps(value, ensure_ascii=False)
    except TypeError:
        shown = str(value)
    return shown[:40]


def _walk(node: object, value: object, root: Mapping, where: str, out: list[str], bare: bool = False) -> None:
    """Why `value` does not fit `node`, into `out`; `bare`: each reason without the value (`$.k: not in the form ...`),
    as a card shows it."""
    def shown() -> str:
        return "" if bare else f"{_show(value)} is "

    if node is True:
        return
    if node is False:
        out.append(f"{where}: no value is allowed here")
        return
    if "$ref" in node:
        _walk(root["$defs"][node["$ref"][8:]], value, root, where, out, bare)
    if "type" in node:
        types = [node["type"]] if isinstance(node["type"], str) else node["type"]
        if not any(_is(value, t) for t in types):
            out.append(f"{where}: {shown()}not {' or '.join(types)}")
            return
    if "enum" in node and not any(_same(value, e) for e in node["enum"]):
        out.append(f"{where}: {shown()}not one of {', '.join(_show(e) for e in node['enum'])}")
    if "const" in node and not _same(value, node["const"]):
        out.append(f"{where}: {shown()}not {_show(node['const'])}")
    if isinstance(value, str):
        if "pattern" in node and not re.search(_ecma(node["pattern"]), value):
            out.append(f"{where}: {shown()}not in the form {node['pattern']}")
        if len(value) < node.get("minLength", 0):
            out.append(f"{where}: shorter than {node['minLength']}")
        if "maxLength" in node and len(value) > node["maxLength"]:
            out.append(f"{where}: longer than {node['maxLength']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in node and value < node["minimum"]:
            out.append(f"{where}: {'' if bare else f'{value} is '}below {node['minimum']}")
        if "exclusiveMinimum" in node and value <= node["exclusiveMinimum"]:
            out.append(f"{where}: {'' if bare else f'{value} is '}not above {node['exclusiveMinimum']}")
        if "maximum" in node and value > node["maximum"]:
            out.append(f"{where}: {'' if bare else f'{value} is '}above {node['maximum']}")
    if isinstance(value, dict):
        props = node.get("properties", {})
        out += [f"{where}.{k}: missing" for k in node.get("required", ()) if k not in value]
        if len(value) < node.get("minProperties", 0):
            out.append(f"{where}: fewer than {node['minProperties']} fields")
        for k, v in value.items():
            if k in props:
                _walk(props[k], v, root, f"{where}.{k}", out, bare)
            elif "additionalProperties" in node:
                _walk(node["additionalProperties"], v, root, f"{where}.{k}", out, bare)
    if isinstance(value, list):
        if len(value) < node.get("minItems", 0):
            out.append(f"{where}: fewer than {node['minItems']} items")
        if "maxItems" in node and len(value) > node["maxItems"]:
            out.append(f"{where}: more than {node['maxItems']} items")
        if "items" in node:
            for i, v in enumerate(value):
                _walk(node["items"], v, root, f"{where}[{i}]", out, bare)
    for sub in node.get("allOf", ()):
        _walk(sub, value, root, where, out, bare)
    if "anyOf" in node and not any(not _problems(s, value, where, root) for s in node["anyOf"]):
        out.append(f"{where}: {'' if bare else _show(value) + ' '}fits none of the shapes it may take")
    if "oneOf" in node and sum(not _problems(s, value, where, root) for s in node["oneOf"]) != 1:
        out.append(f"{where}: {'' if bare else _show(value) + ' '}does not fit exactly one of the shapes it may take")
    if "if" in node:
        branch = node.get("then") if not _problems(node["if"], value, where, root) else node.get("else")
        if branch is not None:
            _walk(branch, value, root, where, out, bare)


def _problems(node: object, value: object, where: str, root: Mapping, bare: bool = False) -> list[str]:
    out: list[str] = []
    _walk(node, value, root, where, out, bare)
    return out


def problems(shape: Mapping, value: object, where: str = "$", bare: bool = False) -> list[str]:
    """Why `value` does not fit `shape` (protocol 12.2's keywords), each naming its place; [] when it fits. `bare`: each
    without the value it found (`$.k: not in the form ^a`, not `$.k: "b" is not in the form ^a`), for a card, where a
    person's words are not shown again. A shape `check_shape` refuses is a ValueError
    here too, never a guess."""
    check_shape(shape, where)
    return _problems(shape, value, where, shape, bare)


def asked(flow_db: str | Path, keys: Iterable[str], by_kind: str = "person",
          shapes: Mapping[str, Mapping] | None = None) -> Step:
    """The Step of a userTask that asks the facts `keys`: never asked again when all are recorded (DONE with their values);
    else waits for a person's answer (asks.answer) and records each asked key it carries. `shapes` is {key: JSON Schema}
    of the keys whose value shape the pack declared (its facts.yaml `shape`); an answer that misses an asked key without a
    record, or gives a value outside its shape, is refused and the ask keeps waiting. Its `answer`
    is the shape of all the keys; its `asking()` that of the keys with no record yet, which a card asks."""
    from . import asks                                   # asks imports runner; kept local so either loads alone
    keys = list(dict.fromkeys(keys))
    if not keys or any(not KEY.match(k) for k in keys):
        raise ValueError(f"asked: the keys a step asks, each a client.facts/1 key, not {keys!r}")
    shapes = dict(shapes or {})
    for k, shape in shapes.items():
        if k not in keys:
            raise ValueError(f"asked: a shape for {k!r}, which this step does not ask ({', '.join(keys)})")
        check_shape(shape, k)
    path = path_beside(flow_db)

    def why_not(data: Mapping, have: Mapping[str, dict | None], bare: bool = False) -> str | None:
        """Why an answer is not taken: an asked key without a record it does not give, a value outside its shape
        (`bare`: without the value, facts.problems)."""
        if not isinstance(data, Mapping):
            return "an answer is a JSON object of the asked keys"
        missing = [k for k in keys if have[k] is None and k not in data]
        found = [f"it does not give {', '.join(missing)}"] if missing else []
        for k in keys:
            if k in data and k in shapes:
                found += _problems(shapes[k], data[k], k, shapes[k], bare)
        return "; ".join(found) or None

    def check(ask: Mapping, data: Mapping) -> str | None:
        return why_not(data, {k: get(path, k) for k in keys})

    def bare(ask: Mapping, data: Mapping) -> str | None:
        return why_not(data, {k: get(path, k) for k in keys}, bare=True)

    def run(call: Call) -> Answer:
        have = {k: get(path, k) for k in keys}
        if all(v is not None for v in have.values()):
            return Answer(Outcome.DONE, data={k: v["value"] for k, v in have.items()}, detail="recorded before: not asked")
        got = asks.answered(flow_db, call.run, call.step)
        if got is None:
            return Answer(Outcome.WAITING)
        data = got["data"]
        why = why_not(data, have)
        if why:                                          # recorded without the check: not taken, the ask stays open
            return Answer(Outcome.WAITING, code="flow_answer_refused",
                          detail=f"the answer #{got['code']} to {call.step} is not taken: {why}; the ask stays open")
        basis = f"{call.run.flow}/{call.run.obj}/{call.run.day} {call.step} answer #{got['code']}"
        out = {}
        for k in keys:
            if have[k] is not None and k not in data:
                out[k] = have[k]["value"]
                continue
            record(path, k, data[k], got["by"], got["at"], basis, by_kind=by_kind)
            out[k] = data[k]
        return Answer(Outcome.DONE, data=out)
    def asking() -> dict:
        """The answer's shape of the keys with no record now: what a card asks."""
        left = [k for k in keys if get(path, k) is None]
        return {"type": "object", "properties": {k: shapes.get(k, {}) for k in left}, "required": left}
    answer = {"type": "object", "properties": {k: shapes.get(k, {}) for k in keys}, "required": keys}
    return asks.Checked(run, check=check, answer=answer, asking=asking, bare=bare)   # sent as a card when its shape makes one


# ---- migrations: a strict reader of migration/1 (protocol schemas/migration-1.schema.json)

_FLOW_ITEM = re.compile(r"^- *\{(.*)\} *$")
_BLOCK_ITEM = re.compile(r"^- +([a-z]+): *(.*)$")
_FIELD = re.compile(r"^([a-z]+): *(.*)$")


def _scalar(raw: str, where: str) -> str | None:
    raw = raw.strip()
    if raw in ("null", "~", "Null", "NULL"):
        return None
    if len(raw) >= 2 and raw[0] == raw[-1] == "'":
        return raw[1:-1].replace("''", "'")
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        try:
            return json.loads(raw)
        except ValueError:
            raise _bad(where, f"a double-quoted value that does not read: {raw}") from None
    if not raw or raw[0] in "[{&*!|>%@`'\"" or ": " in raw or " #" in raw or raw.endswith(":"):
        raise _bad(where, f"a value this reader does not take: {raw!r} (quote it)")
    return raw


def _bad(where: str, why: str) -> Refused:
    return Refused("flow_facts_migration_bad", f"{where}: {why}", {"where": where})


def _split_flow(body: str, where: str) -> list[str]:
    parts, cur, quote = [], "", None
    for ch in body:
        if quote:
            cur += ch
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote, cur = ch, cur + ch
        elif ch == ",":
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    if quote:
        raise _bad(where, "a quote is not closed")
    return parts + [cur]


def read_migration(file: str | Path) -> list[dict]:
    """The changes of one migration/1 file, each {from, to, why}; refused (with file and line) when it is not that shape."""
    file = Path(file)
    lines = file.read_text(encoding="utf-8").splitlines()
    changes: list[dict] = []
    seen_top = False
    item: dict | None = None
    for n, line in enumerate(lines, 1):
        where = f"{file.name}:{n}"
        text = line.split(" #")[0].rstrip() if not line.lstrip().startswith("#") else ""
        if "\t" in line:
            raise _bad(where, "a tab")
        if not text.strip() or text.strip() == "---":
            continue
        indent = len(text) - len(text.lstrip())
        body = text.strip()
        if indent == 0:
            if body != "changes:" or seen_top:
                raise _bad(where, f"the file holds one key, changes, not {body!r}")
            seen_top = True
            continue
        if not seen_top:
            raise _bad(where, "changes: comes first")
        m = _FLOW_ITEM.match(body)
        if m:
            item = None
            fields = {}
            for part in _split_flow(m.group(1), where):
                f = _FIELD.match(part.strip())
                if not f:
                    raise _bad(where, f"not a key: value pair: {part.strip()!r}")
                fields[f.group(1)] = _scalar(f.group(2), where)
            changes.append(fields)
            continue
        m = _BLOCK_ITEM.match(body)
        if m:
            item = {m.group(1): _scalar(m.group(2), where)}
            changes.append(item)
            continue
        f = _FIELD.match(body)
        if f and item is not None and not body.startswith("-"):
            if f.group(1) in item:
                raise _bad(where, f"{f.group(1)} given twice")
            item[f.group(1)] = _scalar(f.group(2), where)
            continue
        raise _bad(where, f"not a line of migration/1: {body!r}")
    if not changes:
        raise _bad(file.name, "changes holds at least one change")
    for i, c in enumerate(changes, 1):
        where = f"{file.name} change {i}"
        if set(c) != {"from", "to", "why"}:
            raise _bad(where, f"a change has from, to and why, nothing else (it has {', '.join(sorted(c)) or 'none'})")
        if not c["from"] or not c["why"] or c["to"] == "":
            raise _bad(where, "from and why are given; to is a key or null")
    return changes


def migration_files(pack_root: str | Path, folder: str = "migrations") -> list[tuple[int, Path]]:
    d = Path(pack_root) / folder
    found = sorted((int(m.group(1)), p) for p in d.glob("*.yaml") if (m := MIGRATION.match(p.name))) if d.is_dir() else []
    seqs = [s for s, _ in found]
    dup = sorted({s for s in seqs if seqs.count(s) > 1})
    if dup:
        raise Refused("flow_facts_migration_gap", f"two migration files have the number {dup[0]:04d}", {"seq": dup[0]})
    return found


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _applied(con: sqlite3.Connection | None) -> dict[int, tuple[str, str]]:
    if con is None:
        return {}
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "fact_migrations" not in have:
        return {}
    return {s: (f, h) for s, f, h in con.execute("SELECT seq, file, sha256 FROM fact_migrations")}


def pending(path: str | Path, pack_root: str | Path, folder: str = "migrations") -> list[int]:
    """The numbers of the files not applied yet; refused when an applied one's bytes changed."""
    files = migration_files(pack_root, folder)
    con = _connect(path, read_only=True)
    try:
        done = _applied(con)
    finally:
        if con is not None:
            con.close()
    for seq, p in files:
        if seq in done and done[seq][1] != _sha(p):
            raise Refused("flow_facts_migration_changed", f"{p.name} was applied as {done[seq][0]} and its bytes changed "
                          "since: a released migration is never edited (protocol 12.15), add a new one",
                          {"seq": seq, "file": p.name})
    return [seq for seq, _ in files if seq not in done]


def _apply(con: sqlite3.Connection, seq: int, changes: list[dict], now: str) -> tuple[int, int]:
    moved = dropped = 0
    for c in changes:
        if c["to"] == c["from"]:                                     # the wording changed, not the meaning
            continue
        cur = [r for r in con.execute(_CURRENT).fetchall() if r[9] != "drop"]   # again: an earlier change may have moved
        for r in [r for r in cur if r[0] == c["from"]]:
            key, entity, market = r[0], r[1], r[2]
            con.execute(f"INSERT INTO fact_records ({_COLS}, action, migration, at) VALUES "
                        "(?, ?, ?, ?, ?, ?, ?, ?, ?, 'drop', ?, ?)", (*r[:9], seq, now))
            dropped += c["to"] is None
            if c["to"] is None:
                continue
            there = con.execute("SELECT confirmed_at, action FROM fact_records WHERE id = (SELECT MAX(id) FROM "
                                "fact_records WHERE key=? AND entity=? AND market=?)", (c["to"], entity, market)).fetchone()
            if there and there[1] != "drop" and there[0] >= r[7]:     # a newer word under the new key wins
                continue
            con.execute(f"INSERT INTO fact_records ({_COLS}, action, migration, at) VALUES "
                        "(?, ?, ?, ?, ?, ?, ?, ?, ?, 'moved', ?, ?)", (c["to"], *r[1:9], seq, now))
            moved += 1
    return moved, dropped


def migrate(path: str | Path, pack_root: str | Path, now: str, folder: str = "migrations") -> dict:
    """Apply the files not applied yet, in order, after a backup; on any failure put the backup back and refuse."""
    todo = pending(path, pack_root, folder)
    files = dict(migration_files(pack_root, folder))
    if not todo:
        return {"applied": [], "moved": 0, "dropped": 0, "backup": None}
    read = {seq: read_migration(files[seq]) for seq in todo}          # every file reads before anything changes
    path = Path(path)
    con = _connect(path)
    con.close()
    backup = db.backup_database(path)
    moved = dropped = 0
    try:
        con = _connect(path)
        try:
            for seq in todo:
                with transaction(con):
                    m, d = _apply(con, seq, read[seq], now)
                    con.execute("INSERT INTO fact_migrations (seq, file, sha256, at) VALUES (?, ?, ?, ?)",
                                (seq, files[seq].name, _sha(files[seq]), now))
                moved, dropped = moved + m, dropped + d
        finally:
            con.close()
    except BaseException as e:
        _restore(path, backup)
        if isinstance(e, Refused):
            raise
        raise Refused("flow_facts_not_migrated", f"migrating facts.db failed ({type(e).__name__}: {e}); the backup "
                      f"{backup.name if backup else '(none)'} was put back",
                      {"backup": str(backup), "cause": type(e).__name__}) from e
    return {"applied": todo, "moved": moved, "dropped": dropped, "backup": str(backup) if backup else None}


def _restore(path: Path, backup: Path | None) -> None:
    for tail in ("-wal", "-shm"):
        Path(f"{path}{tail}").unlink(missing_ok=True)
    if backup is not None:
        tmp = path.with_name(f".{path.name}.restore")
        shutil.copyfile(backup, tmp)
        tmp.replace(path)


def ensure(path: str | Path, pack_root: str | Path, now: str, folder: str = "migrations") -> dict | None:
    """Before a verb: None when every migration file is applied; else migrate, and refuse the verb when that fails."""
    try:
        if not pending(path, pack_root, folder):
            return None
        return migrate(path, pack_root, now, folder)
    except Refused as e:
        raise Refused("flow_facts_not_migrated", f"facts.db is not brought forward to this release: {e.text}",
                      {**e.params, "cause": e.code}) from e

