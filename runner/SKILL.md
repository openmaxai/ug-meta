---
name: agent-flow
version: 0.13.0
description: >-
  The agent-flow runner: one service per host that runs every installed agent-flow pack's schedule on time (host.json
  triggers and tasks, wake included), each through the pack's own command, with no agent turn in between. Use when
  asked whether a pack's scheduled run or wake ran, why a pack's schedule is held, to pause or resume one pack or one
  of its triggers (`runner.py pause <pack> [<trigger>] --by <who> --reason <why>`, `runner.py resume <pack> [<trigger>]`),
  or to check the runner's heartbeat: `python3 ~/zylos/.claude/skills/agent-flow/runner.py status`; when a pack's
  recipients were told a task was not done in time (runner_expect_within) or the runner was down (runner_down, from the
  scheduler task agent-flow.watch). Service: pm2 zylos-agent-flow.
type: utility

lifecycle:
  service:
    type: pm2
    name: zylos-agent-flow
    entry: runner.py
  hooks:
    post-install: hooks/post-install.js
    post-upgrade: hooks/post-upgrade.js
    pre-uninstall: hooks/pre-uninstall.js
  data_dir: ~/zylos/components/agent-flow
  preserve:
    - config.json

next-steps: "Install it in a terminal (`zylos add`, not --json, so the service starts). Then check the heartbeat: `python3 ~/zylos/.claude/skills/agent-flow/runner.py status`. A pack whose host.json engine is 0.5.0 or newer is run from the next scan (60 seconds); one still holding scheduler prompts of an older release is held until `node hooks/post-install.js` is run in its folder."
---

# agent-flow runner

The host-wide runner of the agent-flow engine (engines/runner, engine v0.5.0). It reads `~/zylos/.zylos/components.json`
every 60 seconds and each installed pack's `host.json`; for every pack whose `engine` is 0.5.0 or newer it starts the
pack's scheduled processes (`start <process> <object> --day <day> --json`) and tasks (`wake` and others, as written) at
their times, one child process each, through `~/zylos/bin/<cli.bin>`. It never imports a pack's code and never asks the
agent. The runner tells only the pack's own recipient words (a person's, never `agent`). The agent is still told of
its own steps by the engine, not by the runner: a `work` ask, or an ask on the `agent` lane, reaches it as a one-time
scheduler task: a `work` ask it hands in with `submit <code> --file ...`; an ask on its lane it never answers itself, a
person does.

## Installation from a role bundle

A role bundle may include this component in `runner/`. On Zylos Core 1.0.0 or newer, the role's post-install and post-upgrade hooks install it as the ordinary `agent-flow` component before processing bundled capabilities and running the role's own setup. They reuse the installed copy when its version is equal or newer. Uninstalling a role leaves shared components installed.

If a shared component's install or upgrade command fails, the role hook exits with status 1. Its last line starts with `安装未生效：` and names the component, the reason, and the role directory where you can rerun `node hooks/post-install.js` after fixing the problem.

## What to look at

- `python3 ~/zylos/.claude/skills/agent-flow/runner.py status`: the heartbeat, the packs taken, each trigger's next time,
  last result and why held, and how late it is: `last_started`, `due_since` (the oldest planned time not started on
  time), `late_minutes`, `missed_in_row`, `interval_minutes`, `why` (the latest reason; `runner_gap`: this runner was not
  scanning then; `busy`, `deferred`, `skipped_running`, or the hold's code), `reasons` (each reason of the streak, in
  order). A pack's own `doctor` reads the same and warns for a trigger more than one interval late.
- `~/zylos/components/agent-flow/ledger.jsonl`: one line per start, end, skip and miss, and a `held` line when a hold
  starts and when it ends (the last 7 days); a `skipped_running` line names who holds the lock (`holder`);
  `tails/<day>/` each run's last output, the pack's connection values replaced by their names.
