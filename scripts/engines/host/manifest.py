"""host.json, as the host layer reads it.

The file's shape is registry/host-1.schema.json and its cross checks are engines/host/check.py (`python3 -m engines.host.check`),
which the pack's CI runs (`host manifest`). Here it is read: the format word must be the one this layer knows, and the fields the layer uses
must be there. A field it does not know is warned about, never refused (`Manifest.unknown`; within agent-flow.host/1 fields
are only added). The layer
never sorts packs by kind (engine v0.5.0): what a pack declares says what it does (processes, migrations.facts). Two
promises of the schema are kept here, before anything is installed or run:

  engine               every pack's oldest engine version (required of every pack since v0.5.0): the engines/flow copy
                       beside this layer (`__version__`) must be that or newer, or, a pack with none (it ships only
                       host.json), this layer's own engine version (`engines.host.ENGINE`); else refused.
  migrations.database  the pack's own database, done by this layer (install.migrate_database:
                       a copy, the migrate verb, the copy put back when it fails). Read here: `file` must stay inside the
                       data folder (relative, no `..`), `migrate` is the verb's words, `keep` 1-50 copies (default KEEP).

Fields another package owns. A top-level field this layer does not own is known when a first-party
package (listed in the build lock, scripts/first-party.json in new releases, or uv.lock in legacy releases) ships the file
`schemas/host-<field>-<N>.schema.json` in its installed folder (`<import name>/schemas/`, the import name the distribution's
lower-cased, each run of `-`, `_` and `.` made `_`); of one package's files for a field, the highest N is read. <field> is
[a-z][a-z0-9_]* and N a whole number from 1 with no leading zero (CLAIM): any other file there (host-my-field-1,
host-Card-1, host-card-01) claims nothing, and is not reported. Its value is checked against that shape with
engines/flow/facts.py (`check_shape`, `problems`: protocol 12.2's keywords, no network, nothing fetched). The engine names no such package: the build lock or release metadata identifies them, at the version the pack pins. A problem
is a line naming the file: a shape that is not JSON, not an object or uses a keyword outside that subset, a claim on a
field of agent-flow.host/1 itself (KNOWN), a field two packages claim, each only when host.json writes that field (one broken
file does not fail every pack that locks its package); a lock that does not read fails the whole check, whatever host.json
writes (no package's fields are known at all, not just one); a package's own schemas/ that does not read fails only that
package's claims, also whatever host.json writes, but every other locked package's claims still resolve. The pack's check fails on each
(engines/host/check.py); the host's doctor (`role.main`) warns (`manifest`), never refuses. Where the packages are: in the
Python that runs the check (the pack's .venv, `roots` None), or in a release's scripts/ on a host (`Manifest.fields`,
where engines/release/bundle.py puts first-party packages).

    load(root) -> Manifest
    fields(doc, root, roots=None) -> (unknown, problems)
    claims(lock, roots=None, written=None) -> ({field: Claim}, [(field or None, problem)])
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import re
from pathlib import Path
from typing import Iterable

FILE = "host.json"
FORMAT = "agent-flow.host/1"
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
PATH = re.compile(r"(?!/)(?!.*(^|/)\.\.(/|$))[A-Za-z0-9._/-]{1,200}")   # registry/host-1.schema.json $defs/path
KEEP = 3                         # copies of the pack's own database kept when host.json's migrations.database gives no keep
LOCK = "uv.lock"                 # the pack's, at its root (and the release's)
RELEASED = "scripts"             # where a release holds its first-party packages (engines/release/bundle.py)
SHAPES = "schemas"               # the folder of a package that holds the shapes of the fields it owns
CLAIM = re.compile(r"host-([a-z][a-z0-9_]*)-([1-9][0-9]*)\.schema\.json")   # host-<field>-<N>.schema.json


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
        is that very file (a pack whose own command is `bin/<cli.bin>`; the made file must not take its place)."""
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
        """The variable that gets the hub root; the exchange folder is its `exchange/`."""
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
        """host.json `migrations.database` with `keep` filled in, or None."""
        db = (self.doc.get("migrations") or {}).get("database")
        return None if db is None else {"file": db["file"], "migrate": list(db["migrate"]), "keep": db.get("keep", KEEP)}

    @property
    def processes(self) -> list[dict]:
        """The processes it declares, with their `triggers` and `data` (engine v0.5.0) as written."""
        return list(self.doc.get("processes", []))

    def fields(self) -> tuple[list[str], list[str]]:
        """(the fields no one owns, as dotted paths; the problems of the fields packages own), read from the release's
        first-party metadata (or legacy uv.lock) and the packages in its scripts/: warned about by the doctor, never refused."""
        return fields(self.doc, self.root, [self.root / RELEASED])

    @property
    def unknown(self) -> list[str]:
        """The fields this layer does not know and no package of the release claims, as dotted paths: warned about, never
        refused."""
        return self.fields()[0]

    def task_name(self, task: dict) -> str:
        """The name the host registers a task by."""
        return f"{self.install_name}.{task['name']}"


