"""Tool `reader_classify` (tools.json): each picture's ratio class and layout class from what the reader measured.
Protocol 12.22: reached only through protocol/tools/server_call.py."""

from __future__ import annotations

from ._lib import classify


def run(args: dict) -> dict:
    n = classify.numbers()
    return {"classes": {key: classify.classes(doc, n) for key, doc in args["pictures"].items()}}
