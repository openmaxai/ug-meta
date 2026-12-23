#!/usr/bin/env python3
"""Leak guard: refuse a push that adds a client term.

    python3 kit/tools/leak_guard.py               as a pre-push hook: the commits about to be pushed (stdin)
    python3 kit/tools/leak_guard.py --range A..B  the commits of a range
    python3 kit/tools/leak_guard.py --tree        every file git tracks, as it is in the working tree
    … --terms PATH [--terms PATH …]               these term lists instead of the configured ones

A commit is read whole: every added line, every path it adds or changes
(binary and empty files too; a non-ASCII path as it is, never git's
octal escape), and its message. A term matches case-insensitively,
after both it and the text are NFKC-normalised and stripped of Unicode
format characters, combining marks and Hangul fillers (`norm`: a full-width,
zero-width, accented or padded spelling is the same term, #493, #502; so a
script that writes vowels as marks is matched on its letters alone too). The
NFKC spelling that keeps them is matched as well, so stripping them never
loses a hit; a `re:` term
with a `[…]` class is read only as written (a range would change).
A plain term also matches ignoring whitespace (it is found with spaces
inside it), except a short one: a plain ASCII term of at most 4 characters,
spaces not counted, matches as a word only, on the line as it is (no ASCII
letter or digit right before or after it), because squeezed it hit inside
ordinary words and across word joins (#278: 22 false hits refused a pack's
publish). `_`, `-`, `.`, `/` and a CJK character end a word; a CamelCase
join does not (write such a term as `re:`). A term with a character outside
ASCII keeps the squeezed match: Chinese has no word boundaries.

The term lists are client data, so they live OUTSIDE the repository
(one term per line, `#` starts a comment, `re:` starts a regular
expression). They have one layout: the machine names its clients root (the
one folder that holds every client's folder) with `CLIENTS_DIR`, and each
client's list is `<client>/.machine/client_terms.txt` in it. Every list of
that layout is read whenever CLIENTS_DIR is set, whatever skill-pack.toml
says. A host with no clients root names its lists with
`<PREFIX>_CLIENT_TERMS` (`[skill_pack].env_prefix`; paths or globs separated
by `:`).

skill-pack.toml may add lists that lie inside the repository, and nothing
else:

    [guards.leak]
    terms = ["tests/fixtures/terms.txt"]

Any other `terms` entry (an absolute or `~` path, `..`, another folder under
`{clients}`) is not read, and the file's `[clients] root` is never read as a
path: both are paths of the machine that made the pack, or of a retired
layout. So the guard never reads, or waits on, a developer's disk (seen
2026-11-18: tests hung for 2400s on a runner whose /Volumes path stalled; a
host's `feedback --send` refused), and a stale line cannot stand in for the
real lists (#335: 13 packs named retired paths, and with one more list set a
term of the converged lists passed). Nothing is looked up to decide it: the
test is on the path's text. `{clients}/*/.machine/client_terms.txt` written in
`terms` says what is already so.

A `CLIENTS_DIR` that is not a folder refuses (this machine's own setting; a
disk not mounted). `--terms` replaces every configured list. Fail closed:
no list configured, a named list missing (even beside one that exists), a
list that cannot be read, holds no term, or a pattern that is bad or matches
the empty string refuses, and so does a git error. A glob that matches
nothing adds nothing. `term_source` says what is in use and how many entries
of skill-pack.toml were not read.

A hit prints where it is and the term's place (`term on line N of list
K`, the lists in the order above, a glob's matches sorted), never the
term, the line or a list's path, so the output itself leaks nothing. A
path that holds a term is never printed either: the hit says "a file
path in commit <sha>" (or "a tracked file path"), and a line hit in that
file names it the same way.
Exit 0: no hit; 1: a hit; 2: refused for want of a usable list or git.

It is a floor, not a proof. Ignoring whitespace means a longer term also
matches across a word break (ordinary words side by side can spell a
listed term, and the push is blocked until the sentence is reworded; that
is kept on purpose, a miss is worse than a rewording). It sees only the
terms on the list: a client described without one passes, and so do issue
text, a release note and chat, because it runs at push alone. So an agent
(or a person) also reads the diff, the release note and the issue text for
a description that identifies a client, and the list grows with each new
client.

Install, once per clone: kit/tools/pre-push.sample (its header says how).
Seen in the video-ads skill pack (archived), whose own guard this generalises (one list
per client workspace, several clients beside one skill pack).

Stdlib only; runs without a bound skill pack.

Test: kit/tests/test_leak_guard.py.
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ZERO = re.compile(r"^0+$")
# a hunk header, plain (@@) or combined for a merge (@@@ …): the new side's first line
HUNK = re.compile(r"^(@@+) .*?\+(\d+)(?:,\d+)? \1")
WS = re.compile(r"\s+")
SEP = "\x01"                         # between commits in one `git log` stream
DIFF = ("-p", "--cc", "--unified=0", "--no-color", "--no-ext-diff",
        "--no-renames", "--no-textconv")
GLOB = re.compile(r"[*?\[]")
ENV_NAME = "CLIENT_TERMS"            # <PREFIX>_CLIENT_TERMS
ROOT_ENV = "CLIENTS_DIR"
ROOT_FILES = ("skill-pack.toml", "clients.toml")
DEFAULT_TERMS = "{clients}/*/.machine/client_terms.txt"
SHORT = 4                            # a plain ASCII term this long or shorter matches as a word only (#278)
EDGE = "(?-i:[A-Za-z0-9])"           # what continues a word; `-i`, or re.I folds ı and İ into it (#460)
FILLERS = "\u115f\u1160"             # invisible Hangul letters (Lo); NFKD turns U+3164 and U+FFA0 into U+1160 (#502)


class Refusal(Exception):
    """No usable term list, or git failed: the guard refuses (exit 2)."""


class Terms(list):
    """(place, pattern, plain) per spelling of a term, `words`: the patterns
    of the short plain terms, which are searched in the line as it is only, and `any`:
    the plain terms as one pattern, so a line that holds none of them passes
    them over in one search. A `re:` term is always searched on its own: joined, its
    backreferences would point at another term's group, and on Python 3.9
    an inline global flag such as `(?a)` would reach every other term
    (both fail open; seen in the video-ads skill pack, archived)."""
    any: re.Pattern | None = None
    words: frozenset = frozenset()


def _word(term: str) -> str:
    """The pattern of a short plain ASCII term ("" for any other): its own
    spaces may be left out, and no ASCII letter or digit touches an end of
    it that is one."""
    parts = term.split()
    joined = "".join(parts)
    if len(joined) > SHORT or not joined.isascii():
        return ""
    body = r"\s*".join(re.escape(p) for p in parts)
    if joined[0].isalnum():
        body = f"(?<!{EDGE})" + body
    if joined[-1].isalnum():
        body += f"(?!{EDGE})"
    return body


def git(*args: str, cwd: str | os.PathLike | None = None,
        stdin: str | None = None) -> str:
    """git's output; paths are printed as they are (core.quotePath off)."""
    r = subprocess.run(["git", "-c", "core.quotePath=false", *args],
                       capture_output=True, text=True, input=stdin,
                       encoding="utf-8", errors="replace", cwd=cwd)
    if r.returncode != 0:
        raise Refusal(f"git {args[0]} failed ({r.returncode})")
    return r.stdout


