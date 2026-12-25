"""A role pack's command (protocol 12.14: the role's entry is scripts/run.py): the engine's verbs, the
pack's steps.

The pack's `scripts/run.py` registers what is its own and hands over:

    from engines.host import role
    sys.exit(role.main(sys.argv[1:], ROOT, steps=lambda db: {...task id: Step...}, render=None, authorized=None))

  steps(db)        {task id: runner.Step | Decision} for runner.Runner; a task a person answers registers
                   `engines.flow.asks.asked(db)`, a task the agent does itself (no person confirms it) registers
                   `engines.flow.asks.worked(db)`. `db` is the install's flow.db (in the data folder
                   host.json names). A Step with a check (`asks.asked(db, check=...)`, `facts.asked`: an asks.Checked) has
                   it passed to `answer`: an answer it says no to is refused (flow_answer_refused) before it is recorded
                   and the ask stays open under the same code.
  gates            the write gates (runner.Runner's), default none. A check the pack makes before a write (a limit on
                   an amount, say) is one of them: a refusal pauses the write and tells those who settle
                   (docs/integration-guide.md section 8); the engine wires no business check of its own.
  authorized(by)   who may settle a stopped run; default: a recipient word of host.json that `settles`.
  answers(by, ask) who may answer a waiting task; default: a recipient word the ask is told to (`route`).
                   `by` is the word the host layer found the reply came from, never a word the agent typed (below).
  render(notice)   the words of a notice, default English (the notice's task name, its documentation, the code to reply
                   with); a pack in another language passes its own. A notice of kind `work` (the agent's own step) also has `file` and `submit`: where the agent writes its result, and the command
                   that hands it in. A notice of kind `answer` to `agent` (an ask on its lane) says the step waits for a
                   person to answer it: the agent never answers an ask itself (`answer --by agent` is refused).
                   An approval's notice (asks.asked(plan=...)) also has `digest`, `expires` (and `why`, asked again); the
                   card's body (the frozen snapshot, the digest) is this layer's, put under the pack's words: `render`
                   never gets the snapshot (`words`).
  on_facts_changed(entries, now)
                   the pack's own share of its confirmed facts, default none (engine v0.5.0): called
                   with the whole current set (facts.current) and the verb's time at the end of a verb whenever the set
                   differs from the one the hook last took without raising (its digest kept in the data folder,
                   facts-shared.json; none kept counts as the empty set), and by `facts export` always; never from a
                   verb that only reads (`asks`, `runs`, `show`, `facts list`, `doctor`). The engine
                   writes no client.facts/1 file and reads no layout in the hub root: a pack that hands its facts to
                   another pack writes them itself, here. Its return value (JSON, a Path given as its text) is the
                   verb's `exported`. A hook that raises does not undo the verb (the facts are recorded, the run has
                   moved): the document says so under `facts_hook` (flow_facts_hook_failed), the failure is kept,
                   doctor warns of it and the next verb calls the hook again; `facts export` calls it at once and fails
                   with that code. A verb that changed the facts and then failed, or an install whose facts an older
                   engine recorded, reaches the hook on the next verb the same way. The hook may so take the same set
                   twice (a record that could not be written, a verb that failed after it): it writes idempotently.
  max_moves        node firings in one advance before a run stops flow_run_runaway, handed to runner.Runner(max_moves=)
                  ; default None: engines.flow.runner.MAX_MOVES (10000). Not a
                   positive whole number: a verb raises as the Runner is made (TypeError / ValueError), a pack's bug.

    start FLOW OBJ [--day D] [--data JSON]    start or move a run of a process host.json declares
    wake                                      move every waiting run (the host's scheduled wake task runs this)
    asks                                      the open asks: what a person must answer or settle, and the steps the
                                              agent does itself (kind work), each with its code
    answer CODE --by WORD (--file PATH | [--name NAME] (--data JSON | --text TEXT))   a person's answer to a waiting
                                              task; the run moves at once. WORD is a recipient word the ask was told to (or
                                              the pack's `answers(word, ask)` says yes), NAME who exactly (recorded; default
                                              WORD). --text gives {<task id>: TEXT}; `-` as either value reads it from stdin.
                                              On a card (below) none of them: the platform says.
                                              --file is how the agent passes a reply: a JSON object
                                              {"name"?, "text" | "data"} it wrote with its file tool to
                                              <data>/replies/<CODE>.json (that name: another ask's file is refused), so
                                              nothing a person wrote passes through a shell; the file is removed once the
                                              reply is taken, and left as it was when the verb is refused (a file in the
                                              wrong shape: flow_answer_bad lists every problem at once in params.errors,
                                              each {path, reason}). `--by agent` is refused
                                              (flow_answer_not_authorized) before `answers` is asked: `agent` is this
                                              agent, and only a person answers (a step the agent does itself is a `work`
                                              ask, handed in with submit)
    settle CODE [VERDICT] [--by WHO] [--file PATH | [--data JSON] [--why TEXT]]   a person's word on a stopped run (done,
                                              failed, retry); the run moves at once. The verdict is the one the person
                                              wrote (`#<code> done`, below); VERDICT, when given, must be it.
                                              --file: {"why"?, "data"?} as above
    submit CODE --file PATH                   the agent's result of a step it does itself (an ask of kind `work`); the run moves at once. PATH is <data>/work/<CODE>.json,
                                              a JSON object {"text" | "data"} (one of them) the agent wrote with its file
                                              tool; the same file rules as --file above (that folder, that name, removed
                                              once taken, left when refused). Who is `agent`: no person's reply is looked
                                              for. Only a `work` ask takes it (flow_submit_needs_person otherwise), and
                                              `answer` refuses a `work` ask (flow_answer_is_work). Each result taken is an
                                              event-log row `work_submitted` (code, step, when, the file's sha256)
CODE is an ask's code, six characters a-z and 2-7 (a leading # is dropped); anything else is refused before it is looked up.

Who answered or settled is not the agent's word: the host layer reads the host's message log
(Host.inbox, zylos's `c4-db.js recent`) for a message that came in after the ask opened, from a channel and chat a recipient
word is mapped to (recipients.json, set at configure: `TO_<WORD>` = "CHANNEL ENDPOINT"), with `#<code>` in what the person
wrote (inside `<current-message>` when the log wraps it with context). That recipient word is who answered; it must be one
`answers` / `authorized` accepts. No such message: refused (flow_answer_not_heard), and so when the log cannot be read; heard
only from words that may not: flow_answer_not_authorized / flow_settle_not_authorized. `--by`, when given, must be the
word found. The mapping is per chat: everyone in a chat mapped to a word that settles may settle, so map it to a chat of
those people only.
Only a person's own message counts: one the channel marks as sent by a person, not by a bot, an
agent, the platform, or this agent itself (zylos.sender: a Lark p2p chat; an OpenMax DM whose sender kind is human and not
this agent's member id). A message whose sender the channel does not tell (a Lark or OpenMax group, any other channel) is
not taken: refused flow_answer_not_heard with `why: not_human` and the senders found. A person's message that is a
forwarded conversation (`[Forwarded conversation]`, as both bridges write a merged forward) is others' words: refused with
`why: forwarded`, and no code or verdict is read from it (a message forwarded one by one is not marked in the log and
reads as the forwarder's own: a known limit, zylos.py). A stopped run's verdict is the word right after the code in that
person's message (`#<code> done`, `#<code> failed`, `#<code> retry`), followed by a space, the end, or `.` `,` `!`; none,
two different ones, or another than the VERDICT given: refused flow_settle_verdict_not_heard. Each reply taken is an
event-log row `reply_heard` (the word, the log's message id and the platform's, channel, chat, when, the sender's id and
name as the channel gives them, the sha256 of what they wrote as the bridge rendered it into the log, a settle's verdict).
What the agent passes as the answer's text or data, or a settle's why and data, is still the agent's transcription of that
message: the row's message ids and hash are how it is checked afterwards.
The known limit: the host layer trusts the rows of the host's message log. Any process that can write that log (the same
OS user, the agent included: C4's `c4-receive.js` takes any channel, endpoint and content) can forge an incoming row that
reads as a person's. What this stops is a bot's, an agent's or this agent's own message that arrives through a channel; it
does not stop an agent that writes the log itself. Follow-ups: check the platform message id against the Lark / OpenMax
API; sender / provenance fields only the bridge writes, in zylos-core.
A stopped run told to a recipient mapped with `--members` on a channel that records who clicked a card (OpenMax) is sent as a confirmation card and decided only on it: `settle` reads who clicked which option from
the platform (Host.answer_record), not from the message log, and refuses unless the click holds (engines/host/cards.py);
a `#<code> done` in a chat does not settle it. The event row then holds `via: card`, the card's id, the member who
clicked, the option and when. A recipient with no members is settled from the message log as above, unless the same
stopped run is also told on a card: it is then told that the card decides and a reply there does not count (render's
`via: "card_elsewhere"`, `cards` the words told on one). A card-ready word with no card it may still click for the stop
(told as text before its members were named, mapped elsewhere since, its card expired) is sent one at the next verb.
An ask a person answers whose shape the pack declared as a single choice (`asks.asked(answer=asks.choice(...))`, facts.asked
of one `enum` key; approval cards too, and the card asked again at the write), told to such a recipient, is sent as a
card the same way and answered only on it: `answer CODE` with no data reads the option picked
(and the line typed under it) from the platform (cards.answered), the data given, if any, must be what was picked, then
the answer is checked as any; refused by the check (or the card expired), the ask stays open and a new card is sent at
the next verb (to every word whose card carried that answer, or another answer the check refuses
too). An answer of several questions (asks.form, a JSON Schema
of single choices, multiple choices and lines of text; facts.asked of several keys, asking only the keys with no record)
goes the same way on one form card (engines/host/cards.py: cards.form), its whole answer read back; a form
card sent again after a refusal says why, no value of the answer in it (render's `refused`); one the platform refuses
with HTTP 400 or 422 puts the whole ask on text: told as text at once to that word and to every word holding a form
card for it, which is spent (the verb's `told` entry has `card_refused`, doctor warns). cws-core docs/error-codes.md
lists HTTP 400 for send-time form validation. The edge request schema (Huma) returns 422 outside
that table. The table's click and submit codes describe actions on an already sent card. For other send failures the
engine defaults to retrying at the next verb. A key recorded since a form card was sent keeps its record:
the card's answer to it is dropped before the cards' answers are compared and checked. A shape no card is made of is told
as text; to a card-ready recipient the notice says the reply needs the code (render's `via: "text"`), and any shaped
ask told as text names the keys and options its answer needs (render's `needs`). The doctor's `card_shape` says,
when a recipient is card-ready, which card each step's declared answer makes or why it stays on text.
    runs [--state STATE] [--flow FLOW]        the runs in flow.db and where each stands (engines/flow/runs_cli.py); read only
    show FLOW OBJ DAY                         one run's whole story: its data, waits, step marks, event log and its
                                              approvals (code, state, round, digest, the sha256 of the card sent; never the
                                              snapshot); flow_runs_unknown when there is none; read only
    facts list | migrate | export             the role's confirmed facts (facts.db), bring them forward to this release
                                              (the host's post-upgrade runs it), hand them to on_facts_changed now (none:
                                              `exported` null)
    doctor                                    the data folder, the model, the connections, the recipient words, facts
                                              migrations not applied; and (engine v0.5.0, engines/host/checks.py) each
                                              data name read that no installed pack declares producing
                                              (flow_host_data_no_producer), SKILL.md dependencies not installed, this
                                              install's files against zylos's manifest (not compared when the
                                              post-upgrade hook runs it: checks.HOOK_ENV), the runner's heartbeat and this pack's triggers there. A connection set and a recipient mapped with nothing
                                              to warn of each get an ok line saying what it is set to (a secret's value
                                              never shown); a connection of kind `file` warns when its path is not
                                              absolute, not there, not a file or not readable; a
                                              registered task whose reply route is not the address of its notify word,
                                              and a task not held that the scheduler has no row for, warn (`task`,
                                              not for a pack the runner takes)

Facts (protocol v0.5.37 R7, R8): a role whose host.json names `migrations.facts` has its facts.db brought forward before
every verb (engines/flow/facts.ensure); when that fails the backup is back in place, the verb is refused
(flow_facts_not_migrated) and the recipients that settle are told, once per failure. When the confirmed facts differ
from the set the pack's on_facts_changed last took, the whole set goes to it (above); with none, nothing leaves the data folder (up
to v0.4 the engine wrote it as client.facts/1 under the hub root itself). host.json `data.exchange` still
names the hub root's variable, which the pack's command gets; the engine reads no layout in it.

After start, wake, answer, settle and submit, every open ask is told to its recipients once (asks.due / told): a `work` ask
to the recipient word `agent` when host.json has it, else to nobody (the agent finds it in `asks`),
in words that say what to do, the code, the result file and the exact `submit` command, with nothing to reply (a pack's
own `render` gets kind `work` and the keys `file` and `submit`). `agent` is this agent, not a chat: it is told by a
one-time scheduler task whose prompt is the notice (install.tell, zylos.py queue), since a send to a chat
goes out and never comes back to the agent. It needs no mapping: a mapping is not used for sending, and still is where a
person's reply with a code is recognised as `agent`'s (heard). The prompt runs in the thread of the process that ran the
verb (ZYLOS_SESSION_GROUP, else Origin; zylos.py queue). Only the engine's own notice of an ask becomes a prompt (a `work`
ask, or a waiting task on a lane of `agent`'s, told as waiting for a person to answer: the agent does not answer it, and
`answer --by agent` is refused); host.json may not name `agent` in a task's `notify` or make it settle
(engines/host/check.py), and other text to it is refused (install.tell). A waiting task to the recipient whose `lanes` hold the task's lane, else to the recipients that `settle`; a stopped run to those that settle; a
run that failed on a write it had sent (asks.failed) to those that settle, once; a write a gate holds
(asks.paused: a breaker open, the write switch off, ...) to those that settle, once per pause, with
the gate's code and nothing to reply. A send that fails is told again at the next verb. On a multi-session zylos-core a
recipient whose address another thread owns is handed to that thread to deliver (install.tell): that notice is recorded
handed (to which thread, when), not sent, and is not given again, since handing it on every verb would reach the person
twice; whether that thread delivered it is not checked yet. The output of start, wake, asks,
answer, settle and submit lists such notices of the asks still open under `handed` (facts does not) and `doctor` warns
of them under `notices`, so a person can look in that thread's chat. Every verb
prints one JSON document (`--json` is accepted and ignored); exit 0 ok, 1 refused or failed (the
refusal's `flow_*` code in it), 2 usage. The command runs through bin/<cli.bin> (engines/host), which sets the data folder.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Mapping

from engines.flow import approvals, asks, facts, runs_cli, steplog, store
from engines.flow.executor import Outcome, RunKey, StepResult
from engines.flow.refusal import Refused
from engines.flow.runner import UNKNOWN_WAIT, Approval, Runner

from . import cards, checks, errors, install, runtime, zylos
from .manifest import LOCK as manifest_lock, Manifest, ManifestError, load
from .zylos import Host


def _at_least(version: object, floor: tuple[int, int, int]) -> bool:
    """Whether host.json's `engine` is this version or newer (a write after a card must be bound from 0.5.0 on)."""
    try:
        return tuple(int(x) for x in str(version).split(".")) >= floor
    except ValueError:
        return False


