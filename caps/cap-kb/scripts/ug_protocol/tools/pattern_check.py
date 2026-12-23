#!/usr/bin/env python3
"""pattern_check.py — text-matching word lists (regular expressions) as code data (protocol 12.8, v0.5.0, #18 note 479248 A-G1).

    python3 tools/pattern_check.py FILE...                          check these pattern lists
    python3 <copy>/tools/pattern_check.py --pack-root <包根>        every pattern list in a pack

A pattern list is a JSON file whose `$schema` ends with `pattern-list-1.schema.json` (schemas/pattern-list-1.schema.json): rows of
`id`, `pattern`, `flags`, `examples` (each must match) and optional `non_examples` (none may match). A pattern is written in one
dialect, the part of ECMA-262 (a RegExp with the `u` flag) that this tool can hand to Python `re` with the same meaning: what
differs between the two engines is either translated here (`\\d`, `\\w`, `\\s`, `\\b`, `.`, `$`, named groups, the dotted and
dotless i under `i`) or refused. The full whitelist is protocol 12.8.

Checks, per file: the file against the schema (L1); ids unique, every key a row carries beyond the schema's described in `fields`
(L2); every pattern inside the dialect (L3); it compiles with Python `re` (L4); every example matches and no non-example does (L5).
"Matches" means found anywhere in the text: Python `search`, ECMA `RegExp.prototype.test`.

A pack's code loads a list through `load(path)` (rows with the compiled pattern under "rx") or compiles one pattern with
`compile_pattern(pattern, flags)`, never `re.compile(row["pattern"])` itself: the translation is what makes Python mean what ECMA
means.

Exit: 0 clean; 1 a finding (each printed as `FAIL <code> <where>: <why>`); 2 usage. Standard library only (the schema is checked with
contract_check.validate, which needs no PyYAML for JSON).
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tools"))
import contract_check  # noqa: E402  (its validator: the 12.2 keyword subset)

SCHEMA_NAME = "pattern-list-1.schema.json"
SCHEMA = HERE / "schemas" / SCHEMA_NAME
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
MAX_BYTES = 2_000_000          # a word list is small; a bigger JSON file is data, not read

# ECMA-262 with the u flag: \d is [0-9], \w is [A-Za-z0-9_] (with i also U+017F ſ and U+212A K, which fold to s and k),
# \s is WhiteSpace + LineTerminator, `.` is anything but a LineTerminator. Python's own \d \w \s \b are Unicode-wide, so they
# are spelled out.
_WORD = "A-Za-z0-9_"
_WORD_I = "A-Za-z0-9_\\u017f\\u212a"
_SPACE = "\\t\\n\\v\\f\\r \\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff"
_DOT = "[^\\n\\r\\u2028\\u2029]"
_DOTTED = "(?-i:[\\u0130\\u0131])"   # İ and ı: Python's i-flag matches them for i/I, ECMA's does not
SYNTAX = set("^$\\.*+?()[]{}|/")
_PY_SPECIAL_IN_CLASS = set("\\]^-[")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
FLAGS = ("", "i")


class DialectError(ValueError):
    """A pattern outside the dialect of protocol 12.8; the message says where and what."""


def _lit(ch: str) -> str:
    """One literal character, escaped for Python outside a class."""
    return re.escape(ch)


class _Translator:
    def __init__(self, src: str, icase: bool) -> None:
        self.s, self.i, self.icase = src, 0, icase
        self.names: set[str] = set()

    # -- helpers
    def err(self, why: str, at: int | None = None) -> DialectError:
        return DialectError(f"at {self.i if at is None else at}: {why}")

    def peek(self, k: int = 0) -> str:
        j = self.i + k
        return self.s[j] if j < len(self.s) else ""

    def word(self, negate: bool) -> str:
        body = _WORD_I if self.icase else _WORD
        return f"(?-i:[{'^' if negate else ''}{body}])"

    # -- grammar: alternative ( '|' alternative )*
    def run(self) -> str:
        out, _ = self.disjunction()
        if self.i < len(self.s):
            raise self.err("an unmatched ')'")
        return out

    def disjunction(self) -> tuple[str, bool]:
        parts, caps = [], False
        while True:
            seq, c = self.sequence()
            parts.append(seq)
            caps = caps or c
            if self.peek() == "|":
                self.i += 1
                continue
            return "|".join(parts), caps

    def sequence(self) -> tuple[str, bool]:
        out, caps = [], False
        while self.i < len(self.s) and self.peek() not in "|)":
            start = self.i
            atom, kind, c = self.atom()
            q, qmax = self.quantifier()
            if q:
                if kind == "assertion":
                    raise self.err("an assertion (^, $, \\b, \\B, a lookahead) is not quantified", start)
                if c and (qmax is None or qmax > 1):
                    raise self.err("a capturing group repeated more than once, or inside such a group: ECMA resets it "
                                   "on every repetition, Python keeps the last value it had", start)
            out.append(atom + q)
            caps = caps or c
        return "".join(out), caps

    def quantifier(self) -> tuple[str, int | None]:
        c = self.peek()
        if c in ("*", "+", "?"):
            self.i += 1
            q, qmax = c, (1 if c == "?" else None)
        elif c == "{":
            m = re.compile(r"\{([0-9]+)(,([0-9]*))?\}").match(self.s, self.i)
            if not m:
                raise self.err("'{' is a quantifier {n}, {n,} or {n,m}; a literal brace is written \\{")
            lo = int(m.group(1))
            hi = lo if m.group(2) is None else (int(m.group(3)) if m.group(3) else None)
            if hi is not None and hi < lo:
                raise self.err(f"{{{lo},{hi}}}: the upper bound is below the lower")
            self.i = m.end()
            q, qmax = m.group(0), hi
        else:
            return "", 0
        if self.peek() == "?":
            self.i += 1
            q += "?"
        if self.peek() in ("*", "+", "?", "{"):
            raise self.err("a quantifier after a quantifier (possessive a*+ is Python-only; ECMA has none)")
        return q, qmax

    def atom(self) -> tuple[str, str, bool]:
        c = self.peek()
        if c == "(":
            return self.group()
        if c == "[":
            return self.char_class(), "atom", False
        self.i += 1
        if c == ".":
            return _DOT, "atom", False
        if c == "^":
            return "^", "assertion", False
        if c == "$":
            return r"\Z", "assertion", False   # ECMA $ without m: the end only; Python $ also matches before a final \n
        if c == "\\":
            return self.escape()
        if c in "*+?":
            raise self.err(f"{c!r} has nothing to repeat", self.i - 1)
        if c == "{":
            raise self.err("'{' has nothing to repeat; a literal brace is written \\{", self.i - 1)
        if c in "]}":
            raise self.err(f"a literal {c!r} is written \\{c} (ECMA's u flag refuses it bare)", self.i - 1)
        return self.literal(c), "atom", False

    def literal(self, ch: str) -> str:
        if self.icase:
            if ch in "İı":
                raise self.err(f"U+{ord(ch):04X} under the i flag: the two engines fold it differently", self.i - 1)
            if ch in "iI":
                return "(?-i:[iI])"
        return _lit(ch)

    def group(self) -> tuple[str, str, bool]:
        start = self.i
        self.i += 1
        rest = self.s[self.i:]
        if rest.startswith("?:"):
            self.i += 2
            head, kind, cap = "(?:", "atom", False
        elif rest.startswith("?=") or rest.startswith("?!"):
            head, kind, cap = "(" + rest[:2], "assertion", False
            self.i += 2
        elif rest.startswith("?<=") or rest.startswith("?<!"):
            raise self.err("lookbehind is not in the dialect", start)
        elif rest.startswith("?<"):
            m = _NAME.match(self.s, self.i + 2)
            if not m or self.s[m.end():m.end() + 1] != ">":
                raise self.err("a group name is [A-Za-z_][A-Za-z0-9_]* in (?<name>…)", start)
            name = m.group(0)
            if name in self.names:
                raise self.err(f"the group name {name!r} is used twice", start)
            self.names.add(name)
            self.i = m.end() + 1
            head, kind, cap = f"(?P<{name}>", "atom", True
        elif rest.startswith("?P"):
            raise self.err("(?P…) is Python's spelling; a named group is written (?<name>…)", start)
        elif rest.startswith("?"):
            raise self.err("(?…) other than (?:, (?=, (?! and (?<name> — inline flags, atomic groups, comments — is not in "
                           "the dialect; the only flag is the row's `flags`", start)
        else:
            head, kind, cap = "(", "atom", True
        inner, inner_caps = self.disjunction()
        if self.peek() != ")":
            raise self.err("a '(' is not closed", start)
        self.i += 1
        return head + inner + ")", kind, cap or inner_caps

    def _hex(self, n: int) -> str:
        h = self.s[self.i:self.i + n]
        if len(h) != n or not re.fullmatch(r"[0-9A-Fa-f]+", h):
            raise self.err(f"\\{'x' if n == 2 else 'u'} needs {n} hex digits")
        self.i += n
        ch = chr(int(h, 16))
        if 0xD800 <= ord(ch) <= 0xDFFF:
            raise self.err("a surrogate code unit is not a character; write the character itself")
        return ch

    def _single_escape(self, c: str) -> str | None:
        """The character a one-character escape stands for, in or out of a class; None if it is not one."""
        if c in "tnrfv":
            return {"t": "\t", "n": "\n", "r": "\r", "f": "\f", "v": "\v"}[c]
        if c == "x":
            return self._hex(2)
        if c == "u":
            if self.peek() == "{":
                raise self.err("\\u{…} is ECMA-only; write \\uHHHH or the character itself")
            return self._hex(4)
        if c in SYNTAX:
            return c
        return None

    def escape(self) -> tuple[str, str, bool]:
        at = self.i - 1
        c = self.peek()
        if not c:
            raise self.err("a pattern ends in a lone backslash", at)
        self.i += 1
        if c == "d":
            return "[0-9]", "atom", False
        if c == "D":
            return "[^0-9]", "atom", False
        if c == "w":
            return self.word(False), "atom", False
        if c == "W":
            return self.word(True), "atom", False
        if c == "s":
            return f"[{_SPACE}]", "atom", False
        if c == "S":
            return f"[^{_SPACE}]", "atom", False
        if c in "bB":
            w = self.word(False)
            if c == "b":
                return f"(?:(?<={w})(?!{w})|(?<!{w})(?={w}))", "assertion", False
            return f"(?:(?<={w})(?={w})|(?<!{w})(?!{w}))", "assertion", False
        if c.isdigit():
            raise self.err("\\0 and \\1–\\9 (octal, backreferences) are not in the dialect", at)
        ch = self._single_escape(c)
        if ch is None:
            raise self.err(f"\\{c} is not in the dialect (no \\A \\Z \\z \\G \\k \\p \\c \\N; a literal is escaped only if it is "
                           f"one of ^$\\.*+?()[]{{}}|/)", at)
        return self.literal(ch), "atom", False

    def char_class(self) -> str:
        start = self.i
        self.i += 1
        neg = self.peek() == "^"
        if neg:
            self.i += 1
        if self.peek() == "]":
            raise self.err("an empty class [] or [^] (Python reads ']' there as a literal)", start)
        body: list[str] = []
        first = True
        prev: str | None = None     # the last single character, a possible range start
        while True:
            c = self.peek()
            if not c:
                raise self.err("a '[' is not closed", start)
            if c == "]":
                self.i += 1
                break
            two = self.s[self.i:self.i + 2]
            if two in ("&&", "~~", "||", "--"):
                raise self.err(f"{two!r} in a class: escape one of them (Python warns, ECMA's v flag gives it a meaning)")
            if c == "[":
                raise self.err("a literal '[' inside a class is written \\[ (Python warns: a nested set)")
            if c == "-":
                if first or self.peek(1) == "]":
                    self.i += 1
                    body.append("\\-")
                    prev = None
                    first = False
                    continue
                if prev is None:
                    raise self.err("a '-' that is not a range between two characters is written \\-")
                self.i += 1
                hi = self.class_char()
                if hi is None:
                    raise self.err("a range ends in a character, not in \\d, \\w or \\s")
                if ord(hi) < ord(prev):
                    raise self.err(f"the range {prev!r}-{hi!r} is out of order")
                self.check_dotted(prev, hi)
                body.append("-" + self.py_class_char(hi))
                prev = None
                continue
            got = self.class_char()
            if got is None:
                body.append(self._class_set)
                prev = None
            else:
                self.check_dotted(got, got)
                body.append(self.py_class_char(got))
                prev = got
            first = False
        inner = "".join(body)
        if not self.icase:
            return f"[{'^' if neg else ''}{inner}]"
        # ECMA: İ and ı fold to themselves and are not in the class (refused above), so a class never matches them and a
        # negated class always does. Python's i flag would let a class holding i or I match them too: say it outright.
        if neg:
            return f"(?:{_DOTTED}|[^{inner}])"
        return f"(?:(?!{_DOTTED})[{inner}])"

    def check_dotted(self, lo: str, hi: str) -> None:
        if self.icase and ord(lo) <= 0x131 and ord(hi) >= 0x130:
            raise self.err("a class holding U+0130 İ or U+0131 ı under the i flag: the two engines fold them differently")

    @staticmethod
    def py_class_char(ch: str) -> str:
        return "\\" + ch if ch in _PY_SPECIAL_IN_CLASS else ch

    def class_char(self) -> str | None:
        """One class atom: a character (returned), or a class escape \\d \\w \\s (None, its body left in _class_set)."""
        c = self.peek()
        self.i += 1
        if c != "\\":
            return c
        e = self.peek()
        if not e:
            raise self.err("a pattern ends in a lone backslash")
        self.i += 1
        if e in "dws":
            self._class_set = {"d": "0-9", "w": _WORD_I if self.icase else _WORD, "s": _SPACE}[e]
            return None
        if e in "DWS":
            raise self.err(f"\\{e} inside a class is not in the dialect; write the class out")
        if e == "b":
            raise self.err("\\b inside a class (a backspace in both) is not in the dialect; write \\x08")
        if e == "-":
            return "-"
        if e.isdigit():
            raise self.err("\\0 and \\1–\\9 (octal, backreferences) are not in the dialect")
        ch = self._single_escape(e)
        if ch is None:
            raise self.err(f"\\{e} is not in the dialect")
        return ch

    _class_set = ""


def to_python(pattern: str, flags: str = "") -> str:
    """The Python `re` source that means what the ECMA-262 pattern (u flag, plus `flags`) means; DialectError if it is outside."""
    if flags not in FLAGS:
        raise DialectError(f"flags {flags!r}: only '' or 'i'")
    return _Translator(pattern, flags == "i").run()


def compile_pattern(pattern: str, flags: str = "") -> re.Pattern:
    """Translate and compile one pattern. Use `.search(text)` for "matches"."""
    return re.compile(to_python(pattern, flags), re.IGNORECASE if flags == "i" else 0)


def load(path: pathlib.Path | str) -> list[dict]:
    """The rows of a pattern list, each with its compiled pattern under "rx". Raises ValueError when check_file finds anything."""
    path = pathlib.Path(path)
    found = check_file(path)
    if found:
        raise ValueError(f"{path}: " + "; ".join(f"{code} {where}: {why}" for code, where, why in found[:5]))
    doc = json.loads(path.read_text(encoding="utf-8"))
    return [{**row, "rx": compile_pattern(row["pattern"], row["flags"])} for row in doc["patterns"]]


def _schema() -> dict:
    return json.loads(SCHEMA.read_text(encoding="utf-8"))


def is_pattern_list(doc: object) -> bool:
    return isinstance(doc, dict) and isinstance(doc.get("$schema"), str) and doc["$schema"].endswith(SCHEMA_NAME)


def check_file(path: pathlib.Path, schema: dict | None = None) -> list[tuple[str, str, str]]:
    """[(code, where, why)] for one pattern list; [] when clean."""
    out: list[tuple[str, str, str]] = []
    where = str(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        return [("L1", where, f"not a JSON file: {e}")]
    schema = schema or _schema()
    errs = contract_check.validate(doc, schema, schema)
    if not is_pattern_list(doc):
        errs.append(f"$.$schema: does not end with {SCHEMA_NAME}")
    if errs:
        return [("L1", where, e) for e in errs]
    known = set(schema["$defs"]["row"]["properties"])
    described = set(doc.get("fields", {}))
    seen: set[str] = set()
    for n, row in enumerate(doc["patterns"]):
        rid = row["id"]
        at = f"{where}:{rid}"
        if rid in seen:
            out.append(("L2", at, f"id {rid!r} is listed twice"))
        seen.add(rid)
        for key in sorted(set(row) - known - described):
            out.append(("L2", at, f"key {key!r} is not in the schema and not described in `fields`"))
        try:
            src = to_python(row["pattern"], row["flags"])
        except DialectError as e:
            out.append(("L3", at, f"{e} in {row['pattern']!r}"))
            continue
        try:
            rx = re.compile(src, re.IGNORECASE if row["flags"] == "i" else 0)
        except (re.error, OverflowError) as e:
            out.append(("L4", at, f"Python re does not compile it: {e}"))
            continue
        for text in row["examples"]:
            if not rx.search(text):
                out.append(("L5", at, f"example {text!r} does not match"))
        for text in row.get("non_examples", []):
            m = rx.search(text)
            if m:
                out.append(("L5", at, f"non-example {text!r} matches ({m.group(0)!r})"))
    for key in sorted(described & known):
        out.append(("L2", f"{where}:fields", f"{key!r} is a key of the schema; `fields` describes only a list's own keys"))
    return out


def find_lists(root: pathlib.Path) -> list[pathlib.Path]:
    """Every JSON file under root (not .git, node_modules, caches) whose `$schema` ends with pattern-list-1.schema.json."""
    found = []
    for path in sorted(root.rglob("*.json")):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts[:-1]):
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                continue
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if is_pattern_list(doc):
            found.append(path)
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="文本匹配词表检查（协议 12.8）：写法在方言里、Python 能编译、例句命中、反例不命中")
    ap.add_argument("files", nargs="*", type=pathlib.Path, help="pattern list files")
    ap.add_argument("--pack-root", type=pathlib.Path, help="check every pattern list under this folder")
    args = ap.parse_args(argv)
    if not args.files and not args.pack_root:
        ap.print_usage(sys.stderr)
        return 2
    files = list(args.files)
    if args.pack_root:
        if not args.pack_root.is_dir():
            print(f"--pack-root {args.pack_root} is not a folder", file=sys.stderr)
            return 2
        files += find_lists(args.pack_root)
    schema = _schema()
    findings = [f for path in files for f in check_file(path, schema)]
    for code, where, why in findings:
        print(f"FAIL {code} {where}: {why}")
    if findings:
        return 1
    rows = sum(len(json.loads(p.read_text(encoding="utf-8"))["patterns"]) for p in files)
    print(f"pattern_check: clean ({len(files)} list{'s' if len(files) != 1 else ''}, {rows} patterns)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
