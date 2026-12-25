"""Where a skill pack's data lands: the one resolver for the data dir and DB.

Every verb, ingest and `kit.db.connect()` read their locations from here.

  * `<P>_DATA_DIR` is required and never defaults to the cwd: agent shells
    reset it, and a wrong one lands credentials and client data in the
    wrong place. Unset -> SkillPackError(data_dir_unset), whose `next` names
    the variable. A relative value is cwd-relative too, so it is refused
    the same way (data_dir_not_absolute). `~` is expanded.
  * `<P>_DB` overrides the DB file; a relative one sits under the data
    dir. Default: `<DATA_DIR>/<db_file>`.
  * `replica_marker()` / `replica_refusal()`: a data folder that holds `.twin.json` is a replica of a production host (kit.twin wrote it).
    Platform writes (kit.write_guard) refuse there with
    `replica_read_only`; a pack with its own way out asks `replica_refusal()` before it sends.
  * `inside_repo(p)`: client data that lives in the skill pack checkout (it
    would ship in a release or leak into a commit); kit.usage counts nothing there.

Process env only, read at call time (the CLI loads the env chain into
the process env once, at the entry point).

Test: kit/tests/test_paths.py.
"""

from __future__ import annotations

import os
from pathlib import Path

from kit.config import config
from kit.contract import SkillPackError
from kit.messages import Msg, msg

REPLICA_MARKER = ".twin.json"


def data_dir() -> Path:
    """The client's data directory (absolute), or SkillPackError."""
    cfg = config()
    var = cfg.env("DATA_DIR")
    value = os.environ.get(var, "").strip()
    if not value:
        raise SkillPackError(
            msg("data_dir_unset",
                f"{var} is not set — set it to the directory that holds this "
                f"client's .env and database. The current directory is never "
                f"used as a default: agent shells reset it, and a wrong one "
                f"lands credentials and data in the wrong place", var=var),
            [f"export {var}=/absolute/path/to/client-data",
             f"{cfg.cli} doctor"])
    p = Path(value).expanduser()
    if not p.is_absolute():
        raise SkillPackError(
            msg("data_dir_not_absolute",
                f"{var}={value} is a relative path — set it to an absolute "
                f"path; the current directory is never used",
                var=var, value=value),
            [f"export {var}=/absolute/path/to/client-data"])
    return p


def db_path() -> Path:
    """`<P>_DB` (relative = under the data dir), else <DATA_DIR>/<db_file>."""
    cfg = config()
    override = os.environ.get(cfg.env("DB"), "").strip()
    if override:
        p = Path(override).expanduser()
        return p if p.is_absolute() else data_dir() / p
    return data_dir() / cfg.db_file


def resolve() -> dict[str, str | None]:
    """{env var: resolved path or None} for doctor; never raises on unset."""
    cfg = config()
    out: dict[str, str | None] = {}
    for var, fn in ((cfg.env("DATA_DIR"), data_dir),
                    (cfg.env("DB"), db_path)):
        try:
            out[var] = str(fn())
        except SkillPackError:
            out[var] = None
    return out


def replica_marker() -> Path | None:
    """The replica marker in the data dir or beside the database, or None (also when no data dir is set). Anything by that name counts, a
    dangling link too."""
    for folder in (data_dir, lambda: db_path().parent):
        try:
            f = folder() / REPLICA_MARKER
        except SkillPackError:
            continue
        if os.path.lexists(f):
            return f
    return None


def replica_refusal() -> Msg | None:
    """Why nothing may be confirmed or sent from this data folder (it is a replica), or None."""
    f = replica_marker()
    if f is None:
        return None
    return msg("replica_read_only", f"this data folder is a replica of the production host ({f.name} is in it): nothing is confirmed here and no "
               f"write goes out from a copy; do it on the production host", file=f.name)


def inside_repo(p: Path | str) -> bool:
    """True when `p` is the skill pack checkout or anything inside it."""
    root = config().root.resolve()
    q = Path(p).expanduser().resolve()
    return q == root or root in q.parents
