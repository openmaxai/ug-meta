"""What people read, in the language the shop chose (`language` in the settings). The code holds the Chinese; `words.en.json` beside this file holds
the English of each sentence. A shop whose settings name no language was set up before there was a choice and goes on in Chinese."""

import json
import re
from pathlib import Path

LANGUAGES = ("en", "zh")
NEW = "en"                              # what a shop set up from now on gets when its settings do not say
JOIN = "\uff1b"                         # what the library puts between two of its sentences
MANY = re.compile(r"\{(\w+)\}([^{}\[]*)\[([^|\]]*)\|([^\]]*)\]")          # "{n} [ad|ads]"
_at = {"language": "zh", "book": {}, "theirs": ({}, ())}
CJK = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")


def use(language):
    """From here on this program speaks it. None: Chinese, as before there was a choice."""
    language = language or "zh"
    if language == "en" and not _at["book"]:
        _at["book"] = json.loads(Path(__file__).with_name("words.en.json").read_text("utf-8"))
        rows = json.loads(Path(__file__).with_name("words.lib.en.json").read_text("utf-8"))
        # the longest first: "{} 秒，要求 {}" would also fit a sentence that says more
        _at["theirs"] = rows, [(re.compile("(.*?)".join(map(re.escape, k.split("{}"))), re.S), v) for k, v in sorted(rows.items(), key=lambda kv: -len(kv[0])) if "{}" in k]
    _at["language"] = language


def spoken():
    """The language it speaks now, for a library that has words of its own."""
    return _at["language"]


def tr(text, /, **values):
    """The sentence in the shop's language, with the values in it. A sentence with no English stays as it is; the tests let none through."""
    if _at["language"] == "en":
        text = MANY.sub(lambda m: f"{{{m[1]}}}{m[2]}{m[3] if values.get(m[1]) == 1 else m[4]}", _at["book"].get(text, text))
    return text.format(**values) if values else text


def theirs(said):
    """What the Meta library said in Chinese (a refusal, why a file does not fit), in the shop's language: a text, or lists and dicts of them. Called
    where the library's words come in, before they stand beside a name or a path of the shop's: only a text that is the library's from end to end is
    changed. `words.lib.en.json` holds the sentences, {} for what the library puts in; the tests hold it against the library."""
    if _at["language"] != "en":
        return said
    if isinstance(said, dict):
        return {k: theirs(v) for k, v in said.items()}
    if isinstance(said, (list, tuple)):
        return [theirs(v) for v in said]
    if not isinstance(said, str) or not CJK.search(said):
        return said
    whole = _at["theirs"][0]
    if said in whole:
        return whole[said]
    parts = said.split(JOIN)
    new = [_sentence(x) for x in parts]
    return said if new == parts else whole[JOIN].join(new)


def _sentence(said):
    whole, patterns = _at["theirs"]
    if said in whole:
        return whole[said]
    for pattern, english in patterns:
        if m := pattern.fullmatch(said):
            return english.format(*map(_sentence, m.groups()))          # what the library put in may be a sentence of its own
    return said
