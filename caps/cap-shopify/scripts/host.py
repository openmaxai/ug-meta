#!/usr/bin/env python3
# made by engines/host from host.json (python3 scripts/host.py generate): do not edit
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from engines.host import cli  # noqa: E402

sys.exit(cli.main(sys.argv[1:], ROOT))
