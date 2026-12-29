"""What a generated scene's model is asked for, written from what the role decided (`generate.shot`): who is there, what happens from
which second to which, how the camera moves, what the product looks like, what must not be seen. The role says what is shot; how it is
told to a model is here, so that another model is another way of writing it and not another order.

    {"who": "...图1...", "steps": [{"from_s": 0, "to_s": 4, "does": "..."}], "camera": "...", "product": "...", "avoid": ["..."]}
    {"who": "...图1...", "motion": "walk_settle"}            the movement, camera and what to avoid of a card of motions.json

「图1」 is the scene's `source`, 「图2」 on are `generate.pictures` in their order. A source that is the first frame has no number: there
「图1」 is written as 「第一帧画面」, and 「图2」, where the clip also ends as a picture (`generate.last`), as 「最后一帧画面」.
"""

from __future__ import annotations

from videolib import motions

KEYS = ("who", "steps", "motion", "camera", "product", "avoid")
FRAMES = {"first_frame": {"图1": "第一帧画面"}, "first_last_frame": {"图1": "第一帧画面", "图2": "最后一帧画面"}}
CHANGES = "从图1开始，中间不跳，正好停在图2。产品照图2：形状、部件、颜色、花纹、长短和上面的字一处不改；人、衣服和地方从头到尾不变。"
SAME = "从头到尾是同一件产品：照图1，形状、部件、颜色、花纹、长短和上面的字一处不改。"


def said(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def card(motion: str) -> dict | None:
    return next((c for c in motions.book()["cards"] if c["id"] == motion), None)


def misfit(shot: object, seconds: float) -> str | None:
    """Why the words cannot be written from `shot`."""
    if not isinstance(shot, dict):
        return "`generate.shot` is an object"
    strange = sorted(set(shot) - set(KEYS))
    if strange:
        return f"`generate.shot` has unknown {', '.join(strange)}: it takes {', '.join(KEYS)}"
    if not said(shot.get("who")):
        return "`generate.shot.who` says who is there, where, and how they wear or hold the product"
    if ("steps" in shot) == ("motion" in shot):
        return "`generate.shot` says its `steps` or a `motion` card, one of them"
    for key in ("camera", "product"):
        if key in shot and not said(shot[key]):
            return f"`generate.shot.{key}` is empty"
    avoid = shot.get("avoid", [])
    if not isinstance(avoid, list) or not all(map(said, avoid)):
        return "`generate.shot.avoid` is a list of things not to be seen"
    if "motion" in shot:
        found = card(shot["motion"])
        if not found:
            return f"no card {shot['motion']} among the motions"
        return f"the card {shot['motion']} did not work when it was tried" if set(found["forms"].values()) == {"failed"} else None
    if "camera" not in shot:
        return "`generate.shot.camera` says how the camera stands or moves"
    steps, at = shot["steps"], 0.0
    if not isinstance(steps, list) or not steps:
        return "`generate.shot.steps` is empty"
    for step in steps:
        if not isinstance(step, dict) or not said(step.get("does")):
            return "every one of `generate.shot.steps` says what is done (`does`)"
        start, end = step.get("from_s"), step.get("to_s")
        if not _number(start) or not _number(end) or not at <= start < end <= seconds:
            return f"`generate.shot.steps` go one after the other, from_s before to_s, inside the scene's {seconds} s"
        at = end
    return None


def _ended(text: str) -> str:
    return text.strip().rstrip("。；;.")


def write(shot: dict, pictures: list[dict], mode: str) -> str:
    """`pictures`: the references after the scene's source. `mode`: `generate.media` (clips.MODES)."""
    found = card(shot["motion"]) if "motion" in shot else {}
    avoid = [*([found["avoid"]] if found else []), *shot.get("avoid", [])]
    kept = CHANGES if mode == "first_last_frame" else SAME
    lines = [f"{_ended(shot['who'])}。", kept + (f"{_ended(shot['product'])}。" if shot.get("product") else "")]
    lines += [f"图{n}：{_ended(p['shows'])}。" for n, p in enumerate(pictures, 2)]
    if found:
        lines.append(f"只做一个动作：{_ended(found['action'])}。做完停稳，一直到结束都不再动。")
    else:
        lines += [f"{s['from_s']:g}–{s['to_s']:g} 秒：{_ended(s['does'])}。" for s in shot["steps"]]
    lines.append(f"镜头：{_ended(shot.get('camera') or found['camera'])}。一镜到底，中间不切。")
    if avoid:
        lines.append(f"不许：{'；'.join(map(_ended, avoid))}。")
    said = "\n".join(lines)
    for number, name in FRAMES.get(mode, {}).items():
        said = said.replace(number, name)
    return said
