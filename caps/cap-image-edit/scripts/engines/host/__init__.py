"""engines/host: the host layer, what installs a pack from its host.json and keeps it running on a host.

A pack writes one file for the host, `host.json` (agent-flow.host/1, registry/host-1.schema.json, checked by check.py).
Everything else a host needs is made from it here, so no pack writes its own install entry or task prompts (protocol 12.14):

  manifest.py   reads host.json (the format word, and what the host layer uses of it; the fields owned by first-party packages
                listed in scripts/first-party.json or a legacy uv.lock).
  check.py      `python3 -m engines.host.check [--strict] <pack root>`, the pack's CI: what host.json's schema cannot say.
  bundle_locks.py  the capability locks of skill-pack.toml [bundle] (every [contracts].uses name locked to a GitLab project
                and a vX.Y.Z tag, or to a package uv.lock locks), checked offline; check.py and the release tool read them.
  generate.py   writes the pack's host files from it: the linked command (`bin/<cli.bin>`), the hook shells the host runs
                (`hooks/*.js`), `scripts/host.py`, and the host's keys of SKILL.md's front matter (bin, lifecycle hooks, config,
                next steps). `--check` fails when one is out of date, for the pack's CI. The post-install and post-upgrade
                hooks first install, with zylos, the runner and capability components a role's release carries (runner/,
                caps/), then run the pack's own hook.
  install.py    what the hooks do: the connections a person set up (`connections.json`, readable by this install only),
                where each recipient word is told (`recipients.json`), the scheduled tasks reconciled with the host's
                scheduler by name (`<install_name>.<task>`, one prompt per task made from its `run`), the pack's doctor,
                the linked command's environment (the data folder, the hub root whose exchange/ is the exchange folder, the connections), and `tell`.
  runtime.py    a release's locked dependencies the host installs: with scripts/host-env.json (the
                release tool writes it when uv.lock locks a compiled wheel), post-install and post-upgrade make the pack's own
                environment in its data folder with `uv pip install --require-hashes` from scripts/host-requirements.txt.
                First-party packages stay in scripts/ and are listed in scripts/first-party.json. Legacy releases
                use their own uv.lock. The linked command runs the pack with that environment's python.
  zylos.py      the one host this layer knows today: where its data folders, linked commands and exchange folder are, its
                scheduler's command line and its send command. Everything a test or another host changes is a field.
  cli.py        `scripts/host.py <verb>`: exec, configure, post-install, post-upgrade, snapshot (the pre-upgrade hook),
                pre-uninstall, connections, recipients, tasks, status, tell, feedback, generate.
  feedback.py   `feedback` reports that the channel is unavailable and asks the pack to keep its outbox entry.
  errors.py     what cli.main and role.main do with an unexpected error: the traceback appended to the data folder's
                logs/host-errors.log (or a file in the system temporary folder), a one-line reason and the log's path returned.
  release.py    a pack's release made installable: the host layer copied into the released tree when it holds
                none, and the host files made there, so a pack ships host.json only and the host gets the files.
                zylos reads SKILL.md once when it copies a pack and runs none of the pack's code before that, so
                they cannot be made on the host; engines/release (`python3 -m engines.release`) builds a release with it
                and publishes it.

What this layer does not do yet (later slices): a console. The pack's own database (host.json `migrations.database`)
is brought forward on post-install and post-upgrade by install.migrate_database.

Unlike engines/flow, this layer runs programs (the host's scheduler and send commands, the pack's own command) and reads
the environment: that is its job. A connection's value is the person's, kept in the install's data folder and handed to
the pack's command only. Stdlib only.
"""

__version__ = "0.12.0"
ENGINE = "0.13.0"    # the engine release this host layer came with: what a pack with no engines/flow is checked against
                     # (host.json `engine`); the release commit sets it to the tag
