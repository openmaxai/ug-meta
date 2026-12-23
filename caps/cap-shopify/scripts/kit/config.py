"""The one place a skill pack binds the kit: `<skill pack root>/skill-pack.toml`.

Every kit module that needs a name (an env var, the CLI word, a registry
path, the DB file) asks `config()`; nothing in the kit
hard-codes one. What this module guards:

  * a skill pack declares itself once, and a malformed declaration fails at
    load with the key that is wrong (not later as a KeyError in a verb);
  * env var names are always `<env_prefix>_<NAME>` (`cfg.env("DATA_DIR")`);
  * `cfg.cli` is the word printed for the command: `<P>_CLI` when set (a host
    that runs the pack by a linked name sets it), else the toml `cli`, which
    stays `cfg.cli_word` for file names and guards;
  * which skill pack is bound: `KIT_SKILL_PACK_ROOT` when set, else the first
    directory at or above the kit (a vendored copy lives at
    `<skill-pack>/scripts/kit/`) that holds skill-pack.toml; never the cwd;
  * `KIT_TEST_RUN=1` (TEST_RUN_ENV) marks a process as a test: the test
    runner and kit.testing.check set it;
  * `use(root)` (tests) switches the bound skill pack AND clears every kit
    cache that depends on it: a module registers its clear function with
    `on_reset(fn)`, so a stale registry or env chain never survives a
    switch.

Errors here are plain `ConfigError`s: the message registry itself depends
on the config, so nothing can be coded before it loads.

Test: kit/tests/test_config.py.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

FILE = "skill-pack.toml"
ROOT_ENV = "KIT_SKILL_PACK_ROOT"
TEST_RUN_ENV = "KIT_TEST_RUN"    # "1" in a test (kit.testing sets it)
CLI_ENV = "CLI"                  # `<P>_CLI`: the name to print for the command (see SkillPackConfig.cli)
_PREFIX = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*$")
_WORD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class ConfigError(RuntimeError):
    """skill-pack.toml is missing or malformed (plain text: see the module
    docstring for why this one error is not a coded message)."""


@dataclass(frozen=True)
class SkillPackConfig:
    root: Path
    name: str
    cli_word: str      # skill-pack.toml's `cli`: the script, db and guard word
    env_prefix: str
    db_file: str
    scripts_dir: str
    languages: tuple[str, ...]
    home_env_file: str
    ssot: dict[str, str]
    release: dict
    layers: dict
    raw: dict          # the whole parsed skill-pack.toml, for guards and hooks

    def __hash__(self) -> int:     # the dict fields are not hashable
        return hash((self.root, self.name, self.cli_word, self.env_prefix))

    @property
    def cli(self) -> str:
        """The word the skill pack prints for its own command (a `next` hint, `--help`,
        `verbs --json`, a refusal): `<P>_CLI` when set to a plain word (a host
        wrapper sets it to the linked name, the only one that runs on that
        host), else skill-pack.toml's `cli` (`cli_word`). Read on every call. A file
        name, a path or a guard pattern uses `cli_word`, never this."""
        v = os.environ.get(self.env(CLI_ENV), "").strip()
        return v if _WORD.match(v) else self.cli_word

    def env(self, name: str) -> str:
        """The skill pack's env var for `name`: env("DATA_DIR") -> "SHOP_DATA_DIR"."""
        return f"{self.env_prefix}_{name}"

    def ssot_path(self, key: str) -> Path | None:
        """<root>/<[ssot].key>, None when the skill pack declares no such key."""
        rel = self.ssot.get(key)
        return self.root / rel if rel else None


@dataclass(frozen=True)
class Required:
    """One table `[requires.<name>]` (#677): a pack this one cannot run without on a host."""
    name: str                       # the required pack: the folder and component name a host installs it under
    min_version: str                # x.y.z; no ranges
    contracts: tuple[str, ...]      # the contracts of it this pack reads, e.g. "markets/1"
    repo: str                       # what the host installs it from: `[requires.<name>].repo`, else `<[publish].org>/<name>`, else the name


def requires(cfg: SkillPackConfig | None = None) -> tuple[Required, ...]:
    """The `[requires]` table of `cfg` (default: the bound pack), checked; () when there is none. Checked when read, not when the file loads:
    a bad table stops what judges it (doctor, post-upgrade, the Release page), not every command of the pack."""
    cfg = cfg or config()
    where = f"{cfg.root / FILE}: [requires]"
    table = _table(cfg.raw, "requires", str(cfg.root / FILE))
    publish = cfg.raw.get("publish")
    org = publish.get("org") if isinstance(publish, dict) else None
    out = []
    for name, row in table.items():
        w = f"{where}.{name}"
        if not _WORD.match(name) or name == cfg.name:
            raise ConfigError(f"{w}: name another pack")
        if not isinstance(row, dict) or set(row) - {"min_version", "contracts", "repo"}:
            raise ConfigError(f"{w} holds only min_version, contracts and repo")
        low, read, repo = row.get("min_version"), row.get("contracts"), row.get("repo", "")
        if not isinstance(low, str) or not re.fullmatch(r"\d+\.\d+\.\d+", low):
            raise ConfigError(f"{w}.min_version must be 'x.y.z'")
        if not (isinstance(read, list) and read and all(isinstance(c, str) and c.strip() for c in read)):
            raise ConfigError(f"{w}.contracts must list the contracts of it this pack reads")
        if not isinstance(repo, str) or repo and not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", repo):
            raise ConfigError(f"{w}.repo must be 'organisation/repository'")
        repo = repo or (f"{org}/{name}" if isinstance(org, str) and _WORD.match(org) else name)
        out.append(Required(name, low, tuple(read), repo))
    return tuple(out)


