"""A stopped run decided, or an answer given, on a confirmation card, read back from the platform's record of who clicked
(agent-flow/engine#62, #123).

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

    card(m, notice, to, text, zone=UTC) -> dict    the bridge's `[CARD]` JSON for a stopped run's notice
    question(shape) -> q | None                    the card question an answer's declared shape makes (#123, below)
    ask_card(m, notice, to, text, q, zone=UTC) -> dict   the `[CARD]` JSON for an answer's notice
    summary(m, notice, zone=UTC) -> str            a card's `summary`: `<install_name> · MM-DD HH:MM (+hh:mm)`, the time
                                                   the ask opened in `zone` (Host.zone, the agent's), one line (#131)
    title(m, notice) -> str ; body(text) -> str    a card's title and text; title, summary and text are cut to the
                                                   platform's caps (TITLE, SUMMARY, BODY), marked `…` (engine!185 R4 P2-1),
                                                   an approval's text never (role.approval_fits, role.card_words; R5)
    sent(folder, notice, word, to, message, now, q=None)   keep what was sent
    live(folder, ask, word, to) -> bool            a card for the ask to the word's chat now, not expired: else the next
                                                   verb sends one (role.notify; !118 R1 P2)
    who(m, host, folder, ask, by, may, given) -> got   the click taken for the ask, or Refused
    answered(m, host, folder, ask, by, may) -> got     the click taken for an answer's card, with the answer's data

An answer (agent-flow/engine#123): an `answer` ask (a waiting task, an approval card, the card asked again at its write)
whose declared shape (asks.answer_of) makes a single-choice question (`question`: one required `enum` of 2 to 10 texts, 2
to 5 with the text property, at most one optional `type: string` beside it, labels within the platform's caps, each
option fitting the whole shape alone or with a line typed) is told to a
card-ready word as a card of kind ANSWER_KIND: a question CHOICE with those options (no "other") and, with the text
property, a text question REASON. Its click is read back as a stop's
is, every check above the same (the question CHOICE with the options sent, REASON when it was sent); the answer is
{the enum property: the option's label, the text property: what was typed, when anything was}, which the host's `answer`
then checks as any (the shape, the pack's check). A card whose answer was not taken (the check said no: then every card
of the ask whose click makes that same answer, not only the latest, engine!181 R1 P3-1, and every other card of the ask
whose click the check refuses too, R2 P3-A2; submitted with no option picked) or that expired is marked `dead`: it is
not read again and the next verb sends a new one. Two cards agree when
they pick the same option (the line typed under it is not compared; the latest click's is taken). A shape no card
is made of stays on the message log's text (role.notify tells a card-ready word the reply needs the code).

A card is sent again, at the next verb, when the word has none that may still be clicked for the ask: none sent (the
word was told as text before its members were named), the word mapped to another chat since, or the platform said the
card expired or was superseded (`who` marks it so). cards.json is read and written under a lock (CARDS + ".lock"): two
verbs at once do not lose a card's record.
"""

from __future__ import annotations

import fcntl
import json
import re
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Callable, Iterable, Mapping

from engines.flow import facts, store
from engines.flow.refusal import Refused

from . import install
from .manifest import Manifest
from .zylos import Host

