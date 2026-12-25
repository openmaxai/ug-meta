"""A stopped run decided, or an answer given, on a confirmation card, read back from the platform's record of who clicked.

A run stopped for a person (a `settle` ask) is told to a recipient whose channel records who clicked a card and who names
the members that may decide (install.card_ready: `recipients set WORD openmax CHAT --members ID,ID`) as a card, not text:
its title comes from the pack's title hook or the BPMN step name, falling back to the install name. Its one
single-choice question VERDICT uses the same text within the question label's cap, with the options `done`, `failed`,
`retry` (no "other"), asked of those members. What was sent is kept in the install's data folder (CARDS, 0600): the ask (code, run,
step, since), the word, channel, chat, the platform's message id of the card and its option labels.

`settle CODE` on such an ask reads each card back from the platform (Host.answer_record) and takes a click only when all
of this holds, else it is refused and the run stays stopped (fail closed, nothing falls back to the chat's text):

  * the record reads (the command runs, it is a card);
  * the card is this agent's (its sender is one of Host.own_ids()), in the chat the word is mapped to now, sent no earlier
    than the ask opened, with the recorded message id. Its one question is VERDICT with the options VERDICTS in order, no
    "other". The title can differ from the one sent, including on a card sent by an older engine;
  * it has not expired and was not superseded;
  * someone answered it (`status` succeeded), that member is one the word names (not this agent), and exactly one option
    is picked; the verdict is that option's label.

An ask that has a card-ready recipient among those it is told to, or a card sent for it, is decided on the card only: a
`#<code> done` in a chat is not read for it, whoever wrote it (the refusals are the card's), and a word it is told to as
text is told so (role.notify: render's `via: "card_elsewhere"`). Any other ask is settled from the message log as before
(role.heard).

The trust boundary: the click is the platform's record, which nothing on this host writes; but it is read on this host,
by its code (this module, the OpenMax plugin's command, the token it holds), and the mapping that names the members and
the cards kept are files of the same OS user. An agent that rewrites the host's programs or the mapping is not stopped
here (the platform's signed approval, docs/design/server-mcp.md Q20, is what would; shelved). What this stops is a
verdict taken from chat text or from rows written into the message log, and a click by anyone but the members named.

    card(m, notice, to, text, zone=UTC, *, heading) -> dict    the bridge's `[CARD]` JSON for a stopped run's notice
    question(shape) -> q | None                    the card question an answer's declared shape makes (below)
    ask_card(m, notice, to, text, q, zone=UTC, *, heading) -> dict   the `[CARD]` JSON for an answer's notice
    summary(m, notice, zone=UTC) -> str            a card's `summary`: `<install_name> · MM-DD HH:MM (+hh:mm)`, the time
                                                   the ask opened in `zone` (Host.zone, the agent's), one line
    title(m, notice, title_hook=None, *, name_step=None) -> str   a card's one-line title, cut to TITLE
    body(text) -> str                              a card's text, cut to BODY except for approvals
                                                   (role.approval_fits, role.card_words); truncation is marked `…`
    form(shape) -> f | None                        the form card's questions a shape makes when `question` makes none
                                                   (below)
    uncarded(shape) -> (why, cap) | None           why a shape makes no card, and whether a cap of the platform's is why
    form_card(m, notice, to, text, f, zone=UTC, *, heading) -> dict  the `[CARD]` JSON for an answer's notice on a form card
    sent(folder, notice, word, to, message, now, q=None)   keep what was sent (`q` a question or a form)
    not_taken(folder, ask, word) -> str | None     why the answer on the word's last form card was not taken
    decline(folder, notice, word, to, why, now) ; declined(folder, ask) -> str | None   a form card the platform
                                                   refused (TEXT_INSTEAD): the ask is text from then on
    live(folder, ask, word, to) -> bool            a card for the ask to the word's chat now, not expired: else the next
                                                   verb sends one (role.notify)
    who(m, host, folder, ask, by, may, given) -> got   the click taken for the ask, or Refused
    answered(m, host, folder, ask, by, may, check=None, keys=None) -> got   the click on an answer's card, with its data

An answer: an `answer` ask (a waiting task, an approval card, the card asked again at its write)
whose declared shape (asks.answer_of) makes a single-choice question (`question`: one required `enum` of 2 to 10 texts, 2
to 5 with the text property, at most one optional `type: string` beside it, labels within the platform's caps, each
option fitting the whole shape alone or with a line typed) is told to a
card-ready word as a card of kind ANSWER_KIND: a question CHOICE with those options (no "other") and, with the text
property, a text question REASON. Its click is read back as a stop's
is, every check above the same (the question CHOICE with the options sent, REASON when it was sent); the answer is
{the enum property: the option's label, the text property: what was typed, when anything was}, which the host's `answer`
then checks as any (the shape, the pack's check). A card whose answer was not taken (the check said no: then every card
of the ask whose click makes that same answer, not only the latest, and every other card of the ask
whose click the check refuses too; submitted with no option picked) or that expired is marked `dead`: it is
not read again and the next verb sends a new one. Two cards agree when
they pick the same option (the line typed under it is not compared; the latest click's is taken). A shape no card
is made of stays on the message log's text (role.notify tells a card-ready word the reply needs the code).

A form: an `answer` ask whose shape makes no such question but is an object of 1 to
FIELDS questions a form card asks (`form`: single choices, multiple choices, text questions; the shape is what the ask
asks now, asks.asking_of: facts.asked's keys with no record) is told to a card-ready word as one card of kind
ANSWER_KIND, its questions keyed q1, q2, ... (`form_card`), kept as a row of kind `form` naming per question the
property it fills in, its type, mode, option labels, min and max. Its click is read back as above, every check the
same except the questions: each as sent (key, type, mode, min, max, option labels in order), none taking "other". The
answer is {the property: a single choice's label, a multiple choice's labels in the card's order, a text question's
text} of the questions answered (one not answered gives no key), then checked as any; a pick that is not one of its
question's options, or two on a single choice, is card_unanswered and the card spent. Two form cards agree only when
their answers on the keys still asked are the same. A form card sent again after its answer was refused carries why,
with no value of the answer in it (render's `refused`, `not_taken`, asks.bare_of). A form card the platform refuses with
a status in TEXT_INSTEAD (`decline`) is not tried again: the whole ask is told as text and answered from the chat's
text, every other word's form card for it spent (role.notify); its rows are no card (`live`, `_clicked`); any other
failure is tried again at the next verb, as a stop's card or a single choice's is on any failure.

A card is sent again, at the next verb, when the word has none that may still be clicked for the ask: none sent (the
word was told as text before its members were named), the word mapped to another chat since, or the platform said the
card expired or was superseded (`who` marks it so). cards.json is read and written under a lock (CARDS + ".lock"): two
verbs at once do not lose a card's record.
"""

