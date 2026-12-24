#!/usr/bin/env python3
"""The agent-flow runner's entry (pm2 runs `runner.py serve`): engines/runner beside it in a release (tools/runner_release.py
build), or the repository's engines/ two folders up when run from a checkout.

    python3 runner.py serve | once [--wait] | status | pause | resume | watch [--register | --unregister] [--home DIR]
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE if (HERE / "engines" / "runner").is_dir() else HERE.parents[1]))

from engines.runner import CHILD_ENV_DROP  # noqa: E402

for key in CHILD_ENV_DROP:      # pm2's IPC channel (fork mode): a node child that inherits it aborts
    os.environ.pop(key, None)

from engines.runner.__main__ import main  # noqa: E402

sys.exit(main(sys.argv[1:] or ["serve"]))
