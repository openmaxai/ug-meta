import sys
from pathlib import Path

from . import CHECKS
from .common import run


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in CHECKS:
        print(f"usage: python -m ug_protocol.pack_checks <{'|'.join(CHECKS)}>")
        return 2
    return run(argv[0], CHECKS[argv[0]], Path.cwd())


raise SystemExit(main(sys.argv[1:]))
