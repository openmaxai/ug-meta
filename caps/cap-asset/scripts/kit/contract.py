"""The output contract every skill pack verb keeps.

  * One error base, `SkillPackError(message, next)`: `message` is a coded
    Msg, `next` the command(s) that fix it.
  * One stdout document under `--json`, a failure included: `fail()`
    prints exactly {"error", "next", "code", "params"[, "subject"]} on
    stdout and nothing on stderr; without --json it prints `error:` /
    `next:` lines on stderr. Never a traceback. Exit 2 for a SkillPackError
    (a refusal the skill pack names; the gate's Refused is one), 1 for
    anything else.
  * A challenge from the human gate (an exception carrying `confirm_code`
    and `subject`; kit.human.CodeRequired raised it until kit 0.180.0 removed
    kit.human, a pack's own gate may still) is rendered here too, byte for
    byte what a one-time-code relay reads: code confirm_code_required,
    params.confirm_code, `subject`, and `next` = the same command rerun
    with `--code C --relay-user <sender_id> --relay-at <iso_time>`, plus
    `--relay-quote <their_words>` when the exception has need_quote true.
  * A card challenge (an exception carrying `card`, formerly
    kit.human.CardRequired; code confirm_card_required) has
    no code: `card` is the card to post, `subject` the request, and `next` =
    the same command rerun with `--card <message_id>`.
  * `Parser`: argparse whose usage errors are coded refusals (`usage`),
    so a mistyped verb under --json still prints one document.

Note: the reference skill pack exited 1 on every failure; the kit follows
the spec (2 = a named refusal, 1 = anything else). Both are non-zero,
which is all a relay looks at.

Test: kit/tests/test_contract.py.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path
from typing import Any, Callable, Iterable

from kit.config import config
from kit.messages import Msg, failure, msg


class SkillPackError(Exception):
    """A failure the skill pack names: a (coded) message + the command(s) that
    fix it."""

    def __init__(self, message: Msg | str, next: Iterable[str] = ()):
        super().__init__(message)
        self.next = list(next)

    @property
    def message(self) -> Msg | str:
        return self.args[0]


def emit(doc: Any) -> None:
    """The one JSON document on stdout (one line, key order kept)."""
    sys.stdout.write(json.dumps(doc, ensure_ascii=False, indent=None,
                                sort_keys=False, default=str) + "\n")
    sys.stdout.flush()


def _failure(e: BaseException) -> dict:
    """failure(e), even when the registry itself cannot load (a broken
    skill-pack.toml is reported through fail() too)."""
    try:
        return failure(e)
    except Exception:
        return {"code": "unclassified_error", "params": {"detail": str(e)}}


def failure_doc(e: BaseException, cmd: list[str]) -> dict:
    """{error, next, code, params[, subject]} for `e`; `cmd` is the command
    as run (["shop", "facts", "confirm", …])."""
    doc = {"error": str(e), "next": list(getattr(e, "next", None) or []),
           **_failure(e)}
    confirm_code = getattr(e, "confirm_code", None)
    if confirm_code is not None:
        quote = (" --relay-quote <their_words>"
                 if getattr(e, "need_quote", False) else "")
        doc["next"] = [f"{shlex.join(cmd)} --code {confirm_code} "
                       f"--relay-user <sender_id> --relay-at <iso_time>"
                       f"{quote}"]
    card = getattr(e, "card", None)
    if card is not None:                       # a card challenge: the card to post; no code anywhere
        # The verb the pack's own launcher runs (#268): a script path would run outside the launcher, with none of the host's state set, and the agent had to
        # type BRIDGE_TARGETS, ZYLOS_DIR and KIT_CARD_TARGET in front of it (seen on a client host, kit 0.130.0). The group and the targets file are the host's, read from its env files.
        doc["next"] = [f"save this document to FILE, then: {cmd[0] if cmd else config().cli} card post --from-refusal FILE --json "
                       f"(it prints the card's message_id; the group and everything else it needs are this host's own, nothing to set)",
                       f"{shlex.join(cmd)} --card <message_id>   (once the owner has clicked; never send the owner to the web console)"]
        doc["card"] = card
        image = getattr(e, "image", ())
        if image:                              # #542: a form takes no image block; `card post` sends this picture as its own message before the card
            doc["image"] = {"path": image[0], "alt": image[1]}
    subject = getattr(e, "subject", None)
    if subject is not None:
        doc["subject"] = subject
    return doc


def fail(e: BaseException, *, cmd: list[str], as_json: bool) -> int:
    """The one failure output of every verb; returns the exit code."""
    doc = failure_doc(e, cmd)
    try:
        from kit import usage                  # counts the refusal's code, never its words (#306); it cannot fail a failure
        usage.refusal(str(doc.get("code") or "unclassified_error"))
    except Exception:
        pass
    if as_json:
        emit(doc)
    else:
        print(f"error: {doc['error']}", file=sys.stderr)
        for c in doc["next"]:
            print(f"next: {c}", file=sys.stderr)
    return 2 if isinstance(e, SkillPackError) else 1


def skill_pack_version() -> str | None:
    """[skill_pack].version of skill-pack.toml, else <root>/VERSION, else the `version:` of SKILL.md's frontmatter
    (the release tag a host installs, which its adapter reads there; seen once, a pack versioned only in SKILL.md and its
    pyproject read as "unversioned"), else None."""
    cfg = config()
    return folder_version(cfg.root, cfg.raw)


def folder_version(root: Path, raw: dict) -> str | None:
    """`skill_pack_version` of the pack folder `root`, whose parsed skill-pack.toml is `raw` ({} when it has none)."""
    table = raw.get("skill_pack")
    v = table.get("version") if isinstance(table, dict) else None
    if v:
        return str(v)
    f = root / "VERSION"
    if f.is_file():
        return f.read_text(encoding="utf-8").strip()
    return skill_md_version(root / "SKILL.md")


def skill_md_version(path: Path) -> str | None:
    """The `version:` line of a SKILL.md frontmatter (between the first two `---` lines), unquoted, without a
    trailing comment; None when there is none."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            return None
        if line.startswith("version:"):
            v = line.split(":", 1)[1].split(" #", 1)[0].strip().strip("'\"")
            return v or None
    return None