def _moved(runner: Runner, run: RunKey, now: str) -> list:
    """The run moved after a person's or the agent's word was recorded (answer, settle, submit). Another run of the pack
    holding flow.db.lock (the runner's wake, say: flow_run_busy) does not undo what was recorded: the verb is done, the
    result says so and the next wake moves the run."""
    try:
        return runner.advance(run, now)
    except Refused as e:
        if e.code != "flow_run_busy":
            raise
        return [StepResult(run, "-", Outcome.WAITING, "flow_run_busy: recorded; another run of this pack holds "
                                                      "flow.db.lock now, the next wake moves the run")]


def route(m: Manifest, ask: Mapping) -> list[str]:
    """Who is told of an ask: a waiting task's lane's recipients, else (and for a stopped run) the ones that settle. A
    step the agent does itself (kind work) only the recipient word `agent`, when host.json has it;
    nobody otherwise. An approval card (an ask with a `digest`: the card, or the card asked again at its write) is never
    the agent's: what it carries is the run's data, and what is written must be approved by a person (approvals.py);
    `agent` is left out of its lane, and a lane with no one else goes to those that settle (a card on a lane only
    `agent` takes is refused at load, CARD_AGENT_LANE); with no one that settles either, CARD_NO_PERSON is raised,
    never an empty list."""
    if ask["kind"] == asks.WORK:
        return [asks.AGENT] if any(r["word"] == asks.AGENT for r in m.recipients) else []
    settles = [r["word"] for r in m.recipients if r.get("settles") and r["word"] != asks.AGENT]   # refused (engines.host.check)
    if ask["kind"] == "answer" and ask.get("lane"):          # a failed or paused write goes to those that settle
        lane = [r["word"] for r in m.recipients if ask["lane"] in r.get("lanes", [])
                and not (ask.get("digest") and r["word"] == asks.AGENT)]
        if lane:
            return lane
    if ask.get("digest") and not settles:                  # never the agent, never nobody: a write would wait unseen
        raise Refused(CARD_NO_PERSON, f"#{ask.get('code')} is an approval card and no person's recipient word takes its "
                      f"lane ({ask.get('lane')!r}) or settles: host.json needs one", {"code": ask.get("code")})
    return settles


CARD_AGENT_LANE = "flow_host_card_agent_lane"
CARD_NO_PERSON = "flow_host_card_no_person"


def card_lane_problems(m: Manifest, steps: Mapping, text: Mapping[str, dict]) -> list[str]:
    """Each approval card (asks.asked(plan=...), a runner.Approval) on a lane only `agent` takes: no person would be told
    of it or could answer it, and its write would wait for ever (CARD_AGENT_LANE)."""
    out = []
    for node, step in steps.items():
        lane = (text.get(node) or {}).get("lane")
        if not isinstance(step, Approval) or not lane:
            continue
        takers = [r["word"] for r in m.recipients if lane in r.get("lanes", [])]
        if takers and all(w == asks.AGENT for w in takers):
            out.append(f"{node} is an approval card on lane {lane!r}, which only {asks.AGENT!r} takes: a person approves "
                       "what is written, never the agent; give the lane a person's recipient word")
    return out


CARD_RULE = "----"                                   # the fixed line between the pack's head and this layer's body


def words(render: Callable[[Mapping], str], notice: Mapping) -> str:
    """The words of a notice. An approval's card (engines/flow/approvals.py): the pack's `render` gives
    only its head and never sees the snapshot; the body under a fixed line is this layer's (`card_body`), made from the
    frozen snapshot only, so what a person reads is what is written (the card is not the pack's to word)."""
    if not notice.get("digest"):
        return render(notice)
    head = render({k: v for k, v in notice.items() if k != "snapshot"})
    return "\n".join([head, CARD_RULE, card_body(notice)])


def approval_fits(notice: Mapping) -> bool:
    """Whether an approval's body, with the line above it, goes on a card whole, with room left for its head cut to `…`
    (cards.BODY, counted after cards.plain). Decided from the body only: it is this layer's, made from the ask's frozen
    snapshot, the same wherever the ask is read (`due`, `notify`, `answer`, doctor), never from the pack's `render`,
    which sees other keys in each. One that does not fit is told as text, whole (Role.question)."""
    return len(cards.plain(_approval_rest(notice))) + 2 <= cards.BODY


def _approval_rest(notice: Mapping) -> str:
    return "\n".join([CARD_RULE, card_body({**notice, "via": "card"})])


def card_words(render: Callable[[Mapping], str], notice: Mapping) -> str:
    """The words of a notice on a card: `words`; for an approval its head (the pack's) cut so the whole goes on a card
    and the body (what is written) stays whole (approval_fits; cards.ask_card never cuts it)."""
    if not notice.get("digest"):
        return words(render, notice)
    rest = cards.plain(_approval_rest(notice))
    head = cards.plain(render({k: v for k, v in notice.items() if k != "snapshot"}))
    return "\n".join([cards._cut(head, cards.BODY - len(rest) - 1), rest])


