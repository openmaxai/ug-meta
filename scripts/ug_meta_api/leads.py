"""Instant forms, their test leads, and the audience of the people who sent one. A form and its leads are asked with a Page access token:
give Meta that token. Which questions, which privacy page and how long back are the caller's.

A lead's fields hold what a person typed: keep them out of logs and messages."""

from .graph import Unknown

FIELDS = "id,created_time,ad_id,form_id,field_data"
SENT = "lead_generation_submitted"


def form_body(name, questions, locale, privacy_url, privacy_text, site, *, review, thank_you=None):
    """The body of a new form; post it to <page>/leadgen_forms. A question is Meta's name of a field it fills in itself ("PHONE") or a dict
    {"key", "label", "options"?: [text]} of our own. `site`: where the button after sending leads. `review`: the person confirms what they
    typed before it is sent (Meta's "higher intent"). `thank_you`: Meta's thank_you_page, as it takes it."""
    if not questions or isinstance(questions, str):
        raise ValueError("a form needs the list of its questions")
    if not str(privacy_url).startswith("https://") or not str(site).startswith("https://"):
        raise ValueError("the privacy page and the site are https addresses")
    if len(privacy_text) > 70:
        raise ValueError("the text of the privacy link is at most 70 characters")
    asked = []
    for q in questions:
        if isinstance(q, str):
            asked.append({"type": q})
            continue
        if not q.get("key") or not q.get("label"):
            raise ValueError("a question of our own needs a key and a label")
        own = {"type": "CUSTOM", "key": q["key"], "label": q["label"]}
        if q.get("options"):
            own["options"] = [{"value": o, "key": o} for o in q["options"]]
        asked.append(own)
    body = {"name": name, "locale": locale, "questions": asked, "privacy_policy": {"url": privacy_url, "link_text": privacy_text},
            "follow_up_action_url": site, "is_optimized_for_quality": bool(review)}
    if thank_you:
        body["thank_you_page"] = dict(thank_you)
    return body


def forms(meta, page):
    """The forms of a Page."""
    return meta.all(f"{page}/leadgen_forms", fields="id,name,status,locale")


def read(lead):
    """A lead as Meta gives it: lead_id (a string), created_time with its offset, form_id, ad_id ("" for a test lead or one no ad brought),
    fields {name: [values]}."""
    made = str(lead.get("created_time") or "")
    if not lead.get("id") or not made:
        raise Unknown("Meta 给的线索不完整，下一轮再读")
    if len(made) > 5 and made[-5] in "+-":                  # "+0000" -> "+00:00"
        made = made[:-2] + ":" + made[-2:]
    return {"lead_id": str(lead["id"]), "created_time": made, "form_id": str(lead.get("form_id") or ""), "ad_id": str(lead.get("ad_id") or ""),
            "fields": {f["name"]: list(f.get("values") or []) for f in lead.get("field_data") or []}}


def send_test(meta, form, answers=None):
    """Its lead_id. Meta keeps one test lead a form: delete the old one first. `answers` {field name: text}; without them Meta fills it in."""
    body = {"field_data": [{"name": k, "values": [v]} for k, v in answers.items()]} if answers else {}
    got = meta.post(f"{form}/test_leads", body).get("id")
    if not got:
        raise Unknown("Meta 没给出测试线索的编号，先读回再说")
    return str(got)


def tests(meta, form):
    """The form's test leads. A test lead stands among the real ones too (<form>/leads); one sent with `answers` looks like a real one there."""
    return [read(x) for x in meta.all(f"{form}/test_leads", fields=FIELDS)]


def delete(meta, lead_id):
    """Removes a test lead."""
    got = meta.call("DELETE", str(lead_id))
    if not (got.get("success") or got.get("id")):          # "id": how a dry run answers
        raise Unknown("Meta 没确认删掉，先读回再说")


def audience_body(name, forms, *, days):
    """The body of a custom audience of the people who sent one of these forms in the last `days` (Meta keeps at most 90); post it to
    <account>/customaudiences. To leave them out of an ad set, give structure.ad_set
    targeting={"excluded_custom_audiences": [{"id": its number}]}."""
    if not forms or isinstance(forms, str):
        raise ValueError("an audience needs the list of its forms")
    if type(days) is not int or not 1 <= days <= 90:
        raise ValueError("days is 1 to 90")
    rule = {"event_sources": [{"id": str(f), "type": "lead"} for f in forms], "retention_seconds": days * 86400,
            "filter": {"operator": "and", "filters": [{"field": "event", "operator": "eq", "value": SENT}]}}
    return {"name": name, "prefill": 1, "rule": {"inclusions": {"operator": "or", "rules": [rule]}}}
