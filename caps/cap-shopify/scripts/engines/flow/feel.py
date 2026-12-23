"""The FEEL the executor reads (agent-flow/engine#2): literals, field paths, unary tests, simple conditions, durations.

FEEL is DMN 1.4's expression language (formal-21-12-04, chapter 10), and the one tools/portability_check.py accepts for a
sequence flow's condition. The executor reads the same small part the portability walk reads, and refuses the rest when a
pack is loaded (`Unsupported`, naming the text), so a model never runs on a guess:

  literal     "text" (JSON escapes), a number (-?digits[.digits]), true, false, null
  path        a field of the run's data, `name` or `a.b.c` (letters, digits, `_`; a FEEL word is not a name)
  unary test  a decision table's input entry (10.3.2.9): `-` (any), a comma list of literals, `< <= > >=` a literal,
              a range `[a..b]` / `(a..b)` / `]a..b[` mixes, and `not( ... )` of those
  condition   a sequence flow's or a conditional wait's expression: `path op literal` (op `= != < <= > >=`), a lone path,
              `true`/`false`, joined by `and` / `or` (and binds first), in parentheses, `not( ... )`
  duration    a timer's `timeDuration`: an ISO 8601 duration of weeks, days, hours, minutes, seconds (`P2D`, `PT90M`,
              `P1DT6H`), bare, quoted, or as `duration("...")`; or a path whose value in the run's data is one
  moment      a timer's `timeDate`: an ISO 8601 date and time with its zone (`2026-12-09T10:00:00Z`, `...+08:00`), bare,
              quoted, or as `date and time("...")`; or a path whose value in the run's data is one. A time without a
              zone is refused (the host's clock would decide it); a date alone is not a moment

Semantics are FEEL's ternary logic (10.3.2.5, 10.3.2.12): `=` / `!=` compare null as a value (null = null is true) and two
values of different types as null; `<` and friends need two numbers or two strings, else null; `and` is false if either side is false, true if both
are true, else null; `or` the mirror; `not(null)` is null. A condition is taken only when it is true (BPMN 13.2.1: a flow is
taken when its condition evaluates to true), so null and false both leave the flow. Years and months are calendar lengths, not
fixed ones, so a duration with Y or M (before T) is refused.

    literal(text) -> value; Unsupported
    unary(text) -> predicate(value) -> bool; Unsupported
    condition(text) -> Condition (.names, .test(data) -> True | False | None); Unsupported
    duration(text) -> Duration (.fixed: timedelta | None, .path: str | None); Unsupported
    moment(text) -> Moment (.fixed: datetime | None, .path: str | None, .value(data) -> an aware datetime); Unsupported
    read(kind, text, language="") -> the one entry the BPMN and DMN readers use: `kind` one of KINDS (condition, unary,
                literal, duration, moment), `language` the expression language the file names for it (an empty one or
                FEEL's URIs: FEEL; anything else is refused, never read as FEEL); Unsupported
    lookup(data, path) -> the value, None when any part is missing
    put(data, path, value) -> data with the value set at the path (objects made on the way)

Test: tests/test_flow_runner.py (the FEEL cases).
"""

from __future__ import annotations

import dataclasses
import json
import re
from datetime import datetime, timedelta
from typing import Any, Callable, Mapping

FEEL_LANGS = frozenset({"", "https://www.omg.org/spec/DMN/20211108/FEEL/", "http://www.omg.org/spec/FEEL/20140401"})
WORDS = frozenset({"true", "false", "null", "and", "or", "not", "in", "between", "instance", "of", "if", "then", "else",
                   "for", "some", "every", "satisfies", "function", "return"})
PATH = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")
STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
ISO = re.compile(r"^P(?:([0-9]+)W)?(?:([0-9]+)D)?(?:T(?:([0-9]+)H)?(?:([0-9]+)M)?(?:([0-9]+)S)?)?$")
TOKEN = re.compile(r'\s*(?:(?P<str>"(?:[^"\\]|\\.)*")|(?P<num>-?[0-9]+(?:\.[0-9]+)?(?![A-Za-z_]))|(?P<op><=|>=|!=|=|<|>)|'
                   r'(?P<par>[()])|(?P<name>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*))')


