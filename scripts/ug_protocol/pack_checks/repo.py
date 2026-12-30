"""Dependency checks."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.parse
from pathlib import Path

from .common import Finding, mainline, read

# --------------------------------------------------------------------------------------------------------------- verify-deps

OWN_GROUPS = ("/ug/", "/agent-flow/")   # the base and the packs: known by the path of the git URL, not by its host
RELEASE = re.compile(r"v\d+\.\d+\.\d+")
KIT, KIT_DEV, ENGINE = "agent-flow-kit", "agent-flow-kit-dev", "agent-flow-engine"
NODE_ENGINE = "@agent-flow/engine"
NODE_VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")


def own(url: str) -> bool:
    return urllib.parse.urlsplit(url).path.startswith(OWN_GROUPS)


def _engine():
    from engines.host import runtime
    from engines.release import bundle

    return runtime, bundle


# The two platforms targeted by the compiled dependency check: not redeclared, reused from the engine's own TARGETS (what its release-time check
# actually runs against, docs/design/host-install-from-lock.md 3.3 节、第六节第 2 条：linux x86_64 / aarch64, manylinux_2_28,
# the running Python), so a future target change there changes this check too instead of silently drifting from it.
def _linux_arches() -> tuple[str, ...]:
    return tuple(t.split("-", 1)[0] for t in _engine()[1].TARGETS)


# A required-environments entry covering a linux arch: both markers present, any order/spacing/quoting (uv's own example,
# engine docs/design/host-install-from-lock.md: `sys_platform == 'linux' and platform_machine == 'x86_64'`).
LINUX_MARK = "sys_platform=='linux'"
DRY_RUN_TIMEOUT = 120


def lock_packages(root: Path) -> dict[str, dict]:
    text = read(root, "uv.lock")
    if text is None:
        return {}
    return {p["name"]: p for p in tomllib.loads(text).get("package", []) if "name" in p}


def lock_entries(root: Path) -> list[dict]:
    """Every [[package]] of uv.lock with a name, in order: a distribution resolved differently per marker has one entry per
    resolution, which lock_packages (one per name, the last) does not show."""
    text = read(root, "uv.lock")
    if text is None:
        return []
    return [p for p in tomllib.loads(text).get("package", []) if "name" in p]


def git_source(pkg: dict) -> tuple[str, dict[str, str], str] | None:
    """(url without query, {tag|rev|branch|subdirectory: value}, sha) of a git-sourced lock entry, or None."""
    src = pkg.get("source", {}).get("git")
    if not src:
        return None
    url, _, sha = src.partition("#")
    parts = urllib.parse.urlsplit(url)
    q = {k: v[0] for k, v in urllib.parse.parse_qs(parts.query).items()}
    return urllib.parse.urlunsplit(parts._replace(query="")), q, sha


def _url_has_credentials(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return "@" in urllib.parse.urlsplit(value).netloc
    except ValueError:
        return True


def _lock_command(filename: str) -> str:
    project = Path(filename).parent
    return "uv lock" if project == Path(".") else f"uv lock --project {project}"


def _git_dependencies(py: dict, filename: str) -> list[Finding]:
    f: list[Finding] = []
    main = mainline()
    command = _lock_command(filename)
    for name, src in py.get("tool", {}).get("uv", {}).get("sources", {}).items():
        if not isinstance(src, dict) or not own(str(src.get("git", ""))):
            continue
        if "@" in urllib.parse.urlsplit(src["git"]).netloc:
            f.append(Finding(filename, f"{name}：依赖 URL 带凭据：删掉 URL 里的凭据，改用 Git 凭据助手或 .netrc"))
        if "tag" in src:
            if not RELEASE.fullmatch(src["tag"]):
                f.append(Finding(filename, f"{name}：tag {src['tag']!r} 不是 vX.Y.Z：换成已发布的 vX.Y.Z tag，再跑 {command}"))
        elif main:
            f.append(Finding(filename, f"{name}：主线上内部依赖没钉发布 tag：改用 tag = \"vX.Y.Z\" 并运行 {command}"))
    groups = [py.get("project", {}).get("dependencies", [])] + list(py.get("dependency-groups", {}).values())
    for spec in (s for g in groups for s in g if isinstance(s, str)):
        m = re.search(r"git\+(\S+?)(?:#|\s|$)", spec)
        if not m or not own(m.group(1)):
            continue
        url, ref = m.group(1), ""
        head, at, tail = url.rpartition("@")
        if at and "/" not in tail:
            url, ref = head, tail
        if "@" in urllib.parse.urlsplit(url).netloc:
            f.append(Finding(filename, f"{spec.split()[0]}：依赖 URL 带凭据，删掉凭据并改用 Git 凭据助手或 .netrc"))
        if not RELEASE.fullmatch(ref) and main:
            f.append(Finding(filename, f"{spec.split()[0]}：主线上内部依赖的 URL 没钉发布 tag，改用 @vX.Y.Z 并运行 {command}"))
    return f


def _locked_release_tags(pkgs: dict[str, dict], filename: str) -> list[Finding]:
    f: list[Finding] = []
    project = Path(filename).parent
    manifest = project / "pyproject.toml"
    command = _lock_command(filename)
    if os.environ.get("CI_COMMIT_TAG"):
        for name, pkg in sorted(pkgs.items()):
            g = git_source(pkg)
            if g and own(g[0]) and not RELEASE.fullmatch(g[1].get("tag") or g[1].get("rev") or ""):
                f.append(Finding(filename, f"tag 流水线：{name} 没锁在发过版的 tag 上：在 {manifest} 钉发布 tag，再运行 {command}"))
    return f


def _node_deps(root: Path, host: str) -> list[Finding]:
    findings = [
        Finding(name, f"Node 包的根目录不能有 {name}。协议检查工具的 pyproject.toml 和 uv.lock 放在 tools/checks/。")
        for name in ("pyproject.toml", "uv.lock", ".python-version") if os.path.lexists(root / name)
    ]
    tools = root / "tools/checks"
    py = read(tools, "pyproject.toml")
    if py is not None:
        findings += _git_dependencies(tomllib.loads(py), "tools/checks/pyproject.toml")
    if os.environ.get("CI_COMMIT_TAG"):
        findings += _locked_release_tags(lock_packages(tools), "tools/checks/uv.lock")
    manifest = read(root, "package.json")
    try:
        package = json.loads(manifest) if manifest is not None else None
    except ValueError:
        package = None
    declared = package.get("dependencies") if isinstance(package, dict) else None
    version = declared.get(NODE_ENGINE) if isinstance(declared, dict) else None
    exact = isinstance(version, str) and NODE_VERSION.fullmatch(version)
    if not exact:
        findings.append(Finding("package.json", f"在 dependencies 中把 {NODE_ENGINE} 钉到精确的 X.Y.Z 版本。"))

    if isinstance(package, dict):
        for key in ("dependencies", "devDependencies", "optionalDependencies"):
            group = package.get(key)
            if isinstance(group, dict) and any(_url_has_credentials(value) for value in group.values()):
                findings.append(Finding("package.json", f"{key} 的依赖 URL 带凭据：请移除用户名和密码。"))

    npmrc = read(root, ".npmrc") or ""
    for number, line in enumerate(npmrc.splitlines(), 1):
        key, separator, value = line.strip().partition("=")
        if not separator or key.lstrip().startswith(("#", ";")):
            continue
        key = key.strip().rsplit(":", 1)[-1]
        if key in ("_authToken", "_auth", "_password") and not re.fullmatch(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}", value.strip()):
            findings.append(Finding(".npmrc", f"第 {number} 行的认证设置必须只引用一个环境变量。"))

    filename = "package-lock.json"
    lock_text = read(root, filename)
    if lock_text is None:
        return findings + [Finding(filename, "缺少或无法读取 package-lock.json。运行 npm install 后提交锁文件。")]
    try:
        lock = json.loads(lock_text)
    except ValueError:
        lock = None
    packages = lock.get("packages") if isinstance(lock, dict) else None
    if not isinstance(packages, dict) or lock.get("lockfileVersion") not in (2, 3):
        return findings + [Finding(filename, "package-lock.json 缺少有效的版本或 packages。运行 npm install 后提交锁文件。")]

    if any(isinstance(entry, dict) and _url_has_credentials(entry.get("resolved")) for entry in packages.values()):
        findings.append(Finding(filename, "resolved 的依赖 URL 带凭据：请移除用户名和密码，再运行 npm install。"))

    locked_root = packages.get("")
    locked_deps = locked_root.get("dependencies") if isinstance(locked_root, dict) else None
    engine = packages.get(f"node_modules/{NODE_ENGINE}")
    locked_version = engine.get("version") if isinstance(engine, dict) else None
    locked_pin = locked_deps.get(NODE_ENGINE) if isinstance(locked_deps, dict) else None
    if exact and (locked_pin != version or locked_version != version):
        findings.append(Finding(filename, f"{NODE_ENGINE} 的锁定版本必须与 package.json 的 {version} 一致。运行 npm install。"))
    need = json.loads(host).get("engine")
    if (isinstance(need, str) and NODE_VERSION.fullmatch(need)
            and isinstance(locked_version, str) and NODE_VERSION.fullmatch(locked_version)
            and _ver(need) > _ver(locked_version)):
        findings.append(Finding("host.json", f"engine {need} 比 package-lock.json 锁的引擎 {locked_version} 新："
                                f"升引擎依赖，或把 engine 改成 {locked_version}"))
    return findings


def deps(root: Path) -> list[Finding]:
    if (root / "package.json").is_file():
        from .. import contract_check

        host_manifest = read(root, "host.json")
        if host_manifest is not None and contract_check.node_only(host_manifest):
            return _node_deps(root, host_manifest)
    f: list[Finding] = []
    pv = (read(root, ".python-version") or "").strip()
    if pv != "3.12":
        f.append(Finding(".python-version", f".python-version 当前是 {pv or '缺失'}：将文件内容设为 3.12"))
    text = read(root, "pyproject.toml")
    if text is None:
        return f + [Finding("pyproject.toml", "缺少 pyproject.toml：在包根添加 [project] 和项目依赖声明，再运行 uv lock")]
    py = tomllib.loads(text)
    if py.get("project", {}).get("requires-python") != ">=3.12":
        f.append(Finding("pyproject.toml", '[project] requires-python 缺失或不符合要求：写成 requires-python = ">=3.12"'))
    if read(root, "uv.lock") is None:
        f.append(Finding("uv.lock", "没有 uv.lock：`uv lock` 后提交"))
    f += _git_dependencies(py, "pyproject.toml")
    pkgs = lock_packages(root)
    kit, dev = (git_source(pkgs[n]) if n in pkgs else None for n in (KIT, KIT_DEV))
    if kit and dev and kit[2] != dev[2]:
        f.append(Finding("uv.lock", f"{KIT_DEV} 锁在 {dev[2][:12]}，{KIT} 锁在 {kit[2][:12]}：kit-dev 那一行改成引擎钉的 kit tag（uv 不报这个错）"))
    project = next((p for p in pkgs.values() if p.get("source", {}).get("virtual") == "."), None)
    closure = runtime_closure(pkgs, project) if project else []
    # Every compiled (not provably pure Python) package in the runtime closure. The PyPI exception is for registry packages only:
    # one from a URL or path source is refused here outright and does not go on to the registry-only checks in _r5_compiled (uv
    # records `wheels` for a direct URL or path wheel and `uv lock --check` passes, so this is reachable). A git source never gets
    # here: uv refuses to parse a uv.lock that gives it `wheels`, and `make verify-deps` runs `uv lock --check` first; a git source
    # that would build something compiled is caught by the engine's own release-time check (impure() + direct_url.json,
    # docs/design/host-install-from-lock.md 3.3 节).
    native_registry: list[str] = []
    for name in closure:
        pkg = pkgs[name]
        if not is_compiled(pkg):
            continue
        if "registry" not in pkg.get("source", {}):
            f.append(Finding("pyproject.toml", f"运行时依赖里的编译包 {name}（{pkg.get('version')}）不是来自包索引（registry）："
                                                      "URL/路径来源的编译包没有 PyPI 例外（git 来源 uv 本身就拒），换成 PyPI 上的版本，"
                                                      "或者去掉它"))
            continue
        native_registry.append(name)
    if native_registry:
        f += _r5_compiled(root, py, pkgs, closure, native_registry)
    f += _locked_release_tags(pkgs, "uv.lock")
    host = read(root, "host.json")
    eng = pkgs.get(ENGINE, {}).get("version")
    if host is not None and eng:
        try:
            need = json.loads(host).get("engine", "")
        except ValueError:
            need = ""
        if need and _ver(need) > _ver(eng):
            f.append(Finding("host.json", f"engine {need} 比 uv.lock 锁的引擎 {eng} 新：升引擎依赖，或把 engine 改成 {eng}"))
    return f


def _r5_compiled(root: Path, py: dict, pkgs: dict[str, dict], closure: list[str], native_registry: list[str]) -> list[Finding]:
    """Check the full runtime closure when it includes a compiled wheel. The engine's host install then fetches the *whole* closure itself from
    uv.lock's recorded URLs (no credentials, no index settings, PyPI only) and, with no build on the host, every one of them must
    have a wheel for each of TARGETS: both are whole-closure properties, not the compiled package's own.
    ① and ② use the engine's own functions (`other_index`, `TARGETS`, `runtime.sync_args`/`first_party`), ② through a real
    (offline) `uv sync --dry-run --no-build`, not a wheel-filename guess: uv itself reads the tag (manylinux/musllinux,
    cp/abi3/py3, a compound platform tag such as `manylinux_2_28_aarch64.macosx_11_0_x86_64`), the same judgment the engine's
    release makes. ③ (required-environments) is the template's own rule; it only reads the engine's TARGETS for the arches."""
    f: list[Finding] = []
    compiled = "、".join(native_registry)
    for name in native_registry:
        if not wheel_filenames(pkgs[name]):
            f.append(Finding("pyproject.toml", f"运行时依赖里的编译包 {name}（{pkgs[name].get('version')}）只有 sdist、没有轮子："
                                                      "主机不会编译 sdist，换成有预编译轮子的 PyPI 版本并运行 uv lock，或移除该依赖"))
    try:
        engine_runtime, engine_bundle = _engine()
    except ImportError as e:
        return f + [Finding("pyproject.toml", f"导入不了引擎（{e}），查不了运行时依赖闭包里有编译轮子的 {compiled}："
                                                     "先跑 `make install-tools`（按 uv.lock 装上 agent-flow-engine），再跑这个检查")]
    lock_text = read(root, "uv.lock") or ""
    foreign = engine_bundle.other_index(lock_text, {_norm_name(n) for n in closure})
    if foreign:
        f.append(Finding("pyproject.toml", f"运行时依赖闭包里不是来自 PyPI 的包：{'、'.join(foreign)}。闭包里有编译轮子的 "
                                                  f"{compiled}，主机会把整条闭包都按 uv.lock 记的地址自己取，没有凭据、"
                                                  "只读 PyPI：将列出的包换成 PyPI 来源并运行 uv lock，或移除引入编译轮子的运行时依赖"))
    covered = required_environments(py)
    missing_env = [a for a in _linux_arches() if a not in covered]
    if missing_env:
        f.append(Finding("pyproject.toml", f"pyproject.toml 的 [tool.uv] required-environments 没盖住 {'、'.join(missing_env)}："
                                                  f"为缺少的架构补上 sys_platform == 'linux' 和 platform_machine 条件，再运行 uv lock（编译包：{compiled}）"))
    try:
        problems = _check_install_targets(root, lock_text, engine_runtime, engine_bundle)
    except _CannotDryRun as e:
        return f + [Finding("pyproject.toml", f"跑不了运行时依赖闭包的离线干跑（闭包里有编译轮子的 {compiled}）：{e}；处理上述原因后重跑 verify-deps")]
    cp = f"cp{sys.version_info[0]}{sys.version_info[1]}"
    for problem in problems:
        f.append(Finding("pyproject.toml", f"uv 对运行时依赖闭包的离线干跑装不上（--dry-run --no-build --python-platform，和引擎"
                                                  f"发版时跑的一样）：{problem}。闭包里有编译轮子的 {compiled}。换一个 linux x86_64 和 "
                                                  f"aarch64 两个平台都有 manylinux_2_28 / {cp} 轮子的版本，`uv lock` 后重跑；或者去掉它"))
    return f


def runtime_closure(pkgs: dict[str, dict], project: dict) -> list[str]:
    """The packages a host gets: the project's runtime dependencies (with the extras they name), and theirs; never a dev group."""
    seen: set[str] = set()
    todo = list(project.get("dependencies", []))
    while todo:
        d = todo.pop()
        name = d.get("name")
        if name in seen or name not in pkgs:
            continue
        seen.add(name)
        pkg = pkgs[name]
        todo += pkg.get("dependencies", [])
        for extra in d.get("extra", []):
            todo += pkg.get("optional-dependencies", {}).get(extra, [])
    return sorted(seen)


