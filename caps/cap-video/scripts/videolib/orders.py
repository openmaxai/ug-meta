"""`import creative.order/1`, and `export shelf.delivery/1 --batch`: an order is made from the client's own files.

This pack cuts the files the order lists, draws the subtitles, the legal bar and, where the order says so, the AI mark over them,
and puts each finished video on the shelf with its delivery note. It speaks no line and draws no picture; where a scene `speaks`,
the person of its picture is made to say the order's voiceover by the video gateway, paid under the role's grant (takes.py). What each video
is comes from the order's `creatives[]` (which file, from where, how long, what is written, per channel): this pack chooses no
source and writes no word of its own. Whatever is not made is said in `not_made`, with why.

`$VIDEO_DATA_DIR/orders/<batch>/state.json` keeps the order as taken and what was made of it: a batch id names one order once and
for all, and an item made once is never made again.

New code, from the order contract's own rules (protocol/contracts/creative.order-1.schema.json).
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
from pathlib import Path

from videolib import clips, contracts, db, gateway, made as bought, money, render, shelf, takes
from videolib.errors import CLI, Refused

CONTRACT = "creative.order/1"
MAKER = contracts.PACK


def _dir(batch: str) -> Path:
    return db.data_dir() / "orders" / hashlib.sha256(batch.encode("utf-8")).hexdigest()[:16]


def _load(batch: str) -> dict | None:
    path = _dir(batch) / "state.json"
    return json.loads(path.read_text("utf-8")) if path.is_file() else None


def _save(state: dict) -> None:
    path = _dir(state["order"]["batch"]) / "state.json"
    data = (json.dumps(state, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    contracts.put(path, data)


@contextlib.contextmanager
def _alone(batch: str):
    """One run of a batch at a time, the next one waits: two at once would each pay for the same take."""
    folder = _dir(batch)
    if not folder.is_dir():
        yield
        return
    with open(folder / "lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        yield


def _withdrawn(batch: str) -> bool:
    return (_load(batch) or {}).get("withdrawn", True)


def _keep(state: dict) -> None:
    """What a run made so far. The order may have been withdrawn while it waited, and stays so."""
    _save({**state, "withdrawn": _withdrawn(state["order"]["batch"])})


def _forms() -> set[str]:
    """The ids of every recipe form this pack has written (`export recipe/2`)."""
    found = set()
    for path in (db.data_dir() / "recipes").glob("*.json"):
        found |= {f["id"] for f in json.loads(path.read_text("utf-8"))["forms"]}
    return found


def take(path: Path) -> dict:
    doc, sha = contracts.read(path, CONTRACT)
    broken = contracts.contract_rules.problems(CONTRACT, doc)
    if broken:
        raise Refused("invalid_document", f"{path} is not a {CONTRACT}: {'; '.join(broken[:5])}", file=str(path), contract=CONTRACT)
    batches = [o["batch"] for o in doc["orders"]]
    if len(set(batches)) != len(batches):
        raise Refused("invalid_document", f"{path} names a batch twice", file=str(path), contract=CONTRACT)
    forms, answered = _forms(), []
    for order in doc["orders"]:
        batch, recipe = order["batch"], order.get("recipe")
        held = _load(batch)
        if held and held["order"] != order:
            answered.append({"batch": batch, "ok": False, "reason": "this batch id already names another order"})
        elif not shelf.CLEAN_ID.fullmatch(order["product"]):
            answered.append({"batch": batch, "ok": False, "reason": f"{order['product']!r} cannot be a folder on the shelf"})
        elif recipe and not recipe["contract"].startswith("recipe/"):      # an image's or a white board's form: its order
            answered.append({"batch": batch, "ok": False,
                             "reason": f"a {recipe['contract']} order is for another capability"})
        elif "creatives" not in order and (recipe["producer"] != contracts.PACK or recipe["form_id"] not in forms):
            # with `creatives` the order itself says what each video is, and `recipe` is a record only
            answered.append({"batch": batch, "ok": False,
                             "reason": f"no recipe form {recipe['form_id']} of {recipe['producer']} here"})
        else:
            _save({**(held or {"made": {}}), "order": order, "producer": doc["producer"], "withdrawn": False})
            answered.append({"batch": batch, "ok": True})
    for path_ in (db.data_dir() / "orders").glob("*/state.json"):        # an order its producer no longer lists is withdrawn
        state = json.loads(path_.read_text("utf-8"))
        if state["producer"] == doc["producer"] and state["order"]["batch"] not in batches:
            if not state["withdrawn"]:
                _save({**state, "withdrawn": True})
            dropped = takes.cancel(path_.parent / "takes") + clips.cancel(path_.parent / "clips")      # again: what was being made has ended
            if not state["withdrawn"]:
                answered.append({"batch": state["order"]["batch"], "ok": True, "withdrawn": True, **({"canceled": dropped} if dropped else {})})
    return {"file": {"path": str(path), "sha256": sha}, "orders": answered}


def find_sources(wanted: list[str], folders: list[Path]) -> dict[str, Path]:
    """{sha256: file} for the listed files found under `folders`; what this pack put on a shelf itself is not a source."""
    left, found = set(wanted), {}
    for folder in folders:
        root = folder.expanduser().resolve()
        if not root.is_dir():
            raise Refused("folder_missing", f"{root} is not a folder", dir=str(root))
        for path in sorted(root.rglob("*")):
            if not left:
                return found
            if path.is_file() and path.relative_to(root).parts[0] != "finished":
                sha = contracts.file_sha(path)
                if sha in left:
                    found[sha] = path
                    left.discard(sha)
    return found


def _not_made(count: int, reasons: list[str]) -> list[dict]:
    """The missing creatives by reason: what failed, then what the order never described."""
    rows: dict[str, int] = {}
    for reason in reasons[:count]:
        rows[reason] = rows.get(reason, 0) + 1
    if count > len(reasons):
        rows["the order does not say what these are"] = count - len(reasons)
    return [{"count": n, "reason": reason} for reason, n in rows.items()]


def _cut(item: dict) -> str:
    """What makes two videos the same one: the channel, the frame and what plays, whatever they are called."""
    told = {k: item.get(k) for k in ("channel", "size", "scenes", "legal", "voiceover", "ai_label")}
    told.update({k: item[k] for k in ("callouts", "cta", "music", "scene_sound", "ai_mark") if k in item})    # only where said: older cuts keep their code
    return hashlib.sha256(json.dumps(told, sort_keys=True).encode("utf-8")).hexdigest()


def _beyond(item: dict) -> str | None:
    """What the order asks for and this pack cannot do yet: said, never left out in silence."""
    if item.get("sounds"):
        return "it asks for `sounds` put at chosen moments: not made here yet"
    if item.get("level_sound"):
        return "it asks for `level_sound`: the pieces' own sounds are not levelled here yet"
    for i, scene in enumerate(item["scenes"], 1):
        if scene.get("motion"):
            return f"scene {i} names a motion card in `motion`: here a card goes in `generate.shot.motion`"
        if scene.get("action") and not scene.get("speaks"):
            return f"scene {i} has an `action` and does not speak: here a silent movement is ordered with `generate`"
        for key in ("continues", "redo"):
            if (scene.get("generate") or {}).get(key):
                return f"scene {i} says `generate.{key}`: not made here yet"
    return None


def _uses(item: dict) -> list[str]:
    """The sha256 of every file one video is made from."""
    return _pictures(item) + ([item["voiceover"]] if item.get("voiceover") else [])


def _pictures(item: dict) -> list[str]:
    """The sha256 of everything one video shows."""
    return [sha for s in item["scenes"] for sha in render.pictures(s)]


def _clients(order: dict) -> list[str]:
    """The client's files a video can be made of: the order's `sources` without its music."""
    music = {c["music"]["source"] for c in order.get("creatives", []) if c.get("music")}
    return [s for s in order["sources"] if s not in music]


def _misfit(item: dict, order: dict, others: dict) -> str | None:
    """Why a video does not use what the order names: its voiceover, and at least one of the client's files. A person speaking
    from a portrait counts as the client's own: the portrait comes from the client's photo or recording, which the order lists
    in `sources` (the delivery note declares those, and a note must declare one)."""
    voices = {v["sha256"] for v in order.get("voiceovers", [])}
    voice = item.get("voiceover")
    if voices and voice not in voices:
        return "the order has voiceovers and this video uses none of them"
    if voice and voice not in voices:
        return "the voiceover is not one the order names"
    clients = _clients(order)
    if not any(sha in clients for sha in _pictures(item)):
        if not takes.speaking(item):
            return "it uses none of the client's files"
        if not clients:
            return ("it uses none of the client's files, and the order's `sources` is empty: list there the client's photo or "
                    "recording the speaking portrait comes from")
    if voice and others[voice]["seconds"] > sum(s["seconds"] for s in item["scenes"]) + 0.2:
        return "the voiceover is longer than the cut"
    return None


def _refusal(item: dict, order: dict, files_: dict[str, Path], others: dict) -> str | None:
    """Why a video cannot be made as the order says it, whatever is paid."""
    why = _beyond(item) or _misfit(item, order, others)
    if not why and takes.speaking(item):
        why = takes.misfit(item, files_, others.get(item.get("voiceover"), {}).get("seconds"))
    if not why and clips.generated(item):
        why = clips.misfit(item, files_)
    return why


def _short(studio: takes.Studio, spoken: list, maker: clips.Studio, shown: list) -> clips.Waiting | None:
    """Whether the gateway's cap of the month pays for everything of this order still to be asked for: an order is not half made.
    What cannot be told here is said where the piece is asked for."""
    try:
        (a, said), (b, also) = studio.unasked(spoken), maker.unasked(shown)
    except Refused:
        return None
    why = gateway.short(said or also, a + b)
    return clips.Waiting(why) if why else None


def make(batch: str, *, shelf_dir: Path, sources: list[Path], hub: Path | None, only: list[str] | None = None) -> dict:
    """`only`: the ids of the creatives to make in this run, the others stay for a later one."""
    with _alone(batch):
        return _make(batch, shelf_dir=shelf_dir, sources=sources, hub=hub, only=only)


def _make(batch: str, *, shelf_dir: Path, sources: list[Path], hub: Path | None, only: list[str] | None) -> dict:
    state = _load(batch)
    if state is None:
        raise Refused("order_unknown", f"no order {batch} was taken", [f"{CLI} import creative.order/1 <file>"],
                      batch=batch)
    if state["withdrawn"]:
        raise Refused("order_withdrawn", f"order {batch} was withdrawn: nothing more is made of it", batch=batch)
    order, made = state["order"], state["made"]
    items = order.get("creatives", [])
    strange = sorted(set(only or []) - {i["id"] for i in items})
    if strange:
        raise Refused("creative_unknown", f"order {batch} has no creative {', '.join(strange)}", batch=batch)
    later = list(dict.fromkeys(i["id"] for i in items if only and i["id"] not in only))
    items = [render.marked(i, order["market"]) for i in items if i["id"] not in later]
    others, lost_others = bought.find(order, hub)
    found = find_sources(order["sources"], sources or [shelf_dir])
    unread = [s for s in order["sources"] if s not in found]
    ready: list[tuple[dict, Path]] = []
    whole = None                                                        # why nothing at all is made
    failed: list[dict] = []                                             # described versions that could not be made
    waiting: set[str] = set()                                           # reasons that say "not yet", not "never"
    studio = takes.Studio(order, _dir(batch) / "takes", lambda: _withdrawn(batch))
    maker = clips.Studio(order, _dir(batch) / "clips", lambda: _withdrawn(batch))
    counted = {row["id"] for row in made.values()}
    cuts = {row["cut"] for row in made.values()}
    if unread or lost_others:
        whole = f"{len(unread) + lost_others} of the order's files cannot be read here: nothing is made in their place"
    elif not items:
        whole = "the order says no `creatives`: what each video is was not decided"
    files_ = {**found, **{sha: o["path"] for sha, o in others.items()}}
    todo = [] if unread or lost_others else [i for i in items if f"{i['id']}/{i['channel']}" not in made]
    fit = [(i, files_) for i in todo if not _refusal(i, order, files_, others)]
    spoken_, shown = [j for j in fit if takes.speaking(j[0])], [j for j in fit if clips.generated(j[0])]
    studio.short = maker.short = _short(studio, spoken_, maker, shown)
    studio.start(spoken_)
    maker.start(shown)
    for item in todo:
        if _cut(item) in cuts:                                          # never padded with copies
            failed.append({"id": item["id"], "channel": item["channel"], "ok": False, "reason": "the same cut as another one"})
            continue
        why = _refusal(item, order, files_, others)
        if why:
            failed.append({"id": item["id"], "channel": item["channel"], "ok": False, "reason": why})
            continue
        try:
            spoken, tried, missed = studio.make(item, files_) if takes.speaking(item) else ({}, [], [])
            if clips.generated(item):
                made_, tried_, missed_ = maker.make(item, files_)
                spoken, tried, missed = {**spoken, **made_}, tried + tried_, missed + missed_
            video = render.video(item, files_, [*order["sources"], *others], _dir(batch), *([spoken] if spoken else []))
            ready.append((item, video, tried, missed))
            counted.add(item["id"])
            cuts.add(_cut(item))
        except Refused as e:
            waits = isinstance(e, (takes.Waiting, clips.Waiting))
            if waits:
                waiting.add(e.error)
            failed.append({"id": item["id"], "channel": item["channel"], "ok": False, "reason": e.error,
                           **({"code": e.code, "waiting": e.waits_for} if waits else {})})
    later = [] if whole else [i for i in later if i not in counted]      # nothing of it can be made: no "later" either
    short = order["count"] - len(counted) - len(later)
    lost = {r["id"]: r["reason"] for r in failed if r["id"] not in counted}
    not_made = _not_made(short, [whole] * short if whole else list(lost.values())) if short > 0 else []
    said = [r for r in not_made if r["reason"] not in waiting]          # a note says what will not come, not what is waited for
    about = {"request_id": order["request"]["request_id"], "order_batch": batch}
    spend = money.spend_of(batch)
    files, warnings = [], studio.warnings + maker.warnings
    for item, video, tried, missed in ready:
        used = list(dict.fromkeys(sha for sha in _pictures(item) if sha in order["sources"]))
        used = used or _clients(order)                           # a speaking portrait: what the order says it comes from
        extra = {"sources": used, "made_at": contracts.stamp(), **about, "spend": spend}
        if order.get("recipe"):
            extra["recipe"] = {"form": order["recipe"]["form_id"]}
        if said:
            extra["not_made"] = said
        missed = missed + [{"check": "proves", "detail": f"not checked (没查): whether scene {i} proves {s['proves']!r}"}
                           for i, s in enumerate(item["scenes"], 1) if s.get("proves")]
        if missed:
            extra["warnings"] = missed                                  # checks it did not pass, or that were not made
        from_ai = {*order.get("ai_sources", []), *(sha for sha, o in others.items() if o["ai_generated"])}
        if tried or from_ai & {*_uses(item), (item.get("music") or {}).get("source")}:
            extra["ai_generated"] = True                                # a generated take, or a used voice or picture says it is
        done = shelf.export(video, product=order["product"], platform=item["channel"], shelf_dir=shelf_dir, maker=MAKER, extra=extra)
        made[f"{item['id']}/{item['channel']}"] = {"id": item["id"], "channel": item["channel"], "creative": done["creative"],
                                                   "cut": _cut(item), "ai_label_shown": item["ai_label"], "checks": done["film_checks"],
                                                   "file": str(Path(done["folder"]) / done["video"])}
        _keep(state)                                                    # each one is kept as soon as it is on the shelf
        files += done["files"]
        warnings += done["warnings"]
    if ready:
        state["said"] = {"not_made": said, "spend": spend, "files": []}  # the creatives' own notes carry it
        _keep(state)
    elif said and {"spend": spend, **state.get("said", {}), "files": 0} != {"not_made": said, "spend": spend, "files": 0}:
        doc = {"maker": MAKER, "made_at": contracts.stamp(), "not_made": said, **about, "spend": spend}
        key = hashlib.sha256(batch.encode("utf-8")).hexdigest()[:12]
        files = contracts.deliver(shelf.CONTRACT, doc, out=None, hub=hub, key=key)
        state["said"] = {"not_made": said, "spend": spend, "files": files}
        _keep(state)
    elif said:                                                          # said already, nothing new: no new revision
        files = [{**f, "written": False} for f in state["said"]["files"]]
    rows = [{"ok": True, **{k: r[k] for k in ("id", "channel", "creative", "file", "ai_label_shown", "checks") if k in r}} for r in made.values()]
    rows += failed
    return {"files": files, "batch": batch, "made": rows, "not_made": not_made, "takes": studio.tries + maker.tries,
            "spend": spend, "warnings": warnings, **({"later": later} if later else {})}
