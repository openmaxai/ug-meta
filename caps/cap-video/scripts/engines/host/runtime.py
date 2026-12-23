"""A pack's locked dependencies, installed on the host when the pack is installed (agent-flow/engine#82;
docs/design/host-install-from-lock.md).

A release whose uv.lock locks a compiled wheel from a package index holds `scripts/host-env.json` (engines/release/bundle.py writes
it; it says only that the host installs the lock, and what the release checked): the host runs uv on the release's own
pyproject.toml and uv.lock, the owner's command,

    uv sync --frozen --no-dev --no-default-groups --no-install-project --no-install-package <each first-party package> --no-build

into the pack's own environment. The first-party packages are every package uv.lock takes from somewhere other than a package
index (git, a path, a URL: the engine, the kit, ug-protocol...), read from uv.lock (`first_party`), never listed by hand: they are
in the release's scripts/, as before (a host has no credentials for where they came from), and the pack's code imports them from
there. uv installs the rest, from the URLs and hashes uv.lock records, and fetches nothing from git. A compiled wheel fits one
platform and one Python, so it cannot be in a release every host gets; the host installs it, as a zylos component's
`npm install --omit=dev` installs from its lockfile.

    ensure(m, host, wheels=None) -> doc | None   the environment for this release, installed when it is not (post-install,
                                                 post-upgrade, the verb `runtime`); None when the release has no host-env.json
    python(m, host) -> path                      the interpreter the pack's command runs with (exec): the environment's, or,
                                                 with no host-env.json, this one (the host's python3), as before; raises EnvError
                                                 when the environment is not installed
    activate(env, python) -> env                 VIRTUAL_ENV and the environment's bin/ first on PATH, for that interpreter
    status(m, host) -> {env, ready} | None       for the doctor
    first_party(lock) -> [name]                  the packages of uv.lock (its text) not from a package index, sorted
    sync_args(skip) -> [arg]                     the `uv sync` arguments above (the release's per-platform check uses them too)
    get_uv(folder, environ) -> (path, error)     $UV when set; else the engine's own pinned uv in `folder`, fetched on first need
    uv_too_old(uv) -> message | None             None when `uv --version` is UV_MIN or newer; else why, and how to upgrade

Where: `<data folder>/host-env/<key>/`, `key` the first 16 hex of the sha256 of uv.lock, the Python X.Y and the machine. In the
data folder, not the pack's folder: `zylos upgrade` copies the pack's whole folder as its backup on every upgrade. Named by
content: an upgrade that locks the same dependencies uses the same environment, and the release zylos rolls back to finds its
own. The KEEP most recently used finished environments stay (using one again marks it used), this release's always among them.

How: `UV_PROJECT_ENVIRONMENT=<dir> uv sync ...` (above, `--python <this python3> --project <the release>`); the mark DONE is
written last, so a folder without it (an install cut short, even one with its bin/python) is removed and made again. No build on
the host: the release tool checked, from the lock, that each has a wheel for linux x86_64 and aarch64. One install at a time (a
lock file in host-env/). `uv sync --frozen` fetches each file from the URL uv.lock records (it reads no mirror or --find-links), so
a host that cannot reach the index uses `wheels`: `uv export --frozen` of the same set (no first-party package), then `uv venv`
and `uv pip install --require-hashes --no-deps --no-build --no-index --find-links <wheels>` (docs/design 3.5).

uv: the engine's own, fetched only when a release needs it (bill 12-12, agent-flow/engine!165; it replaces "uv is a
prerequisite of a host", which zylos-core would have had to install on every host). ensure() asks for uv only once it knows the
release has host-env.json and its environment is not installed, so a pure-Python pack never fetches it, and a host that only
installs those never has uv. Then uv UV_VERSION, the static linux build of uv's GitHub release (UV_URL), is downloaded once into
`<data folder>/host-env/.uv/<UV_VERSION>/uv`, refused unless its SHA-256 is the one in UV_SHA256 (the release's own `.sha256`
of the archive, the same as GitHub's asset digest), unpacked (the `uv` file alone) and renamed into place; reused while there.
Nothing else on the host changes: no PATH, no shell profile, no uv installer run, nothing outside the pack's data folder (which
`zylos uninstall --purge` removes). A newer uv is a change to UV_VERSION and UV_SHA256, never `latest` (as
engines/release/gitleaks.py pins gitleaks). $UV, when set, is used instead (an operator's uv; a host that cannot reach GitHub).
It must be UV_MIN or newer: older, the install fails saying the version found. 0.7.21 is the oldest uv with every flag the host
and the release use (`uv sync --python-platform`, the release's check, came in 0.7.21, astral-sh/uv#14320;
`--no-default-groups` 0.5.23; `--dry-run` with `--frozen` 0.6.15; `--no-install-project` and `--no-install-package` 0.3.3;
`--no-build` in `uv sync` 0.4.6: uv's changelogs/0.x.md). Stdlib only: it runs on the host's python3 before any environment is.
"""

