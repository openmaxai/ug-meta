"""host.json, as the host layer reads it (agent-flow/engine#16).

The file's shape is registry/host-1.schema.json and its cross checks are registry/host.py, both run in the pack's CI. Here it
is read: the format word must be the one this layer knows, and the fields the layer uses must be there. A field it does
not know is warned about, never refused (`Manifest.unknown`; within agent-flow.host/1 fields are only added). The layer
never sorts packs by kind (engine v0.5.0): what a pack declares says what it does (processes, migrations.facts). Two
promises of the schema are kept here, before anything is installed or run (agent-flow/engine#37):

  engine               every pack's oldest engine version (required of every pack since v0.5.0): the engines/flow copy
                       beside this layer (`__version__`) must be that or newer, or, a pack with none (it ships only
                       host.json), this layer's own engine version (`engines.host.ENGINE`); else refused.
  migrations.database  the pack's own database, done by this layer since agent-flow/engine#76 (install.migrate_database:
                       a copy, the migrate verb, the copy put back when it fails). Read here: `file` must stay inside the
                       data folder (relative, no `..`), `migrate` is the verb's words, `keep` 1-50 copies (default KEEP).

    load(root) -> Manifest
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

FILE = "host.json"
FORMAT = "agent-flow.host/1"
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
PATH = re.compile(r"(?!/)(?!.*(^|/)\.\.(/|$))[A-Za-z0-9._/-]{1,200}")   # registry/host-1.schema.json $defs/path
KEEP = 3                         # copies of the pack's own database kept when host.json's migrations.database gives no keep


class ManifestError(ValueError):
    """host.json cannot be used: not there, not JSON, another format, or a field the layer needs is missing."""


@dataclasses.dataclass(frozen=True)
class Manifest:
    root: Path
    doc: dict

    @property
    def install_name(self) -> str:
        return self.doc["install_name"]

    @property
    def version(self) -> str:
        return self.doc["version"]

    @property
    def bin(self) -> str:
        return self.doc["cli"]["bin"]

    @property
    def entry(self) -> Path:
        return self.root / self.doc["cli"]["entry"]

    @property
    def launcher(self) -> str:
        """Where the linked command is made, relative to the pack root: `bin/<cli.bin>`, or `host/<cli.bin>` when `cli.entry`
        is that very file (a pack whose own command is `bin/<cli.bin>`; the made file must not take its place, #30)."""
        made = f"bin/{self.bin}"
        return f"host/{self.bin}" if Path(self.doc["cli"]["entry"]).as_posix() == made else made

    @property
    def doctor(self) -> list[str]:
        return list(self.doc["cli"]["doctor"])

    @property
    def data_env(self) -> str:
        return self.doc["data"]["env"]

    @property
    def exchange_env(self) -> str | None:
        """The variable that gets the hub root; the exchange folder is its `exchange/` (#23)."""
        return self.doc["data"].get("exchange")

    @property
    def connections(self) -> list[dict]:
        return list(self.doc.get("connections", []))

    @property
    def recipients(self) -> list[dict]:
        return list(self.doc.get("recipients", []))

    @property
    def tasks(self) -> list[dict]:
        return list(self.doc.get("tasks", []))

    @property
    def database(self) -> dict | None:
        """host.json `migrations.database` with `keep` filled in, or None (agent-flow/engine#76)."""
        db = (self.doc.get("migrations") or {}).get("database")
        return None if db is None else {"file": db["file"], "migrate": list(db["migrate"]), "keep": db.get("keep", KEEP)}

    @property
    def processes(self) -> list[dict]:
        """The processes it declares, with their `triggers` and `data` (engine v0.5.0) as written."""
        return list(self.doc.get("processes", []))

    @property
    def unknown(self) -> list[str]:
        """The fields this layer does not know, as dotted paths: warned about, never refused."""
        return unknown(self.doc)

    def task_name(self, task: dict) -> str:
        """The name the host registers a task by."""
        return f"{self.install_name}.{task['name']}"


def load(root: str | Path) -> Manifest:
    root = Path(root).resolve()
    try:
        doc = json.loads((root / FILE).read_text(encoding="utf-8"))
    except OSError as e:
        raise ManifestError(f"{root / FILE}: cannot be read ({e.strerror or e})") from None
    except ValueError as e:
        raise ManifestError(f"{root / FILE}: not JSON ({e})") from None
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ManifestError(f"{root / FILE}: format {doc.get('format') if isinstance(doc, dict) else None!r}, "
                            f"this host layer reads {FORMAT!r}")
    missing = [k for k in ("install_name", "short", "version", "engine", "cli", "data") if k not in doc]
    missing += [f"cli.{k}" for k in ("bin", "entry", "doctor") if k not in doc.get("cli", {})]
    missing += ["data.env"] if "env" not in doc.get("data", {}) else []
    if missing:
        raise ManifestError(f"{root / FILE}: missing {', '.join(missing)} (python3 registry/host.py check)")
    if "database" in (doc.get("migrations") or {}):
        check_database(doc["migrations"]["database"], f"{root / FILE}: migrations.database")
    need = _version(doc["engine"], f"{root / FILE}: engine")
    try:
        from engines.flow import __version__ as have  # the engine this layer runs with (installed beside it)
        what = "engines/flow"
    except ImportError:                              # a pack with no engines/flow: this layer's own engine version
        if doc.get("processes"):
            raise ManifestError(f"{root / FILE}: a pack that declares processes runs them with engines/flow installed beside "
                                "engines/host, and there is none: depend on agent-flow-engine, which holds both "
                                "(docs/consuming-as-package.md)") from None
        from engines.host import ENGINE as have
        what = "engines/host (its engine version)"
    if need > _version(have, what):
        raise ManifestError(f"{root / FILE}: needs {what} {doc['engine']} or newer, and the copy here is {have}: "
                            "release the pack on agent-flow-engine at that version's tag or newer (docs/consuming-as-package.md)")
    return Manifest(root, doc)


def check_database(db: object, what: str = "migrations.database") -> None:
    """What install.migrate_database relies on, raised as ManifestError. registry/host.py check runs this same function,
    so a file the pack's CI passes is one this layer installs: `file` is the schema's path (relative, no `..` part, only
    [A-Za-z0-9._/-]) and names a file, not the data folder itself; `migrate` has at least one word; `keep` 1 to 50."""
    if not isinstance(db, dict) or not {"file", "migrate"} <= db.keys():
        raise ManifestError(f"{what}: needs file and migrate")
    file = db["file"]
    if not isinstance(file, str) or not PATH.fullmatch(file) or file.split("/")[-1] in ("", "."):
        raise ManifestError(f"{what}.file {file!r}: a file inside the data folder: relative, no .. part, letters, digits "
                            "and ._/- only, ending in a file name")
    if not isinstance(db["migrate"], list) or not db["migrate"] or not all(isinstance(w, str) and w for w in db["migrate"]):
        raise ManifestError(f"{what}.migrate: the migrate verb's words, a list of one or more")
    keep = db.get("keep", KEEP)
    if isinstance(keep, bool) or not isinstance(keep, int) or not 1 <= keep <= 50:
        raise ManifestError(f"{what}.keep {keep!r}: how many copies to keep, 1 to 50")


KNOWN = {"$schema", "format", "install_name", "short", "kind", "version", "engine", "cli", "data", "verbs", "connections",
         "recipients", "processes", "tasks", "migrations", "card"}            # card: ug protocol 12.25, never read (#136)
KNOWN_PROCESS = {"id", "file", "start", "object", "triggers", "data"}


def unknown(doc: dict) -> list[str]:
    """The fields of host.json this layer does not know (top level and each process), as dotted paths."""
    out = [k for k in doc if k not in KNOWN]
    for i, p in enumerate(doc.get("processes") or []):
        if isinstance(p, dict):
            out += [f"processes[{i}].{k}" for k in p if k not in KNOWN_PROCESS]
    return out


def _version(text: object, what: str) -> tuple[int, int, int]:
    m = VERSION.fullmatch(str(text))
    if m is None:
        raise ManifestError(f"{what} {text!r} is not a version X.Y.Z")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))
