"""Taking over the account that ads-launch, the pack before this one, runs. Its files and Meta are read; nothing on Meta is written. What it
made is known by its number from then on: no ad is made twice, none is switched or renamed for being taken over."""

import fcntl
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from ug_meta_api import structure

from . import Refusal, Unclear, ads, orders, shelf


def alone(store, begin=False):
    """Two packs never run one account: refuse while the old one is on or still at work, and when it did something after it was taken over.
    What comes back is to be held while we work: the old pack starts no round as long as it is open."""
    got = store.adopted()
    home = Path(got["from"]) if got else None
    if not home or not home.is_dir():
        return None
    if not (home / "STOP").exists():
        raise Refusal("two_packs", "旧的投放包还开着，两个包不能同时管一个广告账户", "openmax-adlaunch stop")
    try:
        held = (home / "run.lock").open("a")
        fcntl.flock(held, fcntl.LOCK_SH | fcntl.LOCK_NB)            # a round of it ends a little after it is stopped
    except BlockingIOError:
        raise Refusal("two_packs", "旧的投放包还有一轮没跑完，过几分钟再来", "openmax-adlaunch status") from None
    except OSError as e:
        raise Refusal("two_packs", f"旧的投放包的文件夹打不开（{type(e).__name__}），不知道它是不是停了", "openmax-adlaunch status") from None
    if got["at"] < max(p.stat().st_mtime for p in (home / "state.json", *([home / "STOP"] if begin else [])) if p.exists()):
        raise Refusal("adopt_again", "旧包在认领以后又跑过，要用一个空的数据文件夹重新认领" if not begin else "旧包停下来以前可能又改过，要重新认领一次",
                      "openmax-meta adopt --from FOLDER --file FILE")
    return held


def _file(home, name, need=False):
    try:
        return json.loads((home / f"{name}.json").read_text("utf-8"))
    except FileNotFoundError:
        if not need:
            return {}
        raise Refusal("no_old_pack", f"{home} 里没有旧包的 {name}.json", "openmax-meta adopt --from FOLDER --file FILE") from None
    except ValueError:
        raise Refusal("old_pack_damaged", f"旧包的 {name}.json 读不了，没有认领", "openmax-adlaunch status") from None


def adopt(store, meta_for, home, doc, hub, now):
    """Keep the old pack's settings with what the client says now (`doc`) on top, and the numbers of everything it made."""
    if store.adopted() is None and (store.root / "settings.json").exists() or (store.root / "started").exists():
        raise Refusal("not_empty", "这里已经有投放设置了，认领要用一个空的数据文件夹", "openmax-meta status")
    if not isinstance(doc, dict) or not isinstance(doc.get("countries"), dict):
        raise Refusal("bad_settings", "文件里要写 countries：每个国家每月的钱，还要写 stop_roas（最低回报）", "openmax-meta adopt --from FOLDER --file FILE")
    cfg, old, said = _file(home, "config", True), _file(home, "state", True), _file(home, "choices")
    try:
        pids = {p["handle"]: pid for pid, p in shelf.catalog(hub, now).items()}
    except Unclear as e:
        raise Refusal("no_shop", f"{e}，认不出旧广告是哪款商品", "openmax-meta doctor") from None
    meta, doc = meta_for(cfg["account"]), dict(doc)

    got = {"from": str(home), "at": now.timestamp(), "campaigns": {}, "made": {}, "codes": {}, "off": {}, "strangers": []}
    lands, out = {}, {}
    for cc, c in cfg["countries"].items():
        cid = c.get("campaign_id") or (old.get("campaign") or {}).get(cc)
        like = meta.get(c["template_adset"], fields=structure.ASKED) if c.get("template_adset") else {}
        lands[cc] = {k: v for k, v in (("path", c.get("path")), ("extra", {**structure.like(like), **(c.get("adset_extra") or {})}), ("monthly", (said.get("month") or {}).get(cc)),
                                       ("catalog_set", c.get("product_set") or (old.get("set") or {}).get(cc) or (like.get("promoted_object") or {}).get("product_set_id"))) if v}
        if cid:
            got["campaigns"][cc] = {"id": str(cid)}
            out[cc] = _country(meta, cc, str(cid), old, pids, got)
    gone = {h: [cc for cc, rows in (old.get("gone") or {}).items() if h in rows and cc in lands] for rows in (old.get("gone") or {}).values() for h in rows}
    left = {h: sorted({c for c in (*(said.get("excluded") or {}).get(h, []), *gone.get(h, [])) if c == "*" or c in lands}) for h in {*(said.get("excluded") or {}), *gone}}
    more = doc.pop("countries")
    doc = {**{k: cfg[k] for k in ("page_id", "instagram_id", "pixel_id", "brand", "catalog_id") if cfg.get(k)}, "account": cfg["account"], "creatives": str(home / "assets"), "folders": cfg.get("folders") or {},
           "rules": {"key_variants": {"size": [cfg["size"]]}} if cfg.get("size") else {}, "excluded": {h: v for h, v in left.items() if v}, **doc,
           "countries": {cc: {**lands.get(cc, {}), **more.get(cc, {})} for cc in {**lands, **more}}}
    store.put("adopted.json", json.dumps(got, ensure_ascii=False, indent=1, sort_keys=True) + "\n")         # first: with it there, this can be run again
    shown = orders.setup(store, meta_for, doc, now, fresh=True)
    return {**shown, "adopted": out, "then": "openmax-meta round --dry"}


