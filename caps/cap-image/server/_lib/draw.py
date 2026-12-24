"""What may be drawn, with which words, and under which grant. Pure: the pack's side holds the files, the money record and the
call.

The refusals and the prompt's framing are from ug/shared/video-creatives-skill-pack@34b95fbe:vidc/cast.py (still_prompt,
still_plan's refusal of a real person); who may be drawn is image.edit_order/1 x-rules, the grant rules spend.grant/1
x-rules."""

from __future__ import annotations

import datetime as dt

DRAWING = ("portrait", "still")
# What a portrait needs to be a clean first frame of a video, said after the order's own words.
FRAMING = "竖构图写实摄影，中景，正面平视，固定机位，嘴巴自然闭合，双手自然放在身前，人物位于画面中央，头顶到腰部入镜，脸部清晰。"
NO_TEXT = "无文字，无水印，无字幕。"


def _when(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


# A picture made on a rented machine (the item names its `lease`) is one frame of 2 s of H3 text to video. The words H3 reads, from
# ug/shared/video-creatives-skill-pack@0d4fefe2:vidc/cast.py (h3_still_prompt), the one found to look like a real person.
CLIP = ("integrated_multimodal_description: [Shot 1] Live-action, unpolished smartphone footage, natural documentary realism, "
        "a vertical 9:16 medium shot, {camera}. {what}. The shot is near-static with a very slight handheld sway; no phone, tripod "
        "or camera equipment is visible. {person}No captions, subtitles, logos, or on-screen text appear; every sign and label in "
        "the background is blank.{avoid}\n\noverall_soundscape: quiet room tone.\n\nnon_diegetic_music: N/A")
CLIP_PERSON = ("Soft natural light from the left lights one side of the face; the skin shows natural texture, visible pores, slightly "
               "uneven tone and faint shadows under the eyes, unretouched. One person only, head to waist in frame, square to the "
               "lens, hands resting and empty, eyes open and looking straight into the lens, a calm neutral expression and closed "
               "lips, not blinking or turning the head during the first two seconds. Nobody speaks. ")


# The same for a clip that starts as a picture: the order says the one small movement, everything else stays as that picture has it.
# Tried on one product: a slow tilt of the head kept it as it was to the end; a shake of the head changed its colour and length within a second.
CLIP_FROM = ("integrated_multimodal_description: [Shot 1] Live-action, unpolished smartphone footage, natural documentary realism, one "
             "uninterrupted take that starts exactly as the first frame. {what}. Same people, same faces, same clothes, same product, same room "
             "and same light as the first frame, start to end; every part of the product keeps the "
             "colour, the length and the shape it has in the first frame, none of it darker, yellower or longer, and nothing new comes into the "
             "picture. The camera is held still. Nobody speaks. No captions, subtitles, logos, or on-screen text appear.{avoid}\n\n"
             "overall_soundscape: quiet room tone.\n\nnon_diegetic_music: N/A")


def clip_prompt_of(item: dict) -> str:
    who = item["person"] == "ai"
    avoid = item.get("negative_prompt", "").strip()
    if item.get("from_picture"):
        return CLIP_FROM.format(what=item["prompt"].rstrip("。. "), avoid=f" Not in the picture: {avoid}" if avoid else "")
    return CLIP.format(camera="the camera at eye level directly in front of the person" if who else "the camera held still",
                       what=item["prompt"].rstrip("。. "), person=CLIP_PERSON if who else "Nobody speaks. ",
                       avoid=f" Not in the picture: {avoid}" if avoid else "")


def prompt_of(item: dict) -> str:
    """The words sent: the order's own; an invented person's portrait is also framed as a presenter still."""
    if item.get("lease"):
        return clip_prompt_of(item)
    if item["job"] != "portrait" or item["person"] != "ai":
        return item["prompt"]
    return item["prompt"].rstrip("。. ") + "。" + FRAMING + ("" if item.get("text_zone") else NO_TEXT)


def refusal(item: dict, now: str) -> tuple[str, str] | None:
    """(code, why) when the item is not made, whatever it would cost."""
    if item["job"] not in DRAWING:
        return "job_not_done_here", f"this capability does not do {item['job']} yet"
    person, consent, references = item.get("person"), item.get("consent"), item.get("references") or []
    if person not in ("ai", "real", "none"):
        return "person_unstated", "the order does not say whether the picture shows an invented person, a real one or nobody"
    if person == "real":
        if not (isinstance(consent, dict) and consent.get("record") and consent.get("person_ref")):
            return "consent_missing", "a real person's picture needs that person's authorization record"
        if consent.get("valid_until") and _when(consent["valid_until"]) <= _when(now):
            return "consent_expired", f"the authorization ended at {consent['valid_until']}"
        if not references:
            return "source_missing", "a real person's picture is their own photo, never drawn from words: references is empty"
        if len(references) > 1:
            return "references_unclear", "give the person's own photo alone: it is handed back as it is, nothing is composed"
        return None
    if consent is not None:
        return "consent_unexpected", "an authorization record is given for a picture the order calls not a real person's"
    if references:
        return "references_unsupported", "the provider named draws from words only, and nothing is drawn without the pictures named"
    return None


def plan(items: list[dict], now: str) -> list[dict]:
    out = []
    for item in items:
        row = {"item": item["item"], "take": item.get("take", 1)}
        no = refusal(item, now)
        if no:
            out.append({**row, "action": "refuse", "code": no[0], "why": no[1]})
        elif item["person"] == "real":
            out.append({**row, "action": "own_photo", "source": item["references"][0]})
        else:
            out.append({**row, "action": "generate", "prompt": prompt_of(item),
                        "negative_prompt": item.get("negative_prompt", ""), "size": item["size"]})
    return out


def pick_grant(grants: list[dict], *, request_id: str, amount: float, currency: str, spent: dict, now: str) -> dict:
    """The first grant that covers one call of `amount`, else why the last one for this request did not. `grants`: those of the role
    that wrote the order's request; `spent`: {grant id: what this capability's own record already counts under it}."""
    why = ("grant_missing", f"no grant covers request {request_id}")
    for g in grants:
        if g["scope"]["request_id"] != request_id:
            continue
        cap, valid, used = g["cap"], g["validity"], spent.get(g["id"], 0)
        if not _when(valid["start"]) <= _when(now) < _when(valid["end"]):
            why = ("grant_out_of_time", f"grant {g['id']} is not valid now")
        elif cap["currency"] != currency:
            why = ("grant_currency", f"grant {g['id']} is in {cap['currency']}, the price in {currency}")
        elif "unit_amount" in cap and amount > cap["unit_amount"] + 1e-9:
            why = ("grant_unit_price", f"one call costs {amount} {currency}, over grant {g['id']}'s {cap['unit_amount']}")
        elif used + amount > cap["amount"] + 1e-9:
            why = ("grant_over_cap", f"grant {g['id']} has {used} of {cap['amount']} {currency} used, one more call is {amount}")
        else:
            return {"grant": g["id"]}
    return {"grant": None, "code": why[0], "why": why[1]}
