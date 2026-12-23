#!/usr/bin/env python3
"""vendor_check.py — a vendored copy of the protocol repo still matches its MANIFEST.sha256 (protocol v0.2.0, item F).

    python3 protocol/tools/vendor_check.py                       check the copy this file lives in
    python3 <protocol repo>/tools/vendor_check.py DIR            check the copy at DIR

It travels with the copy (vendor.py itself is not vendored), so a pack with no kit — the meta role repo is one — checks its copy with
the copy's own tool: stdlib only, no kit.guards.drift. The manifest has the kit's format (`<sha256>  <relpath>`, sorted, every file but
the manifest, __pycache__, *.pyc and .DS_Store), so a pack that does vendor the kit may still check the copy with check_vendored(dir).
vendor.py --check is this same function.

Exit: 0 the copy matches; 1 it drifted (each changed, missing or unlisted file is named); 2 usage.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

NAME = "MANIFEST.sha256"
SKIP_DIRS = {"__pycache__"}
COPY = Path(__file__).resolve().parents[1]


def files(root: Path) -> list[str]:
    """The relative paths (posix) a manifest covers, sorted."""
    out = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if SKIP_DIRS & set(rel.parts) or p.suffix == ".pyc" or p.name in (NAME, ".DS_Store"):
            continue
        out.append(rel.as_posix())
    return sorted(out)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def render(entries: dict[str, str]) -> str:
    return "".join(f"{entries[rel]}  {rel}\n" for rel in sorted(entries))


def parse(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        if line.strip():
            digest, _, rel = line.partition("  ")
            out[rel] = digest
    return out


def check(dest: Path) -> list[str]:
    """Every drift of the copy at `dest` from its manifest; [] when it matches."""
    path = dest / NAME
    if not path.is_file():
        return [f"{dest}: no {NAME}"]
    want = parse(path.read_text(encoding="utf-8"))
    have = {rel: sha256(dest / rel) for rel in files(dest)}
    out = [f"changed: {rel}" for rel in sorted(want.keys() & have.keys()) if want[rel] != have[rel]]
    out += [f"missing: {rel}" for rel in sorted(want.keys() - have.keys())]
    out += [f"not in {NAME}: {rel}" for rel in sorted(have.keys() - want.keys())]
    if "VERSION" not in want:
        out.append(f"VERSION is not in {NAME}")
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) > 1 or (args and args[0].startswith("-")):
        print(__doc__, file=sys.stderr)
        return 2
    dest = Path(args[0]) if args else COPY
    problems = check(dest)
    for p in problems:
        print(p)
    version = (dest / "VERSION").read_text(encoding="utf-8").strip() if (dest / "VERSION").is_file() else "?"
    print(f"{dest}: ug protocol {version}: {'drift, ' + str(len(problems)) + ' problem(s)' if problems else 'matches ' + NAME}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