class Unsupported(ValueError):
    """FEEL the executor does not read; the text says which."""


def number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def literal(text: str) -> Any:
    t = text.strip()
    if STRING.fullmatch(t):
        return json.loads(t)
    if NUMBER.fullmatch(t):
        return float(t) if "." in t else int(t)
    if t in ("true", "false"):
        return t == "true"
    if t == "null":
        return None
    raise Unsupported(f"not a FEEL literal the executor reads: {t!r}")


def lookup(data: Mapping[str, Any], path: str) -> Any:
    cur: Any = data
    for part in path.split("."):
        if not isinstance(cur, Mapping) or part not in cur:
            return None
        cur = cur[part]
    return cur


def put(data: dict, path: str, value: Any) -> dict:
    if not PATH.match(path) or any(p in WORDS for p in path.split(".")):
        raise ValueError(f"a data field is a path (name or a.b.c), not {path!r}")
    parts = path.split(".")
    cur = data
    for part in parts[:-1]:
        if not isinstance(cur.get(part), dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = value
    return data


def _equal(a: object, b: object) -> bool | None:
    """FEEL `=`: numbers by value; null equals only null; two other values of different types are not comparable (null)."""
    if number(a) and number(b):
        return a == b
    if a is None or b is None:
        return a is b
    return a == b if type(a) is type(b) else None


def _order(op: str, a: object, b: object) -> bool | None:
    if not ((number(a) and number(b)) or (isinstance(a, str) and isinstance(b, str))):
        return None
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]       # type: ignore[operator]


def compare(op: str, a: object, b: object) -> bool | None:
    if op == "=":
        return _equal(a, b)
    if op == "!=":
        same = _equal(a, b)
        return None if same is None else not same
    return _order(op, a, b)


# ---- unary tests (decision table input entries) -----------------------------------------------------------------------------

def _split(text: str) -> list[str]:
    parts, depth, quote, cur, prev = [], 0, False, "", ""
    for ch in text:
        if ch == '"' and prev != "\\":
            quote = not quote
        elif not quote and ch in "([":
            depth += 1
        elif not quote and ch in ")]":
            depth -= 1
        if ch == "," and not quote and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
        prev = ch
    parts.append(cur)
    return [p.strip() for p in parts]


def unary(text: str) -> Callable[[Any], bool]:
    t = text.strip()
    if t == "-":
        return lambda v: True
    m = re.fullmatch(r"not\((.*)\)", t, re.S)
    if m:
        inner = unary(m.group(1))
        return lambda v: not inner(v)
    tests: list[Callable[[Any], bool]] = []
    for part in _split(t):
        cmp = re.fullmatch(r"(<=|>=|<|>)\s*(.+)", part, re.S)
        rng = re.fullmatch(r"([\[\]()])\s*(.+?)\s*\.\.\s*(.+?)\s*([\[\]()])", part, re.S)
        if cmp:
            op, edge = cmp.group(1), literal(cmp.group(2))
            tests.append(lambda v, op=op, e=edge: _order(op, v, e) is True)
        elif rng:
            lo, hi = literal(rng.group(2)), literal(rng.group(3))
            lo_op = ">=" if rng.group(1) == "[" else ">"
            hi_op = "<=" if rng.group(4) == "]" else "<"
            tests.append(lambda v, lo=lo, hi=hi, a=lo_op, b=hi_op: _order(a, v, lo) is True and _order(b, v, hi) is True)
        elif part:
            value = literal(part)
            tests.append(lambda v, x=value: _equal(v, x) is True)
        else:
            raise Unsupported(f"an empty test in {t!r}")
    return lambda v: any(f(v) for f in tests)


