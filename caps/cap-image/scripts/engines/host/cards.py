"""A stopped run decided on a confirmation card, read back from the platform's record of who clicked (agent-flow/engine#62).

A run stopped for a person (a `settle` ask) is told to a recipient whose channel records who clicked a card and who names
the members that may decide (install.card_ready: `recipients set WORD openmax CHAT --members ID,ID`) as a card, not text:
its title holds the ask's code, one single-choice question VERDICT (no "other") with the options `done`, `failed`,
`retry`, asked of those members. What was sent is kept in the install's data folder (CARDS, 0600): the ask (code, run,
step, since), the word, channel, chat, the platform's message id of the card and its option labels.

`settle CODE` on such an ask reads each card back from the platform (Host.answer_record) and takes a click only when all
of this holds, else it is refused and the run stays stopped (fail closed, nothing falls back to the chat's text):

  * the record reads (the command runs, it is a card);
  * the card is this agent's (its sender is one of Host.own_ids()), in the chat the word is mapped to now, sent no earlier
    than the ask opened, its title holds `#<code>`, its one question is VERDICT with the options VERDICTS in that order, no "other";
  * it has not expired and was not superseded;
  * someone answered it (`status` succeeded), that member is one the word names (not this agent), and exactly one option
    is picked; the verdict is that option's label.

An ask that has a card-ready recipient among those it is told to, or a card sent for it, is decided on the card only: a
`#<code> done` in a chat is not read for it, whoever wrote it (the refusals are the card's), and a word it is told to as
text is told so (role.notify: render's `via: "card_elsewhere"`). Any other ask is settled from the message log as before
(role.heard, agent-flow/engine#49).

The trust boundary: the click is the platform's record, which nothing on this host writes; but it is read on this host,
by its code (this module, the OpenMax plugin's command, the token it holds), and the mapping that names the members and
the cards kept are files of the same OS user. An agent that rewrites the host's programs or the mapping is not stopped
here (the platform's signed approval, docs/design/server-mcp.md Q20, is what would; shelved). What this stops is a
verdict taken from chat text or from rows written into the message log, and a click by anyone but the members named.

    card(m, notice, to, text) -> dict              the bridge's `[CARD]` JSON for a stopped run's notice
    sent(folder, notice, word, to, message, now)   keep what was sent
    live(folder, ask, word, to) -> bool            a card for the ask to the word's chat now, not expired: else the next
                                                   verb sends one (role.notify; !118 R1 P2)
    who(m, host, folder, ask, by, may, given) -> got   the click taken for the ask, or Refused

A card is sent again, at the next verb, when the word has none that may still be clicked for the ask: none sent (the
word was told as text before its members were named), the word mapped to another chat since, or the platform said the
card expired or was superseded (`who` marks it so). cards.json is read and written under a lock (CARDS + ".lock"): two
verbs at once do not lose a card's record.
"""

from __future__ import annotations

import fcntl
import json
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Mapping

from engines.flow import store
from engines.flow.refusal import Refused

from . import install
from .manifest import Manifest
from .zylos import Host

CARDS = "cards.json"                    # the cards sent, in the install's data folder
KIND = "agent-flow.settle"              # the card's kind: what the question is for (the bridge records it with the card)
VERDICT = "verdict"                     # the card's one question
VERDICTS = ("done", "failed", "retry")  # its options, in this order; a label is the verdict word
KEEP = 200                              # cards kept: the newest


# What the OpenMax plugin refuses in a card's plain `text` as Markdown (src/lib/card-text-markdown.js: bold, an https link,
# a heading, a fence, a table's delimiter row): each is broken by a zero-width space, so the words read the same and the
# card is sent (a pack's render, a step's documentation or a stop's reason may hold them; !118 R1 P3). Every `*` followed
# by a `*` is broken, not each pair: a run of 5 (a masked password) broken pair by pair keeps a `**` (!118 R2 P3-A).
ZW = "\u200b"
_MARKS = ((re.compile(r"\*(?=\*)"), "*" + ZW), (re.compile(r"\]\(https://"), "]" + ZW + "(https://"),
          (re.compile(r"^( {0,3})(#)", re.MULTILINE), r"\1" + ZW + r"\2"),
          (re.compile(r"^( {0,3})(`{3})", re.MULTILINE), r"\1" + ZW + r"\2"),
          (re.compile(r"^(?=[^\n]*\|)([ \t]*)(\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*)$", re.MULTILINE),
           r"\1" + ZW + r"\2"))


def plain(text: str) -> str:
    """`text` with the marks the plugin would refuse as Markdown in a card's `text` broken (ZW)."""
    for pattern, to in _MARKS:
        text = pattern.sub(to, text)
    return text