def kept(text: str) -> str:
    """NFKC, without Unicode format characters (zero-width and the like): the
    text with its marks, for a caller that prints what it read."""
    return "".join(c for c in unicodedata.normalize("NFKC", text)
                   if unicodedata.category(c) != "Cf")


def norm(text: str) -> str:
    """`kept`, and without combining marks (categories Mn, Mc, Me) and Hangul
    fillers: NFKC alone composes a mark into the letter before it, and a name
    with one more dot was another word (#493); a mark of any kind or a filler
    inside a name split it (#502). Decomposed with NFKD, not NFD: a mark that
    a compatibility
    character carries (a half-width kana's voicing mark) would come back."""
    bare = "".join(c for c in unicodedata.normalize("NFKD", text)
                   if unicodedata.category(c)[0] != "M" and c not in FILLERS)
    return kept(bare)


def _spellings(text: str) -> list[str]:
    """`norm(text)`, then `kept(text)` where it differs. Both are read: without
    its marks `İzorb` is `Izorb`, where a short term is inside a word. ASCII is
    both already (no mark, no format character, nothing NFKC changes), and most
    of a diff is ASCII (#502)."""
    if text.isascii():
        return [text]
    return list(dict.fromkeys((norm(text), kept(text))))


def _skill_pack_toml(root: Path) -> dict:
    path = root / "skill-pack.toml"
    if not path.is_file():
        return {}
    return _toml(path)