from __future__ import annotations

import fcntl
import json
import re
import sys
import unicodedata
from collections.abc import Callable, Collection, Iterable, Mapping
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path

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
ANSWER_KIND = "agent-flow.answer"       # an answer's card
CHOICE = "choice"                       # its single-choice question
REASON = "reason"                       # its optional line of text
# The platform's caps on a form card (cws-comm internal/domain card_form.go, card_form_text.go, card.go, card_blocks.go):
# a card over one is refused, never sent, and its ask stays due. Counted in characters (code points).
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
# A form card, its caps beside the ones above (card_form.go, card_form_text.go):
# FormMappingTests checks both sides of the caps and which keywords can be mapped to form cards.
# questions on a card, at most
FIELDS = 10  # pragma: no mutate: 10 questions fit and 11 do not.
# a multi-line text question's max_length, at most (one past TEXT is multi-line)
TEXT_LONG = 4000  # pragma: no mutate: maxLength 9000 is capped at 4000 and minLength 4001 does not fit.
# multi-line text questions on a card, at most
MULTILINE = 3  # pragma: no mutate: 3 multiline questions fit and 4 do not.
# the max_length of a card's text questions together, at most
TEXT_TOTAL = 8000  # pragma: no mutate: 8000 total text characters fit and 8001 do not.
# a question's description, at most: a longer one is left off the card
DESCRIPTION = 200  # pragma: no mutate: A 200-character description is kept and a 201-character one is omitted.
# Root rules allOf, if and minProperties keep a shape on text.
# what a form's root may hold
FORM_ROOT = frozenset({"type", "properties", "required", "additionalProperties"})  # pragma: no mutate: Root rules fail.
# a single choice's keywords
ONE = frozenset({"enum", "type"})  # pragma: no mutate: Single-choice keywords fit and const does not.
# a multiple choice's
SOME = frozenset({"type", "items", "minItems", "maxItems"})  # pragma: no mutate: Multi-choice keys fit, const fails.
# a text question's
LINE = frozenset({"type", "minLength", "maxLength", "pattern"})  # pragma: no mutate: Text keywords fit and const fails.


# What the OpenMax plugin refuses in a card's plain `text` as Markdown (src/lib/card-text-markdown.js: bold, an https link,
# a heading, a fence, a table's delimiter row): each is broken by a zero-width space, so the words read the same and the
# card is sent (a pack's render, a step's documentation or a stop's reason may hold them). Every `*` followed
# by a `*` is broken, not each pair: a run of 5 (a masked password) broken pair by pair keeps a `**`.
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
    """A card's `summary`, which the platform requires on a form card (422 without it): one line,
    where it came from and when, `<install_name> · MM-DD HH:MM (+hh:mm)`, the time the ask opened (`since`; a time with no
    zone is UTC, as the log's) in `zone`, its offset written out; the install's name alone when `since` is not a time.
    At most SUMMARY characters: a longer install name is cut, marked `…`."""
    t = _time(notice.get("since"))
    if t is None:
        return _cut(m.install_name, SUMMARY)
    t = t.astimezone(zone)
    off = t.strftime("%z")
    when = f" · {t.strftime('%m-%d %H:%M')} ({off[:3]}:{off[3:]})"
    return _cut(m.install_name, SUMMARY - len(when)) + when


def _one_line(text: str) -> str:
    """Collapse whitespace, including U+FEFF as in the plugin's JavaScript trim."""
    return " ".join(text.replace("\ufeff", " ").split())


def step_title(name: str | None, step: str | None) -> str | None:
    """A usable BPMN step name. asks.texts substitutes the step id when name is missing."""
    heading = _one_line(name or "")
    return heading if heading and heading != step else None


