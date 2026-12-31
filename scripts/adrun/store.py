"""The data folder: what the client decided (settings.json) and what Meta cannot tell us (state.json, with the copy before it)."""

import contextlib
import fcntl
import json
import os
import tempfile
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import lines

from . import Refusal, words
from .words import tr

EMPTY = {"campaigns": {}, "made": {}, "codes": {}, "media": {}, "hashes": {}, "off": {}, "waste": {}, "refused": {}, "problems": {}, "count": {},
         "past": {}, "catalog": {}, "goods": {}, "sorted": {}, "strangers": [], "theirs": {}, "wrote": {}, "journal": [], "rounds": [], "reported": "", "sales": {}, "pace": {}, "notes": {}, "calendar": [],
         "asks": {}, "declined": {}, "answers": [], "last_no": 0, "offered": "", "did": [], "halted": {}, "classes": "", "advised": []}
KEEP_JOURNAL, KEEP_ROUNDS = 4000, 24 * 20


def put(path, text):
    """Write a file whole or not at all."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _dump(doc):
    return json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def _state(path):
    """The state in the file; None when there is no file. ValueError when it is not a state."""
    try:
        doc = json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return None
    if not isinstance(doc, dict) or any(k in doc and type(doc[k]) is not type(v) for k, v in EMPTY.items()):
        raise ValueError("not a state")
    return {**json.loads(json.dumps(EMPTY)), **doc}


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.state = None
        self.opened_at = None

    def put(self, name, text):
        put(self.root / name, text)

    def _kept(self, name, what, none=None):
        """A file of ours as it lies there; `none` when it is not there."""
        try:
            return json.loads((self.root / f"{name}.json").read_text("utf-8"))
        except FileNotFoundError:
            return none
        except ValueError:
            raise Refusal(f"{name}_damaged", tr("{what}读不了，没有改任何东西", what=what), f"openmax-meta {'doctor' if name == 'adopted' else 'setup --file FILE'}") from None

    def adopted(self):
        """What was taken over from ads-launch, the pack before this one, on a host where it ran (R45: taking over is gone, the record is still read); None when nothing was."""
        return self._kept("adopted", tr("认领旧包的记录"))

    def _new(self, lost=False):
        """A state with nothing in it but what was taken over: its numbers are written nowhere on Meta. A lost state no longer knows who paused what."""
        got = self.adopted() or {}
        return {**json.loads(json.dumps(EMPTY)), **{k: got[k] for k in ("campaigns", "made", "codes", "strangers") if got}, **({"off": got["off"]} if got and not lost else {})}

    # --- what the client decided ---
    def settings(self):
        if (doc := self._kept("settings", tr("投放设置"))) is None:
            words.use(words.NEW)
            raise Refusal("not_set_up", tr("还没有上岗设置"), "openmax-meta setup --file FILE")
        words.use(doc.get("language"))
        return doc

    def save_settings(self, doc):
        put(self.root / "settings.json", _dump(doc))

    def day(self, now):
        """The day it is by the ad account's clock."""
        return now.astimezone(ZoneInfo(self.settings()["zone"])).date()

    # --- one at a time ---
    @contextlib.contextmanager
    def lock(self, wait=0, ask=False, name="lock"):
        """Hold the folder. With `ask`, the round that holds it is asked to finish early."""
        self.root.mkdir(parents=True, exist_ok=True)
        please = self.root / "yield"
        with open(self.root / f".{name}", "a", encoding="utf-8") as f:
            until = time.monotonic() + wait
            try:
                while True:
                    try:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except OSError:
                        if ask:
                            please.touch()
                        if time.monotonic() >= until:
                            raise Refusal("busy", tr("另一轮正在跑，这次没有做"), tr("过几分钟再跑一次同样的命令")) from None
                        time.sleep(0.5)
            finally:
                if ask:
                    please.unlink(missing_ok=True)
            yield

    def asked(self):
        """Is somebody waiting now? They touch the file twice a second; an old one was left by a command that was killed."""
        try:
            return time.time() - (self.root / "yield").stat().st_mtime < 60
        except OSError:
            return False

    # --- what Meta cannot tell us ---
    def open(self, at):
        """Read the state and keep a copy of it. A damaged or lost file is replaced by the copy of the round before, and said."""
        self.opened_at = at
        now, before = self.root / "state.json", self.root / "state.before.json"
        why = None
        try:
            got = _state(now)
            if got is None and (self.root / "started").exists():
                why = tr("状态文件不见了")
        except ValueError:
            got, why = None, tr("状态文件坏了")
            os.replace(now, self.root / f"state.damaged-{int(time.time())}.json")
        if why:
            try:
                got = _state(before)
            except ValueError:
                got = None
        self.state = got or self._new(lost=bool(why))
        if why:
            text = tr("{why}，用了上一轮的备份", why=why) if got else tr("{why}，备份也没有：从 Meta 重新认一遍，分不清谁暂停的广告组都留着没开", why=why)
            self.state["problems"][f"state:{at:%Y%m%d%H%M}"] = {"first": at.isoformat(), "last": at.isoformat(), "told": False, "text": text}
        if got:
            put(before, _dump(got))
        self.lines = lines.load(self)
        self.save()
        (self.root / "started").touch()
        return self.state

    def peek(self, *, require_existing=False):
        """The state as it lies there, for looking only."""
        try:
            state = _state(self.root / "state.json")
            if state is None and require_existing and (self.root / "started").exists():
                raise ValueError("missing state")
            return state or self._new()
        except ValueError:
            raise Refusal("state_damaged", tr("状态文件坏了，下一轮会用备份"), "openmax-meta round") from None

    def save(self):
        self.state["journal"] = self.state["journal"][-KEEP_JOURNAL:]
        self.state["rounds"] = self.state["rounds"][-KEEP_ROUNDS:]
        if self.opened_at and self.state["asks"]:
            from approvals.cards import refresh

            try:
                settings = self._kept("settings", tr("投放设置"))
            except Refusal:
                settings = None
            if settings:
                refresh(self.state, settings, self.opened_at)
        put(self.root / "state.json", _dump(self.state))
        lines.settle(self)


class Dry(Store):
    """The same folder, looked at only: what a round writes down stays in memory."""

    def open(self, at):
        self.state = self.peek()
        self.lines = lines.load(self, dry=True)
        self.save()
        return self.state

    save = lines.settle
    put = asked = lambda self, *_a: None