def _toml(path: Path) -> dict:
    try:
        import tomllib
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except ImportError:
        raise Refusal("skill-pack.toml needs Python 3.11 or newer to read"
                      ) from None
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise Refusal(f"skill-pack.toml cannot be read "
                      f"({type(e).__name__})") from None


def _file_root(top: Path) -> str:
    """`[clients] root` as the project's file records it ("" when it does not)."""
    for name in ROOT_FILES:
        f = top / name
        if not f.is_file():
            continue
        value = _toml(f).get("clients", {}).get("root")
        if value is not None and not (isinstance(value, str)
                                      and value.strip()):
            raise Refusal(f"[clients] root in {name} must be a path")
        if value:
            return value.strip()
    return ""


def clients_root(top: Path, environ: dict[str, str]) -> Path | None:
    """This machine's clients root: `CLIENTS_DIR`; None when it is unset. The
    file's `[clients] root` is never read as a path: it was written on the
    machine that made the pack, and on another one (a CI runner, a host) it
    is a path that may not exist or may hang (a disk not mounted, a volume a
    new interpreter may not read yet). A CLIENTS_DIR that is not a folder
    refuses: it is this machine's own setting."""
    raw = environ.get(ROOT_ENV, "").strip()
    if not raw:
        return None
    r = Path(raw).expanduser()
    if not r.is_dir():
        raise Refusal("the clients root is not a folder (a disk not "
                      "mounted, or the path moved: CLIENTS_DIR)")
    return r


def recorded_root(top: Path, environ: dict[str, str]) -> Path | None:
    """`CLIENTS_DIR`, else the file's `[clients] root`: for scaffold/clients.py, the developer's tool on the machine that wrote the
    line. The guard itself never reads the file's root (clients_root). A root that is not a folder refuses."""
    raw = environ.get(ROOT_ENV, "").strip() or _file_root(top)
    if not raw:
        return None
    r = Path(raw).expanduser()
    if not r.is_dir():
        raise Refusal("the clients root is not a folder (a disk not "
                      "mounted, or the path moved: [clients] root, or CLIENTS_DIR)")
    return r


def env_var(root: Path) -> str:
    """`<PREFIX>_CLIENT_TERMS` of this skill pack ("" when it names no prefix)."""
    prefix = _skill_pack_toml(root).get("skill_pack", {}).get("env_prefix")
    return f"{prefix}_{ENV_NAME}" if isinstance(prefix, str) and prefix else ""


def _inside(path: str, top: str) -> bool:
    """`path` is `top` or below it, by its text alone (normpath): nothing is
    looked up on the disk, so a path on a dead mount cannot hang here."""
    return path == top or path.startswith(top.rstrip(os.sep) + os.sep)


def _plan(root: Path, environ: dict[str, str]) -> tuple[list[tuple[str, str]], int, str]:
    """(specs, how many `terms` entries are not read, the source word) of configured()."""
    terms = _skill_pack_toml(root).get("guards", {}).get("leak", {}).get("terms", [])
    if not (isinstance(terms, list)
            and all(isinstance(t, str) and t.strip() for t in terms)):
        raise Refusal("[guards.leak] terms must be a list of paths")
    specs, kinds = [], []
    machine = clients_root(root, environ)
    if machine is not None:             # the one layout, whatever the file says
        specs.append((ROOT_ENV, DEFAULT_TERMS.replace("{clients}", str(machine))))
        kinds.append("clients_root")
    # The repository, as written and as the disk has it (/var is /private/var on a Mac): it is this machine's own folder, so looking it
    # up is safe; a list path from the file is only compared as text.
    top = os.path.normpath(os.path.abspath(root))
    tops = {top, os.path.realpath(root)}
    tops |= {d.removeprefix("/private") for d in tops if d.startswith("/private/")}      # a Mac's /var, /tmp: written without it
    named, skipped = [], 0
    for t in (t.strip() for t in terms):
        if t == DEFAULT_TERMS:
            continue                    # read above on a machine with a clients root
        full = os.path.normpath(os.path.join(top, os.path.expanduser(t)))
        if "{clients}" in t or not any(_inside(full, d) for d in tops):
            skipped += 1                # not in this repository: another machine's path, or a retired layout
            continue
        named.append(t)
    specs += [(f"[guards.leak] terms #{i}", t) for i, t in enumerate(named, 1)]
    kinds += ["file"] * len(named)
    var = env_var(root)
    if var:
        parts = [p for p in environ.get(var, "").split(os.pathsep)
                 if p.strip()]
        specs += [(f"{var} #{i}", p) for i, p in enumerate(parts, 1)]
        kinds += ["env"] * len(parts)
    kinds = list(dict.fromkeys(kinds))
    return specs, skipped, kinds[0] if len(kinds) == 1 else "several"