- `python3 ~/zylos/.claude/skills/agent-flow/runner.py once --wait`: one scan now, by hand, only while the service is
  stopped (it holds the service's lock: beside the running service it refuses, `runner_already_running`, so nothing
  runs twice; the service scans every minute by itself).
- One pack runs one trigger at a time (they share its flow.db): a trigger due while another of its pack runs is
  `deferred` in the ledger and starts at a later scan; one that found the pack busy (`busy`, flow_run_busy) is tried
  again each scan until its next planned time. Neither is a failure and nobody is told while it waits. When its next
  planned time comes first, the one waiting is `missed` in the ledger: a flow's planned start is told once (naming the
  run it waited behind) and its recovery once; a task's is not told (its next time does the same work).
- No run goes unlimited: a task that names no `timeout_minutes` is ended after `task_timeout_minutes` (60), so a hung
  task holds its pack's other triggers an hour at most; the timeout is told like any failure.
- A trigger whose cron line or timeout cannot be used is skipped with a warning in `status`; the others run.

## Pausing one pack or one trigger

- `python3 ~/zylos/.claude/skills/agent-flow/runner.py pause <pack> [<trigger>] --by <who> --reason <why>`: from the
  next scan (within 60 seconds) none of the pack's triggers and tasks starts, or only that trigger does not (`<trigger>`
  is an id `status` lists: `p1.0`, `task.wake`). Only a pack this runner runs and a trigger it declares, names exact:
  anything else is refused (`runner_pause_unknown`) and nothing is written; when `~/zylos/.zylos/components.json` cannot
  be read (missing, not JSON) it is refused as `runner_pause_components_unreadable`, naming the file. Held
  `runner_paused`: `status` shows `held` and `paused` (`by`, `reason`, `at`), the ledger one `held` line when it starts
  and one when it ends, the pack's doctor warns `is held`, and the pack's settles words are told once who paused it and
  why (again when the who or why changes). A run already going is not stopped, the pack's own verbs still run by hand,
  and a pack's old scheduler prompts (if any are left) still run its tasks: the notice and `status` say so.
- Time paused is a stop, not a fault. Which planned times are skipped goes by when each was planned, not by when the
  runner looked: one planned from the moment of the pause (`at`) until the resume is skipped (`skipped_paused` lines in
  the ledger: count, first, last, who), never `missed`, not late, not in `missed_in_row`, no doctor late warning for
  them, even when the runner was stopped meanwhile or the resume came seconds before its next look. One planned before
  the pause started that the runner did not see (it was stopped) is missed as any runner gap is; one planned at or after
  the resume runs as usual. A run already queued before the pause and not started yet (held back, `deferred` or `busy`,
  though planned before the pause or at the moment it began) is skipped with them too, even when the pause and the resume both came between two
  looks of the runner (it was stopped, or both within the same minute); one queued after the resume runs: unlike a Kubernetes CronJob's `suspend`, which lets the
  Jobs it already created run, a pause here drops it. A run already going is not stopped. How late it already was before
  the pause is kept, not cleared: `due_since` and `missed_in_row` stay as they were (the skipped times are not added),
  `late_minutes` still counts from `due_since`, so the doctor still warns about it, and after the resume the streak goes
  on from there until a run of it ends done.
- `python3 ~/zylos/.claude/skills/agent-flow/runner.py resume <pack> [<trigger>]`: undoes that pause (without a trigger,
  the whole-pack pause only; `still_paused` lists the triggers paused by name). Nothing is told on resume, and nothing
  is caught up: the next planned time runs as usual. A later pause is told again.
- Both write `~/zylos/components/agent-flow/paused.json` only (`{"<pack>": {"*" | "<trigger>": {by, reason, at}}}`; a
  resumed pause stays a week with `resumed` and earlier pauses of the same name in `earlier`, so the times it covered
  are still skipped by a runner that was stopped meanwhile; written whole and synced to disk); they never take the
  service's lock, so they work while it runs. A name in it this runner does not run is a warning in `status` and is kept
  (a pack paused, removed and added again stays paused).
