"""A pack's host manifest, host.json: cross references and runner checks.

    python3 -m engines.host.check [--strict] <pack root>
                                                    exit 1 and one FAIL line each when host.json disagrees with itself, with the pack's
                                                    skill-pack.toml or its processes/*.bpmn, or a field a package owns does not fit
                                                    its shape; exit 0 and an OK line when it agrees; an INFO line names the pack's
                                                    processes not marked isExecutable="true" either way; a WARN line each field the
                                                    host layer does not know and no package owns (engine v0.5.0: warned, never
                                                    refused), a FAIL with --strict (a pack's CI)

It ships in the engine's wheel, so a pack runs it in its own environment, where the packages its uv.lock
pins are installed; ci/pack-locked.gitlab-ci.yml gives a pack with host.json the job `host manifest`. registry/host.py, where it
was, is kept for one release as a wrapper (`python3 registry/host.py check [--strict] <pack root>`): run from the engine's
checkout, it sees the packages of that Python, not the pack's.

registry/host-1.schema.json defines the file (JSON Schema 2020-12; the tests validate the samples in registry/host-samples/ against it with
the reference `jsonschema` implementation). The schema checks each field it defines (a top-level field it does not define
passes it); a field a package owns is checked here, against that package's shape (below). This checks what spans fields and files
and reports fields that keep the runner from using a declared schedule:

  * a verb, task, process, recipient word or connection named twice;
  * a task whose first argument is not a declared verb, that needs a connection not declared, or tells a recipient not declared;
  * a task's or a schedule trigger's cron line that does not read, or never fires (Feb 31) (engines/flow/cron.py, the
    line the runner reads too: it skips such a trigger);
  * a schedule trigger's missing fields or unusable catchup, overlap, tz, object or timeout_minutes, or a task's unusable
    requires, timeout_minutes or expect_within (engines/flow/schedule_fields.py, the same field checks the runner uses);
  * a task or schedule trigger whose notify is not a list of strings (WARN, or FAIL with --strict). The runner uses the
    settles recipients for that declaration;
  * a process started by schedule that neither a schedule trigger nor a task's arguments start; a process whose `start`
    contradicts its `triggers` (schedule with no schedule trigger, request or event with one); a lane two recipients take;
  * a pack that declares processes with no recipient that settles (engine v0.5.0: by what it declares, not by its kind;
    the install name rule by kind, cap-<short> / <category>-<short>, is a line of business's, checked by its CI);
  * the word `agent` (this agent) in a task's notify or as a recipient that settles: what those are told
    carries a command's output or a run's detail, and a notice to `agent` is a prompt, an instruction to the agent;
  * migrations.database as the host layer reads it (engines/host/manifest.check_database): a file
    that names the data folder itself, or a migrate verb with no words, passes the schema and would be refused at install;
  * capability locks in skill-pack.toml [bundle]: all uses must be covered by tagged GitLab projects or libraries in uv.lock;
  * `[release] line` of skill-pack.toml, when the pack names its release line there (the pack's, not the engine's): one
    lower-case word;
  * a field another package owns (engines/host/manifest.fields): a first-party package of the pack's uv.lock, installed
    in the Python that runs this, that ships schemas/host-<field>-<N>.schema.json owns <field>; its value must fit that shape
    (the highest N), and, when host.json writes that field, the file must be usable (JSON, protocol 12.2's keywords, not a
    field of agent-flow.host/1, the one package claiming that field) or it is a FAIL line naming it; a broken claim on a field
    host.json does not write is not reported. Every other field the host layer does not know is a WARN;
  * against the pack's processes/*.bpmn: a declared process that is not in the file it names, or not marked
    isExecutable="true" there (the engine checks and runs only such a process, so the host would
    start one it will not run); a task whose arguments name a process of the pack that `processes` does not declare.
    The processes still not executable are counted on an INFO line, never a failure: "not executable" is a draft, and
    the count keeps it from being a place where a process hides.

The engine keeps no copy of a protocol and no row per pack (v0.5.0 removed the pinned protocol copy registry/protocol/ and
its packs.yaml reader registry/registry.py). For bundle locking the checker reads only [contracts].uses. Each line of
business checks its contracts and pack names in its own CI.

`problems(doc, toml=None, bpmn=None)` and `check(root)` return the built-in failures.
Only `main()` (the CLI) reports warnings, checks fields owned by other packages via `manifest.fields`,
and promotes warnings to failures with `--strict`.
`bpmn` is what `bpmn_processes(root)` read; `check(root)` reads the files and `drafts(bpmn)` names the processes not executable. Stdlib only,
except where host.json writes a field a package of the lock ships a shape for: engines/flow/facts.py, which reads that shape, imports kit.db.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

from engines.flow import cron, schedule_fields  # stdlib only
from engines.host import bundle_locks, manifest  # stdlib (kit only to read an owned field's shape); the same reading of migrations.database and of owned fields the host does

FILE = "host.json"
FORMAT = "agent-flow.host/1"
AGENT = "agent"                                    # the recipient word that is this agent: notified by no task, settles nothing
LINE = re.compile(r"^[a-z][a-z0-9-]*$")             # a release line's word (skill-pack.toml [release] line)
BPMN = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"


def bpmn_processes(root: Path) -> dict[str, dict]:
    """{process id: {file (relative to the root), executable}} of the pack's processes/*.bpmn; a file that does not parse
    is {file, error} under the key `!<file>`."""
    out: dict[str, dict] = {}
    folder = root / "processes"
    for f in sorted(folder.glob("*.bpmn")) if folder.is_dir() else ():
        rel = f.relative_to(root).as_posix()
        try:
            procs = ET.parse(f).getroot().iter(f"{BPMN}process")
            for p in procs:
                out[p.get("id")] = {"file": rel, "executable": p.get("isExecutable") == "true"}
        except ET.ParseError as e:
            out[f"!{rel}"] = {"file": rel, "error": str(e)}
    return out


def drafts(bpmn: dict[str, dict]) -> list[str]:
    """The pack's processes not marked isExecutable="true", by id."""
    return sorted(k for k, v in bpmn.items() if not k.startswith("!") and not v["executable"])