from __future__ import annotations

import fcntl
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

FILE = Path("scripts") / "host-env.json"      # written by engines/release/bundle.py (HOST_ENV): this release installs its lock
LOCK, PROJECT = "uv.lock", "pyproject.toml"   # the release's own, read by uv sync
FOLDER = "host-env"                           # in the install's data folder
DONE = ".complete"                            # written last: the environment is whole
KEEP = 3                                      # finished environments kept, the most recently used (this release's among them)
TIMEOUT = 1800                                # seconds one uv step may take (a first install downloads hundreds of MB)
TAIL = 20
UV_INSTALL = "curl -LsSf https://astral.sh/uv/install.sh | sh"
UV_MIN = (0, 7, 21)                           # the oldest uv with every flag used here and by the release (module docstring)
UV_VERSION = "0.9.17"                         # the uv the host fetches (released 2025-12-09; the one the CI templates use)
UV_SHA256 = {                                 # uv-<target>.tar.gz.sha256 of that release (= GitHub's asset digest)
    "x86_64": "ab616c1851e7b1ed377a9ff3997dcee184bea7eda0b20bc8607abba6c469cbad",    # x86_64-unknown-linux-musl (static)
    "aarch64": "f6f48a301f8e855765af42ef50257af0cebc9c5439dfdcbc188142941aea45ca",   # aarch64-unknown-linux-musl (static)
}
UV_URL = "https://github.com/astral-sh/uv/releases/download/{v}/uv-{m}-unknown-linux-musl.tar.gz"
UV_DIR = ".uv"                                # in host-env/: the engine's own uv, one folder per UV_VERSION


class EnvError(RuntimeError):
    """The pack's environment is not installed: what to run says the message."""


def _pyver() -> str:
    return f"{sys.version_info[0]}.{sys.version_info[1]}"


def key(text: bytes, python: str, machine: str) -> str:
    return hashlib.sha256(text + b"\0" + python.encode() + b"\0" + machine.encode()).hexdigest()[:16]


def first_party(lock: str) -> list[str]:
    """The packages of uv.lock (its text) that do not come from a package index (`source` without `registry`: git, a path, a
    directory, a URL, the project itself), sorted. They ship in the release's scripts/; the host installs none of them."""
    pkgs = tomllib.loads(lock).get("package", [])
    return sorted({p["name"] for p in pkgs if isinstance(p, dict) and "name" in p
                   and "registry" not in (p.get("source") or {})})


def sync_args(skip: list[str]) -> list[str]:
    """`uv sync` of the lock as it is (`--frozen`), runtime dependencies only (no dependency group: `--no-dev` and any
    `default-groups`), without the project and the packages `skip` names (first_party)."""
    return ["sync", "--frozen", "--no-dev", "--no-default-groups", "--no-install-project",
            *[a for n in skip for a in ("--no-install-package", n)]]


def wanted(m) -> Path | None:
    """The release's host-env.json, or None when it has none (nothing to install: the pack runs as before)."""
    p = m.root / FILE
    return p if p.is_file() else None


def where(m, host) -> Path | None:
    """The folder of this release's environment (it may not exist yet); None with no host-env.json."""
    if wanted(m) is None:
        return None
    lock = m.root / LOCK
    text = lock.read_bytes() if lock.is_file() else b""
    return host.data_dir(m.install_name) / FOLDER / key(text, _pyver(), platform.machine())