def wheel_filenames(pkg: dict) -> list[str]:
    """A registry or URL wheel names its file in `url`; a path wheel in `filename` (uv 0.9.17)."""
    return [w["url"].rsplit("/", 1)[-1] if "url" in w else w.get("filename", "") for w in pkg.get("wheels", [])]


def is_compiled(pkg: dict) -> bool:
    """True when the lock entry is not provably pure Python: any non-`*-none-any.whl` wheel (next to a pure wheel uv installs the
    compiled one for the host's platform when there is one, e.g. charset-normalizer 3.4.4). A registry package with an sdist and no
    wheel also counts: nothing in uv.lock proves what building it makes. A git source has no wheel info (engine, kit, protocol are
    built from source; uv never gives a git source a `wheels` array and refuses to parse a uv.lock that does), so it is never judged
    compiled here. A direct URL or path wheel does get a `wheels` entry (a path one names its file in `filename`, not `url`) and is
    judged by it like any other; deps() then refuses a compiled one for not being from a registry."""
    wheels = wheel_filenames(pkg)
    if not wheels:
        return "registry" in pkg.get("source", {})
    return not all(w.endswith("-none-any.whl") for w in wheels)


def _norm_name(name: str) -> str:
    """PEP 503 normalization, as the engine's own (private) bundle._norm does: a distinct name so it is never confused with the
    marker-normalizer `_norm` below."""
    return re.sub(r"[-_.]+", "-", name).lower()