def card_body(notice: Mapping) -> str:
    """An approval card's body: what is approved, from the frozen snapshot only, each value on a line `key: value` in
    RFC 8785 key order (nested keys by their path, `a.b`, `items[0].id`; the pack's `labels` rename a key, never a
    value), then the digest's first 8 characters and how to answer."""
    labels = notice.get("labels") or {}
    lines = []

    def walk(path: str, v: object) -> None:
        if isinstance(v, dict) and v:
            for k in sorted(v, key=lambda k: k.encode("utf-16-be")):
                walk(f"{path}.{k}" if path else k, v[k])
        elif isinstance(v, list) and v:
            for n, x in enumerate(v):
                walk(f"{path}[{n}]", x)
        else:
            shown = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
            lines.append(f"{labels.get(path, path)}: {shown}")
    walk("", notice.get("snapshot"))
    again = [f"Asked again ({notice['why']}): what was approved before is not what would be written now."] \
        if notice.get("why") else []
    until = [f"It holds until {notice['expires']}."] if notice.get("expires") else []
    reply = "pick on the card" if notice.get("via") in ("card", "card_elsewhere") else \
        f"reply #{notice['code']}"                        # answered on a card, else by a reply with the code
    return "\n".join([*again, "Below is what you approve; only this is written:", *lines, *until,
                      f"digest {notice['digest'].split(':')[-1][:8]} · {reply}"])


def needs(shape: Mapping | None) -> str | None:
    """What an answer's declared shape (asks.answer_of) asks for, in a text notice's words (`needs`), or None when it
    names no object properties: each key, `(optional)` when not required (and the root has no `allOf` / `anyOf` /
    `oneOf` / `if` / `minProperties` / `$ref` that may require it: then none is so labelled), and `one of
    ...` its `enum`, `some of ...` its `items`' `enum` (with `at least` / `at most` for `minItems` / `maxItems`),
    else its `type` (and `at most N characters` its `maxLength`). A shaped ask told as text says so, or
    a plain reply is refused for a key it does not give (`$.take: missing`) and the keys are learnt from the refusal."""
    props = shape.get("properties") if isinstance(shape, Mapping) else None
    if not isinstance(props, Mapping) or not props:
        return None
    required = shape.get("required") if isinstance(shape.get("required"), list) else []
    bound = any(k in shape for k in ("allOf", "anyOf", "oneOf", "if", "minProperties", "$ref"))  # may require any key
    out = []                                                                            # is called optional
    for k, v in props.items():
        v = v if isinstance(v, Mapping) else {}
        options = v.get("enum")
        items = v.get("items")
        multiple = v.get("type") == "array" and isinstance(items, Mapping) and isinstance(items.get("enum"), list)
        if multiple:
            options = items["enum"]
        if isinstance(options, list):
            prefix = "some of " if multiple else "one of "
            what = prefix + ", ".join(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in options)
        else:
            what = str(v["type"]) if isinstance(v.get("type"), str) else "any value"
        if multiple:
            least, most = v.get("minItems"), v.get("maxItems")
            if type(least) is int and least >= 1:
                what += f", at least {least}"
            if type(most) is int:
                what += f", at most {most}"
        if isinstance(v.get("maxLength"), int):
            what += f", at most {v['maxLength']} characters"
        out.append(f"{k}{'' if k in required or bound else ' (optional)'}: {what}")
    return "; ".join(out)


def english(notice: Mapping) -> str:
    where = f"{notice['flow']} / {notice['obj']}, {notice['day']}"
    if notice["kind"] == "answer" and notice.get("to") == asks.AGENT:   # an ask on this agent's lane
        lines = [f"#{notice['code']}: {notice['name']} is waiting for a person to answer ({where}).", notice.get("doc"),
                 f"Do not answer it yourself: a person answers it, replying with #{notice['code']} in their own chat, and "
                 f"that reply is taken as any person's. There is nothing to reply."]
    elif notice["kind"] == "answer":                  # on a card, or as text
        lines = [f"{notice['name']} is waiting for your answer ({where}).", notice.get("doc"),
                 f"Not taken last time: {notice['refused']}." if notice.get("via") == "card" and notice.get("refused")
                 else None,                                         # a form sent again
                 "Pick your answer on this card." if notice.get("via") == "card" else
                 f"It is answered on the confirmation card sent to {', '.join(notice.get('cards') or ()) or 'who answers'}"
                 ": a reply here does not count." if notice.get("via") == "card_elsewhere" else
                 f"Reply with #{notice['code']} and your answer" + (f": {notice['needs']}." if notice.get("needs")
                                                                     else ".")
                 + (f" This one is not on a card: only a reply with #{notice['code']} in it is read."
                    if notice.get("via") == "text" else "")]
    elif notice["kind"] == asks.FAILED:
        lines = [f"{notice['name']} failed after its write was sent ({where}): {notice.get('detail') or 'failed'}.",
                 "The run has ended and nothing will send it again. Check on the platform what it did."]
    elif notice["kind"] == asks.PAUSED and str(notice.get("detail") or "").startswith(UNKNOWN_WAIT):
        lines = [f"{notice['name']} is paused ({where}): {notice['detail']}.",     # flow.db read compat
                 "Nothing was sent and this version does not handle it. It stays paused until the newer engine is "
                 "installed again, which takes it up where it is; there is nothing to reply."]
    elif notice["kind"] == asks.PAUSED:
        lines = [f"{notice['name']} is paused before its write ({where}): {notice.get('detail') or 'held by a gate'}.",
                 "Nothing was sent. It goes out by itself once the gate lets it through; there is nothing to reply."]
    elif notice["kind"] == asks.WORK:                   # the agent's own step
        hand = f"run `{notice['submit']}`" if notice.get("submit") else f"hand it in with `submit {notice['code']}`"
        lines = [f"#{notice['code']}: {notice['name']} is yours to do yourself ({where}).", notice.get("doc"),
                 f"When it is done, write the result with your file tool to `{notice.get('file') or 'work/<code>.json'}`"
                 f", one JSON object: {{\"data\": {{...}}}} with the fields the step's text asks for, or "
                 f"{{\"text\": \"...\"}}. Then {hand}. There is nothing to reply: no person answers it."]
    else:
        why = f": {notice['detail']}" if notice.get("detail") else ""
        lines = [f"{notice['name']} stopped and waits for a person to decide ({where}){why}.", notice.get("doc"),
                 "Pick done, failed or retry on this card." if notice.get("via") == "card" else
                 f"It is decided on the confirmation card sent to {', '.join(notice.get('cards') or ()) or 'who decides'}"
                 ": a reply here does not count." if notice.get("via") == "card_elsewhere" else
                 f"Reply with #{notice['code']} done, #{notice['code']} failed or #{notice['code']} retry."]
    return "\n".join(x for x in lines if x)


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="run.py", description="the role's verbs (engines/host/role.py)")
    sub = ap.add_subparsers(dest="verb", required=True)
    common = argparse.ArgumentParser(add_help=False)     # every verb prints JSON; `--json` is accepted and ignored, as a
    common.add_argument("--json", action="store_true",   # capability's `doctor --json` is
                        help="accepted and ignored: the output is JSON already")

    def verb(name: str) -> argparse.ArgumentParser:
        return sub.add_parser(name, parents=[common])

    s = verb("start")
    s.add_argument("flow")
    s.add_argument("obj")
    s.add_argument("--day")
    s.add_argument("--data", metavar="JSON")
    verb("wake")
    verb("asks")
    a = verb("answer")
    a.add_argument("code")
    a.add_argument("--by")
    a.add_argument("--name")
    g = a.add_mutually_exclusive_group()            # none: an answer on a card, read from the platform
    g.add_argument("--data", metavar="JSON")
    g.add_argument("--text")
    g.add_argument("--file", metavar="PATH")
    t = verb("settle")
    t.add_argument("code")
    t.add_argument("verdict", nargs="?", choices=VERDICT_WORDS)     # the person's, from their message
    t.add_argument("--by")
    t.add_argument("--data", metavar="JSON")
    t.add_argument("--why")
    t.add_argument("--file", metavar="PATH")
    w = verb("submit")
    w.add_argument("code")
    w.add_argument("--file", metavar="PATH", required=True)
    runs_cli.list_arguments(verb("runs"))
    runs_cli.show_arguments(verb("show"))
    f = verb("facts")
    f.add_argument("what", choices=("list", "migrate", "export"))
    verb("doctor")
    return ap


def _stdin(value: str | None) -> str | None:
    """`-` reads the value from stdin (an answer with quotes or several lines never passes through the shell)."""
    return sys.stdin.read().strip() if value == "-" else value


CODE = re.compile(r"#?([a-z2-7]{%d})" % asks.CODE_LEN, re.IGNORECASE)
REPLIES = "replies"              # <data>/replies/: where the agent writes a person's reply for --file
WORK = "work"                    # <data>/work/: where the agent writes its own step's result for submit
FILE_KEYS = {"answer": {"name", "text", "data"}, "settle": {"why", "data"}, "submit": {"text", "data"}}


def _code(raw: str) -> str:
    """An ask's code as typed (`#AB2CDE` or `ab2cde`): six characters a-z, 2-7, else refused before anything is looked up."""
    m = CODE.fullmatch(raw.strip())
    if m is None:
        raise Refused("flow_answer_bad", f"{raw!r} is not an ask's code: {asks.CODE_LEN} characters a-z and 2-7",
                      {"field": "code"})
    return m.group(1).lower()


def _reply_path(folder: Path, raw: str, code: str, sub: str = REPLIES) -> Path:
    """Where the reply to the ask `code` is: <data>/<sub>/<code>.json, the file --file names
    (`sub` replies/ for a person's reply, work/ for the agent's own result). Refused (flow_answer_bad) when it is
    elsewhere, missing, or another ask's: such a file is not this verb's to remove."""
    where = (folder / sub).resolve()
    try:
        path = Path(raw).expanduser().resolve(strict=True)
    except OSError:
        raise Refused("flow_answer_bad", f"--file {raw}: no such file", {"field": "file"}) from None
    if path.parent != where or not path.is_file():
        raise Refused("flow_answer_bad", f"--file is a file the agent wrote in {where}, not {raw}", {"field": "file"})
    if path.name != f"{code}.json":
        raise Refused("flow_answer_bad", f"--file {path.name} is not the reply to #{code}: its name is {code}.json",
                      {"field": "file"})
    return path