def _str(table: dict, key: str, where: str, *, default: str | None = None,
         pattern: re.Pattern | None = None) -> str:
    v = table.get(key, default)
    if v is None:
        raise ConfigError(f"{where}: [skill_pack].{key} is required")
    if not isinstance(v, str):
        raise ConfigError(f"{where}: [skill_pack].{key} must be a string, "
                          f"got {v!r}")
    if pattern is not None and not pattern.match(v):
        raise ConfigError(f"{where}: [skill_pack].{key} = {v!r} is not valid "
                          f"(expected {pattern.pattern})")
    return v


def _strs(table: dict, key: str, where: str, default: list[str]
          ) -> tuple[str, ...]:
    v = table.get(key, default)
    if not (isinstance(v, list) and all(isinstance(x, str) and x.strip()
                                        for x in v)):
        raise ConfigError(f"{where}: [skill_pack].{key} must be a list of "
                          f"non-empty strings, got {v!r}")
    if len(set(v)) != len(v):
        raise ConfigError(f"{where}: [skill_pack].{key} lists a value twice: "
                          f"{v!r}")
    return tuple(v)


def _table(raw: dict, key: str, where: str) -> dict:
    v = raw.get(key, {})
    if not isinstance(v, dict):
        raise ConfigError(f"{where}: [{key}] must be a table")
    return v


def load(root: Path | str) -> SkillPackConfig:
    """Parse `<root>/skill-pack.toml` into a SkillPackConfig (no caching)."""
    root = Path(root).expanduser().resolve()
    path = root / FILE
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"no {FILE} in {root}") from None
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ConfigError(f"{path}: {e}") from None
    where = str(path)
    h = _table(raw, "skill_pack", where)
    if not h:
        raise ConfigError(f"{where}: the [skill_pack] table is required")
    name = _str(h, "name", where, pattern=_WORD)
    cli = _str(h, "cli", where, pattern=_WORD)
    prefix = _str(h, "env_prefix", where, pattern=_PREFIX)
    db_file = _str(h, "db_file", where, default=f"{cli}.db")
    if not db_file or "/" in db_file or db_file.startswith("."):
        raise ConfigError(f"{where}: [skill_pack].db_file must be a plain file "
                          f"name, got {db_file!r}")
    languages = _strs(h, "languages", where, ["en", "zh"])
    if not languages:
        raise ConfigError(f"{where}: [skill_pack].languages must name at least "
                          f"one language")
    ssot = _table(raw, "ssot", where)
    if not all(isinstance(v, str) for v in ssot.values()):
        raise ConfigError(f"{where}: every [ssot] value must be a path string")
    return SkillPackConfig(
        root=root, name=name, cli_word=cli, env_prefix=prefix, db_file=db_file,
        scripts_dir=_str(h, "scripts_dir", where, default="scripts"),
        languages=languages,
        home_env_file=_str(h, "home_env_file", where, default=""),
        ssot={"dir": "ssot", **ssot},
        release=_table(raw, "release", where),
        layers=_table(raw, "layers", where),
        raw=raw)


def find_root(start: Path | str) -> Path | None:
    """The first directory at or above `start` that holds skill-pack.toml."""
    p = Path(start).resolve()
    for d in (p, *p.parents):
        if (d / FILE).is_file():
            return d
    return None


_current: SkillPackConfig | None = None
_resets: list[Callable[[], None]] = []


def on_reset(fn: Callable[[], None]) -> Callable[[], None]:
    """Register a cache-clear function run whenever the bound skill pack
    changes (`use`, `reset`). Usable as a decorator; returns `fn`."""
    _resets.append(fn)
    return fn


def reset() -> None:
    """Forget the bound skill pack and clear every registered kit cache."""
    global _current
    _current = None
    for fn in list(_resets):
        fn()


def config() -> SkillPackConfig:
    """The bound skill pack (cached): KIT_SKILL_PACK_ROOT when set, else the
    first skill-pack.toml at or above the kit's own directory."""
    global _current
    if _current is None:
        env_root = os.environ.get(ROOT_ENV)
        if env_root:
            root = Path(env_root)
        else:
            root = find_root(Path(__file__).resolve().parent)
            if root is None:
                raise ConfigError(
                    f"no {FILE} at or above {Path(__file__).resolve().parent}"
                    f" and {ROOT_ENV} is not set: the kit is not bound to a "
                    f"skill_pack")
        _current = load(root)
    return _current


def use(root: Path | str) -> SkillPackConfig:
    """Tests: bind the skill pack at `root`, clear every kit cache that depends
    on the old one, and export KIT_SKILL_PACK_ROOT so a child process a test
    starts binds the same skill pack."""
    global _current
    cfg = load(root)
    reset()
    _current = cfg
    os.environ[ROOT_ENV] = str(cfg.root)
    return cfg