def _country(meta, cc, cid, old, pids, got):
    """Write down the country's ads and ad sets under our own keys. What cannot be told is left alone for good, and said."""
    mine, made, last = {}, got["made"], (old.get("last") or {}).get(cc, {})
    for rows, was_on in ((old.get("old") or {}, True), (old.get("ads") or {}, False)):        # a running ad of a picture wins over an old one
        for name, v in rows.items():
            m = re.fullmatch(rf"{cc} (\S+) ([0-9a-f]{{12}})", name)
            if m:
                h, sha = m.groups()
                mine[v["id"]] = h
                made[f"{ads.code(cc, pids.get(h, h))} {shelf.short(sha)}"] = {"id": v["id"], "country": cc, "opened": was_on}
                got["codes"].update({shelf.short(sha): sha, sha: sha})
    handles = {*pids, *last, *mine.values()} - {"catalog"}          # its own catalog ads: not a product, and not ours
    codes, names = {hashlib.sha256(f"{cc} {h}".encode()).hexdigest()[:8]: h for h in handles}, {f"{cc} {h}": h for h in handles}
    ours = {ads.code(cc, pids.get(h, h)): h for h in handles}
    sets, rows = (meta.all(f"{cid}/{kind}", fields=f) for kind, f in (("adsets", "id,name,status"), ("ads", "id,name,adset_id,status")))
    inside = {}
    for a in sorted(rows, key=lambda a: int(a["id"])):              # taken over once before: what we made since then is ours still
        if a["id"] not in mine and (k := ads.key(a["name"])) and ours.get(k.split()[0]) in pids and k not in made:
            mine[a["id"]], made[k] = ours[k.split()[0]], {"id": a["id"], "country": cc}
    for a in rows:
        if a["id"] in mine:
            inside.setdefault(a["adset_id"], set()).add(mine[a["id"]])
    count = Counter()
    unknown = [a for a in rows if a["id"] not in mine and ads.key(a["name"])]
    for a in sorted(sets, key=lambda a: int(a["id"])):
        code = (ads.key(a["name"]) or "").split(" ")[0]
        h = codes.get(code) or ours.get(code) or names.get(a["name"]) or (min(inside[a["id"]]) if len(inside.get(a["id"], ())) == 1 else None)       # by its code, else by the ads in it: a person renamed it
        key = h and ads.code(cc, pids.get(h, h))
        if not h or key in made:
            unknown += [a] if h or code or a["id"] in inside else []
            continue
        made[key] = {"id": a["id"], "country": cc}
        if a["status"] == ads.PAUSED and last.get(h) == ads.PAUSED:
            got["off"][a["id"]] = "stock"           # the old pack paused it, so it may be turned on again; what a person paused stays, and what nobody wrote down too
        count["ad_sets"] += 1
    kept = {v["id"] for v in made.values()}
    got["strangers"] += [a["id"] for a in unknown] + [i for i in mine if i not in kept]          # the second: an old ad of a picture that has a newer one
    return {"ad_sets": count["ad_sets"], "ads": sum(a["id"] in mine for a in rows), "left_alone": [a["name"] for a in unknown]}
