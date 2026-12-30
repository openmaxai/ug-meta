"""Telling people: the host's own program carries the text, so a report arrives with no agent awake."""

import json
import subprocess
import sys
from pathlib import Path

from .words import tr

MOST = 10


def tell(words, text, about=""):
    """None when every word's people got it; else why not. `words` are the recipients host.json names."""
    host = Path(__file__).resolve().parents[1] / "host.py"
    if not host.is_file():
        return tr("这里不是装好的主机，没有发消息的程序")
    try:
        p = subprocess.run([sys.executable, str(host), "tell", *words, "--about", about], input=text, capture_output=True, text=True, timeout=120)
        out = json.loads(p.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        return tr("发消息的程序没有回应（{name}）", name=type(e).__name__)
    return None if out.get("ok") else out.get("error") or tr("；").join(tr("{x}：{x2}", x=s.get('word'), x2=s.get('detail')) for s in out.get("sent") or [] if not s.get("ok")) or tr("没有发出去")


def lines(rows, most=MOST):
    rows = list(rows)
    return [f"· {x}" for x in rows[:most]] + ([tr("· 另有 {x} 条，跑 openmax-meta status 看全部", x=len(rows) - most)] if len(rows) > most else [])


def questions(state):
    """Ask the client whether an amount somebody set by hand should stay. Why it could not be asked, or None."""
    why = []
    for _cc, rec in sorted(state["campaigns"].items()):
        q = rec.get("asked") or {}
        if rec.get("hand") and not q.get("told", True):
            bad = tell(["client"], q["text"], about=tr("每天的预算被手改了"))
            q["told"] = bad is None
            why += [bad] if bad else []
    return tr("；").join(why) or None


def new_problems(state):
    """Tell the operator what went wrong for the first time. Why it could not be told, or None."""
    fresh = [p for _k, p in sorted(state["problems"].items()) if not p["told"]]
    if not fresh:
        return None
    why = tell(["operator"], "\n".join(lines(p["text"] for p in fresh)), about=tr("Meta 投放出了问题"))
    for p in fresh:
        p["told"] = why is None
    return why
