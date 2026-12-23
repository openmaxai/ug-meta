"""engines/flow: the engine's flow runtime, the same for every pack and every channel.

What it will hold: moving a flow forward and waking it on time, the step log, the cross-day wait table, progress per object,
write safety (the write switch, pause, stop, the rate-limit hold), state history with its consistency checks, and the channel
interface with its contract tests. 0.1.0 starts with the skeleton: the executor's interface (`executor.py`), the channel
interface a channel pack's adapter implements (`channel.py`) with the contract test the pack runs on it
(`channel_contract.py`); then the first modules taken from the old pack: the cron reader
(`cron.py`), the engine's own SQLite file `flow.db` (`store.py`) with the step log and the event log (`steplog.py`); the chain's verbs `chain next` and `chain done` (`chain_cli.py`, over the chain's registry, calendar and
evaluator `chain.py`) and the triggers' verbs `triggers next` and `triggers done` (`triggers_cli.py`, over the trigger registry with its wait columns deadline, on_expire and notify, the evaluator and the marks
`triggers.py`); `schedule next` (`schedule.py`: when each of the pack's host tasks runs next, with the kit heartbeat's
last good run, or the pack's own evidence, for whether it ran today); write safety: the data folder's
site marker (`site.py`), the write switch declared in it (`write_switch.py`) and the hold on the first apply after an
upgrade (`upgrade_hold.py`) (the hold on a row the channel refused for now, `hold.py`, left with `kit.execute`
in v0.5.0); and the executor
skeleton (`runner.py`): a pack's BPMN 2.0 process moved by standard token flow
(`bpmn.py`), its DMN 1.4 decision tables (`dmn.py`) and the FEEL both read (`feel.py`), one run per flow + object + day, one
runner per flow.db, the wait table, a write recorded as sent before it is called and never sent again, a run pinned to its model, and a person's `settle` of a step stopped unknown (the pack's command:
`settle_cli.py`); extension elements (`ug:`) are never read; and a per-key circuit breaker for the pack's outbound calls
(`breaker.py`: closed / open / half-open, the key, what counts as a failure, which calls may
pass while open, the trial interval and who may reset are all the pack's), plugged into the runner as a gate. A refusal is `refusal.Refused`: a stable `flow_*` code the pack renders in its own words.
Every file here is held to the admission rules CI checks:

  * Python's standard library (SQLite included) and the kit's `base` pack only (tools/flow_stdlib.py);
  * no channel-specific code, no credentials, no direct writes: a write leaves through a channel adapter and the kit's
    write guard, never from here (tools/flow_admission.py);
  * no role, channel or business word, no business number (tools/boundary_check.py).

Business rules and their numbers live in the role and capability packs, as standard files the engine reads.
"""

__version__ = "0.11.0"
