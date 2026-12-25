"""engines/runner: the host-wide runner (engine v0.5.0): one process per host that runs every
installed pack's schedule itself, with no agent turn in between.

It is shipped as the zylos component `agent-flow` (components/agent-flow: SKILL.md, ecosystem.config.cjs with the one pm2 app
`zylos-agent-flow`, runner.py); tools/runner_release.py builds the component's tree. Every 60 seconds it reads zylos's
`components.json` and each pack's `host.json` (`<skillDir>/host.json`), and runs, for every pack whose `engine` is 0.5.0 or
newer, its `processes[].triggers` of kind `schedule` and all its `tasks` (wake included), each in a child process through
the pack's own command. A pack is never imported: the one contract between them is `agent-flow.runner-cli/1` (CONTRACT,
frozen; docs/versioning.md):

  executable   `<home>/bin/<cli.bin>` (host.json `cli.bin`); a notice goes through `python3 <skillDir>/scripts/host.py tell
               <word>... --about <text>`, the body on stdin.
  calls        `start <process> <object> --day <YYYY-MM-DD> --json` (the day in the trigger's zone); a task's `run` as
               written; a zone verb `<verb> --json`.
  environment  the working folder is the pack's skillDir, stdin /dev/null, the runner's environment (less CHILD_ENV_DROP)
               plus AGENT_FLOW_RUNNER=1, AGENT_FLOW_TRIGGER=<trigger id>, AGENT_FLOW_PLANNED_AT=<the planned time, UTC>.
  result       the last JSON object on stdout determines the result. No object means crashed. An object with a `log`
               key, no string `code`, and either `ok: false` or `error` with no `ok` also means crashed. Otherwise
               a boolean `ok` gives done (true) or refused (false). Without a boolean, `error` gives refused, else done.
               Refused keeps its string `code`. Code `flow_run_busy` makes it busy: the pack's flow.db lock was held,
               so it is tried again. A run killed at its timeout is timeout. The exit status is copied into the ledger only.
  zone verb    a JSON object whose `tz` is an IANA name; other keys ignored.
  output       the last 64 KiB of stdout and of stderr are kept, with the pack's connection values replaced by their names.

The modules: declared.py (what the packs declare, which the runner takes), judge.py (a run's result, redaction),
locks.py (one lock per trigger held by the child, the pid file a restarted runner adopts by), core.py (the runner:
scan, plan, launch, poll, notices, ledger, status, and the outside watch), __main__.py (`python3 -m engines.runner serve |
once | status | pause | resume | watch`).

Stdlib only. It imports engines/flow/cron.py and schedule_fields.py, and the version in engines/flow/__init__.py.

Every child the runner starts gets its environment from child_env: the runner's environment without
CHILD_ENV_DROP, plus the call's own keys. pm2 starts the runner in fork mode with an IPC channel and sets NODE_CHANNEL_FD
(and NODE_CHANNEL_SERIALIZATION_MODE); a node child that inherits them takes one of its own descriptors for that channel
and aborts (SIGABRT, exit -6) after printing its output: the scheduler's `list --json`, `c4-send.js` behind a notice, a
pack's command written in node. runner.py drops the same keys from its own environment before the runner is imported.
"""

import os
from typing import Mapping

CONTRACT = "agent-flow.runner-cli/1"     # the frozen call contract between the runner and a pack
STATUS_FORMAT = "agent-flow.runner-status/1"   # status.json, read by a pack's doctor
NAME = "agent-flow"                      # the component's name; its pm2 app is zylos-agent-flow

CHILD_ENV_DROP = ("NODE_CHANNEL_FD", "NODE_CHANNEL_SERIALIZATION_MODE")   # never handed to a child: pm2's IPC channel


def child_env(extra: Mapping[str, str] | None = None, base: Mapping[str, str] | None = None) -> dict[str, str]:
    """A child's environment: `base` (the runner's own, os.environ, when None) and `extra` over it, without CHILD_ENV_DROP
    (taken out last, so an `extra` naming one does not bring it back)."""
    env = {**(os.environ if base is None else base), **(extra or {})}
    return {k: v for k, v in env.items() if k not in CHILD_ENV_DROP}