class _CannotDryRun(Exception):
    """The dry run itself could not run on this machine (not: a dependency cannot install). The message says how to fix it."""


def _check_install_targets(root: Path, lock_text: str, engine_runtime, engine_bundle) -> list[str]:
    """A copy of the engine's own per-target check (engines/release/bundle._check_targets) with `--offline` added: a `--no-build`
    `uv sync --dry-run` for each of engine_bundle.TARGETS, so a manylinux/musllinux/cp-tag mismatch is judged by uv itself, exactly
    as the engine's release does it (docs/design/host-install-from-lock.md 3.3 节). The engine's function is private and reads the
    index, hence the copy; it builds its argv from the same engine_runtime.sync_args/first_party, so only the loop is duplicated.
    `--offline` keeps it off the network and changes nothing it can conclude: a `--frozen` dry run
    reads only uv.lock (every file's name and hash is in it), so it needs neither the network nor uv's local cache (it passes with
    an empty UV_CACHE_DIR). Before it, the engine's own uv version check (engine_runtime.uv_too_old), as the release does.
    Returns one string per target uv refuses, carrying uv's own explanation; raises _CannotDryRun when it cannot run at all."""
    uv = shutil.which("uv")
    if not uv:
        raise _CannotDryRun("uv 不在 PATH 上：先跑 `make install-tools`（或照 uv 官方文档装 uv），再跑这个检查")
    old = engine_runtime.uv_too_old(uv)
    if old:
        raise _CannotDryRun(old)
    skip = engine_runtime.first_party(lock_text)
    args = engine_runtime.sync_args(skip)
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    problems: list[str] = []
    for target in engine_bundle.TARGETS:
        with tempfile.TemporaryDirectory(prefix="verify-deps-dry-") as dry:
            argv = [uv, *args, "--dry-run", "--no-build", "--python-platform", target, "--python", sys.executable, "--offline"]
            try:
                p = subprocess.run(argv, cwd=root, capture_output=True, text=True, timeout=DRY_RUN_TIMEOUT,
                                   env={**env, "UV_PROJECT_ENVIRONMENT": str(Path(dry) / "env")})
            except subprocess.TimeoutExpired:
                raise _CannotDryRun(f"{target} 上的 uv 干跑 {DRY_RUN_TIMEOUT} 秒没跑完（超时）：离线干跑只读 uv.lock，正常几秒内结束；"
                                    "先看机器是不是太忙、uv 是不是卡住，再重跑这个检查") from None
        if p.returncode:
            said = [x.strip() for x in (p.stderr.strip() or p.stdout.strip()).splitlines() if x.strip()]
            problems.append(f"{target}: {' / '.join(said[-3:]) if said else f'exit {p.returncode}'}")
    return problems


def _norm(marker: str) -> str:
    return re.sub(r"\s+", "", marker).replace('"', "'")


def required_environments(py: dict) -> set[str]:
    """Which of _linux_arches() `[tool.uv] required-environments` covers: an entry counts for an arch when it is (after stripping
    whitespace and normalizing quotes) an `and` of exactly the linux marker and that arch's platform_machine marker — no third
    clause — in either order."""
    entries = py.get("tool", {}).get("uv", {}).get("required-environments", [])
    covered: set[str] = set()
    for entry in entries:
        if not isinstance(entry, str):
            continue
        parts = _norm(entry).split("and")
        if len(parts) != 2 or LINUX_MARK not in parts:
            continue
        for arch in _linux_arches():
            if f"platform_machine=='{arch}'" in parts:
                covered.add(arch)
    return covered


def _ver(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return (0,)
