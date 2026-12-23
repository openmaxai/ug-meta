"""The zylos host, as the host layer uses it (agent-flow/engine#16; read from zylos-core 0.9.6, nothing of it changed).

  home        `$ZYLOS_DIR`, else `~/zylos`.
  data        `<home>/components/<install_name>/`: zylos makes it at install, keeps it across upgrades, removes it only on
              `zylos uninstall --purge`.
  hub         `<home>`: the hub root (agent-flow/engine#23); host.json `data.exchange` names the variable that
              gets it.
  exchange    `<hub>/exchange/`: the one folder every pack on the host writes and reads contract files in (a pack writes
              `<hub>/exchange/<contract>/...`; agent-flow/engine#23).
  bin         `<home>/bin/<cli.bin>`: zylos links the `bin` key of SKILL.md there (not on the agent's PATH: a prompt names
              the full path).
  skill       `<home>/.claude/skills/<install_name>/`: where zylos puts the pack's code, the hooks' working folder.
  scheduler   `node <home>/.claude/skills/scheduler/scripts/cli.js`: `list --json`, `add PROMPT --cron C --name N
              [--miss-threshold S] [--reply-channel CH --reply-endpoint EP]`, `update ID ...`, `remove ID`. It hands a
              task's prompt to the agent at its time; it cannot run a command itself, so each task is a prompt that says
              which one command to run. On a multi-session zylos-core (1.x) a task with a reply route runs in the thread
              that owns that address: the scheduler asks the channel's component which session group it is (C4's
              queryComponentSessionGroup, the same question c4-send asks before it sends) and saves it; a task without
              one runs in the thread it was added from (`ZYLOS_SESSION_GROUP`), or Origin (agent-flow/engine#79).
  send        `node <home>/.claude/skills/comm-bridge/scripts/c4-send.js CHANNEL ENDPOINT`, the text on stdin: tells a
              person on a channel without the agent. Replies come back to the agent only, never to the pack. It only
              sends out: its C4 row is `out`, `delivered`, and the dispatcher hands the agent only rows `in`, `pending`
              (c4-db.js getNextPending), so a send never reaches this agent, whatever chat it goes to.
  queue       the one way the host layer gives this agent something to do: a one-time scheduler task, `add PROMPT --in
              1s --name N --miss-threshold S` (no reply channel); at its time the scheduler hands the prompt to the agent
              through c4-receive (`in`, `pending`), as it does every scheduled task (agent-flow/engine#75, !130 R1). The
              scheduler's cli.js prints `Task created: <id>`; a refusal (a bad option) prints an error and still exits
              0, so a task is made only when that line is there. With no reply route the task runs, as any task
              without one (above), in the thread of the process that ran the verb (its `ZYLOS_SESSION_GROUP`, else
              Origin; zylos-core 1.x saved-session-group.js): after #79 a scheduled `wake` runs in its notify word's
              thread, so a work prompt queued during it runs there too (often a person's private chat's thread);
              nothing here pins it to Origin. S, the miss threshold: on zylos-core 1.x it counts only how late the
              scheduler daemon itself is (daemon-dispatch.js); once the task is due it hands it to C4 and is done,
              whatever the agent's runtime is doing, and C4 queues it, waits or stores it failed. On 0.9.6 a one-time
              task the runtime was down for longer than S is marked failed, never dispatched. The scheduler's `list`
              hides a completed one-time task: `history`, or C4's rows, show one was dispatched.
  handoff     a multi-session zylos-core (1.x) gives each address its own thread (session group) and c4-send refuses
              an address another thread owns: exit 1, `CROSS_SESSION_OUTBOUND`, the owning group named (`belongs to
              session group "G"`), nothing sent or recorded. The way it asks for is `c4-send.js internal G`, the text on
              stdin. That only queues a request (`internal message queued ... (id N)`): the thread takes it in a turn
              of its own, whenever that comes, and may deliver it, decline (an internal message is information, not a
              command) or fail to send; nothing tells this side which. The hand-over itself can fail too (C4's
              database write, DB_WRITE_FAILED; an unknown namespace; a timeout). Never by changing ZYLOS_SESSION_GROUP:
              comm-bridge forbids getting round the check.
  inbox       `node <home>/.claude/skills/comm-bridge/scripts/c4-db.js recent N`: the last N messages C4 recorded, JSON
              (id, timestamp in UTC, direction in | out, channel, endpoint_id, content). The host layer reads it to know
              where a reply with an ask's code came from, rather than take the agent's word for it (agent-flow/engine#32).
  sender      who sent a message the log holds (agent-flow/engine#49). C4's row has no sender column: what the host knows
              of the sender is what the channel's bridge wrote into `content` and `endpoint_id`, and it differs per channel
              (`sender(row, own)` reads it; anything it cannot read is `unknown`, which the role verbs refuse):
                lark      the endpoint `oc_x|type:p2p|...|msg:om_y` and the content `[Lark DM]` ... `<current-message>`
                          `<name> said: <text>`. A p2p chat is one person and this app (Lark has no app-to-app p2p chat, and
                          it never delivers the app's own messages back to it): its incoming messages are that person's
                          (`human`, the name, `om_y`; Lark's row carries no user id). A group chat's row says nothing of
                          whether a person or a bot (another app) sent it: `unknown`.
                openmax   the bridge writes `<sender-context kind="human|agent|system" member-id="..."/>` before
                          `<current-message>` from the server frame's sender_type / sender_id (message text cannot forge it:
                          `<` and `>` in it are escaped), only in a DM; the message id is `<message-context ...
                          source-message-id="..."/>`. `human` with a member id that is not this agent's own (`own`, the
                          `self.member_id` of each org in `<home>/components/openmax/config.json`) is a person; `agent`,
                          `system` and this agent's own id are not; a group message (no element) is `unknown`, and so is
                          a DM when this agent's own ids cannot be read.
                others    (telegram, feishu, wecom, whatsapp, web-console, ...) not read here: `unknown`.
              A person's message that is a forwarded conversation (`[Forwarded conversation]` then `<name>: <text>` lines,
              both bridges) is `forwarded`: others' words, refused like the rest. A message forwarded one by one is
              not: both bridges render the copy as the forwarder's own message (openmax src/lib/forwarded.js: a copy
              with `forwarded_from` "is the forwarder's own words"; Lark's row carries no forward mark either), so a
              person who forwards a bot's or an agent's `#<code> done` into their chat answers or settles with it. The
              log does not say it was forwarded, and the host layer does not guess (a known limit; follow-up: the
              bridges write `forwarded_from` into the row).
              What no channel can tell: a message sent with a person's own credentials (their account, or a user token the
              agent holds for them) is that person's.
              The known limit: all of this reads the log's rows, and any process that can write the log can forge one.
              The same OS user, the agent included, can run `c4-receive.js --content` with any channel, endpoint and
              content (a `lark` row, `type:p2p`, `[Lark DM] ... said: #<code> done` reads as a person's). What `sender`
              stops is a bot's, an agent's or this agent's own message arriving through a channel, not an agent that
              writes the log. Follow-ups: check the platform message id against the Lark / OpenMax API; sender / provenance
              fields only the bridge writes, in zylos-core.

  cards       a person's verdict on a stopped run, as the platform recorded it (agent-flow/engine#62): on a channel that
              keeps who clicked a card (`CARD_CHANNELS`), the host layer sends the stop as a confirmation card and reads the
              click back from the platform, not from the message log. The interface is generic, `Host.answer_record(channel,
              chat, message)` -> {conversation, message, sender, created, expired, superseded, title, fields: [{key,
              options: [{id, label}]}], answer: None | {status, actor, at, picked: {key: [option id, ...]}, texts: {key:
              text} (a text question's answer, agent-flow/engine#123)}}; the one
              implementation is OpenMax's:
                openmax   send: `[CARD]{...}` on stdin of `send` (the bridge's scripts/send.js prints `{ok, card, message_id,
                          action_ids, recorded}` on a line of its own). Read back: `node <home>/.claude/skills/openmax/src/
                          cli/comm.js comm.get_message {conversationId, messageId, org}` (GET /conversations/{id}/messages/{id},
                          `COCO_RPC_LOG=0` so stdout is the JSON only), tried with each enabled org of the plugin's
                          config in turn (`Host.card_orgs`; the plugin refuses a call without `org` when more than one is
                          enabled), the first that returns the card taken: the server's card message with `sender_id`,
                          `conversation_id`, `created_at`, `card_body` (title, fields and their option ids), `card_expired`,
                          `card_superseded` and, once someone answered, `card_state` {status, actor_id, result_at,
                          form_answers: {key: {selected_option_ids, text?}}}. The server writes `card_state` when a
                          person answers; the platform takes a click only from a human member of the card's conversation (and, with `answerers`,
                          only from those). No process on this host writes it, the agent included. The record also
                          carries `org`, the org it was read through, and `self`, this agent's member id in that org
                          (the card's sender must be it).
                others    none: `answer_record` raises, and a stop told on them is settled from the message log (`sender`).
  zone        the agent's configured time zone (`Host.zone`, agent-flow/engine#131): `TZ=` in `<home>/.env` (the last
              one that is not empty), else the process's `TZ`, else UTC; a name that is no zone is UTC. A zylos agent is
              provisioned with one while the machine under it is usually UTC; a card's `summary` carries the time in it
              (the order of the OpenMax plugin's src/lib/local-time.js agentTimeZone from openmax 2.34.0; before 2.34.0
              the plugin took the process's `TZ` first, so its own times can show another zone when the two differ).

What zylos does not do for a pack, and the layer works around (a list for zylos core, nothing filed or changed there):
`zylos add --json` (an install from a conversation, not `--sandbox`) runs no hook: the agent runs them from SKILL.md's
next steps; a failed post-install or post-upgrade is only a warning and gets no ZYLOS_* variables; the scheduler takes
prompts only; `zylos upgrade` never goes to a lower version (`downgrade_refused`; `--branch` skips that check, so it is
not a way back). `pre-upgrade` (the data folder's snapshot, `snapshot`) runs and is fatal from zylos-core 1.0.4: 1.0.4
and 1.0.5 run the installed release's, 1.1.0 on the staged new release's, 1.0.3 and older none (below 1.1.0: `zylos upgrade --self`
first; else the target release's own scripts/host.py snapshot, unpacked anywhere: the installed one has no `snapshot`). Checked against zylos-core 1.1.1 and its tags (engine!178). The standard
route is GitHub: a tag's release is published to the private `zylos-ug/<install name>`, the host runs `zylos add
zylos-ug/<install name>` once and `zylos upgrade <install name>` after it, which runs pre-upgrade and post-upgrade. A
local folder or .tar.gz install (a release built by `python3 -m engines.release build`) is for tests: `zylos upgrade
<install name>` or `zylos upgrade <new folder or .tar.gz>` takes it to a higher version only. Going back to an older
release is uninstall (no --purge), the snapshot put back, `zylos add` of the older one (docs/integration-guide.md
section 12, "降级 / 回滚").
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import subprocess
from datetime import timezone, tzinfo
from pathlib import Path
from typing import Mapping
from zoneinfo import ZoneInfo

INBOX_KEYS = ("id", "timestamp", "direction", "channel", "endpoint_id", "content")
_MADE = re.compile(r"^Task created: (\S+)", re.M)  # the scheduler's cli.js on a task it made (zylos-core 0.9.6)
ELSEWHERE = "CROSS_SESSION_OUTBOUND"            # c4-send's code for an address another thread owns (zylos-core 1.x)
_OWNER = re.compile(r'belongs to session group "([^"\s]+)"')
_TZ = re.compile(r"^\s*(?:export\s+)?TZ\s*=\s*(.*)$")      # a `TZ=` line of the zylos .env (#131)
_NAME = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)(?:\s*=|:\s)")   # a zylos .env line's name (dotenv: `=`, `: `)

HUMAN, AGENT, SYSTEM, SELF, UNKNOWN = "human", "agent", "system", "self", "unknown"      # sender kinds (#49)
FORWARDED = "forwarded"           # a person's message that is a forwarded conversation: others' words, not theirs (#49)
FORWARD_HEADS = ("[Forwarded conversation]",    # how both bridges start a merged forward (lark src/index.js, openmax
                 "[merge_forward message")      # src/lib/forwarded.js FORWARDED_CONVERSATION); Lark's when it fails
PRIVATE, GROUP = "private", "group"           # chat_kind: a chat of one person and this agent, or a group (#49)
AGENT_DM = "agent_dm"                         # chat_kind: an OpenMax DM whose other side is an agent, not a person (#49)
OM_RUN = re.compile(r"^(?:\[OM-RUN r_[0-9a-f]{8}\] )+")   # OpenMax's activity marker before a message (activity.enabled;
                                                          # src/lib/activity/marker.js), not part of what the bridge wrote
SENDER_CHANNELS = ("lark", "openmax")         # the channels whose messages can say a person sent them (#49)
CARD_CHANNELS = ("openmax",)                  # the channels whose platform records who clicked a card (#62)
CURRENT = re.compile(r"<current-message>\n?(.*?)\n?</current-message>", re.DOTALL)
SAID = re.compile(r"(.*?) said: (.*)", re.DOTALL)
OM_SENDER = re.compile(r'^<sender-context kind="([a-z]+)"(?: member-id="([^"<>\n]*)")?/>$', re.MULTILINE)
OM_MESSAGE = re.compile(r'^<message-context conversation-id="[^"<>\n]*" source-message-id="([^"<>\n]*)"/>$', re.MULTILINE)


def endpoint_keys(endpoint: object) -> dict:
    """The `key:value` parts after the chat id of a C4 endpoint (`oc_x|type:p2p|msg:om_y` -> {type: p2p, msg: om_y})."""
    out = {}
    for part in str(endpoint or "").split("|")[1:]:
        k, sep, v = part.partition(":")
        if sep and k and k not in out:
            out[k.strip()] = v.strip()
    return out


def _own_words(out: dict, channel: str) -> dict:
    """A person's message, unless what they sent is a forwarded conversation (agent-flow/engine#49): both bridges put a
    merged forward in `<current-message>` under the name of who forwarded it, as `[Forwarded conversation]` and a
    `<name>: <text>` line per message (Lark also writes `[merge_forward message, ...]` when it cannot fetch one). Those
    are others' words, a bot's or an agent's among them: kind `forwarded`, refused; no code or verdict is read from them."""
    if out["said"].lstrip().startswith(FORWARD_HEADS):
        return {**out, "kind": FORWARDED, "why": f"{channel}: a forwarded conversation is others' messages passed on, not "
                "the person's own words: the person writes the reply themselves"}
    return {**out, "kind": HUMAN}


