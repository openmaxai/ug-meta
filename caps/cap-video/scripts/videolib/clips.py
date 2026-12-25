"""The generated scenes of an order: `scenes[].generate` is a clip a model makes from words and, where `generate.media` says so, the
scene's `source` picture (the client's product photo: 「图1」 of the words, or the first frame) and `generate.last`, the last frame. Which model is this pack's to say
(makers.py): MiniMax H3 where it can make the scene, else HappyWan. `generate.pictures` are more references:
「图2」 on. The words are written here from what the role decided (`generate.shot`, shots.py), or are the order's own (`generate.prompt`).
Each is one task, paid by the second under the role's grant (money.py), looked at right after it is made, and asked
for again when the look fails and the grant still pays for one. What cannot be made is said with why; a still never stands in for it.

`<work>/<key>.json` keeps every try of one clip (the task, the seconds paid for, what the looks said) and, before it is sent, the
request without its picture. The video gateway knows a request by its key: one whose answer was lost is sent again as it was. HappyWan
takes no such key: there it is never sent again (it may be a task there, made and billed); it stays counted at what was set aside and
is said to be unsettled, for a person to look up in the gateway's record. A clip begun with one model stays with it. One still being made is collected by the next run; a clip that passed is used again.

New code, on the model of takes.py (the speaking pieces).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from videolib import contracts, errors, happywan, makers, media, money, shots, takecheck, takes
from videolib.errors import Refused, warning
from videolib.limits import limit

MODES = ("reference_image", "first_frame", "first_last_frame", "none")
HARD = ("take_length",)                 # a clip that fails it is not delivered; the others are said and delivered
NO_TEXT = "画面里不要出现任何字幕、标题或后加文字。"


class Waiting(Refused):
    """Not made yet, not given up: the model cannot be used now, or a person has something to settle there. Another run goes on."""

    def __init__(self, e: errors.ProviderError):
        super().__init__(e.code, f"waiting: {e.error}")
        self.waits_for = errors.waits_for(e)


def generated(item: dict) -> list[int]:
    return [i for i, scene in enumerate(item["scenes"]) if scene.get("generate")]


def mode(scene: dict) -> str:
    return scene["generate"].get("media") or ("reference_image" if scene.get("source") else "none")


def more(scene: dict) -> list[dict]:
    """The reference pictures after the scene's `source`: [{source, shows}]."""
    return scene["generate"].get("pictures") or []


def prompt(scene: dict) -> str:
    """What the model is asked for: the words written from the role's shot, or the order's own as it wrote them, and that nothing is
    written onto the picture."""
    told = scene["generate"]
    said = shots.write(told["shot"], more(scene), mode(scene)) if "shot" in told else told["prompt"].strip()
    return said if NO_TEXT in said else f"{said}\n{NO_TEXT}"


def _unwritten(scene: dict) -> str | None:
    """Why the model cannot be told what to make."""
    told = scene["generate"]
    if mode(scene) == "first_last_frame":
        if isinstance(told.get("shot"), dict) and "motion" in told["shot"]:
            return "goes from one picture to another: `generate.shot` says its `steps`, a `motion` card starts with the product in place"
        if scene["seconds"] != int(scene["seconds"]) or scene["seconds"] < makers.H3.min_s:
            return f"ends as its second picture, so it is {makers.H3.min_s} whole seconds or more: a clip longer than the scene loses its end"
    if "shot" in told:
        return "says `generate.shot` and `generate.prompt`: it is one or the other" if "prompt" in told else shots.misfit(told["shot"], scene["seconds"])
    return None if str(told.get("prompt") or "").strip() else "is generated and says neither `generate.shot` nor `generate.prompt`"


