"""The Python a pack is tested on is the Python it ships on: `.python-version` at the pack's root (Python 3.12).

`ensure(root)` is called first by the test runner (`kit.testing.run_tests.main`). If the pack has a
`.python-version` and this interpreter's major.minor differs from it, the process is replaced (os.execv) by the same command line on
the pinned version, found as `python3.X` on PATH (and the usual Homebrew and local folders), else `python3` or `python` when that one
is the version, else `uv run --no-project --python 3.X python ...` when uv is installed. When none exists it stops, exit 2, with the code
`python_version_missing` and the version named. It never runs on another version silently.

`KIT_PYTHON_ANY=1` is the deliberate cross-version run (for example to try 3.13 before a move): the run goes on on this interpreter, and
one line `WARNING: python_version_any ...` says it is not the version of the host. `KIT_PYTHON_REEXEC` marks the child of a re-exec, so a
pin that still does not match after it stops (`python_version_reexec_mismatch`) instead of looping.

Test: kit/tests/test_pyversion.py. Standard library only, and no syntax newer than 3.8: it must run on the oldest `python3` a machine has, before it moves to the right one.
`.python-version` is read as uv and pyenv read it: the first line that is not blank or a comment, `3.12` or `3.12.4` (major.minor count).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

PIN_FILE = ".python-version"
ANY_ENV = "KIT_PYTHON_ANY"
REEXEC_ENV = "KIT_PYTHON_REEXEC"
EXTRA_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "~/.local/bin")     # a launchd or cron PATH has none of them
EXIT_CODE = 2

CODES = {
    "python_version_missing": "this pack pins Python {want} ({file}); this machine runs {have} and has no python{want} on PATH and no uv. "
                              "Install python{want} (or uv), or set " + ANY_ENV + "=1 for one deliberate cross-version run",
    "python_version_reexec_mismatch": "the interpreter found for Python {want} is {have}: not re-run again (a loop); "
                                      "check python{want} on PATH, or set " + ANY_ENV + "=1 for one deliberate cross-version run",
    "python_version_any": "{ANY_ENV}=1: running on Python {have}, the pack pins {want} ({file}); a pass here says nothing about the host",
    "python_version_pin_unreadable": "{file} holds no major.minor version ({found_text!r})",
}


def pin(root) -> "tuple | None":
    """(major, minor) of the pack's `.python-version`, or None when the pack has none. A file that holds no version is an error."""
    path = os.path.join(os.fspath(root), PIN_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    for line in lines:
        text = line.split("#", 1)[0].strip()
        if not text:
            continue
        parts = text.split(".")
        try:
            return int(parts[0]), int(parts[1])
        except (ValueError, IndexError):
            raise ValueError(CODES["python_version_pin_unreadable"].format(file=PIN_FILE, found_text=text))
    return None


def running() -> tuple:
    return tuple(sys.version_info[:2])


def label(v) -> str:
    return "%d.%d" % tuple(v)


def _version_of(exe: str) -> "tuple | None":
    try:
        out = subprocess.run([exe, "-c", "import sys;print('%d.%d' % sys.version_info[:2])"], capture_output=True, text=True, timeout=30,
                             env={k: v for k, v in os.environ.items() if k != REEXEC_ENV}).stdout.strip()
        a, b = out.split(".")
        return int(a), int(b)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _search_path() -> str:
    extra = [os.path.expanduser(d) for d in EXTRA_DIRS]
    return os.pathsep.join([os.environ.get("PATH", os.defpath)] + extra)


def find(want) -> "list | None":
    """The argv prefix that runs Python `want`: [path] or the uv command; None when this machine has neither."""
    path = _search_path()
    seen = set()
    for name in ("python%s" % label(want), "python3", "python"):
        exe = shutil.which(name, path=path)
        if exe and exe not in seen:
            seen.add(exe)
            if _version_of(exe) == tuple(want):
                return [exe]
    uv = shutil.which("uv", path=path)
    if uv:
        return [uv, "run", "--no-project", "--quiet", "--python", label(want), "python"]
    return None


def interpreter(root) -> "list | None":
    """The argv prefix to run a command of this pack on its pinned Python: this interpreter when it is the version (or the pack pins none,
    or KIT_PYTHON_ANY is set), else `find`; None when the pin cannot be met."""
    want = pin(root)
    if want is None or running() == tuple(want) or os.environ.get(ANY_ENV) == "1":
        return [sys.executable]
    return find(want)


def _stop(code: str, **kw) -> "None":
    sys.stdout.flush()
    print("FAILED: %s: %s" % (code, CODES[code].format(**kw)))
    sys.stdout.flush()
    raise SystemExit(EXIT_CODE)


def ensure(root, *, orig_argv: "list | None" = None) -> None:
    """Return when this interpreter is the pack's pinned version; otherwise re-run this command line on it (never returns), or stop."""
    try:
        want = pin(root)
    except ValueError as e:
        print("FAILED: python_version_pin_unreadable: %s" % e)
        raise SystemExit(EXIT_CODE)
    if want is None or running() == tuple(want):
        return
    kw = dict(want=label(want), have=label(running()), file=PIN_FILE, ANY_ENV=ANY_ENV)
    if os.environ.get(ANY_ENV) == "1":
        print("WARNING: python_version_any: " + CODES["python_version_any"].format(**kw))
        return
    if os.environ.get(REEXEC_ENV):
        _stop("python_version_reexec_mismatch", **kw)
    prefix = find(want)
    if prefix is None:
        _stop("python_version_missing", **kw)
    argv = list(orig_argv if orig_argv is not None else (getattr(sys, "orig_argv", None) or [sys.executable] + sys.argv)[1:])
    os.environ[REEXEC_ENV] = "1"
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(prefix[0], prefix + argv)


def banner(root) -> str:
    """One line for the top of a run: the interpreter, and the pin it was held to."""
    want = pin(root)
    return "python: %s (%s)%s" % (".".join(map(str, sys.version_info[:3])), sys.executable,
                                  ", pinned %s by %s" % (label(want), PIN_FILE) if want else ", no %s" % PIN_FILE)