def sender(row: Mapping, own: Mapping[str, frozenset | None]) -> dict:
    """Who sent the log's `row` (agent-flow/engine#49; what each channel tells is in the module's doc): {kind (human,
    forwarded, agent, system, self, unknown), id (the platform's id of the sender, or None), name, message (the platform's
    message id, or None), said (the sender's own words: the text after `said:` inside `<current-message>`, else the whole
    content; as the bridge rendered it into the log, its escaping included), why (for a kind that is not human: why
    not)}. `own` is Host.own_ids()."""
    content, channel = str(row.get("content") or ""), str(row.get("channel") or "")
    keys = endpoint_keys(row.get("endpoint_id"))
    current = CURRENT.findall(content)
    said = SAID.fullmatch(current[0].strip()) if len(current) == 1 else None
    out = {"kind": UNKNOWN, "id": None, "name": None, "message": keys.get("msg"),
           "said": said.group(2) if said else (current[0] if len(current) == 1 else content), "why": None}
    if row.get("direction") != "in":
        return {**out, "kind": SELF, "why": "a message this host sent"}
    if said is None:
        return {**out, "why": f"{channel}: the message is not one `<current-message>` with `<name> said:`"}
    if channel == "lark":
        if keys.get("type") == "p2p" and content.startswith("[Lark DM]"):
            return _own_words({**out, "name": said.group(1)}, channel)
        return {**out, "why": "lark: a group message does not say whether a person or a bot sent it; only a p2p chat "
                "(one person and this app) does"}
    if channel == "openmax":
        head = content.split("<current-message>", 1)[0]
        kinds = OM_SENDER.findall(head)
        msg = OM_MESSAGE.findall(head)
        out["message"] = msg[0] if len(msg) == 1 else out["message"]
        if len(kinds) != 1:
            return {**out, "why": "openmax: no sender kind on the message (the bridge writes it in a DM only)"}
        kind, member = kinds[0]
        out.update(id=member or None, name=said.group(1))
        mine = own.get("openmax")
        if member and mine is not None and member in mine:
            return {**out, "kind": SELF, "why": "openmax: sent as this agent's own member"}
        if kind != HUMAN:
            return {**out, "kind": kind if kind in (AGENT, SYSTEM) else UNKNOWN, "why": f"openmax: sent by a {kind} member"}
        # The bridge writes `<name> (<member id>) said: `, or `<member id> said: ` when the name is the id: split there,
        # not at the first ` said: ` (a display name may hold one); a line that does not name the bridge's member: refused.
        body = current[0].strip()
        named = re.fullmatch(rf"(.*?) \({re.escape(member)}\) said: (.*)", body, re.DOTALL) if member else None
        if named:
            out.update(name=named.group(1), said=named.group(2))
        elif member and body.startswith(f"{member} said: "):
            out.update(name=member, said=body[len(f"{member} said: "):])
        else:
            return {**out, "why": "openmax: the sender's member id is missing or does not match the sender line"}
        if mine is None:
            return {**out, "why": "openmax: this agent's own member ids cannot be read, so its own messages cannot be "
                    "told apart"}
        return _own_words(out, channel)
    return {**out, "why": f"{channel or 'no channel'}: this host layer cannot tell who sent a message on it"}


