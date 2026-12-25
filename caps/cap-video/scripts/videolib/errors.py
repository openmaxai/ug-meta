"""A refusal the pack names (protocol 12.9): printed as {ok: false, code, error, next, params}, exit 2."""

from __future__ import annotations

CLI = "openmax-video"                # the command a `next` names: on a host it runs the verbs in the pack's own environment


class Refused(Exception):
    def __init__(self, code: str, error: str, next_: list[str] | None = None, **params):
        super().__init__(error)
        self.code, self.error, self.next, self.params = code, error, next_ or [], params


class ProviderError(Refused):
    """What a gateway that makes pictures for money, or asking it, came to; one of the five below."""


class Unset(ProviderError):
    """This install does not say where the gateway is, or says it wrongly: a person sets it."""


class Later(ProviderError):
    """The gateway cannot be used now, or the task is not done: nothing is lost, it is asked again later."""


class NotTaken(Later):
    """The request surely did not become a task: nothing is billed, the same one may be sent again later."""


class Barred(ProviderError):
    """The account may not have this. A person settles it; asking again is no use."""


def waits_for(e: ProviderError) -> str:
    """Who ends the wait: `later` when asking again is enough, `person` when somebody has a key, a cap or a price to settle."""
    return "later" if isinstance(e, Later) else "person"


class Failed(ProviderError):
    """This request or task made nothing. Another try is a new request."""


def warning(code: str, **params) -> dict:
    """One thing worth saying that did not stop the verb: {code, params}."""
    return {"code": code, "params": params} if params else {"code": code}