def _unseen(scene: dict, files: dict[str, Path]) -> str | None:
    """Why the model cannot be shown the scene's pictures."""
    how, others = mode(scene), more(scene)
    if not isinstance(others, list) or not all(isinstance(p, dict) and shots.said(p.get("source")) and shots.said(p.get("shows")) for p in others):
        return "`generate.pictures` each say their `source` and what they show (`shows`)"
    if others and how != "reference_image":
        return "`generate.pictures` go with `media` reference_image only"
    if len(others) >= happywan.MAX_PICTURES:
        return f"one clip takes {happywan.MAX_PICTURES} pictures at most"
    if "last" in scene["generate"] and how != "first_last_frame":
        return "`generate.last` goes with `media` first_last_frame only"
    if how == "none":
        return None
    if how == "first_last_frame" and not shots.said(scene["generate"].get("last")):
        return "ends as the picture `generate.last` and names none"
    for sha in _shown(scene):
        if not sha:
            return "is generated from its source and names none"
        if sha not in files:
            return "is generated from a picture the order does not list"
        if files[sha].suffix.lower() not in happywan.TYPES:
            return "is generated from a file that is not a png, jpg or webp picture"
    return None


def _shown(scene: dict) -> list[str]:
    """The sha256 of every picture the model is shown, the scene's source first (of two frames: the first, the last)."""
    last = [scene["generate"]["last"]] if mode(scene) == "first_last_frame" else []
    return [] if mode(scene) == "none" else [scene.get("source"), *last, *(p["source"] for p in more(scene))]


def _asks(item: dict, index: int, files: dict[str, Path]) -> dict:
    """What a model has to be able to do for this scene (makers.why_not)."""
    scene = item["scenes"][index]
    return {"size": item["size"], "mode": mode(scene), "seconds": scene["seconds"], "kinds": {files[s].suffix.lower() for s in _shown(scene)}}


def misfit(item: dict, files: dict[str, Path]) -> str | None:
    """Why no model can make a generated scene, whatever is paid."""
    for i in generated(item):
        scene = item["scenes"][i]
        if scene.get("speaks"):
            return f"scene {i + 1} both speaks and is generated: it is one or the other"
        if mode(scene) not in MODES:
            return f"scene {i + 1}: `generate.media` is one of {', '.join(MODES)}"
        why = _unwritten(scene) or _unseen(scene, files)
        if why:
            return f"scene {i + 1}: {why}"
        whys = [makers.why_not(m, **_asks(item, i, files)) for m in makers.ALL]
        if all(whys):
            return f"scene {i + 1} cannot be generated: {'; '.join(whys)}"
    return None