def chat_kind(row: Mapping, own: Mapping[str, frozenset | None] | None = None) -> str | None:
    """Whether the log's `row` came from a private chat (one person and this agent), a group, or a DM with an agent, as
    the bridge wrote it (agent-flow/engine#49; doctor reads it for a mapped recipient): lark, the endpoint's `type:p2p` or
    `type:group`; openmax, past the activity marker `[OM-RUN r_...] ` the bridge may put first, `[OPENMAX GROUP` at the
    start (a group), else the `<sender-context>` kind (the bridge writes it only in a DM): `human` a private chat, `agent`
    a DM with an agent (its every message is refused, not_human). None when the row does not say (a `system` event, or
    this agent's own member, `own` being Host.own_ids())."""
    channel, content = str(row.get("channel") or ""), str(row.get("content") or "")
    if channel == "lark":
        return {"p2p": PRIVATE, "group": GROUP}.get(endpoint_keys(row.get("endpoint_id")).get("type"))
    if channel == "openmax":
        content = OM_RUN.sub("", content, count=1)
        if content.startswith("[OPENMAX GROUP"):
            return GROUP
        mine = (own or {}).get("openmax") or frozenset()
        kinds = {k for k, m in OM_SENDER.findall(content.split("<current-message>", 1)[0]) if m not in mine}
        if HUMAN in kinds:
            return PRIVATE
        if AGENT in kinds:
            return AGENT_DM
    return None


