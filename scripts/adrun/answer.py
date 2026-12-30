"""The client's answer to what waits for it (flow 18, R55): a yes makes that one change, worked out anew from what Meta says now and read back afterwards; a no holds for a week."""

import copy

from ug_meta_api.graph import MetaError, OutOfTime, Unknown

from . import Refusal, gate, orders
from .round import FAILED, Round

STATUS = "openmax-meta status"


def numbers(typed):
    """The numbers in what was typed: "1 3", "1,3" or "1、3"."""
    got = " ".join(typed).replace("，", " ").replace("、", " ").replace(",", " ").split()
    if not got or not all(x.isdigit() for x in got):
        raise Refusal("bad_order", "写待拍板的编号，几条一起写也行", "openmax-meta approve 1 3")
    return sorted({int(x) for x in got})


def _open(store, now):
    state, s = store.open(now), store.settings()
    if gate.level(s) == gate.AUTO:
        raise Refusal("nothing_waits", "这家店照原来的方式自动改，没有要批的", STATUS)
    return state, s


def approve(store, meta, typed, hub, now):
    """One after another, the smallest number first; each alone, so that one which does not go through holds back no other."""
    nos, out = numbers(typed), []
    with store.lock(wait=orders.CHANGE, ask=True):
        state, s = _open(store, now)
        todo, day = [(no, copy.deepcopy(gate.find(state, no))) for no in nos], store.day(now)          # as the client was shown them, before any is done
        late = {no: copy.deepcopy(gate.renew(state, state["asks"][x["key"]], day)) for no, x in todo if x and gate.stale(x, day)}
        store.save()
        for no, x in todo:
            if x is None:
                out.append({"no": no, "done": False, "result": "没有这一条：可能已经不用改了，或者换了新的编号"})
            elif new := late.get(no):
                out.append({"no": no, "done": False, "what": x["what"], "result": f"没有改：这个编号过了一夜，不再管用。{gate.line({**new, 'why': new['why'].rstrip('。')})}。{gate.answer_with(s, new['no'])}"})
            elif gate.level(s) == gate.SUGGEST:
                out.append({"no": no, "done": False, "what": x["what"], "how": x["how"], "result": "这家店是「只给建议」，程序没有改；照步骤在 Meta 里改好，下一轮读到就划掉"})
            else:
                done, result = _one(store, meta, s, x, hub, now)
                state["answers"].append({"at": now.isoformat(), "no": no, "what": x["what"], "why": x["why"], "result": result, "told": False})
                out.append({"no": no, "done": done, "what": x["what"], "result": result})
                store.save()
    return out


def _one(store, meta, s, x, hub, now):
    """(was it done, what to tell the client)."""
    state, cc, key = store.state, x["country"], x["key"]
    r, before = Round(store, meta, s, now, hub, only={cc}, yes=x), len(state["journal"])
    try:
        r.run()
    except (Refusal, MetaError, Unknown, OutOfTime) as e:
        return False, f"没有改成：{getattr(e, 'text', None) or e}。原样还在，可以再批一次"
    left, films = _rest(r, x) if x["kind"] == "ad" else ([], [])
    did = "；".join(j["text"] for j in state["journal"][before:] if j["country"] == cc)
    wrong = "；".join(dict.fromkeys(t for k, t in r.found.items() if k.split(":")[0] in (cc, "meta", "shop", "creatives")))
    if key in r.gate.lost:
        return False, "发给 Meta 了，但没收到回音，不知道改成了没有。下一轮会读回来看：改成了就划掉，没改成还列在待拍板里" + (f"。已经做成的：{did}" if did else "")
    if left and not (state["asks"].get(key) or x)["no"] != x["no"]:          # part of it: the rest waits on, under the same number
        done_ = len(x["parts"]) - len(left) - len(films)
        return False, (f"只做成了 {done_} 条，" if done_ > 0 else "没有改成，") + f"还有 {len(left)} 条没建成" + (f"：{wrong}" if wrong else "") + "。没建成的还在待拍板里，可以再批一次" + (f"。已经做成的：{did}" if did else "")
    if key in r.gate.given and x["kind"] == "week" and not r.gate.given[key]:
        return True, "记下了，这一周每天的预算照这个写；今天的数正好一样，不用改"
    if key in r.gate.given or films:
        try:
            right = all([ok() for ok in r.gate.given.get(key, ())])
        except FAILED as e:
            return False, f"发给 Meta 了，但没能读回来核对：{e}。下一轮会再看"
        if not right:
            return False, "发给 Meta 了，但读回来不是要改成的样子。下一轮会再看，还没改就重新列给您"
        if films:
            return True, f"批了，还有 {len(films)} 条在等 Meta 处理素材，处理完下一轮接着建" + (f"：{did}" if did else "")
        return True, "改好了，已经读回核对" + (f"：{did}" if did else "") + (f"（改之前：{x['was']}）" if x.get("was") else "") + (f"。还有没做成的：{wrong}" if wrong else "")
    now_ = state["asks"].get(key)
    if now_ and now_["no"] != x["no"]:
        return False, f"没有改：数变了，和您批的那条不一样。换成了第 {now_['no']} 条：{now_['what']}。{now_['why']}"
    if wrong:
        return False, f"没有改成：{wrong}。原样还在，可以再批一次"
    if now_:
        return False, "没有改成，原样还在，可以再批一次"
    return False, "没有改：重新看过，当初的理由已经没有了，不用改"


def _rest(r, x):
    """(what of the ads said yes to was not made and still waits, what is made as soon as Meta is done with its film). Only for a film does the yes hold on."""
    state, rec = r.state, r.state["campaigns"][x["country"]]
    open_ = [k for k in x["parts"] if k in r.queue and k not in state["made"] and k not in state["theirs"]]
    films = [k for k in open_ if k in r.films]
    if films and rec.get("first") is not True:
        rec["first"] = sorted({*rec.get("first", ()), *films})
    if (left := [k for k in open_ if k not in films]) and (state["asks"].get(x["key"]) or x)["no"] == x["no"]:
        state["asks"][x["key"]] = {**x, "parts": left}
    elif films and (state["asks"].get(x["key"]) or {}).get("no") == x["no"]:
        del state["asks"][x["key"]]
    r.store.save()
    return left, films


def decline(store, typed, now):
    """Not asked again for a week, unless it got much worse."""
    nos, out = numbers(typed), []
    with store.lock(wait=orders.CHANGE, ask=True):
        state, _s = _open(store, now)
        day = store.day(now)
        for no in nos:
            if x := gate.find(state, no):
                state["declined"][x["key"]] = {"day": day.isoformat(), "parts": sorted({*x["parts"], *x["shown"]}), "spent": x.get("spent"), "since": x["since"], "no": no, "what": x["what"]}
                del state["asks"][x["key"]]
            out.append({"no": no, "what": x and x["what"], "result": f"记下了，不改，{gate.QUIET} 天内不再提" if x else "没有这一条：可能已经不用改了，或者换了新的编号"})
        store.save()
    return out
