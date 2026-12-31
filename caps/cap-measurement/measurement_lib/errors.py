"""A refusal the caller can act on (protocol 12.9: code, error, next)."""

from __future__ import annotations


class Refused(Exception):
    extra: dict = {}          # more keys of the refusal's result document (doctor: its checks)

    def __init__(self, code: str, error: str, next: list[str] | None = None, **params):
        super().__init__(error)
        self.code, self.error, self.next, self.params = code, error, next or [], params