def _reply_file(path: Path, verb: str, also: Iterable[dict] = (), field: str = "file") -> dict:
    """The reply in `path` (_reply_path): a JSON object with only the keys `verb` takes; refused (flow_answer_bad) when it
    is not JSON, not an object, or has another key or type. `also`: problems of the command line to report with the
    file's, `field` the refusal's field when they are the only ones (_reply_doc)."""
    return _reply_doc(path, _read(path), verb, also, field)


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as e:
        raise Refused("flow_answer_bad", f"--file {path.name} cannot be read: {e}", {"field": "file"}) from None


def _reply_doc(path: Path, raw: bytes, verb: str, also: Iterable[dict] = (), field: str = "file") -> dict:
    """_reply_file of the bytes already read from `path`. Every problem is found before anything is refused, and all of
    them come back in one refusal (flow_answer_bad, field `file`): params `errors`, each {path, reason}, `path` `$` for
    the whole document, `$.<key>` for one key, or the command-line option (`also`); the text names each as
    `<path>: <reason>`. The refusal's field is `file`, or `field` when only the command line is wrong (as before). One
    fix is so enough."""
    errors: list[dict] = []
    doc = None
    try:
        doc = json.loads(raw.decode("utf-8"))
    except ValueError as e:
        errors.append({"path": "$", "reason": f"not JSON: {e}"})
    if doc is not None and not isinstance(doc, dict):
        errors.append({"path": "$", "reason": f"a JSON object, not {type(doc).__name__}"})
    if isinstance(doc, dict):
        takes = ", ".join(sorted(FILE_KEYS[verb]))
        errors += [{"path": f"$.{k}", "reason": f"not a key {verb} takes ({takes})"}
                   for k in sorted(set(doc) - FILE_KEYS[verb])]
        for k, ty in (("name", str), ("text", str), ("why", str), ("data", dict)):
            if k in doc and k in FILE_KEYS[verb] and not isinstance(doc[k], ty):
                errors.append({"path": f"$.{k}", "reason": f"a {'JSON object' if ty is dict else 'text'}, not "
                               f"{type(doc[k]).__name__}"})
        if verb in ("answer", "submit") and ("text" in doc) == ("data" in doc):
            errors.append({"path": "$", "reason": f"an {'answer' if verb == 'answer' else 'agent result'} has text or "
                           f"data, one of them, not {'both' if 'text' in doc else 'neither'}"})
    field = field if errors == [] else "file"
    errors += list(also)
    if errors:
        raise Refused("flow_answer_bad", f"--file {path.name}: {len(errors)} problem{'s' if len(errors) > 1 else ''}, "
                      "the file is left as it is; fix them and run the command again: "
                      + "; ".join(f"{e['path']}: {e['reason']}" for e in errors), {"field": field, "errors": errors})
    return doc


HEARD = 500                      # how many of the host's latest messages are searched for a reply
VERDICT_WORDS = ("done", "failed", "retry")


def _chat(endpoint: object) -> str:
    """The chat of an endpoint: C4 records `oc_x|type:group|root:om_y`, a recipient is mapped to `oc_x`."""
    return str(endpoint or "").split("|", 1)[0].strip()


def _log_time(stamp: object) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(stamp).replace(" ", "T"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)          # the log's timestamps are UTC


def heard(m: Manifest, host: Host, ask: Mapping) -> list[dict]:
    """Where replies with the ask's code came from: per message in the host's log that came in at or
    after the ask opened, from a chat a recipient word is mapped to, with `#<code>` in what its sender wrote; oldest first:
    {word, message, channel, chat, at, sender}. `sender` is zylos.sender's reading of who sent it:
    only a `human` one may answer or settle (_who). Refused (flow_answer_not_heard) when the log cannot be read: never the
    agent's word."""
    try:
        rows = host.inbox(HEARD)
    except RuntimeError as e:
        raise Refused("flow_answer_not_heard", f"where the reply to #{ask['code']} came from cannot be checked: {e}; nothing "
                      "is taken on the agent's word", {"code": ask["code"], "why": "no_log"}) from None
    since = datetime.fromisoformat(ask["since"]).replace(microsecond=0)
    if since.tzinfo is None:
        since = since.replace(tzinfo=timezone.utc)
    since -= timedelta(seconds=1)                 # the log keeps whole seconds
    said = re.compile(rf"#{re.escape(ask['code'])}(?![a-z2-7])", re.IGNORECASE)
    mapped = install.recipients(m, host)
    own = None
    out = []
    for row in rows:
        at = _log_time(row["timestamp"])
        if row["direction"] != "in" or at is None or at < since:
            continue
        own = host.own_ids() if own is None else own
        who = zylos.sender(row, own)
        if not said.search(who["said"]):
            continue
        for word, to in mapped.items():
            if to.get("channel") == row["channel"] and _chat(to.get("endpoint")) == _chat(row["endpoint_id"]):
                out.append({"word": word, "message": row["id"], "channel": row["channel"],
                            "chat": _chat(row["endpoint_id"]), "at": at.isoformat(timespec="seconds"), "sender": who})
    return out


def _who(m: Manifest, host: Host, ask: Mapping, by: str | None, may: Callable[[str], bool], refused: str) -> dict:
    """The reply taken for this ask: the latest heard from a person (not a bot, an agent, this agent,
    or a sender the channel cannot tell) in a chat of a word `may` accepts (and `by`, when given); else refused."""
    found = heard(m, host, ask)
    if not found:
        raise Refused("flow_answer_not_heard", f"no message with #{ask['code']} came in from a chat a recipient is mapped to "
                      f"since {ask['since']}: the person replies there, with the code", {"code": ask["code"], "why": "none"})
    people = [h for h in found if h["sender"]["kind"] == zylos.HUMAN]
    if not people:
        senders = [{"word": h["word"], "message": h["message"], "channel": h["channel"], "kind": h["sender"]["kind"],
                    "why": h["sender"]["why"]} for h in found]
        why = "forwarded" if any(s["kind"] == zylos.FORWARDED for s in senders) else "not_human"
        raise Refused("flow_answer_not_heard", f"#{ask['code']} came in only from senders that are not a person known to "
                      f"this host, or not in a person's own words ({'; '.join(sorted({s['why'] for s in senders}))}): only "
                      "a person's own message answers or settles", {"code": ask["code"], "why": why, "senders": senders})
    ok = [h for h in people if may(h["word"]) and (by is None or h["word"] == by)]
    if not ok:
        words = sorted({h["word"] for h in people})
        raise Refused(refused, f"#{ask['code']} came from {', '.join(words)}" + (f", not {by}" if by is not None and
                      by not in words else "") + f": not who may {'answer' if refused.startswith('flow_answer') else 'settle'}"
                      f" {ask['step']}", {"by": by, "heard": words, "step": ask["step"]})
    return ok[-1]


def _verdict(got: Mapping, ask: Mapping, given: str | None) -> str:
    """The verdict the person wrote: the word right after `#<code>` in their message, `#<code> done`,
    `failed` or `retry` (case and a `:` or `,` between do not matter), then a space, the end, or `.` `,` `!` (or their
    full-width 。，！): `done?` or `done-ish` is no verdict. Refused (flow_settle_verdict_not_heard) when their message has
    none, more than one, or another than `given` (the verdict on the command line, when given)."""
    words = {w.lower() for w in re.findall(rf"#{re.escape(ask['code'])}(?![a-z2-7])[\s:：,，]*({'|'.join(VERDICT_WORDS)})"
                                          r"(?=\s|$|[.,!。，！])", got["sender"]["said"], re.IGNORECASE)}
    if len(words) != 1 or (given is not None and given not in words):
        why = "none" if not words else "several" if len(words) > 1 else "other"
        raise Refused("flow_settle_verdict_not_heard", f"the message with #{ask['code']} (log id {got['message']}) "
                      + ("says no verdict" if not words else f"says {' and '.join(sorted(words))}")
                      + (f", not {given}" if given is not None and words and given not in words else "")
                      + f": the person replies #{ask['code']} done, failed or retry", {"code": ask["code"], "why": why,
                      "heard": sorted(words), "given": given, "message": got["message"]})
    return words.pop()


def _record(db: Path, ask: Mapping, got: dict, verb: str, verdict: str | None = None) -> None:
    """The event-log row of a reply taken: which ask, the log's message id and the platform's, the chat, when, the sender's
    id and name as the channel gives them, the sha256 of what they wrote as the bridge rendered it
    into the host's log (the text after `said:`, the bridge's escaping included: Lark writes & < > ' " as XML entities,
    OpenMax < > and indents every line after the first two spaces; not the platform's original bytes), a settle's
    verdict."""
    who = got["sender"]
    if got.get("via") == "card":       # a card's click: the card's id, who clicked, which option (a form's: the ids
                                       # picked), when the platform says
        said = {"via": "card", "option": got["option"]}
    else:
        said = {"said_sha256": hashlib.sha256(who["said"].encode("utf-8")).hexdigest()}
    con = store.connect(db)
    try:
        steplog.write(con, steplog.ENGINE_EVENTS, ask["flow"], ask["obj"], "reply_heard",
                      {"day": ask["day"], "step": ask["step"], "code": ask["code"], "verb": verb, "message": got["message"],
                       "channel": got["channel"], "chat": got["chat"], "at": got["at"], "platform_message": who["message"],
                       "sender": who["id"], "sender_name": who["name"], **said,
                       **({"verdict": verdict} if verdict is not None else {})}, got["word"])
    finally:
        con.close()


def _submitted(db: Path, got: Mapping, sha: str) -> None:
    """The event-log row of a result the agent handed in: which ask, which step, when, the file's
    sha256 (what was taken, without its words in the log)."""
    con = store.connect(db)
    try:
        steplog.write(con, steplog.ENGINE_EVENTS, got["flow"], got["obj"], "work_submitted",
                      {"day": got["day"], "step": got["step"], "code": got["code"], "at": got["at"], "sha256": sha},
                      asks.AGENT)
    finally:
        con.close()


def _json_object(raw: str | None, what: str) -> dict | None:
    if raw is None:
        return None
    try:
        v = json.loads(raw)
    except ValueError as e:
        raise Refused("flow_answer_bad", f"{what} is not JSON: {e}", {"field": what}) from None
    if not isinstance(v, dict):
        raise Refused("flow_answer_bad", f"{what} is a JSON object", {"field": what})
    return v