def configured(root: Path, environ: dict[str, str]
               ) -> list[tuple[str, str]]:
    """(source, path or glob) of every configured list, in order: the clients
    root's own (`CLIENTS_DIR` + `DEFAULT_TERMS`), the `[guards.leak] terms`
    entries inside the repository, then `<PREFIX>_CLIENT_TERMS`. No other
    `terms` entry is read or looked at. When there is none, it refuses and
    names what to set."""
    specs, skipped, _ = _plan(root, environ)
    if not specs:
        var = env_var(root) or "<PREFIX>_CLIENT_TERMS"
        unread = (f" ({skipped} path(s) of [guards.leak] terms are not read: only a list inside this repository, or the clients "
                  f"root's own)" if skipped else "")
        raise Refusal(f"no term list configured: set {ROOT_ENV} to this "
                      f"machine's clients root, or {var} to a list{unread}")
    return specs


def term_source(root: Path, environ: dict[str, str]) -> dict:
    """Which term lists a scan here would use, for doctor: `source` is
    clients_root, file, env, several or refused; `lists` how many; `skipped`
    how many `terms` entries are not read; `detail` the refusal's text. Never
    a path, never a term."""
    try:
        configured(root, environ)
        specs, skipped, source = _plan(root, environ)
    except Refusal as e:
        return {"source": "refused", "lists": 0, "skipped": _skipped_safely(root, environ), "detail": str(e)}
    return {"source": source, "lists": len(specs), "skipped": skipped, "detail": ""}


def _skipped_safely(root: Path, environ: dict[str, str]) -> int:
    try:
        return _plan(root, environ)[1]
    except Refusal:
        return 0


def _folder(p: Path) -> str:
    """The client folder of a list `<clients>/<client>/.machine/client_terms.txt`: its name only, never a path or a term."""
    return p.parent.parent.name if p.parent.name == ".machine" and p.parent.parent.name else ""


def _missing(source: str, p: Path) -> Refusal:
    folder = _folder(p)
    return Refusal(f"the term list of {source} is missing"
                   + (f" (client folder {folder}: a dangling link or an unmounted tier?)" if folder else ""))


def resolve(specs: list[tuple[str, str]], base: Path) -> list[Path]:
    """The list files, in order, each once. A named file that is missing
    refuses, and so does a glob match that is not a readable file (a dangling
    link): failing closed, naming the client folder only. A glob may match
    nothing."""
    out: list[Path] = []
    for source, spec in specs:
        p = Path(spec.strip()).expanduser()
        if not p.is_absolute():
            p = base / p
        if GLOB.search(str(p)):
            found = [Path(x) for x in sorted(glob.glob(str(p)))]
            for f in found:
                if not f.is_file():
                    raise _missing(source, f)
        else:
            if not p.is_file():
                raise _missing(source, p)
            found = [p]
        out += [f for f in found if f.resolve() not in
                {g.resolve() for g in out}]
    return out


def _compile(t: str, place: str) -> tuple[re.Pattern, bool, bool]:
    """(pattern, plain, matched as a word only) of one spelling of a term."""
    plain = not t.startswith("re:")
    word = _word(t) if plain else ""
    body = word or (re.escape(WS.sub("", t)) if plain else t[3:])
    try:
        pat = re.compile(body, re.I)
    except re.error:
        raise Refusal(f"term on {place} is not a valid regular "
                      f"expression") from None
    if pat.search(""):
        raise Refusal(f"term on {place} matches the empty string "
                      f"(it would match every line)")
    return pat, plain, bool(word)


