# kit/: the shared skill pack kit

The generic half of an agent skill pack, distilled from a skill pack that ran in production: protected human tables, the write guard, closed message registries, the `--json` contract, the clock and the data paths that agent-flow/engine's `engines/flow` runs on, and the drift guard, test runner and release tools a pack's own tests and CI take. Since 0.180.0 (agent-flow/kit#3) the kit serves agent-flow/engine and the new protocol packs (`capabilities/*`, `roles/*`) only: the dispatcher, verbs, doctor, the human gate, the bridge and the day-one suites stayed with the frozen packs, which vendor `ug/core/skill-pack-playbook`'s own copy of the kit. A skill pack adds only its domain.

Stdlib only, Python 3.12 (the fleet's one version, R18: a pack's `.python-version`; the test runner re-runs itself on it, `kit/pyversion.py`). Version: [VERSION](VERSION). Fingerprint: [MANIFEST.sha256](MANIFEST.sha256).

[`docs/`](docs/) holds the checklists every skill pack reads as they are (bug classes, the owner's review loop, triage, vendor API discovery). They arrive with every copy of the kit, whatever packs it takes, so a skill pack keeps no copy of its own (the owner's C5, R29). [`docs/standards.md`](docs/standards.md) comes the same way: the one pack standard every line of work meets, and the loop by which it changes.

## How a skill pack uses it

A skill pack never imports the kit from the playbook. It vendors a plain copy:

```
python3 kit/tools/vendor.py --skill-pack ../acme-skill-pack            # kit and console
python3 kit/tools/vendor.py --skill-pack ../acme-skill-pack --kit      # the kit only
python3 kit/tools/vendor.py --skill-pack ../acme-skill-pack --dry-run  # what would change
```

- The kit lands in `<skill-pack>/scripts/kit/` (`[skill_pack].scripts_dir`, default `scripts`), so `scripts/` on `sys.path` makes `import kit` work and `git archive` ships it. The console lands in `<skill-pack>/console/`, with a `VERSION` file naming the kit version it was vendored with.
- `tests/` stays behind; every copy gets its own `MANIFEST.sha256`. A second run with nothing new changes nothing and says so.
- `scaffold/new_skill_pack.py` does this for a new skill pack, together with the templates, and generates the skill pack's first tests.

### Packs

Every module belongs to one pack in [packs.json](packs.json) (each pack's `side` and its `modules`, each with a one-line note; the shape is [packs-1.schema.json](packs-1.schema.json)), and a skill pack vendors only the packs it names in `skill-pack.toml`:

```toml
[kit]
packs = ["host"]            # base and testkit always come; no [kit] packs = every pack
```

Engine v0.5.0 (final design 6, 7, 7.1) took a line of business's modules out of the kit: `contracts` and the exchange folder code of `raw` (the `exchange` pack), `prices`, `kb_reader` (`kb`), `twin` (`twin`, with the dispatcher's built-in `twin` verb), `changes`, `event_days`, `event_catalogue`, `level_cut` (`ads-core`), and `market` with every module that needs it: `facts`, `decisions`, `pending`, `queue`, `execute`, `stories`, `schema_base` (the seven human tables: `db.with_human(base=...)` now takes them from the caller), `card_roles`, `autonomy_level`, `file_gate`, `guards/hub_keys`. Their origin is `ug/core/skill-pack-playbook`'s kit (`ug-kit-0.152.1`), which the packs that use them vendor.

| Pack | What it holds | Who takes it |
| --- | --- | --- |
| `base` | the contract, messages, clock, paths, config; the database and the protection of the human tables a pack hands it; the write guard, the single-instance lock, atomic writes, the usage counts; `tools/leak_guard.py` (the pre-push guard) | every skill pack |
| `autonomy` | `autonomy` | a skill pack that reads who signed a row (L0 and L1); a batch of writes is approved by one card a person approves once, a step in the engine's process (agent-flow/engine#36) |
| `host` | `heartbeat` | a skill pack whose scheduled tasks a person should hear about when one did not run (engines/flow's schedule reads its file) |
| `testkit` | `guards/`, `testing/`, `tools/` | every skill pack's own tests (keep it in `[release].internal`) |

A module imports only `base` and its own pack, so any choice of packs imports cleanly (`tests/test_packs.py`). A module's message codes (`message_codes.d/<module>.json`) travel with it. `vendor.py` refuses to leave out a module the skill pack's own code imports: it names the file and the pack to add. `scaffold/new_skill_pack.py --packs host` writes the line for a new skill pack.

A pack that follows the development half at a moving ref instead (`ci/dev.gitlab-ci.yml` at `kitdev-stable`, #669) is described in [docs/maintaining.md](../docs/maintaining.md), "Kit upgrades by Renovate".

The skill pack declares itself once, in `skill-pack.toml` at its root ([templates/skill-pack.toml](../templates/skill-pack.toml)); every kit module reads names from it through `kit.config` and hard-codes none:

| Section | What the kit reads |
| --- | --- |
| `[skill_pack]` | `name`, `cli` (the word in every `next` command, the script `<scripts_dir>/<cli>.py` and `db_file`'s default; `config().cli` prints `<P>_CLI` instead when that is set to a plain word, as a host's wrapper does with the linked name, while `config().cli_word` stays the toml word for file names and guards), `env_prefix` (`<P>_DATA_DIR`, `<P>_DB`, `<P>_CONFIRM_CODE_SECRET`, `<P>_ALLOW_WRITES`, `<P>_KILL`, `<P>_AUTH_ENV_PATHS`, `<P>_TOKEN_SOURCE`), `db_file`, `scripts_dir`, `languages` (one `meaning_<lang>` per message row), `markets` (the closed set; `[]` = no partition), `home_env_file` |
| `[ssot]` | `dir`, and the registries: `message_codes` (plus `<dir>/message_codes.d/*.tsv`), `fact_keys`, `decision_keys`, `constants`, `story_checks` |
| `[release]` | `internal` (export-ignore: what `publish_github.py` leaves out of a release), `must_ship`, `runtime` |
| `[contract]`, `[guards.*]` | optional: `no_db_next` (the `next` of a read that finds no database); the guards' parameters (`[guards.clock]`, `[guards.test_clock]`) |

The verb table and its dispatcher (`verbs.py`, `cli.py`), doctor and the human gate left the kit in 0.180.0 (agent-flow/kit#3): a role pack's command line is engines/host's (`engines/host/cli.py`), and the frozen packs keep the playbook's copy. The fake skill pack in [tests/fake_skill_pack/](tests/fake_skill_pack/) is what the kit's own tests bind.

## The modules

Each module's docstring says what it guards and names its test; this is the map.

| Module | What it guards | Test |
| --- | --- | --- |
| `config.py` | A skill pack declares itself once (`skill-pack.toml`); a bad declaration fails at load; which skill pack is bound; `use()` clears every cache | `test_config.py` |
| `messages.py` | Every English message is a `Msg` with a code from a closed registry (kit base + fragments, JSON by [message_codes-1.schema.json](message_codes-1.schema.json), + the skill pack's registry and fragments, TSV); a code defined twice anywhere is refused; one rule for where a code is defined | `test_messages.py` |
| `contract.py` | One stdout document under `--json`, failures included; `SkillPackError`; coded usage errors (`Parser`); the pack's version | `test_contract.py` |
| `dates.py` | One clock every layer reads, patchable in one place | `test_dates.py`, `test_clock.py` |
| `usage.py` | What the host's pack ran into, as counts (#306): the refusals by message code; per guard (the write switches, the allowlist, the single-instance lock, and any `usage.guard(name)` a pack calls) the times reached and refused. **Counts only**: a verb's words when `<P>_USAGE_VERB` names them (else `(unknown)`), a code, a day, a number; never an argument, a path, a value or a client's name. One file per data folder, `<state>/<cli>/usage/<key>/usage.json` (0600; `<state>` is `<P>_USAGE_DIR`, else `$XDG_STATE_HOME`, else `~/.local/state`, `<key>` a hash of the data folder's path), 40 days, written under a lock; **nothing is written in the data folder** (#387: a read verb leaves it byte for byte as it was, a folder with no database stays empty, a read-only copy is counted all the same), and a data folder that is not declared or does not exist counts nothing; a test (`KIT_TEST_RUN=1`) counts only when `<P>_USAGE=1`; it never fails a verb (no data dir, `<P>_USAGE=0`, a bad file: nothing counted, silently). Names follow OpenTelemetry's GenAI conventions (`gen_ai.operation.name`, `gen_ai.tool.name`, `gen_ai.agent.name`, `error.type`; the rest under `skill_pack.`), no collector. The calls and help reads the dispatcher counted, and the `diag` summary, left with `cli` and `diag` in 0.180.0 | `test_usage.py`, `test_usage_read.py` |
| `atomic.py`, `single_instance.py` | A half-written file is never seen (the temp file is fsynced before the rename); a second scheduled run skips | `test_atomic.py` |
| `paths.py` | The data dir is required and absolute, never the cwd; one resolver for the DB | `test_paths.py` |
| `heartbeat.py` | A scheduled task that did not run is named: `heartbeat beat TASK` after a good run, `heartbeat check --expect TASK=SECONDS` lists the tasks whose last good run is older (never run counted from first watched); one line for a person, a beat file that cannot be read is a refusal, never "nothing overdue"; pack `host` | `test_heartbeat.py` |
| `db.py` | Human tables are never dropped, never reshaped (a release's migration keeps them whole: [docs/upgrades.md](../docs/upgrades.md)), never shrink; triggers in the file; backups before a rebuild; a lossy rebuild and a newer file are refused; an upgrade is snapshot first (`.backup/<old version>/`), all or nothing, degraded and restorable when it fails (#469) | `test_db.py` |
| `registry.py` | A registry TSV is read strictly (`read_tsv`: every required column, every row the header's cell count, an id unique and non-empty, a bad file a coded refusal). The fact key, decision key and threshold registries, `limits_file` and `superseded_overrides` left the kit in 0.180.0 (agent-flow/kit#3) | `test_registry.py` |
| `write_guard.py` | Kill switch, opt-in and an exact-shape allowlist for every outbound write | `test_write_guard.py` |
| `autonomy.py` | The levels L0 (a person does it) and L1 (a code per write) and the readers every level needs, pure over the data a skill pack passes: `signed` (a row a person signed, `<user>@tty|relay`), `declarer` / `declare_why` (who a signed row speaks for against the owner registry the pack passes: a colleague's confirm or a relay with no quoted words is refused). The scoped approval, the owner's switch, the rule switch, their tier registry, caps, undo and digest were removed in 0.176.0: one card a person approves once covers a batch (agent-flow/engine#36) | `test_autonomy.py` |
| `guards/` | The structural rules a skill pack's own tests call: vendored-copy drift (`drift.py`: a vendored kit, console, engines/flow or engines/host matches its `MANIFEST.sha256`; a hint when the named playbook's kit is weeks newer), one clock (`clock.py`: no calendar read but `kit.dates.now()`, by AST), registry tables keep their shape (`tsv_shape.py`). The other guards (ssot, release, layering, the `--json` contract, boundaries, roadmap, research, evals, router, ...) and the day-one suites (`testing/suites.py`) left the kit in 0.180.0 with the frozen packs that ran them | `test_guards.py`, `test_clock.py`, `test_clockreads.py`, `test_tsv_shape.py` |
| `testing/` | The test convention: `check()`/`finish()`, the RESULT-gated runner (`--fast` leaves out the files with their own `# kit-timeout` time limit, `--full` runs all; a whole run, `--full` or no filter, runs every file under `env -i`: a minimal PATH, a fresh HOME and none of the caller's variables, as the CI runner does, so a test that passes only on this machine fails here (`--clean-env` asks for it on a filtered run, `--no-clean-env` turns it off, `KIT_TEST_ENV_KEEP=NAME,NAME` passes named variables); the run's cost and slowest files are printed, a file over 60 s with no time limit of its own fails, a run of more than 20 files takes one of the machine's places (`slots.py`: `SUITE_SLOTS`, default cores // workers) and the next waits; four files at a time at a low priority, one bytecode cache per run outside the checkout, a file's cost the smaller of its wall and CPU time); `clockreads.py`, the clock guard (a pack's `[guards.test_clock] mode = "fail"`: a test file whose run read the real clock fails, ug/hq#272) | `test_check.py`, `test_clockreads.py`, `test_run_tests.py`, `test_slots.py` |
| `tools/` | `manifest.py` (the fingerprint, and which file is the development half), `vendor.py` (the plain copy, only the packs a skill pack takes; `--flow`, `--host` copy engines/flow and engines/host), `packs.py` (the pack table and the import reader), `devhalf.py` (#669: the development half put into a pack that does not commit it), `worktree_guard.py` (#232: refuses a commit when `core.worktree` is set in the shared config or git's top level is not the folder; the pre-commit config runs it), `gitleaks.py` (the secret scan: gitleaks pinned by version and SHA-256, `gitleaks.toml` its rules; the CI job and the pre-commit hook run it), `pin_node.py` (the Node CI and the runners test with, pinned by version and SHA-256), `leak_guard.py` with `pre-push.sample` (a push whose added lines, paths or messages hold a client term is refused; the term lists stay outside the repository, and none = refused; [BUILD.md](../BUILD.md), B1), `publish_github.py` (#258: a version tag's `git archive` guarded (secret scan, client-name guard) and pushed as one commit and the tag to the group's GitHub organisation, private, where the host installs and upgrades it natively; [docs/upgrades.md](../docs/upgrades.md)), `host_release.py` (below). The governance tools (`land.py`, `changelog.py`, `release_issues.py`, `release_notes.py`, `mr_form.py`, `closes_gate.py`, `claude_issue.py`, `doc_refs.py`, `tag_carried.py`, `roadmap_sync.py`, the eval tools, ...) left the kit in 0.180.0: ug/dev/hq and the frozen packs run the playbook's copy | `test_manifest.py`, `test_vendor.py`, `test_packs.py`, `test_devhalf.py`, `test_worktree_guard.py`, `test_gitleaks.py`, `test_pin_node.py`, `test_leak_guard.py`, `test_publish_github.py`, `test_host_release.py` |
| `ci/checks.gitlab-ci.yml`, `templates/pre-commit-config.yaml` | The CI jobs a skill pack may include (`secret scan` with gitleaks, `selected check` and `full check`, by default as `selected check (pool)` / `full check (pool)` on the cloud docker pool via `ci/pool_setup.sh` (ug/hq#107, #686); they stay on the full-check runner where a pack sets `KIT_MAC_CHECK` to its own project path with a one-line reason (macOS only), or takes the development half by include (#494); `publish config` and `publish github`; `KIT_POOL_CHECK` is deprecated and still works; no current pack includes it: the new protocol packs take `ci/host-release.gitlab-ci.yml`. The jobs `closes check`, `doc refs`, `release base`, `merge request form`, `release notes`, `release gaps`, `tag carried` and `claude` left in 0.180.0 with their tools) and the pre-commit hooks `vendor.py` writes to the pack's `.pre-commit-config.yaml` while its first line is the kit's (gitleaks on commit, the leak guard and the pre-push tests on push) (X194) |
| `ci/host-release.gitlab-ci.yml`, `tools/host_release.py` | The publish of a pack that ships host.json and takes no `ci/checks.gitlab-ci.yml` (a capability, ug/base/protocol#91): vendored with `vendor.py --kit --host`, its `.gitlab-ci.yml` includes `scripts/kit/ci/host-release.gitlab-ci.yml`, and on a `vX.Y.Z` tag the job `host release` (stage `.post`, after the pack's own jobs) runs the pack's copy of `host_release.py publish . $CI_COMMIT_TAG`: the host files made from host.json, the kit's development half left out, the same guards and push as `publish github`, to `<org>/<install name>`; the same tag with the same content again is "already published". The settings as `publish github` reads them: skill-pack.toml `[publish]` `org` and `token_var`, KIT_PUBLISH_ORG / KIT_PUBLISH_GITHUB_TOKEN winning when set, the group's KIT_PUBLISH_CLIENT_TERMS | `test_host_release.py`; the whole release and the job: `tests/test_host_release.py` (repository root) |

## What each guard paid for

Real incidents from the source project, kept with the module that now prevents them. The rows above say what a module guards; these say why it does.

| Module | Paid for |
| --- | --- |
| `db.py` | Client facts were wiped once. A rolling window moved between a schema change and the ingest, so raw held as many days as the table, but later ones: a count check passed and the rebuild dropped the oldest days (so the check compares the set of days). |
| `messages.py` | Codes were added to a live skill pack in one change without removing a key: about 70 at once. |
| `atomic.py`, `single_instance.py` | A crash mid-write left a truncated raw file that the next ingest read as data; an hourly run outlasted the hour and two drains raced. |
| `heartbeat.py` | *Seen once* (an ads skill pack reading its agent host's scheduler, ROADMAP X423): the host's scheduler skips a run that is late beyond its threshold and only logs it, so a skill task that stopped running looked the same as one with nothing to report. |

The gate protocol end to end (`test_e2e_shop.py`) left with those modules in engine v0.5.0; the gate itself (`human.py`) left in 0.180.0.

## The rules

Each rule has a test that fails when it breaks.

- **Stdlib only.** Vendoring stays a plain copy, and a skill pack installs nothing for the kit. *(tests/test_kit_rules.py)*
- **No domain words.** The kit names no platform, client or product (the market partition left with `kit.market` in engine v0.5.0; the identifiers a few kept modules still carry are counted in `tools/boundary/allowlist.json`, so no new one comes in); everything domain-specific is a parameter in `skill-pack.toml` or a hook. A contract's `x-producer` / `x-consumers` list of pack names is the one line not read (#499). *(tests/test_kit_rules.py)*
- **Never imports the console, and the console never imports the kit.** They meet only in JSON: the gate challenge (`confirm_code_required`, `subject`) and the console's ask format. *(tests/test_kit_rules.py; tests/test_e2e_shop.py proves they still meet)*
- **Every message coded.** A module owns one fragment, `message_codes.d/<module>.json`, en and zh, and emits every code in it. *(each module's test, `check_registry_closed`)*
- **Every test file** runs alone (`python3 kit/tests/test_x.py`), uses `kit.testing.check`, and prints `RESULT: N passed`; `python3 kit/tests/run.py [filter]` fails a file without that line.

## Upgrades and drift

- **A fix goes upstream first.** Change the kit here, with its test and a `Changelog: <type>` trailer on one of its commits (never a [VERSION](VERSION) bump: the release picks it, `tools/release.py`, X197); leave `MANIFEST.sha256` as it is: it is the last release's, and only `tools/release.py` writes it (#442: two kit changes never meet in a generated file; the playbook's `tests/test_manifest_release.py` refuses a branch that changes it, asks a release for a fresh one, and the release train tags no commit whose fingerprint is stale).
- **Then re-vendor** each skill pack: the week's tag `ug-kit-X.Y.Z` (one a week, Tuesday; a hotfix at once; the next bullet) starts Renovate, which opens "Re-vendor the kit to X.Y.Z" in every pack on its allowlist, and the playbook's `tools/renovate_land.py` arms auto-merge where the pack's pipeline gates it (`selected check` on a merge request, R108) (docs/maintaining.md, "Kit upgrades by Renovate"); by hand it is `python3 kit/tools/vendor.py --skill-pack PATH` (or `scaffold/new_skill_pack.py --update-kit`) and the skill pack's suite. Merge it in the skill pack as its own change. The copy's `MANIFEST.sha256` equals this one.
- **A tag is a weekly train, a version is a release.** A release pull request (`tools/release.py`) sets `kit/VERSION`, regenerates the fingerprint and writes the CHANGELOG section, and lands whenever it is ready; that only makes the version *pending*. The playbook's job `tag kit` (`tools/kit_train.py`) tags the newest pending version once a week, on Tuesday at 18:00 Asia/Shanghai (#532; a hotfix, at once, is only a broken live client, a security issue or a release the owner orders (#670): the label `hotfix` and a `Hotfix: live-client-broken|security|owner-ordered <issue link>` commit line, both; anything else off-day is refused), so a skill pack gets one Renovate merge request a week, not one per release ([docs/maintaining.md](../docs/maintaining.md), "Kit upgrades by Renovate").
- **A skill pack that falls behind is told, not failed.** With `[kit] playbook = "../skill-pack-playbook"` in its `skill-pack.toml`, its `tests/test_kit_drift.py` prints `behind: kit X.Y.Z, playbook A.B.C (N days older)` when its kit was released more than three weeks before that checkout's newest release (the days of its `kit-X.Y.Z` tags, #328; the heading of its `CHANGELOG.md` where it has no such tag), or a major ago: an age, not a count, so a kit released more often does not make a pack move more often. Where a date cannot be read, more than two minor versions behind.
- **Never edit a vendored copy.** A skill pack's `tests/test_kit_drift.py` (`kit.guards.drift`) fails on any changed, added or removed file under `scripts/kit/` or `console/`, and when the two copies' versions differ.