CARDS = "cards.json"                    # the cards sent, in the install's data folder
KIND = "agent-flow.settle"              # the card's kind: what the question is for (the bridge records it with the card)
VERDICT = "verdict"                     # the card's one question
VERDICTS = ("done", "failed", "retry")  # its options, in this order; a label is the verdict word
KEEP = 200                              # cards kept: the newest
ANSWER_KIND = "agent-flow.answer"       # an answer's card (agent-flow/engine#123)
CHOICE = "choice"                       # its single-choice question
REASON = "reason"                       # its optional line of text
# The platform's caps on a form card (cws-comm internal/domain card_form.go, card_form_text.go, card.go, card_blocks.go):
# a card over one is refused, never sent, and its ask stays due (engine!185 R4 P2-1). Counted in characters (code points).
OPTIONS = (2, 10)                       # how many options a choice takes when it is the card's one question
OPTIONS_BESIDE = 5                      # at most, once the card has another question (the reason line)
QUESTION = 80                           # a question's label, at most
LABEL = 64                              # an option's label, at most
TEXT = 500                              # a one-line text question's max_length, at most
TITLE, SUMMARY, BODY = 200, 1000, 2000  # the card's title, summary, and its text (one text block), at most
# A text question whose label names one of these is refused as asking for a secret (card_form_text.go
# cardFormSecretWords: an ASCII word whole, the others anywhere, case ignored).
SECRETS = ("密码", "口令", "密钥", "秘钥", "私钥", "验证码", "动态码", "password", "passcode", "passwd", "secret", "token",
           "api key", "apikey", "api_key", "private key", "otp")
SAMPLE = "x"                            # the line `question` types under an option to see the shape takes one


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


def summary(m: Manifest, notice: Mapping, zone: tzinfo = timezone.utc) -> str:
    """A card's `summary`, which the platform requires on a form card (422 without it, agent-flow/engine#131): one line,
    where it came from and when, `<install_name> · MM-DD HH:MM (+hh:mm)`, the time the ask opened (`since`; a time with no
    zone is UTC, as the log's) in `zone`, its offset written out; the install's name alone when `since` is not a time.
    At most SUMMARY characters: a longer install name is cut, marked `…` (R4 P2-1)."""
    t = _time(notice.get("since"))
    if t is None:
        return _cut(m.install_name, SUMMARY)
    t = t.astimezone(zone)
    off = t.strftime("%z")
    when = f" · {t.strftime('%m-%d %H:%M')} ({off[:3]}:{off[3:]})"
    return _cut(m.install_name, SUMMARY - len(when)) + when


def title(m: Manifest, notice: Mapping) -> str:
    """A card's title, `[<install_name>] #<code>`, at most TITLE characters: a longer install name is cut, marked `…`;
    the code is kept whole (`who` reads it back from the title)."""
    code = f"] #{notice['code']}"
    return "[" + _cut(m.install_name, TITLE - 1 - len(code)) + code


def body(text: str) -> str:
    """A card's text: `text` plain (`plain`), at most BODY characters, cut and marked `…` past that (R4 P2-1). Cut after
    `plain`, so the zero-width spaces count and no mark it broke is put back together."""
    return _cut(plain(text), BODY)


def _cut(text: str, most: int) -> str:
    """`text`, or its first `most` - 1 characters and `…` when it is longer than `most`, which is at least 1: TITLE and
    SUMMARY less what the engine writes beside the name (10 and 23 characters), and role.card_words' room, which
    role.approval_fits keeps at 1 or more."""
    return text if len(text) <= most else text[:most - 1] + "…"


