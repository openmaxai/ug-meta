"""The host feedback entry point reports that the channel is unavailable."""

from __future__ import annotations

from .manifest import Manifest
from .zylos import Host


# TODO(agent-flow/engine#184): send to the UG project on Sentry
def feedback(m: Manifest, host: Host, title: str, body: str, kind: str = "complaint") -> dict:
    return {
        "ok": False,
        "code": "flow_host_feedback_unavailable",
        "retry": True,
        "text": "the feedback channel is not open yet: nothing was sent; keep it in the pack's outbox and send it again later",
    }
