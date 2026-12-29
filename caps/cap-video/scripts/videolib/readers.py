"""Where the readers run: the libraries with compiled parts (in pyproject.toml's dependencies: OpenCV, PySceneDetect, RapidOCR,
faster-whisper, Pillow, numpy, av) are imported only by the workers (videolib/workers/), each run as a child process of this
Python. This process never imports them: what is installed is asked of that child. On a host they come with the pack: the host
installs them, as the release lists them, into the pack's own environment, and `openmax-video` runs the verbs in it (engine v0.8.0); when they
are missing, `install()` says what to do.
"""

from __future__ import annotations

import functools
import json
import subprocess
import sys

from videolib.errors import CLI

PROBE = ("import importlib.metadata as m, importlib.util as u, json, sys\n"
         "def v(d):\n"
         "    try:\n"
         "        return m.version(d)\n"
         "    except m.PackageNotFoundError:\n"
         "        return None\n"
         "print(json.dumps({n: (v(n.split('=')[1]) if '=' in n else True) if u.find_spec(n.split('=')[0]) else None"
         " for n in sys.argv[1:]}))")


def python() -> str:
    return sys.executable


def install() -> str:
    """What gets the readers: a bare Python (not a virtual environment) is not the pack's environment, so the verbs go through
    the pack's command; in the pack's environment they were not installed, so the host installs them again."""
    if sys.prefix == sys.base_prefix:
        return f"run the verbs as {CLI} (it runs in the pack's own environment, which has the readers)"
    return "python3 scripts/host.py runtime (in a checkout: uv sync --locked)"


def run(args: list[str], timeout: float, **kw) -> subprocess.CompletedProcess:
    """A worker (a path under videolib/workers/ and its arguments) run by the readers' Python."""
    return subprocess.run([python(), "-I", *map(str, args)], capture_output=True, text=True, errors="replace", timeout=timeout, **kw)


@functools.lru_cache(maxsize=None)
def _have(py: str, names: tuple[str, ...]) -> dict:
    try:
        r = subprocess.run([py, "-I", "-c", PROBE, *names], capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout) if r.returncode == 0 else {}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def missing(*modules: str) -> list[str]:
    """The modules among `modules` the readers' Python does not have."""
    got = _have(python(), modules)
    return [m for m in modules if not got.get(m)]


def version(module: str, dist: str) -> str | None:
    """The installed version of distribution `dist` when the readers' Python has module `module`, else None."""
    return _have(python(), (f"{module}={dist}",)).get(f"{module}={dist}") or None
