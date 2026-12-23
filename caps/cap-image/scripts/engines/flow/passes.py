"""Multi-pass sending (agent-flow/engine#2, split list v2 note 483510 row B6, item 7).

Some rows can only go out once an object an earlier row makes exists: the pack's `plan_item` refuses or defers such a row
until then (one row a pass, a child after its parent). `run` sends again while that is worth it:

    out, rc = passes.run(send_pass, more, max_passes=N)

  send_pass(n) -> (doc, rc)   one send of the pack's executor (an `apply(..., send=True)`; the kit's until v0.5.0), built
                              by the pack: the writer is built again for each pass, every row is planned, claimed, sent once, read back and
                              recorded as when it runs alone. `n` counts from 1.
  more() -> bool              the pack's: is there an approved row another pass could send now (its parent confirmed)?
  max_passes                  the pack's bound, a positive integer; the engine has no default (missing:
                              flow_passes_param_missing; anything else: flow_passes_param_bad, as is a hook that is not
                              callable).

A pass that confirmed nothing, a pass that exited non-zero (a row failed or unknown, the run stopped), or `more()` false is
the last; nothing is retried. Reaching max_passes while `more()` is still true ends the run too and the document says so
(`passes_exhausted`: flow_passes_exhausted, {max_passes}); the rows left stay approved for the next run, so it exits 0.

One document comes out: the last pass's, with `items` holding each row as the last pass that saw it (by id, in id order),
the counts over the whole run (`go`, confirmed, failed, unknown, skipped), `passes`, and the summary `message` /
`message_code` (flow_passes_sent, {passes, sent, confirmed, failed, unknown, skipped}). The last pass's `stopped` stays. Its
exit code is 1 when a row failed or read unknown or a pass stopped, else 0. A pass whose document has no `items` (a refusal
of the whole run, e.g. the executor's lock) is returned as it came, with its exit code.

Engine only: stdlib, no channel words; what a parent is and when a child may go is the pack's (`plan_item`, `more`).

Test: tests/test_flow_passes.py.
"""

from __future__ import annotations

from typing import Callable

from engines.flow.refusal import Refused

SendPass = Callable[[int], "tuple[dict, int]"]
More = Callable[[], bool]
OUTCOMES = ("confirmed", "failed", "unknown", "skipped")


def _check(send_pass: object, more: object, max_passes: object) -> int:
    if max_passes is None:
        raise Refused("flow_passes_param_missing", "max_passes is the pack's: the engine has no default",
                      {"param": "max_passes"})
    if not isinstance(max_passes, int) or isinstance(max_passes, bool) or max_passes < 1:
        raise Refused("flow_passes_param_bad", f"max_passes is a positive integer, not {max_passes!r}",
                      {"param": "max_passes", "value": repr(max_passes)})
    for name, hook in (("send_pass", send_pass), ("more", more)):
        if not callable(hook):
            raise Refused("flow_passes_param_bad", f"{name} is a function, not {hook!r}",
                          {"param": name, "value": repr(hook)})
    return max_passes


def run(send_pass: SendPass, more: More, *, max_passes: int | None) -> tuple[dict, int]:
    """Passes of the executor until one sends nothing new, fails, or `more()` says no; one document and its exit code."""
    bound = _check(send_pass, more, max_passes)
    items: dict = {}
    last: dict = {}
    n, rc, exhausted = 0, 0, False
    while True:
        n += 1
        doc, rc = send_pass(n)
        if not isinstance(doc, dict) or "items" not in doc:
            return doc, rc
        last = doc
        items.update({i["id"]: i for i in doc["items"]})
        confirmed = any(i.get("outcome") == "confirmed" for i in doc["items"])
        if rc != 0 or not confirmed or not more():
            break
        if n >= bound:
            exhausted = True
            break
    final = [items[k] for k in sorted(items)]
    counts = {k: sum(1 for i in final if i.get("outcome") == k) for k in OUTCOMES}
    sent = sum(1 for i in final if "outcome" in i)
    params = {"passes": n, "sent": sent - counts["skipped"], **counts}
    text = (f"{n} pass(es): sent {params['sent']} row(s): {counts['confirmed']} confirmed, {counts['failed']} failed, "
            f"{counts['unknown']} unknown")
    out = {**last, "items": final, "go": sent, **counts, "passes": n, "message": text,
           "message_code": {"code": "flow_passes_sent", "params": params}}
    if exhausted:
        out["passes_exhausted"] = Refused("flow_passes_exhausted", f"stopped after max_passes {bound}; the rows left "
                                          f"stay approved for the next run", {"max_passes": bound}).doc()
    bad = counts["failed"] or counts["unknown"] or "stopped" in last or "stopped_code" in last
    return out, 1 if bad else 0
