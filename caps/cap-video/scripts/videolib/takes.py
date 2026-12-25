"""The speaking pieces of an order: `scenes[].speaks` is the person of the `source` picture saying, on screen, what the creative's
voiceover says during that piece (the voiceover's time line starts at the video's first piece). Each is one take of the video
gateway (gateway.py), paid by the second under the role's grant (money.py), looked at right after it is made (takecheck.py), and
made again with another seed when a look fails and the grant still pays for one. What cannot be made is said with why; a still
never stands in for it.

`<work>/<key>.json` keeps every try of one take (seed, task, the seconds paid for, what the looks said) and, before it is sent, the
request in full: one whose answer was lost is asked for again and is the same task, one still at the gateway is collected by the
next run, a take that passed is used again, and no seed is used twice.

The request is the gateway's audio-locked take with lock `addguide`, whose prompt says nothing of the words, so no line has to be
written for it; why that lock: video-creatives-skill-pack@0d4fefe2:docs/gpu/h3host-e3.md. The prompt is below;
its last part (KEEP) is that pack's vidc/providers/h3host.py (legacy_ref_prompt).
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
from pathlib import Path

from videolib import contracts, errors, gateway, media, money, takecheck
from videolib.errors import Refused, warning
from videolib.limits import limit

LOCK = "addguide"
SIZES = {"9x16": "768x1344", "16x9": "1344x768"}   # the frames asked for; the gateway makes no other shape
# What is asked of every take, in the prompt's order. LOOK, MANNER and MOUTH are there so that the person looks filmed, not made: a
# still camera (without it the picture is pushed in until only the face is left) and small movements of the head (#62). The light and
# the pose are the picture's. An order's `action` takes the place of SAYS and MANNER, which say what the person does.
SAYS = "The person from <Picture 1> talks to the viewer the way they would talk to a friend."
DOES = "The person from <Picture 1> talks naturally to the viewer. What they do meanwhile: {action}"
LOOK = ("Live-action, unpolished smartphone footage, natural documentary realism. The camera holds a near-static shot that shakes "
        "slightly with small amplitude at slow speed. The light stays as it is in the picture and the skin keeps its natural texture "
        "and pores.")
MANNER = ("They are relaxed, breathe visibly and blink naturally every few seconds; the head tilts and nods slightly with the "
          "phrasing, with a calm conversational expression rather than a presenter smile. The hands stay low and mostly still.")
MOUTH = "The lips and jaw open and close naturally in sync with each syllable, and close when the talking ends."
KEEP = ("Use <Picture 1> as the reference frame, with the same face, room and framing, and use <Audio 1> exactly as it is. The video "
        "is clean raw footage with nothing added to the picture: no captions, no subtitles, no titles, no on-screen text, no letters, "
        "no numbers, no logos, no watermarks, no graphics, no stickers.")
HARD = ("take_length", "mouth_moves")             # a take that fails one is not delivered; other failures are said and delivered


class Waiting(Refused):
    """Not made yet, not given up: the gateway cannot be used now, or a person has something to settle there. Another run goes on."""

    def __init__(self, e: gateway.GatewayError):
        super().__init__(e.code, f"waiting: {e.error}")
        self.waits_for = errors.waits_for(e)


def prompt(scene: dict) -> str:
    """What the gateway is asked for; the scene's `action` is put in as the order wrote it."""
    action = scene.get("action", "").strip()
    if not action:
        return " ".join((SAYS, LOOK, MANNER, MOUTH, KEEP))
    said = DOES.replace("{action}", action if action[-1] in ".!?。！？" else action + ".")
    return " ".join((said, LOOK, MOUTH, KEEP))


def speaking(item: dict) -> list[int]:
    return [i for i, scene in enumerate(item["scenes"]) if scene.get("speaks")]


def start_of(item: dict, index: int) -> float:
    """Where on the voiceover's time line the piece starts: after every piece before it."""
    return round(sum(s["seconds"] for s in item["scenes"][:index]), 3)


def misfit(item: dict, files: dict[str, Path], voice_seconds: float | None) -> str | None:
    """Why a speaking piece cannot be made, whatever the gateway says."""
    if not item.get("voiceover"):
        return "a speaking piece needs a `voiceover` to say"
    if item["size"] not in SIZES:
        return f"the video gateway makes {' and '.join(SIZES)} pictures only: a speaking piece cannot be made for {item['size']}"
    for i in speaking(item):
        scene = item["scenes"][i]
        if files[scene["source"]].suffix.lower() not in (".png", ".jpg", ".jpeg"):
            return f"scene {i + 1} speaks and its source is not a png or jpg picture"
        if len(prompt(scene).encode("utf-8")) > limit("speak_prompt_bytes"):
            return f"scene {i + 1} speaks and its `action` is too long for the video gateway's prompt"
        if scene["seconds"] > limit("speak_max_s"):
            return f"scene {i + 1} speaks for {scene['seconds']} s: one take is at most {limit('speak_max_s')} s"
        if voice_seconds is not None and start_of(item, i) >= voice_seconds:
            return f"scene {i + 1} speaks and the voiceover has ended before it starts"
    return None


