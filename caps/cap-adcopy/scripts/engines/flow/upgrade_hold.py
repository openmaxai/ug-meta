"""The hold on the first applied run after an upgrade (agent-flow/engine#2, split list B5).

A host applies its plan on a schedule, so what a new release does for the first time reaches the live account on the next
tick, unseen. This module judges that tick from the data alone:

  * an ACTION KIND is `<rule>/<kind>` of a planned change. The kinds the previous release took are the ones the event log
    kept after an applied run (`plan_kept`), plus the ones the pack's own history holds (`history`: the pack's query of its
    queue, e.g. rows a rule approved; how to find them is the pack's), so a host that ran before this check has a baseline;
  * the run is the first after an UPGRADE when the installed version is not the version of the last `plan_kept` row (an
    applied run with nothing planned keeps nothing, so a quiet first tick does not use the hold up). A host with neither a
    kept row nor history has no previous release: nothing is held;
  * the plan HOLDS when it carries a kind the baseline does not hold (`new_kinds`). A plan with no new kind clears by itself;
  * the held part of the plan is hashed (`plan_hash`: the version and each planned change of a new kind, its rule, kind,
    target, from and to). The host's agent reads the dry run and acks that hash with the pack's ack verb (`ack`, event
    `upgrade_ack`: who, when, the hash); the ack clears only that hash, so a plan whose held part changed is a new hold;
  * `keep` is called by an applied run that got through, with the version, the kinds and a digest of its changes: what the
    next release's dry run is shown against.

Both rows go to flow.db's append-only event log (steplog.write) under the engine's own event names (`steplog.ENGINE_EVENTS`;
a pack's list may not reuse them), keyed by the flow and the object (the scope the pack holds a plan for). Nothing else here
writes. The ack is the host agent's record that it read the plan; a person's consent to the mode stays the pack's.

    installed_version() -> the pack's release (kit.contract), or "unversioned"
    baseline(con, flow, obj, history=()) -> (kinds taken before, version of the last applied run, its changes)
    assess(con, flow, obj, send, version=None, history=()) ->
        {held, upgrade, version, previous_version, new_kinds, changed, changed_count, plan_hash, acked, cleared}
    refusal(hold, ack_command=None) -> Refused (`flow_upgrade_hold`) for a held plan, else None
    keep(con, flow, obj, hold, planned, by) -> the row's id
    ack(con, flow, obj, hold, by) -> the row's id

`cleared` says why a run goes on: `none` (not an upgrade), `no_new_kinds`, `acked`; None while held.

Test: tests/test_flow_write_safety.py.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Iterable

from kit import contract

from . import steplog
from .refusal import Refused

KEPT, ACK = "plan_kept", "upgrade_ack"
DIGEST_CAP = 500          # changes kept per applied run
SHOWN = 20                # changes that differ from the last applied plan, listed in the hold (the count is always whole)


def installed_version() -> str:
    """The release this install is (the pack's version as the kit reads it); one function so a test moves it."""
    return contract.skill_pack_version() or "unversioned"


def kind_of(a: dict) -> str:
    return f"{a['rule']}/{a['kind']}"


def digest(a: dict) -> dict:
    return {"rule": a["rule"], "kind": a["kind"], "target": str(a["target"]), "from": a.get("from"), "to": a.get("to")}


def _key(d: dict) -> tuple:
    return (d["rule"], d["kind"], d["target"], json.dumps(d.get("to"), sort_keys=True))


def _strings(value: object) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def baseline(con: sqlite3.Connection, flow: str, obj: str,
             history: Iterable[str] = ()) -> tuple[set[str], str | None, list[dict]]:
    """(the kinds an earlier release took, the version of the last applied run, its changes): the log's `plan_kept` rows and
    the pack's history together."""
    kept = steplog.rows(con, flow, obj, event=KEPT)
    kinds = {h for h in history if isinstance(h, str) and h.strip()}
    for r in kept:
        kinds |= set(_strings(r["detail"].get("kinds")))
    last = kept[-1]["detail"] if kept else {}
    actions = last.get("actions")
    return kinds, last.get("version"), [d for d in actions if isinstance(d, dict)] if isinstance(actions, list) else []


def plan_hash(version: str, held: list[dict]) -> str:
    held = sorted([digest(a) for a in held], key=lambda d: json.dumps(d, sort_keys=True))
    body = json.dumps({"version": version, "held": held}, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def acked(con: sqlite3.Connection, flow: str, obj: str, version: str, h: str) -> dict | None:
    """The ack of this hash for this release, if there is one: {by, at, plan_hash}."""
    for r in reversed(steplog.rows(con, flow, obj, event=ACK)):
        if r["detail"].get("version") == version and r["detail"].get("plan_hash") == h:
            return {"by": r["by"], "at": r["at"], "plan_hash": h}
    return None


def assess(con: sqlite3.Connection, flow: str, obj: str, send: list[dict], version: str | None = None,
           history: Iterable[str] = ()) -> dict:
    """The hold of the plan `send` (the changes the run would make) as of now; `held` is true only for a plan with a new
    kind and no ack of its hash."""
    version = version or installed_version()
    known, previous, last_actions = baseline(con, flow, obj, history)
    upgrade = (previous is not None and previous != version) or (previous is None and bool(known))
    new = sorted({kind_of(a) for a in send} - known) if upgrade else []
    seen = {_key(d) for d in last_actions if {"rule", "kind", "target"} <= set(d)}
    changed = [digest(a) for a in send if _key(digest(a)) not in seen] if upgrade else []
    held_part = [a for a in send if kind_of(a) in new]
    h = plan_hash(version, held_part) if new else None
    ok = acked(con, flow, obj, version, h) if h else None
    held = bool(new) and ok is None
    cleared = "acked" if new and ok else "no_new_kinds" if upgrade and not new else "none" if not upgrade else None
    return {"held": held, "upgrade": upgrade, "version": version, "previous_version": previous, "new_kinds": new,
            "changed": changed[:SHOWN], "changed_count": len(changed), "plan_hash": h, "acked": ok, "cleared": cleared}


def refusal(hold: dict, ack_command: str | None = None) -> Refused | None:
    """The one refusal of a held plan: what is new, and how to clear it. `ack_command` is the pack's ack verb as a template
    with `{plan_hash}` in it (the engine knows no CLI); without it the text names the hash only."""
    if not hold.get("held"):
        return None
    if ack_command is not None and (not isinstance(ack_command, str) or "{plan_hash}" not in ack_command):
        raise ValueError(f"ack_command is the pack's ack verb with {{plan_hash}} in it, not {ack_command!r}")
    kinds = ", ".join(hold["new_kinds"])
    previous = hold["previous_version"] or "an earlier release"
    verb = ack_command.replace("{plan_hash}", hold["plan_hash"]) if ack_command else None
    clear = f"`{verb}`" if verb else f"an ack of plan hash {hold['plan_hash']}"
    return Refused("flow_upgrade_hold",
                   f"the first apply after the upgrade from {previous} to {hold['version']} is held: the plan holds "
                   f"{len(hold['new_kinds'])} action kind(s) the earlier release did not take ({kinds}), "
                   f"{hold['changed_count']} change(s) differ from the last applied plan; read the dry run, then {clear}",
                   {"previous": previous, "version": hold["version"], "n": len(hold["new_kinds"]), "kinds": kinds,
                    "changed": hold["changed_count"], "plan_hash": hold["plan_hash"]},
                   [verb] if verb else [])


def keep(con: sqlite3.Connection, flow: str, obj: str, hold: dict, planned: list[dict], by: str) -> int:
    """After an applied run that got through: the version, the kinds and the changes it took, so the next release is judged
    against them."""
    return steplog.write(con, steplog.ENGINE_EVENTS, flow, obj, KEPT,
                         {"version": hold["version"], "kinds": sorted({kind_of(a) for a in planned}),
                          "actions": [digest(a) for a in planned[:DIGEST_CAP]]}, by)


def ack(con: sqlite3.Connection, flow: str, obj: str, hold: dict, by: str) -> int:
    """The host agent's record that it read the held plan: clears this hash of this release only."""
    if not hold.get("plan_hash"):
        raise ValueError("nothing to ack: the plan holds no new kind")
    return steplog.write(con, steplog.ENGINE_EVENTS, flow, obj, ACK,
                         {"version": hold["version"], "plan_hash": hold["plan_hash"], "kinds": hold["new_kinds"]}, by)