def _first_json(out: str) -> object:
    """The JSON object a command printed, past any log lines before it: the rest of the output from the first line that
    starts with `{` and reads as JSON to the end."""
    lines = out.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("{"):
            try:
                return json.loads("\n".join(lines[i:]))
            except ValueError:
                continue
    raise ValueError("no JSON document in the output")


def sent_card(out: str) -> str | None:
    """The platform's message id of a card the bridge sent (agent-flow/engine#62): the `message_id` of the JSON line the
    OpenMax bridge's send.js prints (`{ok, card, message_id, ...}`); None when no such line."""
    for line in out.splitlines():
        try:
            doc = json.loads(line)
        except ValueError:
            continue
        if isinstance(doc, dict) and doc.get("card") and doc.get("message_id") not in (None, ""):
            return str(doc["message_id"])
    return None


def om_card(doc: object) -> dict:
    """OpenMax's card message (comm.get_message's `{message, content}`) as the generic answer record (module doc, cards).
    ValueError when it is not a card message of that shape."""
    msg = doc.get("message") if isinstance(doc, dict) else None
    if not isinstance(msg, dict) or str(msg.get("type") or "").upper() != "CARD" or not isinstance(msg.get("card_body"), dict):
        raise ValueError("not a card message")
    body = msg["card_body"]
    fields = []
    for f in body.get("fields") or []:
        if isinstance(f, dict):
            fields.append({"key": f.get("key"), "options": [{"id": o.get("id"), "label": o.get("label")}
                                                            for o in f.get("options") or [] if isinstance(o, dict)],
                           "other": bool(f.get("allow_other"))})
    state, answer = msg.get("card_state"), None
    if isinstance(state, dict) and state.get("actor_id"):
        picked, texts = {}, {}
        for k, v in (state.get("form_answers") or {}).items():
            ids = v.get("selected_option_ids") if isinstance(v, dict) else None
            picked[str(k)] = [str(x) for x in ids] if isinstance(ids, list) else []
            if isinstance(v, dict) and isinstance(v.get("text"), str) and v["text"].strip():   # a text question's (#123)
                texts[str(k)] = v["text"]
        answer = {"status": state.get("status"), "actor": str(state["actor_id"]), "at": state.get("result_at"),
                  "picked": picked, "texts": texts}
    return {"conversation": msg.get("conversation_id"), "message": str(msg.get("id") or ""),
            "sender": msg.get("sender_id"), "created": msg.get("created_at"), "expired": msg.get("card_expired") is True,
            "superseded": msg.get("card_superseded") is True, "title": body.get("title"), "fields": fields,
            "answer": answer}


