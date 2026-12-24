"""Private tracebacks for unexpected errors at the host command entry points.

The temporary fallback uses a fixed name. Another user who already owns
that file or its lock can prevent this user from saving the traceback.
"""

from __future__ import annotations

import fcntl
import os
import stat
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path

from . import ENGINE
from .manifest import Manifest
from .zylos import Host

_LOG = "host-errors.log"
_MAX_BYTES = 1024 * 1024


def _open_private(path: Path) -> int:
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise OSError(f"unsafe host error log file: {path}")
        os.fchmod(fd, 0o600)
    except OSError:
        os.close(fd)
        raise
    return fd


def _append(path: Path, entry: str) -> Path:
    # Lock a separate file so concurrent commands still share the same lock after rotation.
    lock = _open_private(path.with_suffix(".lock"))
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fd = _open_private(path)
        try:
            if os.fstat(fd).st_size > _MAX_BYTES:
                path.replace(path.with_suffix(".log.1"))
                new_fd = _open_private(path)
                os.close(fd)
                fd = new_fd
            with os.fdopen(fd, "a", encoding="utf-8", errors="backslashreplace", closefd=False) as log:
                log.write(entry)
        finally:
            os.close(fd)
    finally:
        os.close(lock)
    return path


def unexpected(exc: Exception, verb: str, manifest: Manifest | None, host: Host | None) -> dict:
    name = manifest.install_name if manifest is not None else None
    if not isinstance(name, str) or not name or Path(name).name != name or name in (".", ".."):
        name = None

    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    trace = "".join(traceback.format_exception(exc))
    entry = f"{stamp} {verb} engine {ENGINE}\n{trace}\n"
    error = f"{verb} failed unexpectedly ({type(exc).__name__})"
    path = None
    if host is not None and name is not None:
        try:
            logs = host.data_dir(name) / "logs"
            logs.mkdir(mode=0o700, exist_ok=True)  # Missing install data is handled by the temporary log.
            path = _append(logs / _LOG, entry)
        except (OSError, ValueError):
            pass
    if path is None:
        try:
            path = _append(Path(tempfile.gettempdir()) / f"{name or 'host'}-{_LOG}", entry)
        except (OSError, ValueError):
            return {"ok": False, "error": f"{error}; the details could not be saved", "log": None}
    return {"ok": False, "error": f"{error}; details in {path}", "log": str(path)}
