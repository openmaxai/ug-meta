#!/usr/bin/env python3
# made by engines/host from host.json (python3 scripts/host.py generate): do not edit
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from engines.host import cli  # noqa: E402

sys.exit(cli.main(sys.argv[1:], str(ROOT)))
