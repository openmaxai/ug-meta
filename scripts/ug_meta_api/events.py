"""How far a lead from an instant form got, told to the client's dataset (Meta's "conversion leads" for a CRM). A lead is named by Meta's
own number only: no name, no email, no phone. Which stages, their names and when one is sent are the caller's.

Meta counts an event sent with a test code like any other: test with a stage that is true."""

from datetime import datetime

from .graph import MetaError, Unknown

MOST = 1000                    # events in one request
OLDEST = 7 * 86400             # seconds; one older event and Meta takes none of the request


def stage(lead_id, name, at: datetime, source):
    """One event: this lead reached the stage `name` at `at` (with its offset; after the lead was sent, or Meta drops it). `source`: what
    the client keeps its leads in. The same stage of the same lead always has the same event_id,
    whatever its time."""
    lead_id = str(lead_id)
    if not (lead_id.isascii() and lead_id.isdigit() and 15 <= len(lead_id) <= 17):
        raise ValueError("lead_id is Meta's number of the lead, 15 to 17 digits")
    if not str(name).strip() or not str(source).strip():
        raise ValueError("a stage needs its name and where it comes from")
    if at.utcoffset() is None:
        raise ValueError("the time needs its offset")
    when = int(at.timestamp())
    return {"event_name": name, "event_time": when, "action_source": "system_generated", "event_id": f"{lead_id}.{name}",
            "user_data": {"lead_id": int(lead_id)}, "custom_data": {"event_source": "crm", "lead_event_source": source}}


def send(meta, dataset, events, save, *, test_code=None):
    """Sends them and answers those Meta did not take: [{"event_id", "code": "too_old" | "refused", "why"}]. `save` gets the event_ids of
    each part as soon as Meta has it: keep them, and do not send them again. One bad event makes Meta refuse all that came with it, so the
    rest is sent without it. A token, a limit or no answer is raised; what was saved by then has arrived."""
    oldest, out, fresh = meta.now() - OLDEST, [], []
    for e in events:
        if e["event_time"] < oldest:
            out.append({"event_id": e["event_id"], "code": "too_old", "why": "Meta 只收 7 天以内的"})
        else:
            fresh.append(e)
    parts = [fresh[i:i + MOST] for i in range(0, len(fresh), MOST)]
    while parts:
        part = parts.pop(0)
        try:
            got = meta.post(f"{dataset}/events", {"data": part, **({"test_event_code": test_code} if test_code else {})})
        except MetaError as x:
            if x.fatal or x.throttled or x.status == 429 or x.gone:      # a bare 429 carries no code for `throttled`
                raise
            if len(part) == 1:
                out.append({"event_id": part[0]["event_id"], "code": "refused", "why": x.text})
            else:
                half = len(part) // 2
                parts[:0] = [part[:half], part[half:]]
            continue
        if got.get("events_received") != len(part) and not str(got.get("id", "")).startswith("dry"):      # "dry": how a dry run answers
            raise Unknown("Meta 没说全收到了，先在事件管理工具里看过再说")
        save([e["event_id"] for e in part])
    return out