class Piece:
    """One take to make: what it is made from, and every try of it so far."""

    def __init__(self, work: Path, key: str, item: dict, index: int, files: dict[str, Path]):
        self.key, self.item, self.index, self.scene = key, item, index, item["scenes"][index]
        self.still, self.voice = files[self.scene["source"]], work / f"{key}.wav"
        self.seconds = max(1.0, round(self.scene["seconds"], 3))    # of voice: what the gateway estimates by
        self.path, self.asked = work / f"{key}.json", 0             # tries that ended in this run
        held = json.loads(self.path.read_text("utf-8")) if self.path.is_file() else {}
        self.tries, self.pending, self.chosen = held.get("tries", []), held.get("pending"), held.get("chosen")

    def save(self) -> None:
        doc = {"tries": self.tries, "pending": self.pending, "chosen": self.chosen}
        contracts.put(self.path, (json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))

    def file(self, row: dict) -> Path | None:
        path = self.path.parent / row["file"] if row.get("file") else None
        return path if path and path.is_file() else None

    def kept(self) -> dict | None:
        """The try chosen before, while its video is still here."""
        return next((t for t in self.tries if t["n"] == self.chosen and self.file(t)), None)


def asked(piece: Piece) -> bool:
    """Whether the piece's next try was sent already: sent again it is the same task."""
    return piece.pending is not None and money.seconds(piece.pending["body"]["idempotency_key"]) is not None