def load_terms(paths: list[Path]) -> Terms:
    """(place, pattern, plain) per term, and one more at the same place for a
    term that `norm` spells differently. A plain term is matched with its
    whitespace removed against text with its whitespace removed, a short one
    as a word against the text as it is (`_word`); a `re:` term against the
    text both as it is and without whitespace."""
    out = Terms()
    words = set()
    for k, path in enumerate(paths, 1):
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            raise Refusal(f"term list {k} cannot be read "
                          f"({type(e).__name__})") from None
        for n, raw in enumerate(text.splitlines(), 1):
            t = kept(raw).strip()
            if not t or t.startswith("#"):
                continue
            place = f"line {n} of list {k}"
            found = [_compile(t, place)]
            bare = norm(raw).strip()
            if bare and bare != t and not (t.startswith("re:") and "[" in t):
                try:
                    found.append(_compile(bare, place))
                except Refusal:
                    pass            # the term as written stands
            for pat, plain, word in found:
                if word:
                    words.add(pat.pattern)
                out.append((place, pat, plain))
    if not out:
        raise Refusal("the term lists hold no term")
    out.words = frozenset(words)
    plains = [p.pattern for _, p, plain in out if plain]
    out.any = re.compile("|".join(plains), re.I) if plains else None
    return out


def scan(text: str, terms: Terms) -> list[str]:
    """The place of every term found in one line of text."""
    found: set[str] = set()
    for spelling in _spellings(text):
        squeezed = WS.sub("", spelling)
        some = terms.any is None or bool(terms.any.search(squeezed)
                                         or terms.any.search(spelling))
        found |= {place for place, pat, plain in terms if (some or not plain)
                  and (pat.search(spelling) or (pat.pattern not in terms.words
                                                and pat.search(squeezed)))}
    return [place for place in dict.fromkeys(t[0] for t in terms) if place in found] if found else []


def _unquote(path: str) -> str:
    """A path from a diff header: git still C-quotes one with a tab, a
    newline, a quote or a backslash in it, even with core.quotePath off."""
    path = path.rstrip("\t")        # git ends a header path holding a space with a tab
    if not (len(path) > 1 and path[0] == path[-1] == '"'):
        return path
    raw, i, body = bytearray(), 0, path[1:-1]
    simple = {"t": 9, "n": 10, '"': 34, "\\": 92, "a": 7, "b": 8, "f": 12,
              "r": 13, "v": 11}
    while i < len(body):
        c = body[i]
        if c == "\\" and i + 1 < len(body):
            nxt = body[i + 1]
            if nxt in "01234567" and re.match(r"[0-7]{3}", body[i + 1:i + 4]):
                raw.append(int(body[i + 1:i + 4], 8))
                i += 4
                continue
            raw.append(simple.get(nxt, ord(nxt)))
            i += 2
            continue
        raw += c.encode("utf-8")
        i += 1
    return raw.decode("utf-8", errors="replace")


def _patch(short: str, patch: str, terms: Terms, hidden: set[str]
           ) -> list[str]:
    """Hits in the added lines of one commit's patch (plain or combined)."""
    hits: list[str] = []
    path, lineno, width = None, 0, 0
    for line in patch.splitlines():
        if line.startswith("diff --"):
            path, width = None, 0            # a file header until its first hunk
            continue
        if not width:
            if line.startswith("+++ "):
                new = _unquote(line[4:])
                path = None if new == "/dev/null" else new.removeprefix("b/")
            m = HUNK.match(line)
            if m and path is not None:
                lineno, width = int(m.group(2)), len(m.group(1)) - 1
            continue
        m = HUNK.match(line)
        if m:
            lineno = int(m.group(2))
            continue
        mark = line[:width]
        if "-" in mark:
            continue                         # a removed line
        if "+" in mark:
            shown = ("(a file whose path holds a term)" if path in hidden
                     else path)
            hits += [f"{short} {shown}:{lineno}: term on {p}"
                     for p in scan(line[width:], terms)]
        lineno += 1
    return hits


def scan_commits(shas: list[str], terms: Terms, cwd=None) -> list[str]:
    """Hits in each commit's message, the paths it adds or changes and its
    added lines: two `git log` runs for all of them, not two per commit."""
    if not shas:
        return []
    given = "".join(s + "\n" for s in shas)
    names = git("log", "--no-walk=unsorted", "--stdin", "-z", "--cc",
                "--name-only", "--no-renames", "--diff-filter=d",
                f"--format={SEP}%H", cwd=cwd, stdin=given)
    paths: dict[str, list[str]] = {}
    for chunk in names.split(SEP)[1:]:
        sha, _, rest = chunk.partition("\0")
        paths[sha] = [n.lstrip("\n") for n in rest.split("\0")
                      if n.lstrip("\n")]
    log = git("log", "--no-walk=unsorted", "--stdin", *DIFF,
              f"--format={SEP}%H%x00%B%x00", cwd=cwd, stdin=given)
    hits: list[str] = []
    for chunk in log.split(SEP)[1:]:
        sha, message, patch = (chunk.split("\0", 2) + ["", ""])[:3]
        short = sha[:10]
        for k, line in enumerate(message.splitlines(), 1):
            hits += [f"{short} (commit message):{k}: term on {p}"
                     for p in scan(line, terms)]
        hidden = set()
        for f in paths.get(sha, []):
            found = scan(f, terms)
            if found:
                hidden.add(f)
                hits += [f"a file path in commit {short}: term on {p}"
                         for p in found]
        hits += _patch(short, patch, terms, hidden)
    return hits