# ---- conditions --------------------------------------------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class Condition:
    text: str
    names: tuple[str, ...]
    _eval: Callable[[Mapping[str, Any]], Any]

    def test(self, data: Mapping[str, Any]) -> bool | None:
        """True, False, or None (null): FEEL's ternary result of the condition over `data`."""
        out = self._eval(data)
        return out if isinstance(out, bool) or out is None else None


def _tokens(text: str) -> list[tuple[str, str]]:
    out, i = [], 0
    while i < len(text):
        if text[i:].strip() == "":
            break
        m = TOKEN.match(text, i)
        if not m or m.end() == i:
            raise Unsupported(f"not a condition the executor reads at {text[i:].strip()[:20]!r} in {text.strip()!r}")
        kind = m.lastgroup or ""
        out.append((kind, m.group(kind)))
        i = m.end()
    return out


def _and(a: Any, b: Any) -> bool | None:
    if a is False or b is False:
        return False
    return True if a is True and b is True else None


def _or(a: Any, b: Any) -> bool | None:
    if a is True or b is True:
        return True
    return False if a is False and b is False else None


def condition(text: str) -> Condition:
    toks = _tokens(text or "")
    if not toks:
        raise Unsupported("an empty condition")
    pos = [0]
    names: list[str] = []

    def peek() -> tuple[str, str] | None:
        return toks[pos[0]] if pos[0] < len(toks) else None

    def take() -> tuple[str, str]:
        t = peek()
        if t is None:
            raise Unsupported(f"the condition ends too soon: {text.strip()!r}")
        pos[0] += 1
        return t

    def operand() -> Callable[[Mapping[str, Any]], Any]:
        kind, val = take()
        if kind in ("str", "num"):
            v = literal(val)
            return lambda d: v
        if kind == "name" and val in ("true", "false", "null"):
            v = literal(val)
            return lambda d: v
        if kind == "name" and val not in WORDS and not any(p in WORDS for p in val.split(".")):
            names.append(val)
            return lambda d: lookup(d, val)
        raise Unsupported(f"not an operand the executor reads: {val!r} in {text.strip()!r}")

    def atom() -> Callable[[Mapping[str, Any]], Any]:
        t = peek()
        if t == ("name", "not") and pos[0] + 1 < len(toks) and toks[pos[0] + 1] == ("par", "("):
            pos[0] += 2
            inner = disj()
            if take() != ("par", ")"):
                raise Unsupported(f"not( without its ) in {text.strip()!r}")
            return lambda d: (None if (r := inner(d)) is None or not isinstance(r, bool) else not r)
        if t == ("par", "("):
            pos[0] += 1
            inner = disj()
            if take() != ("par", ")"):
                raise Unsupported(f"( without its ) in {text.strip()!r}")
            return inner
        left = operand()
        t = peek()
        if t is not None and t[0] == "op":
            op = take()[1]
            right = operand()
            return lambda d: compare(op, left(d), right(d))
        return left

    def conj() -> Callable[[Mapping[str, Any]], Any]:
        f = atom()
        while peek() == ("name", "and"):
            pos[0] += 1
            g = atom()
            f = (lambda a, b: lambda d: _and(a(d), b(d)))(f, g)
        return f

    def disj() -> Callable[[Mapping[str, Any]], Any]:
        f = conj()
        while peek() == ("name", "or"):
            pos[0] += 1
            g = conj()
            f = (lambda a, b: lambda d: _or(a(d), b(d)))(f, g)
        return f

    fn = disj()
    if peek() is not None:
        raise Unsupported(f"not a condition the executor reads: {text.strip()!r} (stops at {peek()[1]!r})")
    return Condition(text.strip(), tuple(dict.fromkeys(names)), fn)


# ---- timer durations ---------------------------------------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class Duration:
    text: str
    fixed: timedelta | None = None
    path: str | None = None

    def value(self, data: Mapping[str, Any]) -> timedelta:
        """The length: the fixed one, or the run data's ISO duration at `path` (ValueError when it is not one)."""
        if self.fixed is not None:
            return self.fixed
        found = lookup(data, self.path or "")
        if not isinstance(found, str):
            raise ValueError(f"{self.path} is {json.dumps(found)} in the run's data, not an ISO 8601 duration")
        return iso_duration(found)


