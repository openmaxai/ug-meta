"""A refusal the pack recognises (protocol 12.9): a code the caller branches on, one sentence, and what would fix it."""

from __future__ import annotations


class Refusal(Exception):
    def __init__(self, code: str, error: str, next_: list[str] | None = None, **params):
        super().__init__(error)
        self.code, self.error, self.next, self.params = code, error, list(next_ or []), params


def warning(code: str, message: str, **params) -> dict:
    """Something worth saying that did not stop the verb, as the result document carries it."""
    return {"code": code, "message": message, **({"params": params} if params else {})}