def scan_range(rng: str, terms: Terms, cwd=None) -> list[str]:
    return scan_commits(git("rev-list", "--reverse", rng, cwd=cwd).split(),
                        terms, cwd)


def scan_push(stdin: str, terms: Terms, cwd=None) -> list[str]:
    """pre-push stdin: `<local ref> <local sha> <remote ref> <remote sha>`
    per ref pushed. A deletion adds nothing; a new branch is what no
    remote has yet."""
    shas: list[str] = []
    for line in stdin.splitlines():
        parts = line.split()
        if len(parts) != 4:
            continue
        local, remote = parts[1], parts[3]
        if ZERO.match(local):
            continue
        if ZERO.match(remote):
            new = git("rev-list", "--reverse", local, "--not", "--remotes",
                      cwd=cwd).split()
        else:
            new = git("rev-list", "--reverse", f"{remote}..{local}",
                      cwd=cwd).split()
        shas += [s for s in new if s not in shas]
    return scan_commits(shas, terms, cwd)


def scan_tree(terms: Terms, cwd=None) -> list[str]:
    root = Path(git("rev-parse", "--show-toplevel", cwd=cwd).strip())
    hits = []
    for f in sorted(x for x in git("ls-files", "-z", cwd=cwd).split("\0")
                    if x):
        found = scan(f, terms)
        hits += [f"a tracked file path: term on {p}" for p in found]
        shown = "(a tracked file whose path holds a term)" if found else f
        try:
            data = (root / f).read_bytes()
        except OSError:
            continue
        if b"\0" in data:
            continue
        text = data.decode("utf-8", errors="replace")
        for k, line in enumerate(text.splitlines(), 1):
            hits += [f"{shown}:{k}: term on {p}" for p in scan(line, terms)]
    return hits


def main(argv: list[str] | None = None, *, stdin: str | None = None,
         cwd: str | os.PathLike | None = None,
         environ: dict[str, str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="leak_guard", description=__doc__.split("\n\n")[0])
    ap.add_argument("hook_args", nargs="*",
                    help="a pre-push hook's remote name and url (ignored)")
    ap.add_argument("--terms", action="append", default=[],
                    help="a term list (path or glob; repeatable); replaces "
                         "the configured ones. A plain ASCII term of 4 "
                         "characters or fewer matches as a word only: add a "
                         "`re:` line to catch it inside identifiers")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--tree", action="store_true",
                      help="scan every tracked file in the working tree")
    mode.add_argument("--range",
                      help="scan the commits of A..B (added lines, paths "
                           "and messages)")
    a = ap.parse_args(argv)
    environ = os.environ if environ is None else environ
    try:
        top = Path(git("rev-parse", "--show-toplevel", cwd=cwd).strip())
        if a.terms:
            specs = [(f"--terms #{i}", t) for i, t in enumerate(a.terms, 1)]
            base = Path(cwd or os.getcwd())
        else:
            specs, base = configured(top, environ), top
        paths = resolve(specs, base)
        if not paths:
            raise Refusal("no configured term list exists")
        terms = load_terms(paths)
        if a.tree:
            hits, what = scan_tree(terms, cwd), "tracked files"
        elif a.range:
            hits, what = scan_range(a.range, terms, cwd), "commits of the range"
        else:
            text = sys.stdin.read() if stdin is None else stdin
            hits, what = scan_push(text, terms, cwd), "commits to push"
    except Refusal as e:
        print(f"leak_guard: {e}; refusing", file=sys.stderr)
        return 2
    for h in hits:
        print(h)
    print(f"leak_guard: {len(hits)} hit(s) in {what} ({len({t[0] for t in terms})} terms, "
          f"{len(paths)} list(s))", file=sys.stderr)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
