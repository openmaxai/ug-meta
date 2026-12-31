"""Another pack's command, as the host installed it (flow 3, R61): run it with `--json` and take its one document. Nothing of the other pack is imported; what it made is read from the file it names."""

import json
import shutil
import subprocess
from pathlib import Path

MEASUREMENT = "openmax-measurement"
SECONDS = 120                                       # the morning message waits for it


class Refused(Exception):
    """The command is not there, gave no answer or refused; `code` and `params` are what it said."""

    def __init__(self, code, error="", params=None):
        super().__init__(error or code)
        self.code, self.params = code, params or {}


def run(hub, name, *args):
    """The command's document. The host links commands in `<hub>/bin`, which is not always on PATH."""
    found = shutil.which(name, path=str(Path(hub) / "bin")) or shutil.which(name)
    if not found:
        raise Refused("not_installed")
    try:
        p = subprocess.run([found, *map(str, args), "--json"], capture_output=True, text=True, timeout=SECONDS)
        out = json.loads(p.stdout)
        ok = out["ok"]
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as e:
        raise Refused("no_answer", type(e).__name__) from None
    if p.returncode or not ok:
        raise Refused(str(out.get("code") or "no_answer"), str(out.get("error") or ""), out.get("params"))
    return out