def _twice(items: list, key: str, what: str) -> list[str]:
    seen, out = set(), []
    for it in items:
        k = it.get(key) if isinstance(it, dict) else None
        if k in seen:
            out.append(f"{what} {k!r} is declared twice")
        seen.add(k)
    return out


def _cron(what: str, line: object) -> list[str]:
    """A cron line that does not read, or reads and never fires (looked for from a fixed time, in UTC)."""
    from datetime import datetime, timezone

    if why := schedule_fields.cron_type_problem(line):
        return [f"{what}: {why}"]
    try:
        cron.next_run(line, datetime(2026, 1, 1, tzinfo=timezone.utc), timezone.utc)
    except ValueError as e:
        return [f"{what}: cron {schedule_fields.value_repr(line)} {schedule_fields.cron_error(e)}"]
    return []


def problems(doc: dict, toml: dict | None = None, bpmn: dict[str, dict] | None = None) -> list[str]:
    """Problems in cross references or runner declarations. `toml` is skill-pack.toml read, `bpmn` the pack's
    processes (bpmn_processes)."""
    return _problems(doc, toml, bpmn, [])


def _problems(doc: dict, toml: dict | None, bpmn: dict[str, dict] | None, warnings: list[str]) -> list[str]:
    verbs, conns = doc.get("verbs", []), doc.get("connections", [])
    recips, procs, tasks = doc.get("recipients", []), doc.get("processes", []), doc.get("tasks", [])
    out = (_twice(verbs, "name", "verb") + _twice(conns, "env", "connection") + _twice(recips, "word", "recipient")
           + _twice(procs, "id", "process") + _twice(tasks, "name", "task"))
    verb_names = {v["name"] for v in verbs}
    envs = {c["env"] for c in conns}
    words = {r["word"] for r in recips}
    for t in tasks:
        name = t["name"]
        if t["run"][0] not in verb_names:
            out.append(f"task {name!r}: runs {t['run'][0]!r}, not one of verbs")
        where = f"task {name!r}"
        if why := schedule_fields.string_list_problem(t, "requires"):
            out.append(f"{where}: {why}")
        else:
            out += [f"{where}: requires {schedule_fields.value_repr(e)}, not one of connections"
                    for e in t.get("requires", []) if e not in envs]
        if why := schedule_fields.notify_problem(t):
            warnings.append(f"{where}: {why}")
        else:
            notify = t.get("notify", [])
            out += [f"{where}: notifies {schedule_fields.value_repr(w)}, not one of recipients"
                    for w in notify if w not in words]
            if AGENT in notify:
                out.append(f"{where}: notifies {AGENT!r}, this agent: what a failed task tells is its command's output, "
                           f"and a notice to {AGENT!r} is an instruction to the agent; notify a person's word")
        invalid_cron = _cron(where, t.get("cron"))
        if invalid_cron:
            out += invalid_cron
        else:
            why = (schedule_fields.timeout_problem(t.get("timeout_minutes"))
                   or schedule_fields.expect_within_problem(t.get("expect_within")))
            if why:
                out.append(f"{where}: {why}")
    for p in procs:
        for n, g in enumerate(p.get("triggers") or []):
            if isinstance(g, dict) and g.get("kind") == "schedule":
                where = f"process {p['id']!r}: trigger {n}"
                if why := schedule_fields.notify_problem(g):
                    warnings.append(f"{where}: {why}")
                why = schedule_fields.schedule_fields_problem(g)
                if why:
                    out.append(f"{where}: {why}")
                    continue
                invalid_cron = _cron(where, g["cron"])
                if invalid_cron:
                    out += invalid_cron
                elif (why := schedule_fields.timeout_problem(g["timeout_minutes"])):
                    out.append(f"{where}: {why}")
        kinds = [g.get("kind") for g in p.get("triggers") or [] if isinstance(g, dict)]
        if p["start"] == "schedule" and "schedule" not in kinds and not any(p["id"] in t["run"][1:] for t in tasks):
            out.append(f"process {p['id']!r}: started by schedule, and no schedule trigger or task runs it")
        if p.get("triggers") is not None and p["start"] == "schedule" and "schedule" not in kinds:
            out.append(f"process {p['id']!r}: start is schedule, and its triggers have no schedule")
        if p["start"] in ("request", "event") and "schedule" in kinds:
            out.append(f"process {p['id']!r}: start is {p['start']}, and a trigger is a schedule")
    lanes: dict[str, str] = {}
    for r in recips:
        for lane in r.get("lanes", []):
            if lane in lanes:
                out.append(f"lane {lane!r}: taken by recipients {lanes[lane]!r} and {r['word']!r}")
            lanes.setdefault(lane, r["word"])
    if "database" in (doc.get("migrations") or {}):
        try:
            manifest.check_database(doc["migrations"]["database"])
        except manifest.ManifestError as e:
            out.append(str(e))
    if any(r["word"] == AGENT and r.get("settles") for r in recips):
        out.append(f"recipient {AGENT!r} settles: {AGENT!r} is this agent, and a stopped run's notice carries what the run "
                   "said; a person settles a run, the agent never decides it")
    if procs and not any(r.get("settles") for r in recips):
        out.append("a pack that declares processes needs a recipient that settles a stopped run")
    if toml is not None:
        rel = toml.get("release", {})
        line = rel.get("line") if isinstance(rel, dict) else None
        if line is not None and not (isinstance(line, str) and LINE.match(line)):
            out.append(f"skill-pack.toml [release] line {line!r}: one lower-case word (letters, digits, dashes)")
        if isinstance(rel, dict) and "delivery" in rel and rel["delivery"] not in ("direct", "bundled"):
            out.append('skill-pack.toml [release] delivery must be "direct" or "bundled"')
    if bpmn is not None:
        out += [f"{v['file']}: does not parse ({v['error']})" for k, v in bpmn.items() if k.startswith("!")]
        for p in procs:
            found = bpmn.get(p["id"])
            if found is None or found["file"] != p["file"]:
                where = f"; it is in {found['file']}" if found is not None else ""
                out.append(f"process {p['id']!r}: no <process id={p['id']!r}> in {p['file']}{where}")
            elif not found["executable"]:
                out.append(f"process {p['id']!r}: {p['file']} does not mark it isExecutable=\"true\": the engine will not run "
                           "a process the host starts")
        declared = {p["id"] for p in procs}
        for t in tasks:
            out += [f"task {t['name']!r}: runs process {a!r}, not one of processes" for a in t["run"][1:]
                    if a in bpmn and a not in declared]
    return out