# ---- argparse + main glue --------------------------------------------------

class Parser(argparse.ArgumentParser):
    """argparse whose usage errors are coded refusals (`usage`, exit 2), so
    a verb run with --json keeps its one document even when it is typed
    wrong. Its subparsers are Parsers too (argparse builds them from the
    parent's class). --help still prints help and exits 0."""

    def error(self, message: str):
        raise SkillPackError(msg("usage", f"{self.prog}: {message}",
                               prog=self.prog, detail=message),
                           [f"{self.prog} --help"])


def add_json_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true",
                        help="print one JSON document on stdout (errors "
                             "included) instead of text")


def run_main(fn: Callable[[list[str]], Any], argv: list[str], *,
             cmd: list[str], as_json_default: bool = False) -> int:
    """Run `fn(argv)`: a dict/list it returns is emitted as the one JSON
    document; an int is the exit code; None = 0 (it printed its own text).
    Any Exception goes through fail(); --json (before a literal `--`) or
    `as_json_default` picks the JSON failure. SystemExit (argparse) and
    KeyboardInterrupt pass through."""
    head = argv[:argv.index("--")] if "--" in argv else argv
    as_json = as_json_default or "--json" in head
    try:
        out = fn(argv)
    except Exception as e:
        return fail(e, cmd=cmd, as_json=as_json)
    if isinstance(out, bool):
        raise TypeError("run_main: fn returned a bool; return an exit code")
    if isinstance(out, int):
        return out
    if out is None:
        return 0
    emit(out)
    return 0