- The file carries `"format": 1`; one with no `format` is read as 1. A field in an entry this runner does not know (a
  newer runner's) is ignored, with one warning in `status` a scan: the pause still holds, the field changes nothing and
  never reaches `status`. `pause` / `resume` write such a field back as it was when it is small: nested 4 containers
  deep at most, at most 1024 bytes as compact JSON `{"<name>": <value>}` (separators `,` `:`, UTF-8, not ASCII-escaped),
  at most 16 in an entry (the first 16 by name); a bigger one is dropped, named in the scan's warning and in the verb's
  `ignored`. `format` is the file's own key: a pack named `format` cannot be paused.
- A `paused.json` that cannot be read (not JSON, not UTF-8, a `format` newer than this runner reads (a runner rolled
  back after a newer one wrote it), the wrong shape: an entry is `by` and `reason`, text of 1 to 200 characters, and
  `at`, an ISO time with its zone, plus `resumed` and `earlier` as above; `--by` and `--reason` longer are refused) is a
  warning in `status` and pauses nothing; a pack it had paused runs again, its settles words
  are told so once, its doctor warns (`runner_paused_unreadable`) until the file reads again. The verbs refuse to
  overwrite such a file: fix or remove it, then pause again.
- `pause` and `resume` ship in the same engine release as the snapshot; a runner older than that has neither.
- Rolling this runner back to a release that reads only a lower `format` lifts every pause on the host: the older runner
  cannot read the file, so it pauses nothing, each pack it had paused runs again and is told once
  (`runner_paused_unreadable`). To keep a pack paused after that, remove or fix the file, then pause it again with the
  older runner's `pause`. When a pack and this runner both go back, take the pack back first and resume it, then the runner.
- Taking a pack back to an older release (zylos refuses a downgrade through `zylos upgrade`, `downgrade_refused`): `pause`
  the pack, `zylos uninstall <pack>` without `--purge` (never `zylos upgrade <pack> --branch v<old>`: it skips the
  version check and puts old code on new data), put back its data folder from the snapshot its pre-upgrade hook
  made (zylos-core 1.1.0 on; below it, `zylos upgrade --self` first, or run the target release's own `scripts/host.py snapshot`, unpacked anywhere, before the upgrade: the installed release has no `snapshot` verb) (`~/zylos/components/<pack>/host-backups/pre-upgrade/<old version>-<UTC time>/`), `zylos add
  <org>/<pack>@v<old version>` in a terminal (it runs post-install), check `python3 scripts/host.py status` and
  `doctor` in its folder, then `resume` it (the engine's integration guide, section 12).

## Told when a task is not done in time, or the runner stops

- `expect_within` is one threshold: at least the task's interval + one run's time + a margin (shorter, it is told before
  each normal run). A task whose host.json names `expect_within` (seconds) and has not been done for longer than that (since its last
  done, or since the runner first saw it) is told once to its `notify` words (else the pack's settles words), code
  `runner_expect_within`, with its last done, why it is held (a connection not set, say) and its last result (not sent:
  tried again as `watch` tries, given up after 24 hours, a ledger line); its next done clears it with one "recovered"
  notice (none when the overdue one was never sent). A run of it going that started after it was already overdue (the
  catch-up after the runner was down) is waited for: done, nothing is told; a run going since before (it hangs) is
  told, with since when. A task paused by a person (`runner_paused`) is not told, and the time it
  was paused is not counted: its window starts again at the resume (a pause is a deliberate stop, not a fault); one held because a connection is not set (`runner_task_requires`) is told. `status` shows
  per trigger `last_done`, `expect_within` and `overdue`; the pack's doctor warns for an overdue one. No `expect_within`,
  never told (there is no default); a task removed, or its `expect_within` removed, is forgotten (added back, it is
  judged again from then); so is every task of a pack no longer run by this runner (uninstalled, or its engine older than
  0.5.0), at the first scan after: installed again, it is not overdue at once and is told again once overdue. Kept while
  components.json or the pack's host.json cannot be read. A single missed planned time is not told on its own.
- `python3 ~/zylos/.claude/skills/agent-flow/runner.py watch`: one look from outside the runner. The install registers
  it as the zylos scheduler script task `agent-flow.watch`, every 5 minutes (hooks `post-install` and `post-upgrade`
  run `runner.py watch --register`; `pre-uninstall` runs `--unregister`, which removes only that task). When
  `status.json`'s `scanned` (the last scan that ended well; a scan that raises freshens the heartbeat only; a pack's
  doctor judges the runner by it too, warning when it is over 3 minutes old or none) is older
  than `watch_stale_minutes` (10), each settles word of each pack the runner takes (not one a person paused as a whole:
  it runs nothing anyway) is told once that the runner is down (`runner_down`), and once more when it runs again, with
  how long it was down (`runner_recovered`, only to the words that got `runner_down`; what is paused stays paused, the
  planned times inside a pause are skipped, never caught up); `~/zylos/components/agent-flow/watch.json` keeps, per word, what was told. A word not sent
  is tried again: at each of the next 2 runs, then 10, 20, 40 minutes ... apart, at most an hour, and given up 24
  hours after its first try (`gave_up` in watch.json and in the output); the other words are never told again. The
  down episode ends when the runner is fresh again (nothing more of it is tried); the next stop is a new one. It exits 1
  only when a notice was tried in that run and could not be sent (or components.json cannot be read); the scheduler
  then wakes the agent: check `pm2 status zylos-agent-flow` and `runner.py status`, and tell the owner. A whole host
  that is down is not covered. Each scan checks the scheduler task `agent-flow.watch`: missing or paused, `status`
  says so (`watch_task`, and a warning) and each pack's doctor warns (`runner_watch_task_missing` /
  `runner_watch_task_paused`); `runner.py watch --register` adds it, or resumes a paused one. Nothing outside this
  host watches `watch` itself (no external heartbeat yet: a separate, later issue).
- If zylos ran no hook (`zylos add --json`): in this folder run `node hooks/post-install.js` once.

## Held, and how it is fixed

- `runner_paused`: a person paused it (above); `runner.py resume <pack> [<trigger>]`.
- `runner_task_requires`: a connection the task `requires` is not set. In a terminal, in the pack's folder:
  `python3 scripts/host.py connections set <ENV> --stdin`. The engine hands no pack a value from `~/zylos/.env`:
  a pack gets connections.json and the environment of the process that starts it (the runner's,
  for a scheduled run; the caller's, for a run by hand: from the agent's session, that has the `.env` values zylos copies
  into it, the names `ZYLOS_TMUX_ENV` and `.zylos/runtime-env.manifest` list and the runtime's own keys); the pack's
  `doctor` points to `connections set` when `~/zylos/.env` has a line with that name.
- `runner_paused_unreadable` (not a hold: a warning): it was paused, `paused.json` cannot be read, so it runs again.
- `runner_stale_scheduler_tasks`: the pack still has scheduler prompts of an older release; they run it, not the runner.
  In a terminal, in the pack's folder: `node hooks/post-install.js`.
- `runner_unscheduled_pack`: a pack older than 0.5.0 with no scheduler prompt: nothing runs it. The same fix.
- `runner_scheduler_list_failed`: the scheduler cannot be read; nothing new starts until it can.
- `runner_tz_unavailable`: the pack's zone verb fails and no recent zone is cached.

Settings (`~/zylos/components/agent-flow/config.json`, all optional): `kill_grace_seconds` (30), `task_timeout_minutes`
(60: a task's limit when its host.json names no `timeout_minutes`), `tz_cache_minutes`
(1440), `tz_stale_max_minutes` (10080), `tz_retry_minutes` (60), `lock_mode` (`fcntl` or `flock-cli`),
`flock_conflict_exit` (200), `watch_stale_minutes` (10: how old the last scan that ended well may be before `watch`
calls the runner down).