def _secret(label: str) -> bool:
    """Whether the platform would read a text question labelled `label` as asking for a secret (SECRETS)."""
    s = label.lower()
    return any(re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", s) if w.isascii() else w in s for w in SECRETS)


def card(m: Manifest, notice: Mapping, to: Mapping, text: str, zone: tzinfo = timezone.utc) -> dict:
    """The card for a stopped run's notice: `text` is the notice's words (`body`: no Markdown the plugin refuses, at most
    BODY characters); asked of the members `to` names (and only they may answer it, `answerers`: the bridge drops that
    in a direct chat, where there is one person); `summary` its source and time in `zone` (#131)."""
    members = list(to["members"])
    return {"kind": KIND, "askedOf": members, "answerers": members,
            "title": title(m, notice), "summary": summary(m, notice, zone), "text": body(text),
            "fields": [{"key": VERDICT, "label": f"#{notice['code']}", "allow_other": False,
                        "options": [{"label": v} for v in VERDICTS]}]}


def question(shape: Mapping | None) -> dict | None:
    """The card question an answer's shape (asks.answer_of) makes, or None when it makes none and the ask stays on text
    (agent-flow/engine#123): an object whose one required property is an `enum` of 2 to 10 distinct texts (each 1 to
    LABEL characters), and at most one other property, not required, of `type: string` (no enum), the optional line of
    text. {choice: the property, options, label, reason: the text property or None, reason_label, max_length}; a
    property's `title` (text, not blank) is its label on the card (else its name). Within the platform's caps on a form
    card (engine!185 R4 P2-1), else it stays on text: with the text property 2 to OPTIONS_BESIDE options (a second
    question), each label at most QUESTION characters, and the text question's label naming no secret (SECRETS). And
    only when each option can be given on the card in a
    way that fits the whole shape (facts.problems, as `answer` checks it): the option alone, or, with the text property,
    with a line typed under it (`_typed`). A shape where some option fits neither way (a required key with no property,
    an `enum` its `type` contradicts, a root `allOf` / `const` that rules an option out, ...) would refuse every click
    of it and send the card again for ever: it stays on text (engine!181 R1 P3-2). A shape that only needs the line (a
    root `allOf` / `if` requiring it, `minProperties: 2`, the line's `minLength` / `pattern`) is a card: a click without
    the line, or with one that does not fit, is refused and a new card sent, as for the pack's check (R2 P3-A1). A text
    property of `maxLength: 0` (no line may be typed) stays on text."""
    if not isinstance(shape, Mapping) or shape.get("type", "object") != "object":
        return None
    props, required = shape.get("properties"), shape.get("required") or []
    if not isinstance(props, Mapping) or not isinstance(required, list):
        return None
    picks = [k for k, v in props.items() if isinstance(v, Mapping) and "enum" in v]
    rest = [k for k in props if k not in picks]
    if len(picks) != 1 or picks[0] not in required or len(rest) > 1:
        return None
    options = props[picks[0]]["enum"]
    if (not isinstance(options, list) or not OPTIONS[0] <= len(options) <= OPTIONS[1]
            or not all(isinstance(o, str) and not _blank(o) and len(o) <= LABEL for o in options)
            or len({unicodedata.normalize("NFC", o.strip()) for o in options}) != len(options)):
        return None                                       # the platform reads two texts trimmed + NFC as one (R5)
    reason = rest[0] if rest else None
    if reason is not None:
        text = props[reason]
        if reason in required or not isinstance(text, Mapping) or text.get("type") != "string" or "enum" in text:
            return None
    limit = props[reason].get("maxLength") if reason is not None else None
    if reason is not None and limit == 0:                   # a line nobody may type: no text question (R2 P3-A1)
        return None
    label, reason_label = _label(props, picks[0]), _label(props, reason) if reason is not None else None
    if any(_blank(x) or len(x) > QUESTION for x in (label, reason_label) if x is not None):
        return None                                       # a card the platform or the plugin refuses (R4 P2-1, R5)
    if reason is not None and (len(options) > OPTIONS_BESIDE or _secret(reason_label)):
        return None
    if not all(_fits(shape, {picks[0]: o}) or (reason is not None and _typed(shape, picks[0], o, reason))
               for o in options):                         # each option can be given in some way (R1 P3-2, R2 P3-A1)
        return None
    return {"choice": picks[0], "options": list(options), "label": label, "reason": reason, "reason_label": reason_label,
            "max_length": min(limit, TEXT) if isinstance(limit, int) and limit > 0 else None}


def _label(props: Mapping, key: str) -> str:
    """A property's label on the card: its `title` when that is text that is not blank, else its name."""
    t = props[key].get("title")
    return t if isinstance(t, str) and not _blank(t) else key


def _blank(text: str) -> bool:
    """Whether `text` is blank once trimmed: the plugin's JavaScript trim takes U+FEFF too, which Python's strip does
    not, so it is taken here; Python's strip takes U+0085 (as the platform's Go TrimSpace does) and also \\x1c-\\x1f,
    which neither does: such a label stays on text, a card neither would refuse (the safe side)."""
    return not text.replace("\ufeff", " ").strip()


def _typed(shape: Mapping, choice: str, option: str, reason: str) -> bool:
    """Whether `option` with a line typed under it can fit the shape: a line of the reason's `minLength` (at least one
    character, at most TEXT) is tried, and what only another line would mend (shorter than, not in the form of a
    `pattern`, at the reason) is not held against it; anything else (an option a root `allOf` / `if` rules out, a
    `minProperties` above two, a line longer than the reason allows) is (engine!181 R2 P3-A1)."""
    least = shape["properties"][reason].get("minLength")
    least = max(1, least) if isinstance(least, int) and not isinstance(least, bool) else 1
    if least > TEXT:
        return False
    try:
        bad = facts.problems(shape, {choice: option, reason: SAMPLE * least})
    except ValueError:
        return False
    at = f"$.{reason}: "
    return all(b.startswith(at) and (b[len(at):].startswith("shorter than ") or " is not in the form " in b)
               for b in bad)


def _fits(shape: Mapping, data: Mapping) -> bool:
    """Whether `data` fits the declared shape (facts.problems finds nothing; a shape it cannot read does not)."""
    try:
        return not facts.problems(shape, data)
    except ValueError:
        return False


def ask_card(m: Manifest, notice: Mapping, to: Mapping, text: str, q: Mapping, zone: tzinfo = timezone.utc) -> dict:
    """The card for an answer's notice (agent-flow/engine#123): as `card` (its `summary` too), its one single-choice
    question CHOICE with the shape's options (no "other"), and with a text property a text question REASON under it, not
    required. An approval's text (the notice has a `digest`) is never cut: it is what is written, and a member must not
    approve what they could not read (R5): role.card_words cuts the pack's head to fit instead, one whose body does not
    fit is told as text (Role.question, role.approval_fits), and if one reaches here too long the platform refuses it
    whole."""
    members = list(to["members"])
    fields = [{"key": CHOICE, "label": q["label"], "allow_other": False, "options": [{"label": o} for o in q["options"]]}]
    if q.get("reason"):
        fields.append({"key": REASON, "type": "text", "label": q["reason_label"],
                       **({"max_length": q["max_length"]} if q.get("max_length") else {})})
    return {"kind": ANSWER_KIND, "askedOf": members, "answerers": members,
            "title": title(m, notice), "summary": summary(m, notice, zone),
            "text": plain(text) if notice.get("digest") else body(text), "fields": fields}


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


def sent(folder: Path, notice: Mapping, word: str, to: Mapping, message: str, now: str, q: Mapping | None = None) -> None:
    """Keep a card sent: a stop's, or with `q` (question) an answer's, with the shape's properties its click fills in."""
    with _locked(folder):
        rows = _read(folder)
        rows.append({**{k: notice[k] for k in ("code", "flow", "obj", "day", "step", "since")}, "word": word,
                     "channel": to["channel"], "chat": _chat(to.get("endpoint")), "message": message,
                     "labels": list(VERDICTS) if q is None else list(q["options"]), "at": now,
                     **({"kind": "answer", "keys": [q["choice"], q.get("reason")]} if q is not None else {})})
        install._write_private(folder / CARDS, rows[-KEEP:])


def _dead(folder: Path, messages: str | Iterable[str] | Mapping[str, str], why: str | None = None) -> None:
    """Mark the cards `messages` (one id, several, or {id: why} when each has its own reason, engine!181 R3 P3-1) as ones
    that cannot be clicked any more (`why`): the next verb sends a new one to each card's word."""
    if not isinstance(messages, Mapping) and not why:
        raise ValueError("a card is spent with a reason: `dead` empty would read as one that may still be clicked")
    reasons = (dict(messages) if isinstance(messages, Mapping)
               else {m: why for m in ({messages} if isinstance(messages, str) else set(messages))})
    with _locked(folder):
        rows = _read(folder)
        for r in rows:
            if r.get("message") in reasons:
                r["dead"] = reasons[r["message"]]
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
    key, labels = (CHOICE, list(rec.get("labels") or ())) if rec.get("kind") == "answer" else (VERDICT, list(VERDICTS))
    keys = [key] + ([REASON] if rec.get("kind") == "answer" and (rec.get("keys") or [None, None])[1] else [])
    if ([f.get("key") for f in fields] != keys or any(f.get("other") for f in fields)
            or [o.get("label") for o in fields[0].get("options") or []] != labels
            or any(f.get("options") for f in fields[1:])):
        return "card_mismatch", f"the card's question is not the {'answer' if key == CHOICE else 'verdict'} with the " \
                                "options sent"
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
    picked = (answer.get("picked") or {}).get(key) or []
    options = {o.get("id"): o.get("label") for o in fields[0]["options"]}
    if len(picked) != 1 or options.get(picked[0]) not in labels:
        return "card_unanswered", f"the card's answer picks no single {'option' if key == CHOICE else 'verdict'}"
    return {"verdict": options[picked[0]], "actor": actor, "at": answer.get("at"), "option": picked[0],
            "text": (answer.get("texts") or {}).get(REASON) if len(keys) > 1 else None}


def _for(folder: Path, ask: Mapping) -> list[dict]:
    """The cards kept for this ask (this wait of it: the same code, run, step and since)."""
    return [r for r in _read(folder) if r.get("code") == ask["code"] and r.get("since") == ask["since"]
            and all(r.get(k) == ask[k] for k in ("flow", "obj", "day", "step"))]


def decided_on_card(m: Manifest, host: Host, folder: Path, ask: Mapping, words) -> bool:
    """Whether a stopped run is decided on a card only: one of the words it is told to is card-ready, or a card was sent
    for it (taking the members off the mapping afterwards does not send it back to the chat's text)."""
    mapped = install.recipients(m, host)
    return any(install.card_ready(mapped.get(w)) for w in words) or bool(_for(folder, ask))


def _clicked(m: Manifest, host: Host, folder: Path, ask: Mapping, verb: str) -> list[dict]:
    """What the members picked on the cards kept for the ask, where it holds: [{word, message, channel, chat, at, verdict, option, text, via,
    sender, rec}]; refused flow_answer_not_heard when there are none (no card, or none carries a click that holds: `why`
    the cards' reasons). An answer's card that may not be clicked any more (`dead`: its answer was not taken) is not
    read (`verb` answer); a card the platform says expired is marked so, and the next verb sends a new one."""
    recs = [r for r in _for(folder, ask) if verb == "settle" or not r.get("dead")]
    what, holds = ("decided", "the run stays stopped") if verb == "settle" else ("answered", "the ask stays open")
    if not recs:
        failed = _failed(folder, ask)
        raise Refused("flow_answer_not_heard", f"#{ask['code']} is {what} on a card, and none "
                      f"{'has been sent for it yet' if verb == 'settle' else 'may be clicked for it now'}"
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
        if isinstance(out, tuple) and (out[0] == "card_expired" or (     # a new card is sent at the next verb (R1 P2)
                verb == "answer" and out[0] == "card_unanswered" and got.get("answer")
                and got["answer"].get("status") == "succeeded")):        # an answer's card submitted with no pick (#123)
            _dead(folder, rec["message"], out[1])
            out = (out[0], out[1] + "; a new card is sent at the next verb (wake)")
        if isinstance(out, tuple):
            cards.append({"word": rec["word"], "message": rec["message"], "why": out[0], "text": out[1]})
            continue
        found.append({"word": rec["word"], "message": rec["message"], "channel": rec["channel"], "chat": rec["chat"],
                      "at": out["at"], "verdict": out["verdict"], "option": out["option"], "text": out["text"],
                      "via": "card", "sender": {"id": out["actor"], "name": None, "message": rec["message"]}, "rec": rec})
    if not found:
        whys = sorted({c["why"] for c in cards})
        raise Refused("flow_answer_not_heard", f"no card for #{ask['code']} carries "
                      f"{'a verdict' if verb == 'settle' else 'an answer'} that holds ("
                      + "; ".join(sorted({c['text'] for c in cards})) + f"): {holds} until one of the members "
                      "picks on the card", {"code": ask["code"], "why": whys[0] if len(whys) == 1 else "cards",
                                           "cards": cards})
    return found


def answered(m: Manifest, host: Host, folder: Path, ask: Mapping, by: str | None, may: Callable[[str], bool]) -> dict:
    """The click taken for an answer's card (agent-flow/engine#123), as `who` takes a stop's: {word, message, channel,
    chat, at, sender, via, option, data}, `data` the answer the click makes ({the choice property: the option's label,
    the text property: the line typed, when one was}), the latest click's, and `same`: the ids of every card read for
    the ask whose click makes that very data (this one among them), each spent if the answer is not taken (role.main
    marks them all `dead`, so no card is left carrying an answer the check refused; engine!181 R1 P3-1), and `others`:
    [{message, data}] of every other card read for the ask with a click (another option, or the same with another line),
    which role.main runs the check over too when the answer is refused, spending each it refuses as well and leaving
    those it takes (engine!181 R2 P3-A2: two refused answers with different lines would otherwise leave one card that is
    never judged, and `several` until --by). Refused as
    `who` is (flow_answer_not_heard, and flow_answer_not_authorized for a word `may` does not accept or not `by`), and
    flow_answer_not_heard `why: several` when two cards pick different options. Only the option picked is compared, not
    the line typed under it: two members who pick the same option with different reasons agree, and the latest click's
    reason is the one taken (R1 P3-1)."""
    found = _clicked(m, host, folder, ask, "answer")
    ok = [f for f in found if may(f["word"]) and (by is None or f["word"] == by)]
    if not ok:
        words = sorted({f["word"] for f in found})
        raise Refused("flow_answer_not_authorized", f"#{ask['code']} was answered on the card of {', '.join(words)}"
                      + (f", not {by}" if by is not None and by not in words else "") + f": not who may answer {ask['step']}",
                      {"by": by, "heard": words, "step": ask["step"]})
    for f in found:
        choice, reason = (f["rec"].get("keys") or [None, None])[:2]
        f["data"] = {choice: f["verdict"], **({reason: f["text"]} if reason and f["text"] is not None else {})}
    if len({f["verdict"] for f in ok}) != 1:                          # the option only, not the reason (R1 P3-1)
        raise Refused("flow_answer_not_heard", f"the cards for #{ask['code']} were answered differently: the members "
                      "agree on one card", {"code": ask["code"], "why": "several", "heard": [f["data"] for f in ok]})
    got = max(ok, key=lambda f: str(f["at"] or ""))
    same = [f["message"] for f in found if f["data"] == got["data"]]
    others = [{"message": f["message"], "data": f["data"]} for f in found if f["data"] != got["data"]]
    words = {f["message"]: f.get("word") for f in found}              # whose card each is (R4 P3-C1)
    return {**{k: v for k, v in got.items() if k not in ("rec", "verdict", "text")}, "same": same, "others": others,
            "words": words}


def who(m: Manifest, host: Host, folder: Path, ask: Mapping, by: str | None, may: Callable[[str], bool],
        given: str | None) -> dict:
    """The click taken for a stopped run (the module's doc): {word, message, channel, chat, at, sender, verdict, via,
    option}, the latest of the cards' answers that hold. Refused flow_answer_not_heard (no card sent, or none carries a
    click that holds: `why` the cards' reasons), flow_settle_not_authorized (only words that may not, or not `by`),
    flow_settle_verdict_not_heard (two cards with different verdicts, or not `given`)."""
    found = _clicked(m, host, folder, ask, "settle")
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
    got = max(ok, key=lambda f: str(f["at"] or ""))
    return {k: v for k, v in got.items() if k not in ("rec", "text")}
