"""The models a generated scene can be made by, each behind the same few questions (clips.py asks them): can it make this scene, is it
set on this install, what does a second cost, take this request, is it done, what was billed.

MiniMax H3, behind the video gateway every speaking piece already uses (gateway.py), makes what it can: a clip that starts as the
scene's picture, and ends as a second one where the order gives it, up to 15 s. HappyWan (happywan.py) makes the rest, references and longer clips, on an install whose client
brings a key of their own; without one such a scene waits and says which settings are missing.
"""

from __future__ import annotations

import random
from pathlib import Path

from videolib import errors, gateway, happywan, money
from videolib.takes import SIZES


UNSOLD = ("sku_not_enabled", "price_not_configured")      # the codes of a model this account has no price for


class H3:
    id, name = "cws-h3", "MiniMax H3"
    media, ratios = ("first_frame", "first_last_frame"), SIZES
    kinds = (".png", ".jpg", ".jpeg")
    min_s, max_s, least_s = 4, 15, 0                # least_s: a shorter scene plays the start of a min_s clip
    asks_again = True                               # the gateway knows a request by its key: a lost answer is asked for again
    is_set = staticmethod(gateway.is_set)

    def __init__(self):
        self.gate = gateway.connect()
        self._usage: dict = {}

    @staticmethod
    def held_s(seconds: int, mode: str) -> int:
        return gateway.billed(seconds)

    def price(self, size: str, sent: dict | None) -> tuple[str, float]:
        """(the SKU, what a second costs now); of the SKU a request already sent names."""
        self._usage = self._usage or self.gate.usage()
        skus = [s for s in self._usage.get("skus") or [] if not sent or s.get("sku") == sent["sku"]]
        found = gateway.price({"skus": skus}, gateway.FRAMES, SIZES[size])
        if found is None:
            raise gateway.Barred("sku_not_enabled", "the video gateway lets this account make no clip from a picture")
        if found[1] is None:
            raise gateway.Barred("price_not_configured", "the video gateway has no price for a clip from a picture: nothing is paid")
        return found

    def request(self, words: str, seconds: int, *, pictures: list[Path], shas: list[str], mode: str, audio: bool, size: str,
                ref: str, sku: str) -> dict:
        return {"capability": gateway.FRAMES, "idempotency_key": ref, "sku": sku,
                "inputs": {"first_frame": f"sha256:{shas[0]}", **({"last_frame": f"sha256:{shas[1]}"} if mode == "first_last_frame" else {}),
                           "prompt": words},
                "params": {"duration_s": seconds, "resolution": SIZES[size], "seed": random.randrange(2**31)}}

    @staticmethod
    def written(request: dict) -> dict:
        return request

    def hand_over(self, pictures: list[Path]) -> None:
        for path in pictures:
            self.gate.put(path)

    def submit(self, request: dict) -> str:
        try:
            task = self.gate.submit(request)
        except gateway.Later as e:
            if e.code in gateway.NOT_TAKEN:
                raise errors.NotTaken(e.code, e.error) from None
            raise
        key = request["idempotency_key"]
        if gateway.least_billed(task) > (money.seconds(key) or 0):
            money.settle(key, gateway.least_billed(task))
        return task["task_id"]

    def wait(self, task_id: str) -> dict:
        return self.gate.wait(task_id)

    def call_off(self, task_id: str) -> None:
        self.gate.cancel(task_id)

    def hurry(self) -> None:
        self.gate.patience_s = 0

    def fetch(self, task: dict) -> bytes:
        return self.gate.fetch(task)

    @staticmethod
    def why_not(task: dict) -> str | None:
        return None if task["status"] == "succeeded" else gateway.why_failed(task)

    @staticmethod
    def count(ref: str, task: dict) -> None:
        money.settle(ref, gateway.seconds_billed(task, money.seconds(ref) or 0), gateway.amount_billed(task))


class HappyWan:
    id, name = "apiflow-happywan", "HappyWan"
    media = ("reference_image", "first_frame", "none")
    ratios = {"9x16": "9:16", "16x9": "16:9", "1x1": "1:1", "3x4": "3:4", "4x3": "4:3"}
    kinds = tuple(happywan.TYPES)
    min_s, max_s, least_s = happywan.MIN_S, happywan.MAX_S, happywan.MIN_S
    asks_again = False
    is_set = staticmethod(happywan.is_set)
    held_s = staticmethod(happywan.held_s)

    def __init__(self):
        self.wan = happywan.connect()

    def price(self, size: str, sent: dict | None) -> tuple[str, float]:
        amount = happywan.unit_amount()
        if amount is None:
            raise happywan.Barred("price_not_configured", f"no price a second is set for HappyWan at {happywan.resolution()}: "
                                                          f"set {happywan.PRICE}")
        return "", amount

    def request(self, words: str, seconds: int, *, pictures: list[Path], shas: list[str], mode: str, audio: bool, size: str,
                ref: str, sku: str) -> dict:
        return happywan.body(words, seconds, pictures=pictures, mode=mode, audio=audio, ratio=self.ratios[size])

    @staticmethod
    def written(request: dict) -> dict:
        """Without its pictures: they are in it whole."""
        return {**request, "input": {k: v for k, v in request["input"].items() if k != "media"}}

    def hand_over(self, pictures: list[Path]) -> None:
        pass

    def submit(self, request: dict) -> str:
        return self.wan.submit(request)

    def wait(self, task_id: str) -> dict:
        return self.wan.wait(task_id)

    def call_off(self, task_id: str) -> None:
        """It cannot be: what was asked is made and billed."""

    def hurry(self) -> None:
        self.wan.patience_s = 0

    def fetch(self, task: dict) -> bytes:
        return self.wan.fetch(task)

    @staticmethod
    def why_not(task: dict) -> str | None:
        return None if happywan.status(task) == "SUCCEEDED" else happywan.why_failed(task)

    @staticmethod
    def count(ref: str, task: dict) -> None:
        """The seconds made, at the price set aside; nothing for a task that made nothing (what it charged up front is given back)."""
        money.settle(ref, happywan.seconds_made(task, money.seconds(ref) or 0))


ALL = (H3, HappyWan)                                # in the order they are taken


def why_not(maker: type, *, size: str, mode: str, seconds: float, kinds: set[str]) -> str | None:
    """Why that model cannot make such a scene, whoever pays."""
    if mode not in maker.media:
        return f"{maker.name} takes no {mode} scene"
    if size not in maker.ratios:
        return f"{maker.name} makes {', '.join(maker.ratios)} pictures only, not {size}"
    if not maker.least_s <= seconds <= maker.max_s:
        return f"one {maker.name} clip is {maker.min_s} to {maker.max_s} s, not {seconds} s"
    if kinds - set(maker.kinds):
        return f"{maker.name} takes {', '.join(k[1:] for k in maker.kinds)} pictures only"
    return None


def choose(sells=lambda maker: True, **scene) -> type:
    """The first model that can make the scene, is set here and has a price (`sells`); else the first that is set, else the first that
    can: asking it says what is missing."""
    able = [m for m in ALL if not why_not(m, **scene)]
    there = [m for m in able if m.is_set()]
    return next(filter(sells, there), (there or able)[0])


def by_id(name: str | None) -> type:
    """Of a clip's record; one written before there were two says none."""
    return next((m for m in ALL if m.id == name), HappyWan)