def unknown(doc: dict) -> list[str]:
    """The fields the host layer does not know, including package-owned fields since no claims are read here.
    The CLI reports only the unclaimed unknown fields returned by `manifest.fields`."""
    return manifest.unknown(doc)


def check(root: Path) -> list[str]:
    """The FAIL lines for the pack at root, except what main() adds: a field a package owns (manifest.fields) and, with --strict, the unknown fields."""
    return _check(root)[0]


def _check(root: Path) -> tuple[list[str], list[str], list[str]]:
    """(FAIL lines, processes not executable, WARN lines) for the pack at `root`.
    `main()` adds the lines for a field a package owns (`manifest.fields`) and, with `--strict`, the unknown fields."""
    try:
        doc = json.loads((root / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as e:
        return [f"{FILE}: cannot be read ({e.__class__.__name__}: {e})"], [], []
    if not isinstance(doc, dict):
        return [f"{FILE}: not a JSON object"], [], []
    if doc.get("format") != FORMAT:
        return [f"{FILE}: format {doc.get('format')!r}, this checker reads {FORMAT!r}"], [], []
    toml_path = root / "skill-pack.toml"
    toml = tomllib.loads(toml_path.read_text(encoding="utf-8")) if toml_path.is_file() else None
    bpmn = bpmn_processes(root)
    warnings = []
    out = _problems(doc, toml, bpmn, warnings)
    if toml is None:
        out.append("skill-pack.toml: not found beside host.json")
    elif toml.get("contracts"):
        _, lock_problems = bundle_locks.check(toml, root / "uv.lock")
        out += lock_problems
    return out, drafts(bpmn), warnings


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    strict = "--strict" in args
    args = [a for a in args if a != "--strict"]
    if len(args) != 1:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    root = Path(args[0])
    found, draft, warnings = _check(root)
    try:
        doc = json.loads((root / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        doc = None
    extra, owned = manifest.fields(doc, root) if isinstance(doc, dict) and doc.get("format") == FORMAT else ([], [])
    found += owned
    for k in extra:
        if strict:
            found.append(f"{k}: a field the host layer does not know (--strict)")
        else:
            print(f"WARN {FILE}: {k}: a field the host layer does not know (a newer engine's, or a typo)")
    if strict:
        found += warnings
    else:
        for warning in warnings:
            print(f"WARN {FILE}: {warning}")
    for p in found:
        print(f"FAIL {FILE}: {p}")
    if draft:
        print(f"INFO processes: {len(draft)} not marked isExecutable=\"true\" (the engine neither checks nor runs them): "
              + ", ".join(draft))
    if not found:
        print(f"OK {FILE}: agrees with itself, skill-pack.toml and the pack's processes")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