def _machine() -> str | None:
    """UV_SHA256's key for this host, None when uv is not pinned for it (not linux, or another architecture)."""
    if platform.system() != "Linux":
        return None
    arch = {"amd64": "x86_64", "arm64": "aarch64"}.get(platform.machine().lower(), platform.machine().lower())
    return arch if arch in UV_SHA256 else None


def fetch(url: str) -> bytes:
    """curl when the host has it (it uses the system's certificates), else urllib (engines/release/gitleaks.py's). Either way
    bounded (R5 P3-8): a host whose packets to GitHub are dropped fails in about two minutes, not after curl's and then
    urllib's long timeouts with the install lock held. The bound is on a stall, not on the whole download (R6 P3-10): curl gives
    up when under 10 kB/s for 30 s, so a slow host still gets the ~22 MB archive. Any failure is an OSError (a cut-short body
    included, R5 P3-7)."""
    if shutil.which("curl"):
        got = subprocess.run(["curl", "-fsSL", "--connect-timeout", "15", "--retry", "3", "--retry-max-time", "120",
                              "--speed-limit", "10000", "--speed-time", "30", url], capture_output=True)
        if got.returncode != 0:                                 # not tried again with urllib: it would wait as long again
            raise OSError(f"curl exit {got.returncode}: {got.stderr.decode(errors='replace').strip()[-300:]}")
        return got.stdout
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=30) as r:     # noqa: S310 (a fixed https address)
            return r.read()
    except OSError:
        raise
    except Exception as e:                                      # http.client.IncompleteRead and the like are not OSErrors
        raise OSError(f"{type(e).__name__}: {e}") from e


def own_uv(folder: Path) -> Path:
    """Where the engine's own uv is (or will be): host-env/.uv/<UV_VERSION>/uv."""
    return folder / UV_DIR / UV_VERSION / "uv"


def get_uv(folder: Path, environ: Mapping[str, str] | None = None) -> tuple[str | None, str | None]:
    """(uv, None), or (None, why not). $UV when set (it must be executable); else the engine's own uv in `folder` (host-env/),
    fetched now when it is not there: checked against UV_SHA256 before anything is unpacked, a wrong one refused and nothing
    kept. Older pinned versions in host-env/.uv/ are removed once this one is in place. Called with the install lock held."""
    environ = os.environ if environ is None else environ
    if environ.get("UV"):
        if os.access(environ["UV"], os.X_OK):
            return environ["UV"], None
        return None, f"$UV is {environ['UV']!r}, not an executable file / $UV 指向的不是可执行文件"
    exe = own_uv(folder)
    if exe.is_file() and os.access(exe, os.X_OK):
        return str(exe), None
    arch = _machine()
    if arch is None:
        return None, (f"the engine has no uv for {platform.system()} {platform.machine()} (it fetches uv {UV_VERSION} for linux "
                      f"{' and '.join(UV_SHA256)} only): set $UV to a uv {'.'.join(map(str, UV_MIN))} or newer / "
                      f"这台主机的系统或架构没有引擎固定的 uv：设 $UV 指向一个 uv")
    url = UV_URL.format(v=UV_VERSION, m=arch)
    try:
        data = fetch(url)
    except Exception as e:                                      # whatever the download raised: refused with how, never a crash
        return None, (f"cannot download uv {UV_VERSION} ({url}): {e}. A host that cannot reach GitHub: set $UV to a uv "
                      f"{'.'.join(map(str, UV_MIN))} or newer / 下载不了 uv {UV_VERSION}：主机连不上 GitHub 时设 $UV 指向一个 uv")
    got = hashlib.sha256(data).hexdigest()
    if got != UV_SHA256[arch]:
        return None, (f"the uv {UV_VERSION} download for linux {arch} ({url}) has SHA-256 {got}, not the pinned "
                      f"{UV_SHA256[arch]}: refused, nothing kept / 下载的 uv 校验和不对，拒绝使用，什么都没留")
    part = exe.with_name(f"uv.part{os.getpid()}")
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            body = tar.extractfile(f"uv-{arch}-unknown-linux-musl/uv")
            if body is None:
                raise KeyError("uv is not a file")
            exe.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(body.read())
        part.chmod(0o755)
        part.replace(exe)                                       # whole or not there: never a half-written uv at `exe`
    except (KeyError, tarfile.TarError, OSError) as e:
        part.unlink(missing_ok=True)
        return None, f"the uv {UV_VERSION} archive cannot be unpacked ({type(e).__name__}: {e}): refused / uv 的压缩包解不开"
    for d in (folder / UV_DIR).iterdir():                       # an earlier pin's uv (a release still on it fetches it again)
        if d.is_dir() and d.name != UV_VERSION:
            shutil.rmtree(d, ignore_errors=True)
    return str(exe), None


