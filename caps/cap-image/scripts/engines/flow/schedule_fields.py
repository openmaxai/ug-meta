"""Field checks shared by the runner and the host manifest checker."""

from __future__ import annotations

_REPR_LIMIT = 80
_CATCHUP = ("none", "latest")


def schedule_fields_problem(trigger: dict) -> str | None:
    """Why a schedule trigger's required fields or its catchup, overlap, tz or object are unusable."""
    required = ("cron", "tz", "object", "overlap", "catchup", "timeout_minutes")
    missing = [key for key in required if trigger.get(key) is None]
    if missing or trigger.get("catchup") not in _CATCHUP or trigger.get("overlap") != "skip" or not _tz_ok(trigger.get("tz")):
        return (f"cannot be run as written (missing {', '.join(missing) or '-'}"
                "; catchup none | latest, overlap skip, tz a name or {\"verb\": ...})")
    obj = trigger["object"]
    if not isinstance(obj, str) or not obj:
        return f"has an object {value_repr(obj)} that must be a non-empty string"
    return None


def value_repr(value: object) -> str:
    """A bounded representation for reporting values in schedule diagnostics."""
    return _truncate(repr(value))


def _truncate(text: str) -> str:
    if len(text) > _REPR_LIMIT:
        return f"{text[:_REPR_LIMIT]}... ({len(text)} characters)"
    return text


def cron_type_problem(line: object) -> str | None:
    if line is None:
        return "has no cron line"
    if not isinstance(line, str):
        return f"has a cron line {value_repr(line)} that must be a string"
    return None


def cron_error(error: ValueError) -> str:
    detail = str(error)
    if detail.endswith(" never fires"):
        return "never fires"
    return f"does not read ({_truncate(detail)})"


def string_list_problem(declaration: dict, field: str) -> str | None:
    value = declaration.get(field, [])
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        return f"has a {field} {value_repr(value)} that must be a list of strings"
    return None


def notify_problem(declaration: dict) -> str | None:
    if why := string_list_problem(declaration, "notify"):
        return f"{why}: it runs with the settles recipients"
    return None


def timeout_problem(timeout: object) -> str | None:
    """Why a supplied timeout is unusable. A task may leave it unset."""
    if timeout is not None:
        try:
            if isinstance(timeout, bool) or not 0 < float(timeout) < 10 ** 6:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            return f"has a timeout_minutes {value_repr(timeout)} that is no number of minutes above 0 (and below 10^6)"
    return None


def expect_within_problem(seconds: object) -> str | None:
    """Why a task's expect_within cannot be used. An unset value disables the check."""
    if seconds is not None and (isinstance(seconds, bool) or not isinstance(seconds, (int, float))
                                or not 0 < seconds < 10 ** 9):
        return f"has an expect_within {value_repr(seconds)} that is no number of seconds above 0"
    return None


def _tz_ok(tz: object) -> bool:
    return (isinstance(tz, str) and bool(tz)) or (isinstance(tz, dict) and isinstance(tz.get("verb"), str) and
                                                   bool(tz["verb"]))