class Studio:
    """The takes of one order. Once the gateway takes nothing more, nothing more is asked of it in this run; what it already took is
    still collected."""

    def __init__(self, order: dict, work: Path, withdrawn=lambda: False):
        self.order, self.work, self.withdrawn = order, work, withdrawn
        self._gate: gateway.Gateway | None = None
        self._usage: dict = {}
        self._down: Waiting | None = None
        self.short: Waiting | None = None           # the month's cap does not pay for all that is still to be asked for
        self._pieces: dict[str, Piece] = {}
        self._gave_up: dict[str, Refused] = {}      # pieces that got no usable take in this run
        self.tries: list[dict] = []                 # every take that ended in this run
        self.warnings: list[dict] = []

    def _gateway(self) -> gateway.Gateway:
        self._gate = self._gate or gateway.connect()
        return self._gate

    def _voice(self, voice: Path, start: float, seconds: float, out: Path) -> None:
        """The piece of the voiceover the take says, silence after the voice ends."""
        part = out.with_suffix(".part.wav")
        try:
            done = media.run([media.need_tool("ffmpeg"), "-v", "error", "-y", "-ss", f"{start}", "-i", str(voice), "-af", "apad",
                              "-t", f"{seconds}", "-ac", "1", "-ar", "48000", str(part)], 300)
        except subprocess.TimeoutExpired:
            raise Refused("take_failed", "ffmpeg ran too long cutting the voiceover") from None
        if done.returncode != 0 or not part.is_file():
            raise Refused("take_failed", f"ffmpeg could not cut the voiceover: {media.tail(done.stderr)}")
        os.replace(part, out)

    def _piece(self, item: dict, index: int, files: dict[str, Path]) -> Piece:
        scene, start = item["scenes"][index], start_of(item, index)
        told = [scene["source"], item["voiceover"], start, scene["seconds"], SIZES[item["size"]], LOCK, prompt(scene)]
        key = hashlib.sha256(json.dumps(told).encode("utf-8")).hexdigest()[:16]
        if key not in self._pieces:
            piece = Piece(self.work, key, item, index, files)
            if not piece.kept() and not piece.voice.is_file():      # a request sent before names the bytes cut then
                self.work.mkdir(parents=True, exist_ok=True)
                self._voice(files[item["voiceover"]], start, piece.seconds, piece.voice)
            self._pieces[key] = piece
        return self._pieces[key]

    # ---- one try ----

    def _ended(self, piece: Piece, row: dict) -> None:
        piece.pending, piece.asked = None, piece.asked + 1
        piece.tries.append(row)
        piece.save()
        self.tries.append({"id": piece.item["id"], "channel": piece.item["channel"], "scene": piece.index + 1,
                           **{k: v for k, v in row.items() if k not in ("task_id", "file")}})

    def unasked(self, jobs: list[tuple[dict, dict[str, Path]]]) -> tuple[float, dict]:
        """(what the first tries of those videos still to be asked for cost, what the gateway says of the month)."""
        pieces = {p.key: p for p in (self._piece(item, i, files) for item, files in jobs for i in speaking(item)) if not p.kept() and not asked(p)}
        if not pieces:
            return 0, {}
        self._usage = self._usage or self._gateway().usage()
        return sum(gateway.billed(p.seconds) * self._price(SIZES[p.item["size"]])[1] for p in pieces.values()), self._usage

    def _price(self, resolution: str, sku: str | None = None) -> tuple[str, float]:
        """(the SKU to ask for, what a second of it costs now); of `sku` alone when the request names it already."""
        skus = [s for s in self._usage.get("skus") or [] if sku in (None, s.get("sku"))]
        found = gateway.price({"skus": skus}, gateway.TALKING, resolution)
        if found is None:
            raise Waiting(gateway.Barred("sku_not_enabled", "the video gateway lets this account make no speaking video"))
        if found[1] is None:
            raise Waiting(gateway.Barred("price_not_configured", f"the video gateway has no price for a {resolution} speaking video: nothing is paid"))
        return found[0], found[1]

    def _ask(self, piece: Piece) -> None:
        """Has the gateway take the piece's next try, unless it has it. The request is written down before it is sent, and what it is
        expected to cost is set aside under the grant; one whose answer was lost is sent again as it was."""
        if piece.pending and piece.pending["task_id"]:
            return
        if self.withdrawn():
            raise Refused("order_withdrawn", "the order was withdrawn: no new take is paid for")
        if self._down:
            raise self._down
        resolution = SIZES[piece.item["size"]]
        try:
            gate = self._gateway()
            self._usage = self._usage or gate.usage()
        except gateway.GatewayError as e:
            self._down = Waiting(e)
            raise self._down from None
        again = asked(piece)
        if self.short and not again:
            raise self.short
        if again:
            _, price = self._price(resolution, piece.pending["body"]["sku"])
        else:
            sku, price = self._price(resolution)
            n, seed = 1 + len(piece.tries), random.randrange(2**31)
            while seed in {t["seed"] for t in piece.tries}:
                seed = random.randrange(2**31)
            key = hashlib.sha256(json.dumps([self.order["batch"], piece.key, n, seed]).encode("utf-8")).hexdigest()[:40]
            piece.pending = {"task_id": None, "seed": seed, "body": {
                "capability": gateway.TALKING, "idempotency_key": key, "sku": sku,
                "inputs": {"ref_images": [f"sha256:{piece.scene['source']}"], "audio": f"sha256:{contracts.file_sha(piece.voice)}",
                           "prompt": prompt(piece.scene)},
                "params": {"lock": LOCK, "resolution": resolution, "seed": seed}}}
            piece.save()
        key = piece.pending["body"]["idempotency_key"]
        try:
            gate.put(piece.still)
            gate.put(piece.voice)
            money.reserve(key, batch=self.order["batch"], request=self.order["request"], seconds=gateway.billed(piece.seconds), unit_amount=price)
            try:
                task = gate.submit(piece.pending["body"])
            except gateway.GatewayError as e:
                if not again and (e.code in gateway.NOT_TAKEN or not isinstance(e, gateway.Later)):
                    money.release(key)                      # of one sent before, an earlier sending may have been taken
                raise
        except gateway.Failed as e:
            self._ended(piece, {"n": 1 + len(piece.tries), "audio_s": piece.seconds, "seed": piece.pending["seed"],
                                "billed_s": money.seconds(key) or 0, "error": e.error, "checks": []})
        except gateway.GatewayError as e:
            self._down = Waiting(e)
            raise self._down from None
        else:
            if gateway.least_billed(task) > (money.seconds(key) or 0):      # more than was set aside: `_collect` sees whether a grant pays it
                money.settle(key, gateway.least_billed(task))
            piece.pending["task_id"] = task["task_id"]
            piece.save()

    def _collect(self, piece: Piece) -> None:
        """Waits for the try the gateway has, counts what it is billed, fetches it and looks at it. One no grant pays for any more is
        called off first: canceled, it is not billed; one already being made may still be made, and is then paid for and used."""
        pending, n = piece.pending, 1 + len(piece.tries)
        key = pending["body"]["idempotency_key"]
        row = {"n": n, "audio_s": piece.seconds, "seed": pending["seed"], "task_id": pending["task_id"]}
        try:
            if money.uncovered(key, self.order["request"]):
                self._gateway().cancel(pending["task_id"])
            task = self._gateway().wait(pending["task_id"])
            count(key, task)
            if task["status"] != "succeeded":
                raise gateway.Failed("take_failed", f"the video gateway did not make it: {gateway.why_failed(task)}")
            out = piece.path.with_name(f"{piece.key}-{n}.mp4")
            contracts.put(out, self._gateway().fetch(task))
        except gateway.Failed as e:
            return self._ended(piece, {**row, "billed_s": money.seconds(key) or 0, "error": e.error, "checks": []})
        except gateway.GatewayError as e:                   # the try stays pending: a later run collects it
            if self._gate and e.code in ("gateway_slow", "gateway_unreachable"):
                self._gate.patience_s = 0                   # long enough: the others are asked about once
            raise Waiting(e) from None
        row.update(billed_s=money.seconds(key) or 0, queued_s=(task.get("timing") or {}).get("queued_s"), file=out.name)
        try:
            row["checks"] = takecheck.look(out, piece.still, piece.voice, piece.scene["seconds"])
        except Refused as e:                                # not a video at all
            row.update(error=e.error, checks=[])
        self._ended(piece, row)

    # ---- one piece, one order ----

    def start(self, jobs: list[tuple[dict, dict[str, Path]]]) -> None:
        """Asks for the first take of every piece of those videos before any is waited for: the gateway makes several at once. What
        stands in the way of one is said when its turn comes."""
        for item, files in jobs:
            for i in speaking(item):
                try:
                    piece = self._piece(item, i, files)
                    if not piece.kept():
                        self._ask(piece)
                except Refused:
                    pass

    def _take(self, item: dict, index: int, files: dict[str, Path]) -> tuple[Path, dict]:
        """(the video, its try) of one speaking piece."""
        piece = self._piece(item, index, files)

        def used(row: dict) -> tuple[Path, dict]:
            if piece.chosen != row["n"]:
                piece.chosen = row["n"]
                piece.save()
            return piece.file(row), {**row, "tries": len(piece.tries), "billed_s": round(sum(t["billed_s"] for t in piece.tries), 3)}

        if piece.kept():
            return used(piece.kept())
        if piece.key in self._gave_up:                      # another channel's version of it: no second round of takes
            raise self._gave_up[piece.key]
        unpaid = None
        while piece.asked < limit("speak_takes"):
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
        why = [f"no usable take in {len(piece.tries)} tries"] if piece.tries else []
        if unpaid:
            why.append(f"{'another one' if why else 'it'} is not paid for ({unpaid.code}: {unpaid.error})")
        why += whys[-1:]
        self._gave_up[piece.key] = Refused("take_failed", f"scene {index + 1}: {'; '.join(why)}")
        raise self._gave_up[piece.key]

    def make(self, item: dict, files: dict[str, Path]) -> tuple[dict[int, Path], list[dict], list[dict]]:
        """({scene index: its video}, the selected takes, the delivery note's `warnings`). Each ended try is recorded
        in takes/ and in the export reply's `takes[]`."""
        videos, takes, failed = {}, [], []
        for i in speaking(item):
            videos[i], row = self._take(item, i, files)
            takes.append({"scene": i + 1, "seed": row["seed"], "tries": row["tries"], "audio_s": row["audio_s"],
                          "billed_s": row["billed_s"]})
            for c in row["checks"]:
                if c["result"] == "passed":
                    continue
                missed = c["result"] == "not_checked"
                failed.append({"check": c["check"], "detail": f"scene {i + 1}: {'not checked (没查): ' if missed else ''}{c['detail']}"})
                self.warnings.append(warning("take_not_checked" if missed else "take_check_failed", item=item["id"],
                                             channel=item["channel"], scene=i + 1, check=c["check"]))
            if item["scenes"][i]["seconds"] > limit("speak_warn_s"):
                self.warnings.append(warning("take_long", item=item["id"], scene=i + 1, seconds=item["scenes"][i]["seconds"]))
        return videos, takes, failed