def uv_too_old(uv: str) -> str | None:
    """None when `uv --version` says UV_MIN or newer; else the reason (the version found, or that none could be read)."""
    want = ".".join(map(str, UV_MIN))
    try:
        p = subprocess.run([uv, "--version"], capture_output=True, text=True, timeout=60)
        said = (p.stdout or "").strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        said = f"{type(e).__name__}: {e}"
    m = re.match(r"uv (\d+)\.(\d+)\.(\d+)", said)
    if m and tuple(int(x) for x in m.groups()) >= UV_MIN:
        return None
    found = f"uv {m.group(1)}.{m.group(2)}.{m.group(3)}" if m else f"no version from `{uv} --version` ({said[:80]!r})"
    return (f"{found} at {uv}: uv {want} or newer is needed (the flags the engine passes uv came in {want}). Upgrade uv "
            f"(`uv self update`, or `{UV_INSTALL}`) / uv 版本太旧（{found}），至少要 {want}：先升级 uv（`uv self update`）")


def _ready(d: Path) -> bool:
    """One predicate for "installed", used by python(), status() and ensure(): the mark and the interpreter both there."""
    return (d / DONE).is_file() and (d / "bin" / "python").exists()


def _fix(m) -> str:
    return f"python3 {m.root / 'scripts' / 'host.py'} runtime"


def python(m, host) -> str:
    """The interpreter the pack's command runs with. Raises EnvError when the release needs an environment not installed."""
    d = where(m, host)
    if d is None:
        return sys.executable
    if not _ready(d):
        raise EnvError(f"{m.install_name} {m.version}: its dependencies (uv.lock) are not installed on this host "
                       f"({d}): run `{_fix(m)}` (the post-install hook does it; its output says why it failed) / "
                       f"{m.install_name} {m.version} 的依赖（uv.lock）还没装到这台主机上：跑 `{_fix(m)}`")
    return str(d / "bin" / "python")


def activate(env: Mapping[str, str], python_path: str) -> dict[str, str]:
    """`env` as an activated environment's: VIRTUAL_ENV, and its bin/ first on PATH (a subprocess that runs `python` gets it).
    The host's own interpreter (no environment): `env` unchanged."""
    out = dict(env)
    if python_path == sys.executable:
        return out
    d = Path(python_path).parent.parent
    out["VIRTUAL_ENV"] = str(d)
    out["PATH"] = str(d / "bin") + os.pathsep + out.get("PATH", "")
    return out


def status(m, host) -> dict | None:
    d = where(m, host)
    if d is None:
        return None
    return {"env": str(d), "ready": _ready(d)}


def _tail(p: subprocess.CompletedProcess) -> list[str]:
    return ((p.stdout or "") + (p.stderr or "")).strip().splitlines()[-TAIL:]


def _used(d: Path) -> float:
    return (d / DONE).stat().st_mtime


def _prune(folder: Path, current: Path) -> None:
    done = sorted((d for d in folder.iterdir() if d.is_dir() and d != current and (d / DONE).is_file()), key=_used, reverse=True)
    for d in done[KEEP - 1:]:
        shutil.rmtree(d, ignore_errors=True)
    for d in folder.iterdir():                # what an install cut short left (no other install runs: we hold the lock)
        if d.is_dir() and d != current and d.name != UV_DIR and not (d / DONE).is_file():
            shutil.rmtree(d, ignore_errors=True)


