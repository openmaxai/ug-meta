"""The business parameters a role gave: its `params/image.yaml` (passed with --params; YAML is read by PyYAML in a child process of
IMAGE_PYTHON, as the picture workers are; JSON is read here), checked
against params/image.params-1.schema.json. The defaults are not read here: they are the core's (protocol 12.5 as of v0.5.58, 12.22),
and each core tool merges the role's values with them itself. No --params is no override."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from lib import contracts, reader
from lib.errors import Refused

SCHEMA = Path(__file__).resolve().parents[2] / "params" / "image.params-1.schema.json"
# Run as `IMAGE_PYTHON -I -c YAML PATH`: the file's YAML as one JSON document on stdout (a date becomes its ISO text, which the schema
# then judges); exit 3 without PyYAML, 4 with PyYAML's whole message on stderr when the YAML is broken.
YAML = ("import json, sys\ntry:\n    import yaml\nexcept ImportError:\n    sys.exit(3)\n"
        "try:\n    doc = yaml.safe_load(open(sys.argv[1], encoding='utf-8').read()) or {}\n"
        "except yaml.YAMLError as e:\n    print(' '.join(str(e).split()), file=sys.stderr)\n    sys.exit(4)\n"
        "print(json.dumps(doc, default=str))")


def _yaml(path: str) -> dict:
    try:
        r = subprocess.run([reader.python(), "-I", "-c", YAML, path], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ValueError(f"IMAGE_PYTHON could not read it: {e}") from None
    if r.returncode == 3:
        raise Refused("params_unreadable", f"{path}: PyYAML is not installed, so a .yaml file cannot be read",
                      [reader.install(), "or give the values as .json"],
                      file=path)
    if r.returncode == 4:
        raise ValueError(r.stderr.strip()[:400])
    if r.returncode != 0:
        lines = [x for x in r.stderr.splitlines() if x.strip()]
        raise ValueError(lines[-1] if lines else f"exit {r.returncode}")
    return json.loads(r.stdout)


def load(override: str | None = None) -> dict:
    """The role's values as given, {} without a file."""
    if not override:
        return {}
    schema = json.loads(SCHEMA.read_text("utf-8"))
    try:
        text = Path(override).read_text("utf-8")
        given = json.loads(text) if override.endswith(".json") else _yaml(override)
    except (OSError, ValueError) as e:
        raise Refused("params_unreadable", f"{override}: {e}", file=override) from None
    found = contracts.contract_check.validate(given, schema, schema)
    if found:
        raise Refused("params_invalid", f"{override}: {'; '.join(found[:5])}", file=override)
    return given