def count(key: str, task: dict) -> None:
    """Writes down what a finished task cost; what was set aside for it is what the gateway set aside, the most it bills."""
    money.settle(key, gateway.seconds_billed(task, money.seconds(key) or 0), gateway.amount_billed(task))


def cancel(work: Path, paid_as=lambda pending: pending["body"]["idempotency_key"]) -> int:
    """Asks the gateway to drop what it still has of a withdrawn order, as far as it can be reached: how many tasks it dropped. One
    already being made is only asked to stop: it may still be made and billed, and stays counted until it is asked about again and has
    ended; `<piece>.ended` names the task that has. `paid_as`: the key a task is counted under, None for one the gateway does not have."""
    dropped = 0
    for path in sorted(work.glob("*.json")):
        pending = json.loads(path.read_text("utf-8"))["pending"]
        ended = path.with_suffix(".ended")
        if not pending or not pending["task_id"] or not paid_as(pending) or ended.exists() and ended.read_text("utf-8") == pending["task_id"]:
            continue
        try:
            task = gateway.connect().cancel(pending["task_id"])
        except gateway.Failed:                              # it knows no such task
            continue
        except gateway.GatewayError:
            break
        if task.get("status") in gateway.DONE:
            count(paid_as(pending), task)
            contracts.put(ended, pending["task_id"].encode("utf-8"))
            dropped += task["status"] == "canceled"
    return dropped