@dataclasses.dataclass(frozen=True)
class Host:
    home: Path
    scheduler_cmd: tuple[str, ...]
    send_cmd: tuple[str, ...]
    exchange: Path
    inbox_cmd: tuple[str, ...] = ()               # none: this host cannot say where a reply came from (refused, #32)
    card_cmd: tuple[str, ...] = ()                # none: this host cannot read a card's answer back (#62)

    @property
    def hub(self) -> Path:
        """The hub root a pack is given (#23): the exchange folder is its `exchange/`; the engine reads no layout in it."""
        return self.exchange.parent

    @classmethod
    def here(cls, home: str | Path | None = None) -> "Host":
        h = Path(home or os.environ.get("ZYLOS_DIR") or Path.home() / "zylos")
        skills = h / ".claude" / "skills"
        return cls(home=h, scheduler_cmd=("node", str(skills / "scheduler" / "scripts" / "cli.js")),
                   send_cmd=("node", str(skills / "comm-bridge" / "scripts" / "c4-send.js")), exchange=h / "exchange",
                   inbox_cmd=("node", str(skills / "comm-bridge" / "scripts" / "c4-db.js")),
                   card_cmd=("node", str(skills / "openmax" / "src" / "cli" / "comm.js")))

    def data_dir(self, install_name: str) -> Path:
        return self.home / "components" / install_name

    def bin_path(self, name: str) -> Path:
        return self.home / "bin" / name

    def scheduler(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([*self.scheduler_cmd, *args], capture_output=True, text=True, timeout=60)

    def scheduled(self) -> list[dict]:
        """The scheduler's tasks (`list --json`)."""
        p = self.scheduler("list", "--json")
        if p.returncode != 0:
            # the zylos scheduler says why on stdout (`{"ok": false, "error": ...}`), stderr empty (!168 R1 P3-1)
            raise RuntimeError(f"the scheduler's list exited {p.returncode}: {(p.stderr or p.stdout).strip()[-300:]}")
        return json.loads(p.stdout or "[]")

    def queue(self, name: str, prompt: str, miss: int) -> tuple[str | None, str]:
        """A one-time scheduler task: (its id, what the scheduler said); the id None when no task was made."""
        p = self.scheduler("add", prompt, "--in", "1s", "--name", name, "--miss-threshold", str(miss))
        said = f"{p.stdout or ''}\n{p.stderr or ''}".strip()
        made = _MADE.search(p.stdout or "") if p.returncode == 0 else None
        return (made.group(1) if made else None), said[-300:]

    def send(self, channel: str, endpoint: str, text: str) -> subprocess.CompletedProcess:
        return subprocess.run([*self.send_cmd, channel, endpoint], input=text, capture_output=True, text=True, timeout=60)

    def env_lines(self) -> list[str]:
        """The lines of `<home>/.env`, as zylos's node reads it (`utf8`): a byte that is not UTF-8 (a GBK comment) becomes
        U+FFFD and loses its own line only (engine!189 R1 P3-1); a BOM is dropped, as JavaScript's whitespace class skips
        it (dotenv, the OpenMax plugin's local-time.js); a file that cannot be read has none."""
        try:
            return (self.home / ".env").read_text(encoding="utf-8", errors="replace").lstrip("\ufeff").splitlines()
        except OSError:
            return []

    def env_names(self) -> set[str]:
        """The names `<home>/.env` assigns (agent-flow/engine#132, plan B): only for doctor's hint that the engine hands no
        pack a value from that file. The whole file is read; only the names are kept, no value."""
        return {got.group(1) for got in map(_NAME.match, self.env_lines()) if got}

    def zone(self) -> tzinfo:
        """The agent's configured time zone (agent-flow/engine#131): the last non-empty `TZ=` of `<home>/.env`, else the
        process's `TZ`, else UTC; a name that is no zone is UTC (a card's time then says +00:00, never a guessed zone)."""
        name = ""
        for line in self.env_lines():
            got = _TZ.match(line)
            value = got.group(1).split("#")[0].strip().strip("'\"").strip() if got else ""
            name = value or name
        name = name or os.environ.get("TZ", "").strip()
        try:
            return ZoneInfo(name) if name else timezone.utc
        except (ValueError, KeyError, OSError):
            return timezone.utc

    def own_ids(self) -> dict[str, frozenset | None]:
        """This agent's own sender ids per channel that `sender` checks (agent-flow/engine#49): openmax, the
        `orgs.*.self.member_id` of `<home>/components/openmax/config.json`; None when it cannot be read (an openmax
        message is then `unknown`)."""
        try:
            doc = json.loads((self.home / "components" / "openmax" / "config.json").read_text(encoding="utf-8"))
            ids = frozenset(str(o["self"]["member_id"]) for o in doc["orgs"].values()
                            if isinstance(o, dict) and isinstance(o.get("self"), dict) and o["self"].get("member_id"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {"openmax": None}
        return {"openmax": ids or None}
    def owner_elsewhere(self, p: subprocess.CompletedProcess) -> str | None:
        """The session group c4-send names when it refused `send` because another thread owns the address, else None
        (a sent message, another failure, or a refusal that names no group)."""
        if p.returncode == 0:
            return None
        said = f"{p.stderr or ''}\n{p.stdout or ''}"
        m = _OWNER.search(said) if ELSEWHERE in said else None
        return m.group(1) if m else None

    def hand(self, group: str, text: str) -> subprocess.CompletedProcess:
        """Ask the thread of `group` to deliver: `c4-send.js internal <group>`, the request on stdin."""
        return subprocess.run([*self.send_cmd, "internal", group], input=text, capture_output=True, text=True, timeout=60)

    def inbox(self, limit: int) -> list[dict]:
        """The last `limit` messages the host's message log holds (`<inbox_cmd> recent <limit>`), each with INBOX_KEYS.
        RuntimeError when there is no log, it cannot be run, or what it says is not that shape: the caller refuses."""
        if not self.inbox_cmd:
            raise RuntimeError("this host has no message log to read")
        try:
            p = subprocess.run([*self.inbox_cmd, "recent", str(limit)], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(f"the message log cannot be read: {type(e).__name__}: {e}") from None
        if p.returncode != 0:
            raise RuntimeError(f"the message log's recent exited {p.returncode}: {(p.stderr or p.stdout).strip()[-300:]}")
        try:
            rows = json.loads(p.stdout)
        except ValueError as e:
            raise RuntimeError(f"the message log's recent is not JSON: {e}") from None
        if not isinstance(rows, list) or not all(isinstance(r, dict) and all(k in r for k in INBOX_KEYS) for r in rows):
            raise RuntimeError(f"the message log's recent is not a list of messages with {', '.join(INBOX_KEYS)}")
        return rows

    def reads_cards(self) -> bool:
        """Whether this host has a command to read a card's answer back (its script, when it names one, is there)."""
        return bool(self.card_cmd) and all(Path(x).exists() for x in self.card_cmd[1:] if Path(x).is_absolute())

    def card_orgs(self) -> list[tuple[str, str | None]] | None:
        """The OpenMax orgs a card is read through (agent-flow/engine#62, !118 R1 P1): [(org_id, this agent's member id
        there or None)] of `<home>/components/openmax/config.json`'s orgs the plugin counts as enabled (an `org_id`,
        `enabled` not false), in the file's order; None when that file cannot be read."""
        try:
            doc = json.loads((self.home / "components" / "openmax" / "config.json").read_text(encoding="utf-8"))
            orgs = doc["orgs"].values()
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None
        out = []
        for o in orgs:
            if isinstance(o, dict) and o.get("org_id") and o.get("enabled") is not False:
                me = o.get("self", {}).get("member_id") if isinstance(o.get("self"), dict) else None
                out.append((str(o["org_id"]), str(me) if me else None))
        return out

    def answer_record(self, channel: str, chat: str, message: str) -> dict:
        """The platform's record of the card `message` in `chat` (agent-flow/engine#62; the module's doc, cards): who sent
        it, when, its title and options, and who answered it with what, as the platform keeps it; `org` the org it was
        read through and `self` this agent's member id there. Read with each enabled org (card_orgs) in turn, the first
        that returns a card taken (with none listed, once without an org: the plugin's own default). RuntimeError when the
        channel keeps none, the command cannot be run, or no org returns a card: the caller refuses."""
        if channel not in CARD_CHANNELS:
            raise RuntimeError(f"{channel or 'no channel'} keeps no record of who answered a card")
        if not self.card_cmd:
            raise RuntimeError("this host cannot read a card's answer back")
        said = []
        for org, me in self.card_orgs() or [(None, None)]:
            arg = json.dumps({"conversationId": chat, "messageId": message, **({"org": org} if org else {})})
            try:
                p = subprocess.run([*self.card_cmd, "comm.get_message", arg], capture_output=True, text=True, timeout=60,
                                   env={**os.environ, "COCO_RPC_LOG": "0"})
            except (OSError, subprocess.TimeoutExpired) as e:
                raise RuntimeError(f"the card cannot be read: {type(e).__name__}: {e}") from None
            where = f"org {org}: " if org else ""
            if p.returncode != 0:
                said.append(f"{where}reading the card exited {p.returncode}: {(p.stderr or p.stdout).strip()[-200:]}")
                continue
            try:
                return {**om_card(_first_json(p.stdout)), "org": org, "self": me}
            except ValueError as e:
                said.append(f"{where}what reading the card printed is not a card: {e}")
        raise RuntimeError("; ".join(said)[-600:])
