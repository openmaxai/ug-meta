"""engines/host: the host layer, what installs a pack from its host.json and keeps it running on a host (agent-flow/engine#16).

A pack writes one file for the host, `host.json` (agent-flow.host/1, registry/host-1.schema.json, checked by registry/host.py).
Everything else a host needs is made from it here, so no pack writes its own install entry or task prompts (protocol 12.14):

  manifest.py   reads host.json (the format word, and what the host layer uses of it).
  generate.py   writes the pack's host files from it: the linked command (`bin/<cli.bin>`), the hook shells the host runs
                (`hooks/*.js`), `scripts/host.py`, and the host's keys of SKILL.md's front matter (bin, lifecycle hooks, config,
                next steps). `--check` fails when one is out of date, for the pack's CI.
  install.py    what the hooks do: the connections a person set up (`connections.json`, readable by this install only),
                where each recipient word is told (`recipients.json`), the scheduled tasks reconciled with the host's
                scheduler by name (`<install_name>.<task>`, one prompt per task made from its `run`), the pack's doctor,
                the linked command's environment (the data folder, the hub root whose exchange/ is the exchange folder, the connections), and `tell`.
  runtime.py    a release's locked dependencies the host installs (agent-flow/engine#82): with scripts/host-env.json (the
                release tool writes it when uv.lock locks a compiled wheel), post-install and post-upgrade make the pack's own
                environment in its data folder with `uv sync --frozen` of the release's uv.lock (the first-party packages, in
                scripts/, skipped), and the linked command runs the pack with that environment's python.
  zylos.py      the one host this layer knows today: where its data folders, linked commands and exchange folder are, its
                scheduler's command line and its send command. Everything a test or another host changes is a field.
  cli.py        `scripts/host.py <verb>`: exec, configure, post-install, post-upgrade, snapshot (the pre-upgrade hook),
                pre-uninstall, connections, recipients, tasks, status, tell, feedback, feedback-token, generate.
  feedback.py   `feedback` (agent-flow/engine#96): a complaint or finding to the shared inbox of skill-pack.toml
                `[feedback]`, one confidential issue at most once (a fingerprint in its title, a ledger in the data
                folder, a search before the create), with the host's one feedback token.
  release.py    a pack's release made installable (#30): the host layer copied into the released tree when it holds
                none, and the host files made there, so a pack ships host.json only and the host gets the files.
                zylos reads SKILL.md once when it copies a pack and runs none of the pack's code before that, so
                they cannot be made on the host; engines/release (`python3 -m engines.release`, #92) builds a release with it
                and publishes it.

What this layer does not do yet (agent-flow/engine#16, later slices): a console, installing the capabilities a role
requires. The pack's own database (host.json `migrations.database`) is brought forward on post-install and post-upgrade
since agent-flow/engine#76 (install.migrate_database).

Unlike engines/flow, this layer runs programs (the host's scheduler and send commands, the pack's own command) and reads
the environment: that is its job. A connection's value is the person's, kept in the install's data folder and handed to
the pack's command only. The one credential of its own is the host's feedback token (feedback.py, agent-flow/engine#96),
kept in the runner's data folder, sent only to the feedback inbox and never put into a pack's environment. Stdlib only.
"""

__version__ = "0.9.0"
ENGINE = "0.10.0"    # the engine release this host layer came with: what a pack with no engines/flow is checked against
                     # (host.json `engine`, final design section 2); the release commit sets it to the tag