def card(m: Manifest, notice: Mapping, to: Mapping, text: str) -> dict:
    """The card for a stopped run's notice: `text` is the notice's words (plain: no Markdown the plugin refuses); asked of
    the members `to` names (and only they may answer it, `answerers`: the bridge drops that in a direct chat, where there is
    one person)."""
    members = list(to["members"])
    return {"kind": KIND, "askedOf": members, "answerers": members,
            "title": f"[{m.install_name}] #{notice['code']}", "text": plain(text),
            "fields": [{"key": VERDICT, "label": f"#{notice['code']}", "allow_other": False,
                        "options": [{"label": v} for v in VERDICTS]}]}


def _read(folder: Path) -> list[dict]:
    try:
        doc = json.loads((folder / CARDS).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return []
    return [x for x in doc if isinstance(x, dict)] if isinstance(doc, list) else []


@contextmanager
def _locked(folder: Path):
    """cards.json's read and write, one verb at a time (a blocking flock on CARDS.lock beside it; !118 R1 P3)."""
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / (CARDS + ".lock"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def sent(folder: Path, notice: Mapping, word: str, to: Mapping, message: str, now: str) -> None:
    with _locked(folder):
        rows = _read(folder)
        rows.append({**{k: notice[k] for k in ("code", "flow", "obj", "day", "step", "since")}, "word": word,
                     "channel": to["channel"], "chat": _chat(to.get("endpoint")), "message": message,
                     "labels": list(VERDICTS), "at": now})
        install._write_private(folder / CARDS, rows[-KEEP:])


def _dead(folder: Path, message: str, why: str) -> None:
    """Mark the card `message` as one that cannot be clicked any more (`why`): the next verb sends a new one."""
    with _locked(folder):
        rows = _read(folder)
        for r in rows:
            if r.get("message") == message:
                r["dead"] = why
        install._write_private(folder / CARDS, rows)


def live(folder: Path, ask: Mapping, word: str, to: Mapping | None) -> bool:
    """Whether the word has a card for this wait of the ask in the chat it is mapped to now that may still be clicked."""
    return any(r.get("word") == word and r.get("channel") == (to or {}).get("channel")
               and r.get("chat") == _chat((to or {}).get("endpoint")) and not r.get("dead") for r in _for(folder, ask))


def _failed(folder: Path, ask: Mapping) -> dict[str, str]:
    """{word: why} of this wait's notices whose last try failed (flow_notices), e.g. a card the bridge would not send."""
    path = folder / store.FILE
    if not path.is_file():
        return {}
    con = store.connect(path, read_only=True)
    try:
        if not store.has_table(con, "flow_notices"):
            return {}
        return {r[0]: r[1] or "not sent" for r in con.execute(
            "SELECT recipient, why FROM flow_notices WHERE flow=? AND obj=? AND day=? AND node=? AND since=? "
            "AND state='failed'", (ask["flow"], ask["obj"], ask["day"], ask["step"], ask["since"]))}
    finally:
        con.close()


def _chat(endpoint: object) -> str:
    """The chat of an endpoint (`conv|msg:x` -> `conv`)."""
    return str(endpoint or "").split("|", 1)[0].strip()


def _time(stamp: object) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _check(rec: Mapping, got: Mapping, ask: Mapping, to: Mapping | None, own: frozenset | None) -> tuple[str, str] | dict:
    """(why, text) when the card's record does not carry a verdict for the ask; else {verdict, actor, at, option}."""
    since = _time(ask["since"])
    created = _time(got.get("created"))
    if not install.card_ready(to) or _chat(to.get("endpoint")) != rec["chat"] or to.get("channel") != rec["channel"]:
        return "card_mismatch", "the word is not mapped to the chat the card went to, with members named, any more"
    me = got.get("self")                    # this agent's member id in the org the card was read through (R1 P1)
    if own is None or got.get("sender") not in own or (me is not None and got.get("sender") != me):
        return "card_mismatch", "the card was not sent by this agent (or its own member ids cannot be read)"
    if str(got.get("conversation") or "") != rec["chat"] or str(got.get("message") or "") != rec["message"]:
        return "card_mismatch", "the platform's card is in another chat or has another id"
    if since is None or created is None or created < since - timedelta(seconds=1):
        return "card_mismatch", "the card was sent before the ask opened"
    if f"#{ask['code']}" not in str(got.get("title") or ""):
        return "card_mismatch", "the card's title does not hold the ask's code"
    fields = got.get("fields") or []
    if (len(fields) != 1 or fields[0].get("key") != VERDICT or fields[0].get("other")
            or [o.get("label") for o in fields[0].get("options") or []] != list(VERDICTS)):
        return "card_mismatch", "the card's question is not the verdict with the options sent"
    if got.get("expired") or got.get("superseded"):
        return "card_expired", "the card expired or was superseded before it was answered"
    answer = got.get("answer")
    if not answer:
        return "card_unanswered", "nobody has answered the card yet"
    if answer.get("status") != "succeeded":
        return "card_unanswered", f"the card's answer did not go through ({answer.get('status')})"
    actor = answer.get("actor")
    if actor in own or actor not in (to.get("members") or ()):
        return "not_member", "the card was answered by someone who is not one of the members who decide"
    picked = (answer.get("picked") or {}).get(VERDICT) or []
    options = {o.get("id"): o.get("label") for o in fields[0]["options"]}
    if len(picked) != 1 or options.get(picked[0]) not in VERDICTS:
        return "card_unanswered", "the card's answer picks no single verdict"
    return {"verdict": options[picked[0]], "actor": actor, "at": answer.get("at"), "option": picked[0]}


def _for(folder: Path, ask: Mapping) -> list[dict]:
    """The cards kept for this ask (this wait of it: the same code, run, step and since)."""
    return [r for r in _read(folder) if r.get("code") == ask["code"] and r.get("since") == ask["since"]
            and all(r.get(k) == ask[k] for k in ("flow", "obj", "day", "step"))]


def decided_on_card(m: Manifest, host: Host, folder: Path, ask: Mapping, words) -> bool:
    """Whether a stopped run is decided on a card only: one of the words it is told to is card-ready, or a card was sent
    for it (taking the members off the mapping afterwards does not send it back to the chat's text)."""
    mapped = install.recipients(m, host)
    return any(install.card_ready(mapped.get(w)) for w in words) or bool(_for(folder, ask))


def who(m: Manifest, host: Host, folder: Path, ask: Mapping, by: str | None, may: Callable[[str], bool],
        given: str | None) -> dict:
    """The click taken for a stopped run (the module's doc): {word, message, channel, chat, at, sender, verdict, via,
    option}, the latest of the cards' answers that hold. Refused flow_answer_not_heard (no card sent, or none carries a
    click that holds: `why` the cards' reasons), flow_settle_not_authorized (only words that may not, or not `by`),
    flow_settle_verdict_not_heard (two cards with different verdicts, or not `given`)."""
    recs = _for(folder, ask)
    if not recs:
        failed = _failed(folder, ask)
        raise Refused("flow_answer_not_heard", f"#{ask['code']} is decided on a card, and none has been sent for it yet"
                      + ("; the last try failed: " + "; ".join(f"{w}: {y}" for w, y in sorted(failed.items()))
                         if failed else "") + ". The next verb (wake) sends it again; the person picks on the card",
                      {"code": ask["code"], "why": "no_card", **({"failed": failed} if failed else {})})
    mapped = install.recipients(m, host)
    own = host.own_ids().get("openmax")
    found, cards = [], []
    for rec in recs:
        try:
            got = host.answer_record(rec["channel"], rec["chat"], rec["message"])
        except RuntimeError as e:
            cards.append({"word": rec["word"], "message": rec["message"], "why": "card_unreadable", "text": str(e)[-300:]})
            continue
        out = _check(rec, got, ask, mapped.get(rec["word"]), own)
        if isinstance(out, tuple) and out[0] == "card_expired":      # a new card is sent at the next verb (R1 P2)
            _dead(folder, rec["message"], out[1])
            out = (out[0], out[1] + "; a new card is sent at the next verb (wake)")
        if isinstance(out, tuple):
            cards.append({"word": rec["word"], "message": rec["message"], "why": out[0], "text": out[1]})
            continue
        found.append({"word": rec["word"], "message": rec["message"], "channel": rec["channel"], "chat": rec["chat"],
                      "at": out["at"], "verdict": out["verdict"], "option": out["option"], "via": "card",
                      "sender": {"id": out["actor"], "name": None, "message": rec["message"]}})
    if not found:
        whys = sorted({c["why"] for c in cards})
        raise Refused("flow_answer_not_heard", f"no card for #{ask['code']} carries a verdict that holds ("
                      + "; ".join(sorted({c['text'] for c in cards})) + "): the run stays stopped until one of the members "
                      "picks on the card", {"code": ask["code"], "why": whys[0] if len(whys) == 1 else "cards",
                                           "cards": cards})
    ok = [f for f in found if may(f["word"]) and (by is None or f["word"] == by)]
    if not ok:
        words = sorted({f["word"] for f in found})
        raise Refused("flow_settle_not_authorized", f"#{ask['code']} was decided on the card of {', '.join(words)}"
                      + (f", not {by}" if by is not None and by not in words else "") + f": not who may settle {ask['step']}",
                      {"by": by, "heard": words, "step": ask["step"]})
    verdicts = {f["verdict"] for f in ok}
    if len(verdicts) != 1 or (given is not None and given not in verdicts):
        why = "several" if len(verdicts) > 1 else "other"
        raise Refused("flow_settle_verdict_not_heard", f"the card for #{ask['code']} says {' and '.join(sorted(verdicts))}"
                      + (f", not {given}" if given is not None and len(verdicts) == 1 else "") + ": the verdict is the one "
                      "picked on the card", {"code": ask["code"], "why": why, "heard": sorted(verdicts), "given": given,
                                             "message": ok[-1]["message"]})
    return max(ok, key=lambda f: str(f["at"] or ""))