def iso_duration(text: str) -> timedelta:
    m = ISO.fullmatch(text.strip())
    if not m or text.strip() in ("P", "PT") or text.strip().endswith("T"):
        raise ValueError(f"not an ISO 8601 duration of weeks, days, hours, minutes, seconds: {text!r}")
    w, d, h, mi, s = (int(g) if g else 0 for g in m.groups())
    return timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)


@dataclasses.dataclass(frozen=True)
class Moment:
    text: str
    fixed: datetime | None = None
    path: str | None = None

    def value(self, data: Mapping[str, Any]) -> datetime:
        """The moment: the fixed one, or the run data's ISO date and time with zone at `path` (ValueError otherwise)."""
        if self.fixed is not None:
            return self.fixed
        found = lookup(data, self.path or "")
        if not isinstance(found, str):
            raise ValueError(f"{self.path} is {json.dumps(found)} in the run's data, not an ISO 8601 date and time")
        return iso_moment(found)


MOMENT = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?(?:Z|[+-][0-9]{2}:[0-9]{2})?$")


def iso_moment(text: str) -> datetime:
    t = text.strip()
    if not MOMENT.fullmatch(t):
        raise ValueError(f"not an ISO 8601 date and time: {text!r}")
    got = datetime.fromisoformat(t[:-1] + "+00:00" if t.endswith("Z") else t)
    if got.tzinfo is None:
        raise ValueError(f"{text!r} has no zone: a timer's date names its offset (Z or +hh:mm)")
    return got


def moment(text: str) -> Moment:
    t = (text or "").strip()
    m = re.fullmatch(r'date and time\(\s*("(?:[^"\\]|\\.)*")\s*\)', t)
    raw = json.loads(m.group(1)) if m else json.loads(t) if STRING.fullmatch(t) else t
    if ISO.fullmatch(raw):
        raise Unsupported(f"{t!r} is a duration, not a date: a timer's duration is its timeDuration")
    if raw[:1].isdigit():
        try:
            return Moment(t, fixed=iso_moment(raw))
        except ValueError as e:
            raise Unsupported(str(e)) from None
    if m is None and PATH.match(raw) and not any(p in WORDS for p in raw.split(".")):
        return Moment(t, path=raw)
    raise Unsupported(f"not a timer date the executor reads: {t!r}")


def duration(text: str) -> Duration:
    t = (text or "").strip()
    m = re.fullmatch(r'duration\(\s*("(?:[^"\\]|\\.)*")\s*\)', t)
    raw = json.loads(m.group(1)) if m else json.loads(t) if STRING.fullmatch(t) else t
    if raw.startswith("P"):
        try:
            return Duration(t, fixed=iso_duration(raw))
        except ValueError as e:
            raise Unsupported(str(e)) from None
    if m is None and PATH.match(raw) and not any(p in WORDS for p in raw.split(".")):
        return Duration(t, path=raw)
    raise Unsupported(f"not a timer duration the executor reads: {t!r}")


KINDS = ("condition", "unary", "literal", "duration", "moment")


def read(kind: str, text: str, language: str = "") -> Any:
    """Every expression a pack's model holds, read here: FEEL only, by its kind (KINDS). A language the file names that is
    not FEEL is refused (Unsupported), so a model never runs an expression of another language as if it were FEEL; there
    is no `eval` of any language."""
    if kind not in KINDS:
        raise ValueError(f"an expression kind is one of {', '.join(KINDS)}, not {kind!r}")
    if (language or "") not in FEEL_LANGS:
        raise Unsupported(f"{kind} in language {language!r}: the executor reads FEEL only")
    return {"condition": condition, "unary": unary, "literal": literal, "duration": duration, "moment": moment}[kind](text)
