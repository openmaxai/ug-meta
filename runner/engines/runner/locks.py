"""One lock per trigger, held by the child, not by the runner.

`fcntl` (the default): the runner opens `locks/<pack>.<trigger>.lock`, takes `flock(LOCK_EX | LOCK_NB)`, starts the child with
the descriptor passed on (`pass_fds`, a new session) and closes its own copy at once. The lock lives on the open file
description: while the child (or a grandchild that inherited it) runs, it is held, through a runner restart or SIGKILL, so
a new runner cannot start the trigger again. The child's process group (its pid) and its start time in /proc are written to
`<lock>.pid`, so a restarted runner adopts it (its timeout still kills it) and never mistakes a reused pid for it.

`flock-cli` (the fallback, for a pack whose command shell closes inherited descriptors): the runner tries the lock and lets
go, then starts `flock -n -E <conflict> <lock> <command>`; only that exit status with nothing on stdout is a conflict.

    busy(path) -> bool
    launch(argv, lock, mode, conflict, env, **popen) -> Popen | None
                                                                     None: the lock is held (skipped_running); the
                                                                     child's env through child_env
    proc_start(pid) -> str | None                                    /proc/<pid>/stat's start time, None when gone
    holders(path) -> [{pid, name}]                                   the processes that have the lock file open (/proc/*/fd;
                                                                     those this user cannot read are not seen)
    write_pid(lock, doc), read_pid(lock) -> dict | None
"""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
from pathlib import Path

from . import child_env

FCNTL, FLOCK_CLI = "fcntl", "flock-cli"


def _open(path: Path) -> int:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    return os.open(path, os.O_RDWR | os.O_CREAT, 0o600)


def busy(path: Path) -> bool:
    fd = _open(path)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)                     # closing lets go of a lock taken here
    return False


def launch(argv: list[str], lock: Path, mode: str, conflict: int, env: dict[str, str] | None = None,
           **popen) -> subprocess.Popen | None:
    """`env` (the runner's own when None) goes through child_env: never CHILD_ENV_DROP."""
    if mode == FLOCK_CLI:
        if busy(lock):
            return None
        return subprocess.Popen(["flock", "-n", "-E", str(conflict), str(lock), *argv], start_new_session=True,
                                env=child_env(base=env), **popen)
    fd = _open(lock)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    try:
        return subprocess.Popen(argv, pass_fds=(fd,), start_new_session=True, env=child_env(base=env), **popen)
    finally:
        os.close(fd)                     # the child holds it now; on a failed start this lets it go


def proc_start(pid: int) -> str | None:
    """Field 22 of /proc/<pid>/stat (start time in clock ticks since boot); None when there is no such process or it is a
    zombie (ended, not yet reaped)."""
    try:
        raw = Path(f"/proc/{pid}/stat").read_bytes().decode(errors="replace")   # comm is any bytes
    except OSError:
        return None
    rest = raw[raw.rfind(")") + 2:].split()            # after `(comm) `: state is field 3
    if not rest or rest[0] == "Z":
        return None
    return rest[19]


def holders(path: Path, limit: int = 20) -> list[dict]:
    """The processes that have `path` open, from /proc/<pid>/fd (a process of another user is not readable: not listed);
    at most `limit`, by pid. Read only, for a skipped_running ledger line."""
    want = os.path.realpath(path)
    found = []
    try:
        pids = sorted(int(d) for d in os.listdir("/proc") if d.isdigit())
    except OSError:
        return []
    for pid in pids:
        try:
            fds = os.listdir(f"/proc/{pid}/fd")
        except OSError:
            continue
        for fd in fds:
            try:
                if os.readlink(f"/proc/{pid}/fd/{fd}") == want:
                    break
            except OSError:
                continue
        else:
            continue
        try:
            name = Path(f"/proc/{pid}/comm").read_bytes().decode(errors="replace").strip()   # cut at 15 bytes
        except OSError:
            name = None
        found.append({"pid": pid, "name": name})
        if len(found) >= limit:
            break
    return found


def pid_file(lock: Path) -> Path:
    return lock.with_suffix(".pid")


def write_pid(lock: Path, doc: dict) -> None:
    p = pid_file(lock)
    tmp = p.with_suffix(".pid.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(doc, f)
    os.replace(tmp, p)


def read_pid(lock: Path) -> dict | None:
    try:
        return json.loads(pid_file(lock).read_text())
    except (OSError, ValueError):
        return None