def load(root: str | Path) -> Manifest:
    root = Path(root).resolve()
    try:
        doc = json.loads((root / FILE).read_text(encoding="utf-8"))
    except OSError as e:
        raise ManifestError(f"{root / FILE}: cannot be read ({e.strerror or e})") from None
    except (ValueError, RecursionError) as e:
        raise ManifestError(f"{root / FILE}: not JSON ({e})") from None
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ManifestError(f"{root / FILE}: format {doc.get('format') if isinstance(doc, dict) else None!r}, "
                            f"this host layer reads {FORMAT!r}")
    missing = [k for k in ("install_name", "short", "version", "engine", "cli", "data") if k not in doc]
    missing += [f"cli.{k}" for k in ("bin", "entry", "doctor") if k not in doc.get("cli", {})]
    missing += ["data.env"] if "env" not in doc.get("data", {}) else []
    if missing:
        raise ManifestError(f"{root / FILE}: missing {', '.join(missing)} (python3 -m engines.host.check)")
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
    """What install.migrate_database relies on, raised as ManifestError. engines/host/check.py runs this same function,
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
         "recipients", "processes", "tasks", "migrations"}
KNOWN_PROCESS = {"id", "file", "start", "object", "triggers", "data"}


@dataclasses.dataclass(frozen=True)
class Claim:
    """A field a package owns: its file (`<import name>/schemas/host-<field>-<N>.schema.json`, as shown) and shape, None when
    the field is not checked (the file cannot be used, two packages claim the field, or the field is not in written:
    its shape is never read)."""
    field: str
    package: str
    file: str
    shape: dict | None

    def __str__(self) -> str:
        return f"{self.package}: {self.file}"


def _folders(import_name: str, roots: Iterable[Path] | None) -> list[Path]:
    """The installed folders of a package: `<root>/<import name>` in each root, or, with no roots, where this Python
    imports it from (found, not imported)."""
    if roots is not None:
        return [Path(r) / import_name for r in roots]
    spec = importlib.util.find_spec(import_name)
    return [Path(p) for p in (spec.submodule_search_locations or ())] if spec is not None else []


def claims(lock: str, roots: Iterable[Path] | None = None,
           written: Iterable[str] | None = None) -> tuple[dict[str, Claim], list[tuple[str | None, str]]]:
    """({field: Claim} the first-party packages of uv.lock (its text) ship, [(the field a problem is of, or None for one of
    no field; the problem, naming the file)]). `roots`: the folders the packages are in (a release's scripts/); None: this
    Python's. `written`: the fields host.json actually writes; None (every direct caller but `fields`) resolves every
    claim's shape regardless. Only a claim whose field is in `written` needs engines/flow/facts.py (kit) to read and
    validate its shape (`_shape`): a claim on a field host.json does not write needs no kit at all.
    Raises ValueError when the lock does not read."""
    from engines.host.runtime import first_party
    try:
        names = first_party(lock)
    except (ValueError, TypeError, AttributeError, KeyError, RecursionError) as e:     # not TOML, nested too deep, not uv.lock's tables, or a name not text
        raise ValueError(f"{e.__class__.__name__}: {e}") from None
    return _claims(names, roots, written)


def _claims(names: Iterable[str], roots: Iterable[Path] | None,
            written: Iterable[str] | None) -> tuple[dict[str, Claim], list[tuple[str | None, str]]]:
    roots = None if roots is None else list(roots)
    written = None if written is None else set(written)
    found: dict[str, list[Claim]] = {}
    out: list[tuple[str | None, str]] = []
    for name in names:
        imp = re.sub(r"[-_.]+", "_", name).lower()
        try:
            folders = _folders(imp, roots)
        except Exception as e:                       # a name this Python cannot look up: say so, read the rest
            out.append((None, f"{name}: cannot be looked up ({e.__class__.__name__}: {e})"))
            continue
        best: dict[str, tuple[int, Path]] = {}
        for folder in folders:
            try:
                files = sorted((folder / SHAPES).iterdir()) if (folder / SHAPES).is_dir() else []
            except OSError as e:
                out.append((None, f"{name}: {imp}/{SHAPES}: cannot be read ({e.strerror or e})"))
                continue
            for f in files:
                m = CLAIM.fullmatch(f.name)
                if m and int(m.group(2)) > best.get(m.group(1), (0, f))[0]:
                    best[m.group(1)] = (int(m.group(2)), f)
        for field, (_, f) in sorted(best.items()):
            shown = f"{imp}/{SHAPES}/{f.name}"
            if field in KNOWN:
                out.append((field, f"{name}: {shown} claims {field!r}, a field of {FORMAT} itself"))
                continue
            if written is None or field in written:
                shape, why = _shape(f, field)
                if why:
                    out.append((field, f"{name}: {shown}: {why}; {field!r} is not checked"))
            else:
                shape = None          # not written: its shape is never read, so no need for kit either
            found.setdefault(field, []).append(Claim(field, name, shown, shape))
    result: dict[str, Claim] = {}
    for field, cs in found.items():
        if len(cs) > 1:
            out.append((field, f"{field!r} is claimed by both {' and '.join(str(c) for c in cs)}: its value is not checked"))
            result[field] = dataclasses.replace(cs[0], shape=None)
        else:
            result[field] = cs[0]
    return result, out


def _shape(f: Path, field: str) -> tuple[dict | None, str]:
    """(the shape in `f`, '') or (None, why it cannot be used)."""
    from engines.flow import facts
    try:
        shape = json.loads(f.read_text(encoding="utf-8"))
    except OSError as e:
        return None, f"cannot be read ({e.strerror or e})"
    except (ValueError, RecursionError) as e:
        return None, f"not JSON ({e})"
    if not isinstance(shape, dict):
        return None, "not a JSON object"
    try:
        facts.check_shape(shape, field)
    except ValueError as e:
        return None, str(e)
    return shape, ""


def fields(doc: dict, root: str | Path, roots: Iterable[Path] | None = None) -> tuple[list[str], list[str]]:
    """(the fields of host.json no one owns, as dotted paths; problems): the first-party packages of `root` that claim a field
    (the generated list or legacy uv.lock), the claimed fields' values checked against their shapes, each line naming the file. A
    claim's own problem counts only when `doc` writes its field (so `claims` needs engines/flow/facts.py, kit, only then:
    field schemas); kit genuinely needed and not importable here is reported as a problem, never a traceback."""
    from engines.host.runtime import FIRST_PARTY, release_first_party

    root = Path(root)
    source = FIRST_PARTY if (root / FIRST_PARTY).is_file() else LOCK
    try:
        owned, found = _claims(release_first_party(root), roots, written=set(doc))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError) as e:
        return unknown(doc), [f"{source}: cannot be read ({e.__class__.__name__}: {e}): no package's fields are known"]
    except (ModuleNotFoundError, ImportError) as e:
        return unknown(doc), [f"a claimed field's shape needs engines.flow.facts, not importable here ({e}): "
                              "no package's fields are checked"]
    out = [p for k, p in found if k is None or k in doc]           # a broken claim on a field not written: not reported
    for k, c in owned.items():
        if k in doc and c.shape is not None:
            from engines.flow import facts             # kit too: only when a package owns a field host.json writes
            try:
                out += [f"{p} ({c})" for p in facts.problems(c.shape, doc[k], k)]
            except RecursionError:                     # nested deeper than this Python can check: a problem, never an OK
                out.append(f"{k}: nested too deep to check against its shape ({c})")
    return unknown(doc, owned), out


def unknown(doc: dict, owned: Iterable[str] = ()) -> list[str]:
    """The fields of host.json this layer does not know and no package owns (`owned`; top level and each process), as
    dotted paths."""
    owned = set(owned)
    out = [k for k in doc if k not in KNOWN and k not in owned]
    for i, p in enumerate(doc.get("processes") or []):
        if isinstance(p, dict):
            out += [f"processes[{i}].{k}" for k in p if k not in KNOWN_PROCESS]
    return out


def _version(text: object, what: str) -> tuple[int, int, int]:
    m = VERSION.fullmatch(str(text))
    if m is None:
        raise ManifestError(f"{what} {text!r} is not a version X.Y.Z")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))
