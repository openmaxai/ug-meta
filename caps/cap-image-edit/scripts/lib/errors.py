"""A refusal the pack names (protocol 12.9): printed as {ok: false, code, error, next, params}, exit 2."""

from __future__ import annotations


class Refused(Exception):
    def __init__(self, code: str, error: str, next_: list[str] | None = None, **params):
        super().__init__(error)
        self.code, self.error, self.next, self.params = code, error, next_ or [], params
