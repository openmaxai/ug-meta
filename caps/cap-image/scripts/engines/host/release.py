"""A pack's release made installable: the host files made from host.json in the released tree (agent-flow/engine#30).

    build(tree) -> {name, version, layer, layer_version, made}

A pack ships host.json only (protocol 12.18: the made files are not committed). zylos 0.9.6 cannot make them on the host:
`zylos add` reads SKILL.md once, right after it copies the pack, and that one read decides everything that follows: the
component's name (SKILL.md `name`), the command it links (`bin`) and the hooks it runs (`lifecycle.hooks`). It runs none
of the pack's code before that read, so a hook cannot make the files the read needs. The files are therefore made into
the release itself, before a host sees it: `tree` is an unpacked release of the pack (`git archive` of its tag), and
`build` turns it, in place, into what `zylos add` installs:

  scripts/engines/host/   the host layer, when the release holds no copy of its own: this engine's copy (its VERSION
                          written beside it). A tree that already holds one (a pack still carrying copies) keeps it.
  the host files          made by that copy from host.json (generate.py): the linked command, hooks/*.js,
                          scripts/host.py, and SKILL.md's host keys (`name` is the install name, `version` host.json's).

The files are made in a child process with the release's own `scripts/` on its path, so the copy that ships is the copy
that made them; it writes no bytecode, so two builds of one tag are the same tree. Nothing outside `tree` is written.
Stdlib only.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__
from .manifest import load

HERE = Path(__file__).resolve().parent
COPY = Path("scripts") / "engines" / "host"
VERSION = re.compile(r"""^__version__ = ["']([^"']+)["']$""", re.M)
MAKE = ("import json, sys; sys.path.insert(0, sys.argv[1]); from engines.host import generate, manifest; "
        "print(json.dumps(generate.write(manifest.load(sys.argv[2]))))")


class ReleaseError(ValueError):
    """The release cannot be made installable: its host.json does not read, or the host files could not be made."""


def _layer(tree: Path) -> tuple[str, str]:
    """The host layer the release ships: its own copy, else this one copied in. Returns (whose, version)."""
    dest = tree / COPY
    if (dest / "__init__.py").is_file():
        m = VERSION.search((dest / "__init__.py").read_text(encoding="utf-8"))
        return "pack", m.group(1) if m else ""
    if dest.exists() or dest.is_symlink():
        raise ReleaseError(f"{COPY.as_posix()} is in the release but is not the host layer (no __init__.py)")
    dest.mkdir(parents=True)
    for src in sorted(HERE.glob("*.py")):
        shutil.copy2(src, dest / src.name)
    (dest / "VERSION").write_text(f"{__version__}\n", encoding="utf-8")
    return "engine", __version__


def build(tree: str | Path) -> dict:
    """Make the unpacked release `tree` installable, in place. Raises ReleaseError."""
    tree = Path(tree).resolve()
    try:
        m = load(tree)
    except ValueError as e:
        raise ReleaseError(str(e)) from None
    whose, version = _layer(tree)
    p = subprocess.run([sys.executable, "-B", "-c", MAKE, str(tree / "scripts"), str(tree)], capture_output=True, text=True)
    if p.returncode:
        raise ReleaseError(f"the host files were not made: {(p.stderr.strip().splitlines() or ['?'])[-1]}")
    return {"name": m.install_name, "version": m.version, "layer": whose, "layer_version": version,
            "made": json.loads(p.stdout)}