def title(m: Manifest, notice: Mapping, title_hook: Callable[[Mapping], str | None] | None = None,
          *, name_step: str | None = None) -> str:
    """A card's title, within TITLE characters. Give the pack the same notice as render, without an approval snapshot."""
    if title_hook is not None:
        card_notice = {k: v for k, v in notice.items() if k != "snapshot"}
        try:
            custom = title_hook(card_notice)
        except Exception as exc:
            print(f"Card title hook raised {type(exc).__name__}. Using the default title.", file=sys.stderr)
        else:
            heading = _one_line(custom) if isinstance(custom, str) else ""
            if heading:
                return _cut(heading, TITLE)
    heading = step_title(notice.get("name"), name_step or notice.get("step")) or m.install_name
    return _cut(heading, TITLE)


def body(text: str) -> str:
    """A card's text: `text` plain (`plain`), at most BODY characters, cut and marked `…` past that. Cut after
    `plain`, so the zero-width spaces count and no mark it broke is put back together."""
    return _cut(plain(text), BODY)


def _cut(text: str, most: int) -> str:
    """`text`, or its first `most` - 1 characters and `…` when it is longer than `most`, which is at least 1: TITLE and
    SUMMARY less what the engine writes beside the name, QUESTION, and role.card_words' room, which
    role.approval_fits keeps at 1 or more."""
    return text if len(text) <= most else text[:most - 1] + "…"