FACTS_SHARED = "facts-shared.json"      # in the data folder: the digest of the set the pack's on_facts_changed last took, and
                                        # its last failure; written whole (temp file, then replace)


def _shown(value):
    """A hook's return value as the verb's JSON shows it: a Path as its text, anything JSON as it is, else its repr."""
    if isinstance(value, Path):
        return str(value)
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return repr(value)
    return value


class Role:
    def __init__(self, m: Manifest, host: Host, steps: Callable[[Path], Mapping], gates: Iterable = (),
                 authorized: Callable[[str], bool] | None = None, render: Callable[[Mapping], str] | None = None,
                 env: Mapping[str, str] | None = None,
                 on_facts_changed: Callable[[list, str], object] | None = None, max_moves: int | None = None,
                 *, title: Callable[[Mapping], str | None] | None = None):
        if on_facts_changed is not None and not callable(on_facts_changed):
            raise TypeError(f"on_facts_changed must be callable, not {on_facts_changed!r}")
        self.m, self.host, self.render = m, host, render or english
        self.title_hook = title
        self.on_facts_changed = on_facts_changed
        folder = (env if env is not None else os.environ).get(m.data_env)
        if not folder:
            raise Refused("flow_host_no_data", f"{m.data_env} is not set: run this command as {m.bin} (bin/{m.bin}), "
                          "which sets the data folder", {"env": m.data_env})
        self.db = Path(folder) / store.FILE
        for sub in (REPLIES, WORK):            # where the agent writes a person's replies and its own results
            (Path(folder) / sub).mkdir(mode=0o700, parents=True, exist_ok=True)
        self.facts = facts.path_beside(self.db)
        self.fact_folder = m.doc.get("migrations", {}).get("facts")      # declared: done (no kind, v0.5.0)
        settles = {r["word"] for r in m.recipients if r.get("settles")}
        self.authorized = authorized or (lambda by: by in settles)
        self.runner = Runner(self.db, dict(steps(self.db)), gates=tuple(gates), authorized=self.authorized,
                             bind_approvals=_at_least(m.doc.get("engine"), (0, 5, 0)),
                             pack_version=m.version, max_moves=max_moves)   # None: MAX_MOVES
        self.runner.load(m.root)
        self.text = asks.texts(m.root)
        bad = card_lane_problems(m, self.runner.steps, self.text)
        if bad:
            raise Refused(CARD_AGENT_LANE, "; ".join(bad), {"problems": bad})

    def open(self) -> list[dict]:
        return asks.open_asks(self.runner, self.text)

    def question(self, ask: Mapping) -> dict | None:
        """The card question of an answer ask whose shape makes one (cards.question), else the form
        it makes (cards.form: a dict with `fields`); the shape is what it asks now (asks.asking_of:
        facts.asked's keys with no record, else the declared answer). None for an approval (an ask with a `digest`)
        whose body does not go on a card whole (approval_fits): it is what is written, and a card's text stops at the
        platform's cap, so it is told as text, whole."""
        if ask["kind"] != "answer" or cards.declined(self.db.parent, ask):   # a form the platform refused: text, whatever
            return None                                                        # is left to ask
        shape = asks.asking_of(self.runner, ask)                    # facts.asked: the keys left
        q = cards.question(shape) or cards.form(shape)              # step 1's card first: it stays as it was
        return None if q is not None and ask.get("digest") and not approval_fits(ask) else q

    def on_card(self, ask: Mapping) -> bool:
        """Whether the ask is decided or answered on a card only (cards.decided_on_card): a stop, or an answer whose shape
        makes a card question."""
        return ((ask["kind"] == "settle" or self.question(ask) is not None)    # `agent` is told by a prompt, never a card
                and cards.decided_on_card(self.m, self.host, self.db.parent, ask,
                                          [w for w in route(self.m, ask) if w != install.AGENT]))

    def bring_forward(self, now: str) -> dict | None:
        """facts.ensure before a verb; on failure tell those who settle (once per failure) and refuse."""
        if not self.fact_folder:
            return None
        mark = self.db.parent / "facts-migrate-told.json"
        try:
            done = facts.ensure(self.facts, self.m.root, now, self.fact_folder)
        except Refused as e:
            told = json.loads(mark.read_text(encoding="utf-8")) if mark.is_file() else {}
            key = f"{e.code}:{e.params.get('cause', '')}:{e.params.get('seq', '')}:{e.params.get('where', '')}"
            if told.get("key") != key:                    # the text may hold a backup's name, new every time: not a key
                words = [r["word"] for r in self.m.recipients if r.get("settles")]
                sent = install.tell(self.m, self.host, words, f"{self.m.install_name} cannot bring its confirmed facts "
                                    f"forward to {self.m.version}; nothing runs until a person fixes it.\n{e.text}")
                if all(x["ok"] for x in sent):          # handed to another thread is not told: the mark says so
                    handed = {x["word"]: x["handed"] for x in sent if x.get("handed")}
                    mark.write_text(json.dumps({"key": key, "text": e.text, "at": now, **({"handed": handed} if handed
                                                                                          else {})}), encoding="utf-8")
            raise
        mark.unlink(missing_ok=True)
        return done

    def shared(self) -> dict:
        """FACTS_SHARED as kept ({} when there is none or it does not read: then the empty set counts as the last one)."""
        try:
            doc = json.loads((self.db.parent / FACTS_SHARED).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return doc if isinstance(doc, dict) else {}

    def share(self, now: str, force: bool = False) -> tuple[object, dict | None]:
        """Hand the current set to the pack's on_facts_changed when it differs from the set the hook last took without
        raising (FACTS_SHARED; none kept: the empty set), or always when `force` (`facts export`). Kept by digest, not per
        verb: a verb that changed the facts and then failed, a hook that raised, an install whose facts an older engine
        recorded, all reach the hook on the next verb. (the hook's return value, None); (None, None) with no hook or
        nothing to hand; (None, {ok, code, text}) when the hook raised: the verb is not undone, the failure is kept for
        doctor and the next verb calls the hook again."""
        if self.on_facts_changed is None:
            return None, None
        entries = facts.current(self.facts)
        digest = hashlib.sha256(json.dumps(entries, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        kept = self.shared()
        last = kept.get("digest") or hashlib.sha256(b"[]").hexdigest()
        if not force and digest == last and "failed" not in kept:
            return None, None
        try:
            out = self.on_facts_changed(entries, now)
        except Exception as e:                             # the pack's code: said, kept, called again; never undoes the verb
            text = f"on_facts_changed raised {type(e).__name__}: {e}"[:500]
            if not self._keep({**({"digest": kept["digest"]} if kept.get("digest") else {}),
                               "failed": {"at": now, "text": text}}):
                text += f" (and {FACTS_SHARED} could not be written)"
            return None, {"ok": False, "code": "flow_facts_hook_failed", "text": text}
        self._keep({"digest": digest, "at": now})          # not kept: the hook takes the same set again next time
        return _shown(out), None

    def _keep(self, doc: dict) -> bool:
        """FACTS_SHARED written whole: a temp file beside it, then replaced (a reader never sees half of it). False when
        it cannot be written: the verb's work is done and stays done, the hook is called again at the next verb (a pack's
        hook must take the same set twice without harm)."""
        path = self.db.parent / FACTS_SHARED
        tmp = path.with_name(f".{path.name}.tmp")
        try:
            tmp.write_text(json.dumps(doc), encoding="utf-8")
            os.replace(tmp, path)
        except OSError:
            tmp.unlink(missing_ok=True)
            return False
        return True

    def due(self, mapped: Mapping[str, Mapping]) -> list[dict]:
        """The notices to give: asks.due's, and a card for a stopped run or an answer with a card question to a card-ready
        word that has none it may still click (cards.live: told as text before its members were named, mapped to another
        chat since, its card expired or was superseded, or its answer was not taken), though its notice
        is on record as given."""
        listed = self.listed()
        out = asks.due(self.db, listed, lambda a: route(self.m, a), work=True)
        given = {(n["flow"], n["obj"], n["day"], n["step"], n["since"], n["to"]) for n in out}
        for a in listed:
            if a["kind"] != "settle" and self.question(a) is None:     # an answer's card too
                continue
            for w in dict.fromkeys(route(self.m, a)):
                if ((a["flow"], a["obj"], a["day"], a["step"], a["since"], w) not in given and w != install.AGENT
                        and install.card_ready(mapped.get(w)) and not cards.live(self.db.parent, a, w, mapped.get(w))):
                    out.append({**{k: a[k] for k in ("code", "flow", "obj", "day", "step", "kind", "since", "name", "lane",
                                                     "doc")}, "detail": a.get("detail"), "to": w,
                                **{k: a[k] for k in ("snapshot", "digest", "expires", "why", "labels") if a.get("digest")}})
        return out

    def notify(self, now: str) -> list[dict]:
        out = []
        mapped = install.recipients(self.m, self.host)
        lacking = None
        texted = set()                          # (code, word) told as text by another word's refused form card
        for n in self.due(mapped):
            if (n["code"], n["to"]) in texted:
                continue
            to = mapped.get(n["to"])
            extra = ""
            if n["kind"] in ("settle", asks.FAILED):            # a run stopped or failed: name the data no pack produces (6)
                lacking = checks.missing_data(self.m, self.host) if lacking is None else lacking
                names = sorted({x["data"] for x in lacking if x["process"] == n["flow"]})     # this process's reads only
                if names:
                    extra = "\n" + f"Missing data: {', '.join(names)} (no installed pack declares producing it)."
            q = self.question(n)                                         # an answer on a card
            if n["kind"] == "settle" and install.card_ready(to):        # decided on a card, read back from it
                n = {**n, "via": "card"}
                sent = install.tell_card(self.m, self.host, n["to"],
                                         cards.card(self.m, n, to, self.render(n) + extra, self.host.zone(),
                                                    heading=cards.title(self.m, n, self.title_hook)))
                if sent["ok"]:
                    cards.sent(self.db.parent, n, n["to"], to, sent["message"], now)
            elif q is not None and install.card_ready(to) and n["to"] != install.AGENT:
                n = {**n, "via": "card"}
                why = cards.not_taken(self.db.parent, n, n["to"])          # a form sent again: why
                c = {**n, "refused": why} if why else n
                make = cards.form_card if "fields" in q else cards.ask_card
                # A renewed approval uses the approval step's name, even while it waits at the write.
                name_step = getattr(self.runner.steps.get(n["step"]), "approved_by", None) if n.get("digest") else None
                heading = cards.title(self.m, c, self.title_hook, name_step=name_step)
                sent = install.tell_card(self.m, self.host, n["to"],
                                         make(self.m, c, to, card_words(self.render, c), q, self.host.zone(),
                                              heading=heading))
                said = sent.get("platform") or {}
                if sent["ok"]:
                    cards.sent(self.db.parent, n, n["to"], to, sent["message"], now, q)
                    self._card_sent(n)
                elif "fields" in q and said.get("status") in cards.TEXT_INSTEAD:   # a form the platform does not take:
                    why = f"HTTP {said['status']} {said.get('code') or ''}".rstrip() + f": {said['error']}"
                    cards.decline(self.db.parent, n, n["to"], to, why, now)       # this ask is text from now on
                    told = self._to_text(n, mapped, why, now)                      # every word's live card with it
                    texted |= {(t["code"], t["to"]) for t in told}
                    out += told
                    n, sent = self._text(n, to, extra)                             # `via` text, not card
                    sent = {**sent, "card_refused": why}
            elif n["to"] != install.AGENT and self.on_card(n):           # `agent` gets its prompt as before
                on = [w for w in route(self.m, n) if w != install.AGENT and install.card_ready(mapped.get(w))]   # a reply here is not read
                sent = install.tell(self.m, self.host, [n["to"]], words(self.render, {**n, "via": "card_elsewhere",
                                                                                      "cards": on}) + extra)[0]
            else:
                n, sent = self._text(n, to, extra)
            asks.told(self.db, n, now, failed=None if sent["ok"] else (sent["detail"] or "not sent")[:300],
                      handed=sent["detail"][:300] if sent.get("handed") else None)
            out.append({"code": n["code"], "to": n["to"], "ok": sent["ok"], "detail": sent["detail"],
                        **({"handed": sent["handed"]} if sent.get("handed") else {}),
                        **({"card": sent["message"]} if sent.get("message") else {}),
                        **({"card_refused": sent["card_refused"]} if sent.get("card_refused") else {})})
        return out

    def _to_text(self, n: Mapping, mapped: Mapping[str, Mapping], why: str, now: str) -> list[dict]:
        """The platform refused the ask's form card to one word (`why`): every other word holding a form card for it
        that may still be clicked has it spent and is told as text now, so the whole ask is answered from the chat's
        text. What was told, as notify lists it."""
        rows = [x for x in cards._for(self.db.parent, n) if x.get("kind") == "form" and x.get("message")
                and not x.get("dead") and x.get("word") != n["to"]]
        if not rows:
            return []
        cards._dead(self.db.parent, [x["message"] for x in rows], f"the platform refused this ask's form card ({why}): "
                    "it is answered as text")
        out = []
        for w in dict.fromkeys(x["word"] for x in rows):
            m, sent = self._text({**n, "to": w}, mapped.get(w), "")
            asks.told(self.db, m, now, failed=None if sent["ok"] else (sent["detail"] or "not sent")[:300],
                      handed=sent["detail"][:300] if sent.get("handed") else None)
            out.append({"code": m["code"], "to": w, "ok": sent["ok"], "detail": sent["detail"],
                        **({"handed": sent["handed"]} if sent.get("handed") else {})})
        return out

    def _text(self, n: Mapping, to: Mapping | None, extra: str) -> tuple[dict, dict]:
        """Tell the notice as text (a chat's message, or `agent`'s prompt): (the notice as told, install.tell's result)."""
        if n["kind"] == "answer" and install.card_ready(to) and n["to"] != install.AGENT:   # no card: the code
            n = {**n, "via": "text"}
        if n["kind"] == "answer" and n["to"] != install.AGENT and needs(asks.answer_of(self.runner, n)):
            n = {**n, "needs": needs(asks.answer_of(self.runner, n))}    # the keys a reply gives
        if n["kind"] == asks.WORK:              # where the agent writes its result and how it hands it in
            file = str(self.db.parent / WORK / f"{n['code']}.json")
            n = {**n, "file": file, "submit": shlex.join(install.command(self.m, "submit", n["code"], "--file", file))}
        sent = install.tell(self.m, self.host, [n["to"]], words(self.render, n) + extra, about=f"{n['kind']} #{n['code']}",
                            ask=n["kind"])[0]
        if sent["ok"]:
            self._card_sent(n)
        return dict(n), sent

    def _card_sent(self, n: Mapping) -> None:
        """What a person read of an approval, kept beside it (runs show): the sha256 of its card's body."""
        if not n.get("digest"):
            return
        body = card_body(n)
        con = store.connect(self.db)                      # autocommit: one statement
        try:
            approvals.card_sent(con, n["code"], hashlib.sha256(body.encode("utf-8")).hexdigest())
        finally:
            con.close()

    def listed(self) -> list[dict]:
        """Every ask a notice may be given for: open, failed writes, paused writes."""
        return self.open() + asks.failed(self.db, self.text) + asks.paused(self.db, self.text)

    def handed(self) -> list[dict]:
        """Notices handed to another thread to deliver, of the asks still listed: not known to be delivered."""
        return asks.handed(self.db, self.listed())


def _results(rs) -> list[dict]:
    return [{"flow": r.run.flow, "obj": r.run.obj, "day": r.run.day, "step": r.step, "outcome": r.outcome.value,
             "detail": r.detail} for r in rs]


def main(argv: list[str], root: str | Path, steps: Callable[[Path], Mapping], *, gates: Iterable = (),
         authorized: Callable[[str], bool] | None = None, render: Callable[[Mapping], str] | None = None,
         answers: Callable[[str, Mapping], bool] | None = None, host: Host | None = None,
         env: Mapping[str, str] | None = None, now: str | None = None,
         on_facts_changed: Callable[[list, str], object] | None = None, max_moves: int | None = None,
         title: Callable[[Mapping], str | None] | None = None) -> int:
    verb = "role"
    m = None
    try:
        a = _parser().parse_args(argv)
        verb = a.verb
        t = datetime.fromisoformat(now) if now else datetime.now(timezone.utc)
        try:
            m = load(root)
        except ManifestError as e:
            print(f"role: {e}", file=sys.stderr)
            return 1
        host = host or Host.here()
        return _run(a, m, host, t, steps, gates, authorized, render, answers, env, on_facts_changed, max_moves, title)
    except Exception as e:
        doc = {"verb": verb, **errors.unexpected(e, verb, m, host)}
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return 1


def _run(a, m, host, t, steps, gates, authorized, render, answers, env, on_facts_changed, max_moves, title) -> int:
    now = t.isoformat(timespec="seconds")
    if a.verb == "doctor":
        return _doctor(m, host, steps, gates, env, max_moves)
    used: list[Path | None] = []                          # the ask's reply file, removed once taken
    try:
        r = Role(m, host, steps, gates, authorized, render, env, on_facts_changed, max_moves, title=title)
        if a.verb in ("runs", "show"):                    # read only: nothing told, nothing moved
            doc = runs_cli.list_doc(r.runner, a.state, a.flow) if a.verb == "runs" else \
                runs_cli.show_doc(r.runner, runs_cli.run_of(a))
            print(json.dumps({"ok": True, "verb": a.verb, **doc}, ensure_ascii=False, indent=2))
            return 0
        results: list = []
        if a.verb == "facts" and a.what == "migrate":
            if not r.fact_folder:
                doc = {"ok": True, "verb": "facts", "what": "migrate", "migrated": None,
                       "why": "host.json names no migrations.facts folder"}
            else:
                doc = {"ok": True, "verb": "facts", "what": "migrate", "migrated": r.bring_forward(now)}
            print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0
        migrated = r.bring_forward(now)
        if a.verb == "facts":
            out, failed = r.share(now, force=True) if a.what == "export" else (None, None)
            if failed is not None:                        # asked for at once: the hook's failure is the verb's
                raise Refused(failed["code"], failed["text"], {"hook": "on_facts_changed"})
            doc = {"ok": True, "verb": "facts", "what": a.what, "facts": facts.current(r.facts), "exported": out,
                   "migrated": migrated}
            print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0
        if a.verb == "start":
            declared = {p["id"] for p in m.doc.get("processes", [])}
            if a.flow not in declared:
                raise Refused("flow_host_not_declared", f"{a.flow} is not a process host.json declares: "
                              f"{', '.join(sorted(declared)) or 'none'}", {"flow": a.flow})
            results = r.runner.advance(RunKey(a.flow, a.obj, a.day or t.date().isoformat()), now,
                                       data=_json_object(a.data, "--data"))
        elif a.verb == "wake":
            results = r.runner.wake(now)
        elif a.verb == "answer":
            code = _code(a.code)
            taken = _reply_path(r.db.parent, a.file, code) if a.file else None
            if taken is not None:
                reply = _reply_file(taken, "answer", [{"path": "--name", "reason": "with --file, who answered is its "
                                                       "name, not --name"}] if a.name is not None else [], "name")
            else:
                reply = {}
            data = reply["data"] if taken is not None and "data" in reply else _json_object(_stdin(a.data), "--data")
            ask = next((x for x in r.open() if x["code"] == code), None)
            if a.by == install.AGENT:       # this agent is never who answered: refused before `answers` is asked
                raise Refused("flow_answer_not_authorized", f"--by {install.AGENT}: {install.AGENT} is this agent, and only a "
                              "person answers an ask, with the code, in their own chat; a step the agent does itself is "
                              "a work ask, handed in with submit", {"code": code, "by": install.AGENT})
            who = None
            carded = ask is not None and ask["kind"] == "answer" and r.on_card(ask)    # answered on a card only
            if taken is None and a.data is None and a.text is None and not carded:
                raise Refused("flow_answer_bad", "an answer gives --text, --data or --file (only an answer on a card "
                              "is read from the platform without one)", {"field": "text"})
            check = asks.check_of(r.runner, ask)
            if ask is not None and ask["kind"] == "answer":
                may = answers or (lambda w, k: w in route(m, k))
                if carded:
                    asking = asks.asking_of(r.runner, ask)
                    keys = asking.get("properties") if asking is not None else None
                    who = cards.answered(m, host, r.db.parent, ask, a.by, lambda w: may(w, ask), check=check, keys=keys)
                else:
                    who = _who(m, host, ask, a.by, lambda w: may(w, ask), "flow_answer_not_authorized")
            if data is None and (taken is not None or a.text is not None):
                text = reply["text"] if taken is not None else _stdin(a.text)
                data = {ask["step"]: text} if ask else {}
            if carded:                                    # what was picked on the card, never the agent's word
                if data is not None and data != who["data"]:
                    picked = json.dumps(who["data"], ensure_ascii=False)
                    raise Refused("flow_answer_bad", f"#{code} was answered on the card: {picked}; what is given is not "
                                  "that (run answer without it)", {"field": "data", "heard": who["data"]})
                data = who["data"]
            name = (reply.get("name") if taken is not None else a.name) or (who["word"] if who else a.by) or "-"
            try:
                got = asks.answer(r.db, r.open(), code, name, data, now, check=check)
            except Refused as e:
                if not carded or e.code != "flow_answer_refused":
                    raise
                bare = asks.bare_of(r.runner, ask)                      # a form card's reason: no value in it
                spent = {m: e.params.get("why") for m in who["same"]}   # every card with the answer refused
                shown = {m: (bare(ask, data) if bare else None) or "not taken" for m in who["same"]}
                for o in who["others"]:                                  # and every other card whose click
                    why = check(ask, o["data"]) if check is not None else None   # the check refuses too,
                    if why:                                              # each with its own reason
                        spent[o["message"]] = why
                        shown[o["message"]] = (bare(ask, o["data"]) if bare else None) or "not taken"
                cards._dead(r.db.parent, {m: cards.NOT_TAKEN + w for m, w in spent.items()}, shown=shown)
                raise Refused(e.code, f"{e.text}; the ask stays open, and a new card is sent at the next verb (wake)",
                              {**e.params, "card": who["message"], "cards": list(spent),
                               "refused": [{"card": m, "word": who["words"].get(m), "why": w}
                                           for m, w in spent.items()]}) from None
            used.append(taken)                            # taken: whatever comes after, the file has done its work
            _record(r.db, ask, who, "answer")
            results = _moved(r.runner, RunKey(got["flow"], got["obj"], got["day"]), now)
        elif a.verb == "settle":
            code = _code(a.code)
            taken = _reply_path(r.db.parent, a.file, code) if a.file else None
            reply = _reply_file(taken, "settle", [{"path": f"--{k}", "reason": "with --file, the data and why are in "
                                                   "it, not --data / --why"} for k in ("data", "why")
                                                  if getattr(a, k) is not None]) if taken is not None else {}
            ask = next((x for x in r.open() if x["code"] == code and x["kind"] == "settle"), None)
            if ask is None:
                raise Refused("flow_answer_unknown", f"no stopped run has the code {a.code!r}", {"code": a.code})
            run = RunKey(ask["flow"], ask["obj"], ask["day"])
            stop = next(s for s in r.runner.stopped() if s["run"] == run)
            data = reply.get("data") if taken is not None else _json_object(a.data, "--data")
            why = (reply.get("why") if taken is not None else a.why) or ""
            if cards.decided_on_card(m, host, r.db.parent, ask, route(m, ask)):  # decided on the card only
                who = cards.who(m, host, r.db.parent, ask, a.by, r.authorized, a.verdict)
                verdict = who["verdict"]                     # what the person picked, as the platform recorded it
            else:
                who = _who(m, host, ask, a.by, r.authorized, "flow_settle_not_authorized")
                verdict = _verdict(who, ask, a.verdict)      # what the person wrote, never the agent's word
            results = [r.runner.settle(run, stop["step"], verdict, who["word"], stop["seen"], now, data=data, why=why)]
            used.append(taken)
            _record(r.db, ask, who, "settle", verdict)
            results += _moved(r.runner, run, now)          # the person's word moves the run now, as an answer does
        elif a.verb == "submit":
            code = _code(a.code)
            taken = _reply_path(r.db.parent, a.file, code, WORK)
            raw = _read(taken)
            work = _reply_doc(taken, raw, "submit")
            ask = next((x for x in r.open() if x["code"] == code), None)
            data = work["data"] if "data" in work else ({ask["step"]: work["text"]} if ask else {})
            got = asks.submit(r.db, r.open(), code, data, now)
            used.append(taken)
            _submitted(r.db, got, hashlib.sha256(raw).hexdigest())
            results = _moved(r.runner, RunKey(got["flow"], got["obj"], got["day"]), now)
        told = r.notify(now) if a.verb != "asks" else []
        exported, failed = r.share(now) if a.verb != "asks" else (None, None)    # `asks` only reads: no hook from it
        doc = {"ok": True, "verb": a.verb, "results": _results(results), "asks": cards.with_messages(r.db.parent, r.open()),
               "told": told, "handed": r.handed(), "exported": exported, "migrated": migrated,
               **({"facts_hook": failed} if failed is not None else {})}
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return 0
    except Refused as e:
        print(json.dumps({"ok": False, "verb": a.verb, **e.doc()}, ensure_ascii=False, indent=2))
        return 1
    finally:
        for f in used:              # taken: a person's words do not stay in the data folder (refused: left as it was)
            if f is not None:
                f.unlink(missing_ok=True)


def _card_failures(r: Role, mapped: Mapping[str, Mapping]) -> list[dict]:
    """The cards for stopped runs and answers the last notice could not send, to words card-ready now: {code, flow,
    obj, kind, to, why}."""
    out = []
    for a in r.open():
        if a["kind"] != "settle" and r.question(a) is None:
            continue
        for w, why in sorted(cards._failed(r.db.parent, a).items()):
            if install.card_ready(mapped.get(w)):
                out.append({"code": a["code"], "flow": a["flow"], "obj": a["obj"], "kind": a["kind"], "to": w, "why": why})
    return out


def _doctor(m: Manifest, host: Host, steps, gates, env, max_moves: int | None = None) -> int:
    env = os.environ if env is None else env
    found = []

    def put(check: str, level: str, text: str) -> None:
        found.append({"check": check, "level": level, "text": text})

    extra, owned = m.fields()
    metadata = (m.root / runtime.FIRST_PARTY).exists() or (m.root / manifest_lock).exists()
    why = "" if metadata else "; the release has neither a first-party list nor uv.lock, so no package's fields are known"
    for k in extra:                                       # a field this layer does not know: warned, never refused (v0.5.0)
        put("manifest", "warn", f"host.json: {k} is a field this host layer does not know (a newer engine's, or a typo"
            f"{why if '[' not in k else ''})")   # only a top-level field can be a package's
    for p in owned:                                       # a package's field that does not fit, or cannot be read: warned
        put("manifest", "warn", f"host.json: {p}")
    folder = env.get(m.data_env)
    if not folder or not Path(folder).is_dir() or not os.access(folder, os.W_OK):
        put("data", "fail", f"{m.data_env} is not a writable folder ({folder!r}): run as {m.bin}")
    else:
        put("data", "ok", folder)
        try:
            r = Role(m, host, steps, gates, env=env, max_moves=max_moves)
            put("model", "ok", f"{m.root / 'processes'} loads")
            for n in _card_failures(r, install.recipients(m, host)):
                put("card", "warn", f"#{n['code']} ({n['flow']} / {n['obj']}) is "
                    f"{'decided' if n['kind'] == 'settle' else 'answered'} on a card to {n['to']}, and the card could not "
                    f"be sent ({n['why']}): its {'settle' if n['kind'] == 'settle' else 'answer'} is refused (no_card) "
                    "until one is; fix what it says and run wake")
            if any(install.card_ready(to) for to in install.recipients(m, host).values()):
                for sid, s in sorted(r.runner.steps.items()):  # which card each declared answer makes
                    shape = s.answer if isinstance(s, (asks.Checked, asks.CheckedApproval)) else None
                    if shape is None:
                        continue
                    f, why = cards.form(shape), cards.uncarded(shape)
                    if why is not None:
                        put("card_shape", "warn" if why[1] else "info", f"{sid} is told as text: {why[0]}"
                            + (" (a cap of the platform's on a form card)" if why[1] else ""))
                    else:
                        put("card_shape", "ok", f"{sid} is answered on a single-choice card" if cards.question(shape)
                            else f"{sid} is answered on a form card of {len(f['fields'])} questions")
                        if cards.step_title(r.text.get(sid, {}).get("name"), sid) is None:
                            put("card_title", "warn", f"{sid} has no BPMN name: its card uses the install name as its "
                                "title. Give the step a name or set the title hook so people know what they are answering.")
            for a in r.open():                                 # a form card the platform refused
                why = cards.declined(r.db.parent, a)
                if why:
                    put("card", "warn", f"#{a['code']} ({a['flow']} / {a['obj']}): the platform refused its form card "
                        f"({why}): it was told as text and is answered from the chat's text with the code")
            for sid, s in sorted(r.runner.steps.items()):     # each write left unbound to an approval, with its reason
                if getattr(s, "unbound", None):
                    put("approval", "warn", f"step {sid} writes unbound to any approval: {s.unbound}")
            for h in r.handed():
                put("notices", "warn", f"#{h['code']} ({h['kind']}, {h['flow']} / {h['obj']}) to {h['to']} was {h['why']} "
                    f"at {h['at']}, not sent from here and not confirmed delivered: check that "
                    "thread's chat")
            mark = r.db.parent / "facts-migrate-told.json"
            handed = (json.loads(mark.read_text(encoding="utf-8")) if mark.is_file() else {}).get("handed") or {}
            for w, g in handed.items():
                put("notices", "warn", f"the notice that facts cannot be brought forward was handed to thread {g} for "
                    f"{w}, not sent from here and not confirmed delivered: check that thread's chat")
            failed = r.shared().get("failed")
            if isinstance(failed, dict):
                put("facts", "warn", f"the pack's on_facts_changed failed at {failed.get('at', '?')} "
                    f"({failed.get('text', '?')}): its share of the confirmed facts is behind; every verb "
                    f"calls it again, `facts export` does it now")
            if r.fact_folder:
                try:
                    left = facts.pending(r.facts, m.root, r.fact_folder)
                    files = dict(facts.migration_files(m.root, r.fact_folder))
                    for seq in left:                       # a file the next verb could not apply is a failure now
                        facts.read_migration(files[seq])
                    put("facts", "warn" if left else "ok", f"facts migrations not applied: {left} (the next verb applies "
                        "them)" if left else "facts.db is brought forward to this release")
                except Refused as e:
                    put("facts", "fail", f"{e.code}: {e.text}")
        except Refused as e:
            put("model", "fail", f"{e.code}: {e.text}")
    in_env_file = host.env_names()
    for c in m.connections:
        value = env.get(c["env"])
        if not value:
            if c["env"] in in_env_file:                    # a name only, never the file's value
                put("connection", "warn" if c["required"] else "info",
                    f"{c['env']} is not set ({c['means']}): {host.home / '.env'} has a {c['env']} line, but the engine "
                    f"hands no pack a value from that file: python3 scripts/host.py connections set {c['env']} --stdin")
            elif c["required"]:
                put("connection", "warn", f"{c['env']} is not set ({c['means']}): python3 scripts/host.py connections set "
                    f"{c['env']} ...")
        elif c["kind"] == "secret":
            put("connection", "ok", f"{c['env']} is set (secret, not shown)")
        elif c["kind"] == "file":                         # found now, not when a run reaches it
            why = _unusable_file(value)
            if why:                                       # the value only when it is a path: never a pasted key
                shown = f"set to {value}" if Path(value).is_absolute() else "set"
                put("connection", "warn", f"{c['env']} is {shown}, {why} ({c['means']}): the step that reads it "
                    f"fails until it is; python3 scripts/host.py connections set {c['env']} ...")
            else:
                put("connection", "ok", f"{c['env']} is set: {value} (a readable file)")
        else:
            put("connection", "ok", f"{c['env']} is set: {value}")
    for f in checks.findings(m, host, event=env.get(checks.HOOK_ENV)):   # data names, dependencies, files, the runner
                                                         # (engine v0.5.0, commit 7; the hook's event)
        put(f["check"], f["level"], f["text"] + (f" [{f['code']}]" if f.get("code") else ""))
    try:
        host.inbox(1)
        put("replies", "ok", "the host's message log reads: replies can be checked for where they came from")
    except RuntimeError as e:
        put("replies", "warn", f"the host's message log cannot be read ({e}): every answer and settle is refused "
            "(flow_answer_not_heard) until it can")
    mapped = install.recipients(m, host)
    if any(r["word"] == install.AGENT for r in m.recipients):   # this agent, not a chat
        to = mapped.pop(install.AGENT, None)
        put("recipient", "ok", f"{install.AGENT} is this agent: told by a one-time scheduler task (a prompt the scheduler "
            "hands to the agent), not on a chat, which only sends out"
            + (f"; its mapping ({to.get('channel')} {to.get('endpoint')}) is not used for sending, only to recognise a "
               "person's reply there with a code as agent's" if to else ""))
    orgs = host.card_orgs()
    on = "answers approval cards, single-choice and form asks and decides stopped runs on"
    for w, to in sorted(mapped.items()):
        if install.card_ready(to) and not host.reads_cards():
            put("card", "warn", f"{w} {on} an {to.get('channel')} card, but this host cannot read a card's answer back: "
                "every answer and settle from it on a card is refused (flow_answer_not_heard, why card_unreadable)")
        elif install.card_ready(to) and not orgs:          # a card is read through an org of the plugin
            put("card", "warn", f"{w} {on} an {to.get('channel')} card, but no enabled OpenMax org can be read from "
                "components/openmax/config.json (orgs.*.org_id): a card is read back through one, so every answer and "
                "settle from it on a card may be refused (flow_answer_not_heard, why card_unreadable)")
        elif install.card_ready(to) and any(me is None for _, me in orgs):
            put("card", "warn", f"{w} {on} an {to.get('channel')} card, but an enabled OpenMax org has no "
                f"self.member_id ({', '.join(o for o, me in orgs if me is None)}): a card read through it cannot be told "
                "to be this agent's, and is refused (card_mismatch)")
        elif to.get("channel") in zylos.CARD_CHANNELS and not install.card_ready(to):
            put("card", "warn", install.text_only(w, to))
    for w in (r["word"] for r in m.recipients):
        if w not in mapped and w != install.AGENT:
            put("recipient", "warn", f"{w} is not mapped: python3 scripts/host.py recipients set {w} CHANNEL ENDPOINT")
    try:
        rows = [r for r in host.inbox(HEARD) if r.get("direction") == "in"]
    except RuntimeError:
        rows = []                                         # told above (replies): each chat then cannot be confirmed
    own = host.own_ids()
    for w, to in sorted(mapped.items()):
        told = len(found)
        _recipient_checks(w, to, put, rows, own)
        if len(found) == told:                            # nothing to warn of: say where it is told
            put("recipient", "ok", f"{w} is mapped to {to.get('channel')} {to.get('endpoint')}")
    _task_routes(m, host, put)
    ok = not any(f["level"] == "fail" for f in found)
    print(json.dumps({"ok": ok, "verb": "doctor", "findings": found}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def _task_routes(m: Manifest, host: Host, put: Callable[[str, str, str], None]) -> None:
    """Each registered task of host.json against the route it is given (install.route): on a
    multi-session zylos-core it runs in the thread of its reply route, and what it tells a word at another thread's
    address is handed there, not sent. A task that is not held (status says why) but has no row in the scheduler warns:
    its add was refused (with a reply route the scheduler asks the channel which thread owns that address, and refuses
    the add when it cannot tell) or it was never applied. No word mapped is the recipient lines'. A pack the
    runner takes (install.by_runner) registers no task: nothing here (the runner's lines are engines/host/checks.py's,
    and a prompt an older release left holds the pack there, runner_stale_scheduler_tasks)."""
    if not m.tasks or install.by_runner(m):
        return
    try:
        rows = host.scheduled()
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as e:
        put("task", "warn", f"the scheduler's tasks cannot be read ({type(e).__name__}: {str(e)[-200:]}), so where each "
            "task runs is not checked")
        return
    for task in m.tasks:
        name, to = m.task_name(task), install.route(m, host, task)
        mine = [r for r in rows if r.get("name") == name]
        if not mine and not install.held(m, host, task):
            put("task", "warn", f"{name} is not registered with the scheduler, so it never runs: its add failed (see "
                "`failed` in python3 scripts/host.py status) or the tasks were not applied; python3 scripts/host.py "
                "tasks --apply")
        for row in mine:
            if to is None:
                continue
            if install.routed(row, to):
                put("task", "ok", f"{name} has {to['word']}'s address as its reply route ({to['channel']} "
                    f"{to['endpoint']})")
                continue
            have = (f"with reply route {row.get('reply_channel')} {row.get('reply_endpoint')}"
                    if row.get("reply_channel") else "with no reply route")
            put("task", "warn", f"{name} is registered to run {have}, but {to['word']} is told at {to['channel']} "
                f"{to['endpoint']}: on a multi-session zylos-core it then runs in whichever thread that route (or the "
                f"thread it was added from) gives, and when that is not the thread owning {to['word']}'s address, what "
                f"it tells {to['word']} is handed there, not sent; python3 scripts/host.py tasks "
                "--apply")


def _unusable_file(value: str) -> str | None:
    """Why a connection of kind `file` cannot be used as it is set, or None."""
    path = Path(value)
    if not path.is_absolute():
        return "not an absolute path"
    try:                                                  # a folder this user cannot enter, a path too long: the stat
        if not path.exists():                             # raises (Python 3.12), a warning, not a crash
            return "no such file"
        if not path.is_file():
            return "not a file"
        if not os.access(path, os.R_OK):
            return "it cannot be read by this user"
    except OSError as e:
        return f"cannot be checked: {errno.errorcode.get(e.errno, 'OSError')} ({e.strerror or e})"
    return None


def _recipient_checks(w: str, to: Mapping, put: Callable[[str, str, str], None], rows: list, own: Mapping) -> None:
    """The warnings for recipient `w` mapped to `to`."""
    if to.get("channel") not in zylos.SENDER_CHANNELS:
        put("recipient", "warn", f"{w} is mapped to {to.get('channel')}: this host layer cannot tell who sends a "
            "message there, so every answer and settle from it is refused (flow_answer_not_heard, why not_human); "
            f"map it to a chat of one of {', '.join(zylos.SENDER_CHANNELS)} where the sender is told (a Lark p2p chat, "
            "an OpenMax DM)")
        return
    if to.get("channel") == "openmax" and own.get("openmax") is None:
        put("recipient", "warn", f"{w} is mapped to openmax {_chat(to.get('endpoint'))}, but this agent's own "
            "OpenMax member id cannot be read (orgs.*.self.member_id in components/openmax/config.json), so its own "
            "messages cannot be told apart and every OpenMax answer and settle is refused (flow_answer_not_heard, "
            "why not_human); fix that config (an OpenMax org with self.member_id) and run doctor again")
    kinds = {zylos.chat_kind(r, own) for r in rows
             if r.get("channel") == to.get("channel") and _chat(r.get("endpoint_id")) == _chat(to.get("endpoint"))}
    if zylos.GROUP in kinds:
        put("recipient", "warn", f"{w} is mapped to {to.get('channel')} {_chat(to.get('endpoint'))}, a group chat: "
            "a group message does not say whether a person or a bot sent it, so every answer and settle from it is "
            "refused (flow_answer_not_heard, why not_human); map it to the person's private chat (a Lark p2p chat, an "
            "OpenMax DM)")
    elif zylos.PRIVATE not in kinds and zylos.AGENT_DM in kinds:
        put("recipient", "warn", f"{w} is mapped to {to.get('channel')} {_chat(to.get('endpoint'))}, a private chat "
            "with an agent, not a person: an agent's message is refused, so every answer and settle from it is "
            "refused (flow_answer_not_heard, why not_human); map it to the person's own private chat (an OpenMax DM "
            "with them)")
    elif zylos.PRIVATE not in kinds:
        put("recipient", "warn", f"{w} is mapped to {to.get('channel')} {_chat(to.get('endpoint'))}: no message from "
            "it in the host's log yet, so it cannot confirm it is a private chat; check by hand that it is the "
            "person's private chat (a Lark p2p chat, an OpenMax DM), not a group, whose answers and settles are "
            "refused (flow_answer_not_heard, why not_human)")