class Piece:
    """One clip to make: what it is made from, and every try of it so far."""

    def __init__(self, work: Path, key: str, maker: type, item: dict, index: int, files: dict[str, Path]):
        self.maker = maker
        self.key, self.item, self.index, self.scene = key, item, index, item["scenes"][index]
        self.mode = mode(self.scene)
        self.audio = bool(self.scene["generate"].get("audio", True))
        self.shas = _shown(self.scene)
        self.pictures = [files[sha] for sha in self.shas]
        self.seconds = max(maker.min_s, int(-(-self.scene["seconds"] // 1)))        # whole seconds asked for, never fewer than the scene
        self.path, self.asked = work / f"{key}.json", 0
        held = json.loads(self.path.read_text("utf-8")) if self.path.is_file() else {}
        self.tries, self.pending, self.chosen = held.get("tries", []), held.get("pending"), held.get("chosen")

    def save(self) -> None:
        doc = {"tries": self.tries, "pending": self.pending, "chosen": self.chosen}
        contracts.put(self.path, (json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))

    def file(self, row: dict) -> Path | None:
        path = self.path.parent / row["file"] if row.get("file") else None
        return path if path and path.is_file() else None

    def kept(self) -> dict | None:
        return next((t for t in self.tries if t["n"] == self.chosen and self.file(t)), None)


def begun(path: Path) -> bool:
    """Whether a clip's record says anything was asked of its model."""
    held = json.loads(path.read_text("utf-8")) if path.is_file() else {}
    return bool(held.get("tries") or (held.get("pending") or {}).get("sent"))


class Studio:
    """The generated clips of one order. Once a model takes nothing more, nothing more is asked of it in this run; what it already
    took is still collected."""

    def __init__(self, order: dict, work: Path, withdrawn=lambda: False):
        self.order, self.work, self.withdrawn = order, work, withdrawn
        self._open: dict[str, object] = {}              # by model: the maker in use, and why one takes nothing more
        self._down: dict[str, Waiting] = {}
        self.short: Waiting | None = None               # the video gateway's cap does not pay for all that is still to be asked for
        self._pieces: dict[str, Piece] = {}
        self._gave_up: dict[str, Refused] = {}
        self.tries: list[dict] = []
        self.warnings: list[dict] = []

    def _sells(self, kind: type, size: str) -> bool:
        """Whether that model has a price for this account; one that cannot be asked now is waited for, not passed over."""
        if kind.id in self._down:
            return True
        try:
            self._maker(kind).price(size, None)
        except errors.ProviderError as e:
            if e.code in makers.UNSOLD:
                return False
            self._down[kind.id] = Waiting(e)                # asked once a run, not once a clip
        return True

    def _maker(self, kind: type):
        if kind.id not in self._open:
            self._open[kind.id] = kind()
        return self._open[kind.id]

    def _piece(self, item: dict, index: int, files: dict[str, Path]) -> Piece:
        scene = item["scenes"][index]
        asks = _asks(item, index, files)
        able = [m for m in makers.ALL if not makers.why_not(m, **asks)]

        def named(maker: type) -> str:
            told = [scene.get("source") if mode(scene) != "none" else None, prompt(scene), scene["seconds"],
                    makers.HappyWan.ratios[item["size"]], mode(scene), bool(scene["generate"].get("audio", True)),
                    *([[p["source"] for p in more(scene)]] if more(scene) else []),
                    *([scene["generate"]["last"]] if mode(scene) == "first_last_frame" else []), *([] if maker is makers.HappyWan else [maker.id])]
            return hashlib.sha256(json.dumps(told, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]

        for maker in able:
            if named(maker) in self._pieces:
                return self._pieces[named(maker)]
        maker = next((m for m in able if begun(self.work / f"{named(m)}.json")), None) \
            or makers.choose(lambda m: self._sells(m, item["size"]), **asks)
        piece = self._pieces[named(maker)] = Piece(self.work, named(maker), maker, item, index, files)
        return piece

    def unasked(self, jobs: list[tuple[dict, dict[str, Path]]]) -> tuple[float, dict]:
        """(what the first tries still to be asked of the video gateway cost, what it says of the month)."""
        pieces = {p.key: p for p in (self._piece(item, i, files) for item, files in jobs for i in generated(item))
                  if p.maker is makers.H3 and not p.kept() and not (p.pending and p.pending.get("sent"))}
        if not pieces:
            return 0, {}
        maker = self._maker(makers.H3)
        return sum(makers.H3.held_s(p.seconds, p.mode) * maker.price(p.item["size"], None)[1] for p in pieces.values()), maker.usage

    def _ended(self, piece: Piece, row: dict) -> None:
        piece.pending, piece.asked = None, piece.asked + 1
        row["model"] = piece.maker.name
        piece.tries.append(row)
        piece.save()
        self.tries.append({"id": piece.item["id"], "channel": piece.item["channel"], "scene": piece.index + 1,
                           **{k: v for k, v in row.items() if k not in ("task_id", "file")}})

    def _stop(self, piece: Piece, e: errors.ProviderError) -> Waiting:
        self._down[piece.maker.id] = Waiting(e)
        return self._down[piece.maker.id]

    def _ask(self, piece: Piece) -> None:
        """Has the model take the piece's next try, unless it has it. The request is written down and what it is charged up front is set
        aside under the grant before it is sent; one sent whose answer was lost is sent again only where that cannot make a second."""
        pending, kind = piece.pending, piece.maker
        if pending and pending["task_id"]:
            return
        again = bool(pending and pending.get("sent"))
        if again and not kind.asks_again:
            raise Waiting(errors.Barred("call_unsettled", f"a request for scene {piece.index + 1} was sent and its answer lost: it "
                                        f"may be a task at {kind.name}, made and billed. Look it up in the gateway's record "
                                        f"(request {pending['ref']}) before anything is asked again"))
        if self.withdrawn():
            raise Refused("order_withdrawn", "the order was withdrawn: no new clip is paid for")
        if kind.id in self._down:
            raise self._down[kind.id]
        if self.short and not again:
            raise self.short
        n, size = 1 + len(piece.tries), piece.item["size"]
        ref = pending["ref"] if again else hashlib.sha256(json.dumps([self.order["batch"], piece.key, n]).encode("utf-8")).hexdigest()[:40]
        try:
            maker = self._maker(kind)
            sku, price = maker.price(size, pending["request"] if again else None)
            request = pending["request"] if again else maker.request(
                prompt(piece.scene), piece.seconds, pictures=piece.pictures, shas=piece.shas, mode=piece.mode, audio=piece.audio,
                size=size, ref=ref, sku=sku)
            maker.hand_over(piece.pictures)
        except errors.Failed as e:
            raise Refused(e.code, f"scene {piece.index + 1}: {e.error}") from None
        except errors.ProviderError as e:
            raise self._stop(piece, e) from None
        held = kind.held_s(piece.seconds, piece.mode)
        if not again:
            piece.pending = {"task_id": None, "ref": ref, "maker": kind.id, "sent": False, "seconds": piece.seconds, "held_s": held,
                             "request": kind.written(request)}
            piece.save()
        money.reserve(ref, batch=self.order["batch"], request=self.order["request"], seconds=held, unit_amount=price)
        piece.pending["sent"] = True
        piece.save()
        try:
            task_id = maker.submit(request)
        except errors.ProviderError as e:
            taken = again or (isinstance(e, errors.Later) and not isinstance(e, errors.NotTaken))      # it, or an earlier sending, may be a task
            if not taken:
                money.release(ref)
            if isinstance(e, errors.Failed):
                return self._ended(piece, {"n": n, "seconds": piece.seconds, "billed_s": money.seconds(ref) or 0, "error": e.error, "checks": []})
            if not taken:                                   # a later run sends it
                piece.pending = None
                piece.save()
            raise self._stop(piece, e) from None
        piece.pending["task_id"] = task_id
        piece.save()

    def _collect(self, piece: Piece) -> None:
        """Waits for the try the model has, counts what it is billed, fetches it and looks at it. One no grant pays for any more is
        called off where the model's gateway can; one made all the same is collected and counted, and no try after it is asked for."""
        pending, n, kind = piece.pending, 1 + len(piece.tries), piece.maker
        ref = pending["ref"]
        row = {"n": n, "seconds": piece.seconds, "task_id": pending["task_id"]}
        try:
            maker = self._maker(kind)
            if money.uncovered(ref, self.order["request"]):
                maker.call_off(pending["task_id"])
            task = maker.wait(pending["task_id"])
            kind.count(ref, task)
            if kind.why_not(task):
                raise errors.Failed("take_failed", f"{kind.name} did not make it: {kind.why_not(task)}")
            out = piece.path.with_name(f"{piece.key}-{n}.mp4")
            contracts.put(out, maker.fetch(task))
        except errors.Failed as e:
            return self._ended(piece, {**row, "billed_s": money.seconds(ref) or 0, "error": e.error, "checks": []})
        except errors.ProviderError as e:                   # the try stays pending: a later run collects it
            if kind.id in self._open and e.code.endswith(("_slow", "_unreachable")):
                self._open[kind.id].hurry()                 # long enough: the others are asked about once
            raise Waiting(e) from None
        row.update(billed_s=money.seconds(ref) or 0, file=out.name)
        try:
            if not piece.audio:
                mute(out)                                   # H3 always makes a sound
            row["checks"] = look(out, piece.pictures if piece.mode == "first_last_frame" else piece.pictures[:1], piece.scene["seconds"],
                                 one_take="shot" in piece.scene["generate"])
        except Refused as e:
            row.update(error=e.error, checks=[])
        except subprocess.TimeoutExpired:
            row.update(error="the clip took too long to read", checks=[])
        self._ended(piece, row)

    def start(self, jobs: list[tuple[dict, dict[str, Path]]]) -> None:
        """Asks for the first try of every clip of those videos before any is waited for: a gateway makes several at once."""
        for item, files in jobs:
            for i in generated(item):
                try:
                    piece = self._piece(item, i, files)
                    if not piece.kept():
                        self._ask(piece)
                except Refused:
                    pass

    def _take(self, item: dict, index: int, files: dict[str, Path]) -> tuple[Path, dict]:
        piece = self._piece(item, index, files)

        def used(row: dict) -> tuple[Path, dict]:
            if piece.chosen != row["n"]:
                piece.chosen = row["n"]
                piece.save()
            return piece.file(row), {**row, "tries": len(piece.tries), "billed_s": round(sum(t["billed_s"] for t in piece.tries), 3)}

        if piece.kept():
            return used(piece.kept())
        if piece.key in self._gave_up:
            raise self._gave_up[piece.key]
        unpaid = None
        while piece.asked < limit("generate_takes"):
            try:
                self._ask(piece)
            except money.Unpaid as e:
                unpaid = e
                break
            if piece.pending:
                self._collect(piece)
            last = piece.tries[-1]
            if last["checks"] and not any(c["result"] == "failed" for c in last["checks"]):
                return used(last)
        usable = [t for t in piece.tries if t["checks"] and piece.file(t)
                  and not any(c["result"] == "failed" and c["check"] in HARD for c in t["checks"])]
        if usable:
            return used(min(usable, key=lambda t: sum(c["result"] != "passed" for c in t["checks"])))
        whys = [t["error"] for t in piece.tries if t.get("error")]
        whys += [c["detail"] for t in piece.tries for c in t["checks"] if c["result"] == "failed" and c["check"] in HARD]
        why = [f"no usable clip in {len(piece.tries)} tries"] if piece.tries else []
        if unpaid:
            why.append(f"{'another one' if why else 'it'} is not paid for ({unpaid.code}: {unpaid.error})")
        why += whys[-1:]
        self._gave_up[piece.key] = Refused("take_failed", f"scene {index + 1}: {'; '.join(why)}")
        raise self._gave_up[piece.key]

    def make(self, item: dict, files: dict[str, Path]) -> tuple[dict[int, Path], list[dict], list[dict]]:
        """({scene index: its clip}, the selected takes, the delivery note's `warnings`). Each ended try, including
        its model, is recorded in clips/ and in the export reply's `takes[]`."""
        videos, takes, failed = {}, [], []
        for i in generated(item):
            videos[i], row = self._take(item, i, files)
            takes.append({"scene": i + 1, "generated": True, "model": self._piece(item, i, files).maker.name, "tries": row["tries"], "seconds": row["seconds"],
                          "billed_s": row["billed_s"]})
            for c in row["checks"]:
                if c["result"] == "passed":
                    continue
                missed = c["result"] == "not_checked"
                failed.append({"check": c["check"], "detail": f"scene {i + 1}: {'not checked (没查): ' if missed else ''}{c['detail']}"})
                self.warnings.append(warning("take_not_checked" if missed else "take_check_failed", item=item["id"],
                                             channel=item["channel"], scene=i + 1, check=c["check"]))
        return videos, takes, failed


def look(clip: Path, pictures: list[Path], seconds: float, *, one_take: bool) -> list[dict]:
    """The looks at one clip: long enough (hard), no text the model drew (said, not hard: a product's own packaging has words on it)
    and, where the words asked for one take, no cut in it (said, not hard). `pictures`: what the clip starts as, and ends as; text that one
    of them has is the product's own."""
    facts = media.probe(clip)
    checks = [takecheck.take_length(facts, seconds)]
    checks.append(takecheck.burned_text(clip, pictures, facts) if pictures else takecheck.result("burned_text", "not_checked", "no picture to compare the clip's text with"))
    if one_take:
        checks.append(takecheck.one_take(clip, seconds))
    return checks


def mute(clip: Path) -> None:
    """The clip without the sound the model gave it."""
    if not media.probe(clip)["has_audio"]:
        return
    out = clip.with_suffix(".mute.mp4")
    try:
        done = media.run([media.need_tool("ffmpeg"), "-v", "error", "-y", "-i", str(clip), "-an", "-c:v", "copy", str(out)], 300)
        why = media.tail(done.stderr) or "nothing written" if done.returncode != 0 or not out.is_file() else None
    except subprocess.TimeoutExpired:
        why = "it took too long"
    if why:
        out.unlink(missing_ok=True)
        raise Refused("take_failed", f"ffmpeg could not take the sound off the clip: {why}")
    out.replace(clip)


def cancel(work: Path) -> int:
    """Asks the video gateway to drop what it still has of a withdrawn order's clips (takes.cancel); HappyWan cannot call one off."""
    return takes.cancel(work, lambda pending: pending["ref"] if pending.get("maker") == makers.H3.id else None)