def _secret(label: str) -> bool:
    """Whether the platform would read a text question labelled `label` as asking for a secret (SECRETS)."""
    s = label.lower()
    return any(re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", s) if w.isascii() else w in s for w in SECRETS)


def card(m: Manifest, notice: Mapping, to: Mapping, text: str, zone: tzinfo = timezone.utc,
             *, heading: str) -> dict:
    """The card for a stopped run's notice: `text` is the notice's words (`body`: no Markdown the plugin refuses, at most
    BODY characters); asked of the members `to` names (and only they may answer it, `answerers`: the bridge drops that
    in a direct chat, where there is one person); `summary` its source and time in `zone`."""
    members = list(to["members"])
    return {"kind": KIND, "askedOf": members, "answerers": members,
            "title": heading, "summary": summary(m, notice, zone), "text": body(text),
            "fields": [{"key": VERDICT, "label": _cut(heading, QUESTION), "allow_other": False,
                        "options": [{"label": v} for v in VERDICTS]}]}


def question(shape: Mapping | None) -> dict | None:
    """The card question an answer's shape (asks.answer_of) makes, or None when it makes none and the ask stays on text: an object whose one required property is an `enum` of 2 to 10 distinct texts (each 1 to
    LABEL characters), and at most one other property, not required, of `type: string` (no enum), the optional line of
    text. {choice: the property, options, label, reason: the text property or None, reason_label, max_length,
    multiline?, min_length?}; a property's `title` (text, not blank) is its label on the card (else its name). The
    reason's `max_length` is mapped as a form's text question is (`_form`): its `maxLength` when given (over TEXT is
    multiline, up to TEXT_LONG), else `max(minLength, TEXT)` so a `minLength` above the platform's own default (200)
    still gets a `max_length` that holds it within the cap. The card carries `min_length`
    when `minLength` is at least 1. A `minLength` past `max_length` (past TEXT_LONG or `maxLength`) keeps the ask
    on text, as in `_form`. The platform refuses those bounds, and a refused single-choice card would be retried
    on each verb. Within the platform's caps on a form
    card, else it stays on text: with the text property 2 to OPTIONS_BESIDE options (a second
    question), each label at most QUESTION characters, and the text question's label naming no secret (SECRETS). And
    only when each option can be given on the card in a
    way that fits the whole shape (facts.problems, as `answer` checks it): the option alone, or, with the text property,
    with a line typed under it (`_typed`). A shape where some option fits neither way (a required key with no property,
    an `enum` its `type` contradicts, a root `allOf` / `const` that rules an option out, ...) would refuse every click
    of it and send the card again for ever: it stays on text. A shape that only needs the line (a
    root `allOf` / `if` requiring it, `minProperties: 2`, the line's `minLength` / `pattern`) is a card: a click without
    the line, or with one that does not fit, is refused and a new card sent, as for the pack's check. A text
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
        return None                                       # the platform reads two texts trimmed + NFC as one
    reason = rest[0] if rest else None
    if reason is not None:
        text = props[reason]
        if reason in required or not isinstance(text, Mapping) or text.get("type") != "string" or "enum" in text:
            return None
    limit = props[reason].get("maxLength") if reason is not None else None
    if reason is not None and limit == 0:                   # a line nobody may type: no text question
        return None
    label, reason_label = _label(props, picks[0]), _label(props, reason) if reason is not None else None
    if any(_blank(x) or len(x) > QUESTION for x in (label, reason_label) if x is not None):
        return None                                       # a card the platform or the plugin refuses
    if reason is not None and (len(options) > OPTIONS_BESIDE or _secret(reason_label)):
        return None
    if not all(_fits(shape, {picks[0]: o}) or (reason is not None and _typed(shape, picks[0], o, reason))
               for o in options):                         # each option can be given in some way
        return None
    max_length = min_length = None
    multiline = False
    if reason is not None:
        least = props[reason].get("minLength")
        least = least if isinstance(least, int) and not isinstance(least, bool) and least > 0 else 0
        max_length = min(limit, TEXT_LONG) if isinstance(limit, int) and limit > 0 else min(max(least, TEXT), TEXT_LONG)
        if least > max_length:
            return None
        multiline = max_length > TEXT
        min_length = least or None
    return {"choice": picks[0], "options": list(options), "label": label, "reason": reason, "reason_label": reason_label,
            "max_length": max_length, **({"multiline": True} if multiline else {}),
            **({"min_length": min_length} if min_length else {})}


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
    `minProperties` above two, a line longer than the reason allows) is."""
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


def form(shape: Mapping | None) -> dict | None:
    """The form card an answer's shape makes, or None (`uncarded` says why): {fields: [
    {key (q1, q2, ... in the shape's order), prop (the property), label, description?, type (choice or text), and for a
    choice mode (single or multiple), options, min?, max?; for a text question max_length, multiline?, min_length?}]}.
    The shape's root holds only FORM_ROOT's keywords (and notes: `title`, `description`, ...; a rule across its fields,
    `allOf`, `if`, `minProperties`, ..., is the pack's check), `required` names only its properties, and each of its 1 to
    FIELDS properties is one of: an `enum` of texts (a single choice), an `array` whose `items` is an `enum` of texts (a
    multiple choice: `minItems` its min when 1 or more, `maxItems` its max when 2 or more and no more than the options;
    `maxItems` 1 stays on text), a `string` with no `enum` (a text question: `maxLength` its max_length, at most
    TEXT_LONG, multi-line past TEXT; with no `maxLength` TEXT, or the `minLength` when that is more; `minLength` its
    min_length when 1 or more, and one past the max_length stays on text; `maxLength` 0 too; a `pattern` the card cannot
    hold: a line out of it is refused when read back). Each keeps to its own keywords (ONE, SOME, LINE, and notes), and
    within the platform's caps: options as `question` takes them (2 to 10 on a one-question card, 2 to OPTIONS_BESIDE
    otherwise, each at most LABEL characters, distinct trimmed and NFC), labels at most QUESTION characters, at most
    MULTILINE multi-line questions and TEXT_TOTAL characters of text questions (their max_length together), no text
    question whose label or the description it carries names a secret (SECRETS). A `description` (text, not blank, at
    most DESCRIPTION characters) goes under its question; a longer one is left off."""
    return _form(shape)[0]


def uncarded(shape: Mapping | None) -> tuple[str, bool] | None:
    """Why an answer's shape makes no card and stays on text, and whether that is one of the platform's caps on a form
    card (the pack may have meant a card: doctor warns); None when it makes one (`question` or `form`)."""
    if question(shape) is not None:
        return None
    _, why, cap = _form(shape)
    return None if why is None else (why, cap)


def _notes(node: Mapping) -> set:
    """The keywords of `node` that bear on what fits it: not the notes (facts.SHAPE_NOTES, `x-...`)."""
    return {k for k in node if k not in facts.SHAPE_NOTES and not str(k).startswith("x-")}


def _options(options: object, most: int) -> tuple[list | None, str | None, bool]:
    """(the options, None, False) when a choice's `enum` goes on a card with at most `most` options; else (None, why,
    whether one of the platform's caps)."""
    if not isinstance(options, list) or not all(isinstance(o, str) and not _blank(o) for o in options):
        return None, "its options are not all text", False
    if len({unicodedata.normalize("NFC", o.strip()) for o in options}) != len(options):
        return None, "two of its options are the same to the platform (trimmed, NFC)", False
    if len(options) < OPTIONS[0]:
        return None, f"it has fewer than {OPTIONS[0]} options", False
    if len(options) > most:
        return None, f"it has {len(options)} options, past the {most} a question of this card takes", True
    if any(len(o) > LABEL for o in options):
        return None, f"an option is longer than {LABEL} characters", True
    return list(options), None, False


def _form(shape: object) -> tuple[dict | None, str | None, bool]:
    """(form, None, False), or (None, why it stays on text, whether one of the platform's caps): `form`'s rules."""
    if not isinstance(shape, Mapping):
        return None, "no answer shape is declared", False
    extra = sorted(_notes(shape) - FORM_ROOT)
    if extra:
        return None, f"its root holds {', '.join(extra)}: a rule across fields is the pack's check", False
    props, required = shape.get("properties"), shape.get("required", [])
    if shape.get("type", "object") != "object" or not isinstance(props, Mapping) or not props:
        return None, "it is not an object of fields", False
    if not isinstance(required, list) or any(k not in props for k in required):
        return None, "it requires a field it has no property for", False
    if len(props) > FIELDS:
        return None, f"it has {len(props)} fields, past the {FIELDS} questions a card takes", True
    fields, long, total = [], 0, 0
    for n, (name, p) in enumerate(props.items(), 1):
        if not isinstance(p, Mapping):
            return None, f"{name}: not a question a card asks", False
        label, words = _label(props, name), _notes(p)
        why, cap = _question(p, words, len(props))
        if why is not None:
            return None, f"{name}: {why}", cap
        if _blank(label) or len(label) > QUESTION:
            return None, f"{name}: its label is blank or longer than {QUESTION} characters", True
        about = p.get("description")
        about = about if isinstance(about, str) and not _blank(about) and len(about) <= DESCRIPTION else None
        f = {"key": f"q{n}", "prop": name, "label": label, **({"description": about} if about else {})}
        if "enum" in p:
            f.update(type="choice", mode="single", options=list(p["enum"]))
        elif p.get("type") == "array":
            options, least, most = p["items"]["enum"], p.get("minItems", 0), p.get("maxItems")
            f.update(type="choice", mode="multiple", options=list(options), **({"min": least} if least >= 1 else {}),
                     **({"max": most} if most is not None and most <= len(options) else {}))
        else:
            if _secret(label) or (about is not None and _secret(about)):
                return None, f"{name}: the platform reads its label or description as asking for a secret", True
            least, limit = p.get("minLength", 0), p.get("maxLength")
            most = min(limit if limit is not None else max(least, TEXT), TEXT_LONG)
            if least > most:
                return None, f"{name}: no line of {least} characters fits", limit is None or limit > TEXT_LONG
            f.update(type="text", max_length=most, **({"multiline": True} if most > TEXT else {}),
                     **({"min_length": least} if least >= 1 else {}))
            long, total = long + (most > TEXT), total + most
        fields.append(f)
    if long > MULTILINE:
        return None, f"it has {long} multi-line text questions, past the {MULTILINE} a card takes", True
    if total > TEXT_TOTAL:
        return None, f"its text questions take {total} characters, past the {TEXT_TOTAL} a card takes", True
    return {"fields": fields}, None, False


def _question(p: Mapping, words: set, count: int) -> tuple[str | None, bool]:
    """(None, False) when the property is a question a form card asks; else (why, whether one of the platform's caps)."""
    most = OPTIONS[1] if count == 1 else OPTIONS_BESIDE
    if "enum" in p:
        if not words <= ONE or p.get("type", "string") != "string":
            return "an enum with other rules (or not of text)", False
        return _options(p["enum"], most)[1:]
    if p.get("type") == "array":
        items = p.get("items")
        if (not words <= SOME or not isinstance(items, Mapping) or "enum" not in items or not _notes(items) <= ONE
                or items.get("type", "string") != "string"):
            return "a list that is not picks of an enum of texts", False
        options, why, cap = _options(items["enum"], most)
        if why is not None:
            return why, cap
        least, most_ = p.get("minItems", 0), p.get("maxItems")
        if most_ is not None and most_ < 2:
            return "maxItems below 2: one pick is an enum", False
        if least > len(options) or (most_ is not None and least > most_):
            return "no number of picks fits minItems", False
        return None, False
    if p.get("type") == "string" and words <= LINE:
        if p.get("maxLength") == 0:
            return "maxLength 0: no line may be typed", False
        return None, False
    return "not a question a card asks (an enum, a list of picks of an enum, or a string)", False


def ask_card(m: Manifest, notice: Mapping, to: Mapping, text: str, q: Mapping, zone: tzinfo = timezone.utc,
             *, heading: str) -> dict:
    """The card for an answer's notice: as `card` (its `summary` too), its one single-choice
    question CHOICE with the shape's options (no "other"), and with a text property a text question REASON under it, not
    required. An approval's text (the notice has a `digest`) is never cut: it is what is written, and a member must not
    approve what they could not read: role.card_words cuts the pack's head to fit instead, one whose body does not
    fit is told as text (Role.question, role.approval_fits), and if one reaches here too long the platform refuses it
    whole."""
    members = list(to["members"])
    fields = [{"key": CHOICE, "label": q["label"], "allow_other": False, "options": [{"label": o} for o in q["options"]]}]
    if q.get("reason"):
        fields.append({"key": REASON, "type": "text", "label": q["reason_label"],
                       **({"max_length": q["max_length"]} if q.get("max_length") else {}),
                       **({"multiline": True} if q.get("multiline") else {}),
                       **({"min_length": q["min_length"]} if q.get("min_length") else {})})
    return {"kind": ANSWER_KIND, "askedOf": members, "answerers": members,
            "title": heading, "summary": summary(m, notice, zone),
            "text": plain(text) if notice.get("digest") else body(text), "fields": fields}


def form_card(m: Manifest, notice: Mapping, to: Mapping, text: str, f: Mapping, zone: tzinfo = timezone.utc,
             *, heading: str) -> dict:
    """The card for an answer's notice whose shape makes a form (`form`): as `ask_card`
    (its title, summary, members, and its text: an approval's never cut), its questions `f`'s, in order: a choice with
    its options (no "other"), `selection_mode` single or multiple, `min_select` / `max_select` when `f` has them
    (`form`: not a `maxItems` past the options); a text question with its `max_length`, `multiline` and `min_length`
    when set; a `description` under either when `f` has one (`form`: not a longer one than DESCRIPTION). Not
    `required`: the platform takes every question as optional (the card's one question excepted), and what the shape
    requires is judged when the card is read back."""
    members = list(to["members"])
    fields = []
    for x in f["fields"]:
        q = {"key": x["key"], "label": x["label"], **({"description": x["description"]} if x.get("description") else {})}
        if x["type"] == "text":
            q.update(type="text", max_length=x["max_length"], **({"multiline": True} if x.get("multiline") else {}),
                     **({"min_length": x["min_length"]} if x.get("min_length") else {}))
        else:
            q.update(allow_other=False, selection_mode=x["mode"], options=[{"label": o} for o in x["options"]],
                     **({"min_select": x["min"]} if x.get("min") is not None else {}),
                     **({"max_select": x["max"]} if x.get("max") is not None else {}))
        fields.append(q)
    return {"kind": ANSWER_KIND, "askedOf": members, "answerers": members,
            "title": heading, "summary": summary(m, notice, zone),
            "text": plain(text) if notice.get("digest") else body(text), "fields": fields}


def _read(folder: Path) -> list[dict]:
    try:
        doc = json.loads((folder / CARDS).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return []
    return [x for x in doc if isinstance(x, dict)] if isinstance(doc, list) else []


@contextmanager
def _locked(folder: Path):
    """cards.json's read and write, one verb at a time (a blocking flock on CARDS.lock beside it)."""
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / (CARDS + ".lock"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def sent(folder: Path, notice: Mapping, word: str, to: Mapping, message: str, now: str, q: Mapping | None = None) -> None:
    """Keep a card sent: a stop's, or with `q` (question) an answer's, with the shape's properties its click fills in;
    with `q` a form (`form`: it has `fields`), kind `form` and per question its key, the property it fills in, its type,
    mode, option labels, min and max, as sent."""
    if q is not None and "fields" in q:
        keep = {"kind": "form", "fields": [{"key": x["key"], "prop": x["prop"], "type": x["type"], "mode": x.get("mode"),
                                            "labels": list(x.get("options") or ()), "min": x.get("min"),
                                            "max": x.get("max")} for x in q["fields"]]}
    else:
        keep = {"labels": list(VERDICTS) if q is None else list(q["options"]),
                **({"kind": "answer", "keys": [q["choice"], q.get("reason")]} if q is not None else {})}
    with _locked(folder):
        rows = _read(folder)
        rows.append({**{k: notice[k] for k in ("code", "flow", "obj", "day", "step", "since")}, "word": word,
                     "channel": to["channel"], "chat": _chat(to.get("endpoint")), "message": message, "at": now, **keep})
        install._write_private(folder / CARDS, rows[-KEEP:])


def _dead(folder: Path, messages: str | Iterable[str] | Mapping[str, str], why: str | None = None,
          shown: Mapping[str, str] | None = None) -> None:
    """Mark the cards `messages` (one id, several, or {id: why} when each has its own reason) as ones
    that cannot be clicked any more (`why`): the next verb sends a new one to each card's word. `shown` {id: why} is the
    reason a form card sent again shows (`not_taken`: no value of the answer in it), kept on form rows."""
    if not isinstance(messages, Mapping) and not why:
        raise ValueError("a card is spent with a reason: `dead` empty would read as one that may still be clicked")
    reasons = (dict(messages) if isinstance(messages, Mapping)
               else {m: why for m in ({messages} if isinstance(messages, str) else set(messages))})
    with _locked(folder):
        rows = _read(folder)
        for r in rows:
            if r.get("message") in reasons:
                r["dead"] = reasons[r["message"]]
                if r.get("kind") == "form" and r["message"] in (shown or {}):
                    r["shown"] = shown[r["message"]]
        install._write_private(folder / CARDS, rows)


# how a card whose answer was refused is marked `dead` (role.main)
NOT_TAKEN = "answered, not taken: "  # pragma: no mutate: FormSeveralSiblingTests asserts the literal dead reason.
# cws-core docs/error-codes.md lists HTTP 400 for send-time form validation: COMM_CARD_FORM_INVALID, _UNSUPPORTED,
# _ANSWERER_INVALID and _SECRET_FIELD. The edge request schema (Huma) also returns 422 for validation failures
# (e.g. a missing required field). This status comes from the schema layer, outside that error-code table.
# The table's submit-time 400/403 codes and interaction-time 403/409 codes describe actions on a sent card.
# For any other send failure the engine defaults to trying the card again at the next verb.
TEXT_INSTEAD = (400, 422)  # pragma: no mutate: 400/422 go to text; 401/403/404/409/500/503 and no status retry.


def decline(folder: Path, notice: Mapping, word: str, to: Mapping, why: str, now: str) -> None:
    """Keep that the platform refused the ask's form card (a status in TEXT_INSTEAD, `why` its words): from now on this
    wait of the ask is told and answered as text (`declined`, role.Role.question). A row
    of its own in cards.json with no message, which `live` and `_clicked` pass over."""
    with _locked(folder):
        rows = _read(folder)
        rows.append({**{k: notice[k] for k in ("code", "flow", "obj", "day", "step", "since")}, "word": word,
                     "channel": to["channel"], "chat": _chat(to.get("endpoint")), "message": None, "at": now,
                     "kind": "form", "declined": why})
        install._write_private(folder / CARDS, rows[-KEEP:])


def declined(folder: Path, ask: Mapping) -> str | None:
    """Why the platform refused this wait of the ask's form card (`decline`), or None."""
    rows = [r for r in _read(folder) if r.get("declined") and _same(r, ask)]
    return rows[-1]["declined"] if rows else None


def not_taken(folder: Path, ask: Mapping, word: str) -> str | None:
    """Why the answer on the word's last form card for this wait of the ask was not taken, as the card sent again shows
    it (its `shown`: the shape's reasons without the values typed or picked, the pack's check's as the pack wrote them),
    or None: that card was not refused (expired, never clicked) or there is none."""
    rows = [r for r in _for(folder, ask) if r.get("word") == word and r.get("kind") == "form"]
    last = rows[-1] if rows else {}
    return last.get("shown") if str(last.get("dead") or "").startswith(NOT_TAKEN) else None


def live(folder: Path, ask: Mapping, word: str, to: Mapping | None) -> bool:
    """Whether the word has a card for this wait of the ask in the chat it is mapped to now that may still be clicked."""
    return any(r.get("word") == word and r.get("channel") == (to or {}).get("channel")
               and r.get("chat") == _chat((to or {}).get("endpoint")) and not r.get("dead") and not r.get("declined")
               for r in _for(folder, ask))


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
    me = got.get("self")                    # this agent's member id in the org the card was read through
    if own is None or got.get("sender") not in own or (me is not None and got.get("sender") != me):
        return "card_mismatch", "the card was not sent by this agent (or its own member ids cannot be read)"
    if str(got.get("conversation") or "") != rec["chat"] or str(got.get("message") or "") != rec["message"]:
        return "card_mismatch", "the platform's card is in another chat or has another id"
    if since is None or created is None or created < since - timedelta(seconds=1):
        return "card_mismatch", "the card was sent before the ask opened"
    fields = got.get("fields") or []
    if rec.get("kind") == "form":                         # a form: each question as sent
        want = rec.get("fields") or []
        if ([f.get("key") for f in fields] != [w.get("key") for w in want] or any(f.get("other") for f in fields)
                or any([f.get("type"), f.get("mode"), f.get("min"), f.get("max"),
                        [o.get("label") for o in f.get("options") or []]]
                       != [w.get("type"), w.get("mode"), w.get("min"), w.get("max"), w.get("labels")]
                       for f, w in zip(fields, want))):
            return "card_mismatch", "the card's questions are not the ones sent"
    key, labels = (CHOICE, list(rec.get("labels") or ())) if rec.get("kind") == "answer" else (VERDICT, list(VERDICTS))
    keys = [key] + ([REASON] if rec.get("kind") == "answer" and (rec.get("keys") or [None, None])[1] else [])
    if rec.get("kind") != "form" and ([f.get("key") for f in fields] != keys or any(f.get("other") for f in fields)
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
    if rec.get("kind") == "form":
        return _filled(rec, fields, answer, actor)
    picked = (answer.get("picked") or {}).get(key) or []
    options = {o.get("id"): o.get("label") for o in fields[0]["options"]}
    if len(picked) != 1 or options.get(picked[0]) not in labels:
        return "card_unanswered", f"the card's answer picks no single {'option' if key == CHOICE else 'verdict'}"
    return {"verdict": options[picked[0]], "actor": actor, "at": answer.get("at"), "option": picked[0],
            "text": (answer.get("texts") or {}).get(REASON) if len(keys) > 1 else None}


def _filled(rec: Mapping, fields: list, answer: Mapping, actor: str) -> tuple[str, str] | dict:
    """A form card's answer as `_check` gives a click: `data` {the property behind each question answered:
    a single choice's label, a multiple choice's labels in the card's order, a text question's text}, `option` the ids
    picked, in the card's order, and `verdict` the data as JSON (two cards agree when their data does). card_unanswered
    when a pick is not one of its question's options, or a single choice has more than one."""
    data, ids = {}, []
    for f, w in zip(fields, rec["fields"]):
        if w["type"] == "text":
            text = (answer.get("texts") or {}).get(w["key"])
            if text is not None:
                data[w["prop"]] = text
            continue
        picked = (answer.get("picked") or {}).get(w["key"]) or []
        options = [o for o in f.get("options") or [] if o.get("id") in picked]
        if len(options) != len(set(picked)) or (w["mode"] == "single" and len(options) > 1):
            return "card_unanswered", f"the card's answer to {w['key']} is not a pick its question takes"
        if options:
            labels = [o.get("label") for o in options]
            data[w["prop"]] = labels[0] if w["mode"] == "single" else labels
            ids += [o.get("id") for o in options]
    return {"verdict": json.dumps(data, ensure_ascii=False, sort_keys=True), "data": data, "actor": actor,
            "at": answer.get("at"), "option": ids, "text": None}


def _for(folder: Path, ask: Mapping) -> list[dict]:
    """The cards kept for this ask (this wait of it: the same code, run, step and since)."""
    return [r for r in _read(folder) if _same(r, ask)]


def _same(r: Mapping, ask: Mapping) -> bool:
    """Whether the row is of this wait of the ask: the same code, run, step and since."""
    return (r.get("code") == ask["code"] and r.get("since") == ask["since"]
            and all(r.get(k) == ask[k] for k in ("flow", "obj", "day", "step")))


def with_messages(folder: Path, open_asks: Iterable[dict]) -> list[dict]:
    """Add locally live card message ids to public ask rows, using one snapshot of the card records."""
    live_rows = [r for r in _read(folder) if r.get("message") and not r.get("dead")]
    return [{**ask, "cards": [r["message"] for r in live_rows if _same(r, ask)]} for ask in open_asks]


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
    recs = [r for r in _for(folder, ask) if (verb == "settle" or not r.get("dead")) and not r.get("declined")]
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
        if isinstance(out, tuple) and (out[0] == "card_expired" or (     # a new card is sent at the next verb
                verb == "answer" and out[0] == "card_unanswered" and got.get("answer")
                and got["answer"].get("status") == "succeeded")):        # an answer's card submitted with no pick
            _dead(folder, rec["message"], out[1])
            out = (out[0], out[1] + "; a new card is sent at the next verb (wake)")
        if isinstance(out, tuple):
            cards.append({"word": rec["word"], "message": rec["message"], "why": out[0], "text": out[1]})
            continue
        found.append({"word": rec["word"], "message": rec["message"], "channel": rec["channel"], "chat": rec["chat"],
                      "at": out["at"], "verdict": out["verdict"], "option": out["option"], "text": out["text"],
                      "via": "card", "sender": {"id": out["actor"], "name": None, "message": rec["message"]}, "rec": rec,
                      **({"data": out["data"]} if "data" in out else {})})        # a form's
    if not found:
        whys = sorted({c["why"] for c in cards})
        raise Refused("flow_answer_not_heard", f"no card for #{ask['code']} carries "
                      f"{'a verdict' if verb == 'settle' else 'an answer'} that holds ("
                      + "; ".join(sorted({c['text'] for c in cards})) + f"): {holds} until one of the members "
                      "picks on the card", {"code": ask["code"], "why": whys[0] if len(whys) == 1 else "cards",
                                           "cards": cards})
    return found


def answered(m: Manifest, host: Host, folder: Path, ask: Mapping, by: str | None, may: Callable[[str], bool],
             check: Callable[[Mapping, Mapping], str | None] | None = None,
             keys: Collection[str] | None = None) -> dict:
    """The click taken for an answer's card, as `who` takes a stop's: {word, message, channel,
    chat, at, sender, via, option, data}, `data` the answer the click makes ({the choice property: the option's label,
    the text property: the line typed, when one was}), the latest click's, and `same`: the ids of every card read for
    the ask whose click makes that very data (this one among them), each spent if the answer is not taken (role.main
    marks them all `dead`, so no card is left carrying an answer the check refused), and `others`:
    [{message, data}] of every other card read for the ask with a click (another option, or the same with another line),
    which role.main runs the check over too when the answer is refused, spending each it refuses as well and leaving
    those it takes (two refused answers with different lines would otherwise leave one card that is
    never judged, and `several` until --by). Refused as
    `who` is (flow_answer_not_heard, and flow_answer_not_authorized for a word `may` does not accept or not `by`), and
    flow_answer_not_heard `why: several` when two cards pick different options (or, with no `check`, any two whole
    answers that differ, as a form's are compared). Only the option picked is compared, not
    the line typed under it: two members who pick the same option with different reasons agree, and the latest click's
    reason is the one taken. With `check` (the pack's, asks.check_of), a disagreement where every one of
    `ok`'s answers is one `check` refuses is not held for `several`: it is not a real disagreement needing --by, only
    every answer failing the same way (with a form card, where a whole answer is
    what disagrees); `got` is then the latest as any tie is, and role.main's own check-refused
    handling (below) spends it and every other one `check` refuses too, same as when there was only ever one verdict. A
    disagreement where `check` takes at least one of them is left `several` (a real one: the valid answers differ and
    --by is still how one is chosen). When `keys` is given, only those still-asked keys from each form's answer are
    compared, checked and returned (including `same` and `others`)."""
    found = _clicked(m, host, folder, ask, "answer")
    ok = [f for f in found if may(f["word"]) and (by is None or f["word"] == by)]
    if not ok:
        words = sorted({f["word"] for f in found})
        raise Refused("flow_answer_not_authorized", f"#{ask['code']} was answered on the card of {', '.join(words)}"
                      + (f", not {by}" if by is not None and by not in words else "") + f": not who may answer {ask['step']}",
                      {"by": by, "heard": words, "step": ask["step"]})
    for f in found:
        if f["rec"].get("kind") == "form":
            if keys is not None:
                f["data"] = {k: v for k, v in f["data"].items() if k in keys}
                f["verdict"] = json.dumps(f["data"], ensure_ascii=False, sort_keys=True)
            continue
        choice, reason = (f["rec"].get("keys") or [None, None])[:2]
        f["data"] = {choice: f["verdict"], **({reason: f["text"]} if reason and f["text"] is not None else {})}
    if len({f["verdict"] for f in ok}) != 1 and not (check is not None and all(check(ask, f["data"]) for f in ok)):
        raise Refused("flow_answer_not_heard", f"the cards for #{ask['code']} were answered differently: the members "
                      "agree on one card", {"code": ask["code"], "why": "several", "heard": [f["data"] for f in ok]})
    got = max(ok, key=lambda f: str(f["at"] or ""))
    same = [f["message"] for f in found if f["data"] == got["data"]]
    others = [{"message": f["message"], "data": f["data"]} for f in found if f["data"] != got["data"]]
    words = {f["message"]: f.get("word") for f in found}              # whose card each is
    return {**{k: v for k, v in got.items() if k not in ("rec", "verdict", "text")}, "same": same, "others": others,
            "words": words, **({"form": True} if got["rec"].get("kind") == "form" else {})}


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