def _steps(uv: str, m, d: Path, skip: list[str], wheels: Path | None, folder: Path) -> list[list[str]]:
    if wheels is None:
        return [[uv, *sync_args(skip), "--no-build", "--python", sys.executable, "--project", str(m.root)]]
    req = folder / f".{d.name}.wheels.txt"    # the same set, from the same lock, for a folder of wheels (no index)
    return [[uv, "export", "--frozen", "--no-dev", "--no-default-groups", "--no-emit-project",
             *[a for n in skip for a in ("--no-emit-package", n)], "--no-header", "--format", "requirements-txt",
             "--project", str(m.root), "-o", str(req)],
            [uv, "venv", "--no-project", "--python", sys.executable, str(d)],
            [uv, "pip", "install", "--python", str(d / "bin" / "python"), "--require-hashes", "--no-deps", "--no-build",
             "--no-index", "--find-links", str(wheels), "-r", str(req)]]


def ensure(m, host, wheels: Path | None = None) -> dict | None:
    """This release's environment, installed when it is not. None with no host-env.json; else {rc, env, installed,
    first_party, tail[, error]}: rc 0 installed or already there, 1 not (nothing half made is left)."""
    if wanted(m) is None:
        return None
    d = where(m, host)
    out = {"rc": 0, "env": str(d), "installed": False, "first_party": [], "tail": []}
    missing = [n for n in (LOCK, PROJECT) if not (m.root / n).is_file()]
    if missing:
        return {**out, "rc": 1, "error": f"the release has scripts/host-env.json but no {' and '.join(missing)}: it cannot be "
                f"installed; install a release the engine's release tool built / 发布物缺 {' 和 '.join(missing)}，装不了"}
    skip = first_party((m.root / LOCK).read_text(encoding="utf-8"))
    out["first_party"] = skip
    folder = d.parent
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if _ready(d):
            os.utime(d / DONE)                # used again: the newest, so pruning keeps it (a rollback finds it)
            return out
        uv, why = get_uv(folder)             # only here: a release with host-env.json whose environment is not installed
        if uv is None:
            return {**out, "rc": 1, "error": (
                f"{m.install_name} cannot install the dependencies its uv.lock locks: no uv: {why}. Then run `{_fix(m)}`. / "
                f"{m.install_name} 装不了 uv.lock 锁住的依赖（没有 uv），修好后跑 `{_fix(m)}`。")}
        old = uv_too_old(uv)
        if old:
            return {**out, "rc": 1, "error": f"{m.install_name} cannot install its dependencies (uv.lock): {old}; then run "
                                             f"`{_fix(m)}` / 然后跑 `{_fix(m)}`"}
        if d.exists():
            shutil.rmtree(d)
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        env["UV_PROJECT_ENVIRONMENT"] = str(d)
        steps = _steps(uv, m, d, skip, wheels, folder)
        try:
            for argv in steps:
                try:
                    p = subprocess.run(argv, cwd=folder, env=env, capture_output=True, text=True, timeout=TIMEOUT)
                    rc, tail = p.returncode, _tail(p)
                except (OSError, subprocess.TimeoutExpired) as e:
                    rc, tail = 1, [f"{type(e).__name__}: {e}"]
                out["tail"] = tail
                if rc != 0:
                    shutil.rmtree(d, ignore_errors=True)
                    return {**out, "rc": 1, "error": (
                        f"`uv {argv[1]}` failed for {m.install_name} {m.version} on this host (Python {_pyver()}, "
                        f"{platform.machine()}): its last lines are in `tail`. Fix it and run `{_fix(m)}` (a host that cannot "
                        "reach the package index: `--wheels DIR`, a folder of the wheels) / 依赖没装上，看 `tail`，修好后重跑上面的命令")}
        finally:
            for f in folder.glob(f".{d.name}.wheels.txt"):
                f.unlink(missing_ok=True)
        (d / DONE).write_text(json.dumps({"key": d.name, "python": _pyver(), "machine": platform.machine(),
                                          "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n",
                              encoding="utf-8")
        _prune(folder, d)
    return {**out, "installed": True}
