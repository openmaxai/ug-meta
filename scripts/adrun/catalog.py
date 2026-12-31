"""The catalog ads (DPA): in each country's campaign one ad set of its own with one ad, whose cards Meta draws from the shop's catalog. It
is made once and never switched by us: its name carries no code of ours, so the rules that stop ads leave it alone. What we keep up to date
is its product set, once a day and when the client asks. A catalog ad that is there already, whoever made it, is the country's catalog
ad."""

import re

from promotion import kept
from ug_meta_api import creative, listing
from ug_meta_api.graph import MetaError, Unknown

from . import Refusal, ads, gate, kinds, shelf, texts
from .ads import ACTIVE, PAUSED
from .words import theirs, tr

NAMED = re.compile("catalog|目录|dpa", re.I)


def local(e):
    """Meta's no to something about the catalog (no right to it, a wrong number) is this country's catalog only, not the account's."""
    return isinstance(e, MetaError) and not (e.throttled or e.code == 190)


def title(cc):
    return f"{cc} catalog"


def catalog_id(r):
    """The shop's catalog: from the settings, else the one a product set we know draws from. None when nobody said and nothing tells."""
    if not (got := r.s.get("catalog_id") or r.state.get("catalog_id")):
        for sid in filter(None, (c.get("catalog_set") for c in r.s["countries"].values())):
            try:
                got = listing.catalog_of(r.meta, sid)
            except MetaError as e:
                if not local(e):
                    raise
                raise Unknown(tr("商品目录读不到：{x}", x=theirs(e.text))) from None
            if got:
                r.state["catalog_id"] = got
                break
    return got


def in_catalog_campaign(r, cc):
    return bool((r.live[cc]["campaign"].get("promoted_object") or {}).get("product_catalog_id"))


def set_of(r, cc):
    """The product set the country's ad sets name: the client's or the old pack's; else ours, in a campaign made for the catalog."""
    return r.s["countries"][cc].get("catalog_set") or ((r.state["catalog"].get(cc) or {}).get("set") if in_catalog_campaign(r, cc) else None)


def _there(r, cc):
    """The catalog ads the country has, and whether an ad set named for the catalog has ads that do not say so themselves."""
    made = {v["id"] for v in r.state["made"].values()}
    there = [a for a in r.live[cc]["all_ads"] if a["name"].startswith(title(cc)) or          # a product's ad is never taken for it
             (a.get("creative") or {}).get("product_set_id") and not ads.key(a["name"]) and a["id"] not in made]
    return there, any(NAMED.search(s["name"]) and any(a["adset_id"] == s["id"] for a in r.live[cc]["all_ads"]) for s in r.live[cc]["all_sets"])


def shows(r, cc):
    """The products in the country's catalog ad, as Meta has them; none while there is no such ad."""
    return listing.products_in(r.meta, sid) if any(_there(r, cc)) and (sid := set_of(r, cc)) else set()


def keep(r, cc, wanted, products):
    """Once a day, or now when asked: bring the product set to what may be advertised, and make the country's catalog ad when it has none."""
    ids = sorted(p for p in wanted if p.isdigit())
    camp = r.live[cc]["campaign"]["id"]
    rec = r.state["catalog"].get(cc) or {}
    if rec.get("campaign") != camp:                 # a campaign made anew starts with nothing
        rec = {"campaign": camp}
    r.state["catalog"][cc] = rec
    mark = [r.day.isoformat(), r.s.get("sync_asked", 0)]     # a new day, or a word of the client since: due until it went through
    there, other = _there(r, cc)
    ours = next((s for s in r.live[cc]["all_sets"] if s["name"] == title(cc)), None)
    if there or other:
        rec["seen"] = True
        rec["opened"] = rec.get("opened", False) or any(a["status"] == ACTIVE for a in there)
    if ids and in_catalog_campaign(r, cc) and not set_of(r, cc):
        _find_set(r, cc, rec, ids)                  # the products' own ad sets need it too, whoever made the catalog ad
    if rec.get("synced") != mark and set_of(r, cc) and ids:          # an empty set is not taken by Meta
        if _refresh(r, cc, rec, ids):
            rec["synced"] = mark                    # only once it went through: what failed is tried again within the hour
        rec["refused"] = kept(lambda: [[x["name"], x["reasons"]] for x in listing.refused(r.meta, catalog_id(r))])          # None: not to be read
    if not ids and any(a["status"] == ACTIVE for a in there) and (left := [shelf.label(products[p]) for p in sorted(shows(r, cc)) if p in products and kinds.barred(r.s, cc, products[p], kinds.had(r.state, p))]):
        r.bad(cc, "set:catalog", tr("{cc} 没有一款能投的了，Meta 不收空的商品组，目录广告里还有 {n} 款不该投的：{list}。请在 Ads Manager 把「{x}」关掉", cc=cc, n=len(left), list=tr('、').join(left[:5]), x=title(cc)))
    if rec.get("seen"):
        mine = [a for a in there if a["name"] == title(cc)]
        rec["state"] = "deleted" if not (there or other) else "waiting" if mine and mine[0]["status"] == PAUSED and not rec["opened"] else "there"
        return
    rec["state"] = "none"
    if not ((r.make or r.sync) and ids) or cc in r.s["stopped"]:
        return
    if not (home := in_catalog_campaign(r, cc)) or not (sid := set_of(r, cc)):
        rec["state"] = "none" if home and r.gate.waits("catalog_ad:" + cc) else "campaign" if not home and catalog_id(r) else "no_id"       # Meta takes a catalog ad only in a campaign made for the catalog
        return
    _make(r, cc, rec, sid, ours, products[ids[0]])


def _refresh(r, cc, rec, ids):
    sid, no = set_of(r, cc), r.state["declined"].get("catalog:" + cc) or {}
    if r.gate.undone("catalog:" + cc) and not r.sync:          # what they took back stays as they want it for a while; the rest goes on
        ids = sorted({*ids, *(p[1:] for p in no["parts"] if p[0] == "-")} - {p[1:] for p in no["parts"] if p[0] == "+"}) or ids
    have = listing.products_in(r.meta, sid)
    if have != set(ids) and (now := _at_once(r, have, set(ids))) != have:
        with r.gate.own():
            r.meta.post(sid, {"filter": creative.in_stock(sorted(now))})
        r.did(cc, tr("目录广告先换了 {n} 款：您点名的", n=len(now ^ have)))
        have = now
    if have != set(ids):
        more, less = len(set(ids) - have), len(have - set(ids))
        ok = r.gate.ask("catalog", cc, tr("{cc} 目录广告换商品：加 {more} 款，拿掉 {less} 款", cc=cc, more=more, less=less), tr("加的是又有货或新上的，拿掉的是缺货、下架或您不投的；预算不变"), free=r.sync and not r.said or r.state["campaigns"].get(cc, {}).get("first") is True, part=[*(f"+{i}" for i in sorted(set(ids) - have)), *(f"-{i}" for i in sorted(have - set(ids)))],
                        was=tr("{n} 款商品", n=len(have)), to=tr("{n} 款（加 {more} 款，拿掉 {less} 款）", n=len(ids), more=more, less=less), detail=tr("商品组 {sid} 里应有的商品编号：{list}", sid=sid, list=tr('、').join(ids)))
        if not ok:
            return False
        with ok:
            one = ok.noted(sid, {"products": sorted(have)}, {"products": ids})
            try:
                r.meta.post(sid, {"filter": creative.in_stock(ids)})
            except MetaError:
                ok.forget(one)
                raise
            ok.checks.append(lambda: listing.products_in(r.meta, sid) == set(ids))
            ok.sure()
        r.did(cc, tr("目录广告换成现在能投的 {n} 款：加了 {more} 款，拿掉 {less} 款", n=len(ids), more=more, less=less))
    return True


def _at_once(r, have, ids):
    """What the set may hold before the client was asked: the products they just named as they said."""
    now = (have - (r.said - ids)) | (r.said & ids) if r.said else have
    return now if now and r.gate.level in gate.WRITES and r.gate.own() else have          # Meta takes no empty set


def _find_set(r, cc, rec, ids):
    """Our own product set, by its name (our record may be lost); made when there is none. A person's set is never taken for it."""
    if not (top := catalog_id(r)):
        return
    name = f"OpenMax {cc} in stock"
    sid = listing.product_set(r.meta, top, name)
    if not (sid or r.make or r.sync):
        return
    if not sid:
        if not (ok := _may(r, cc)):
            return
        with ok:
            sid = r.meta.post(f"{top}/product_sets", {"name": name, "filter": creative.in_stock(ids)})["id"]
    rec["set"] = sid
    r.store.save()


def _may(r, cc):
    """The pass for the country's catalog ad and what it needs: one matter for the client."""
    return r.gate.ask("catalog_ad", cc, tr("{cc} 建目录广告", cc=cc), tr("自动展示店里能卖的商品；") + (tr("建好直接打开") if gate.opens(r.s, cc, r.state["campaigns"].get(cc)) else tr("建出来是暂停的，打开才花钱")), free=r.first(cc) or bool(r.state["catalog"][cc].get("again")), to=tr("建成后打开") if gate.opens(r.s, cc, r.state["campaigns"].get(cc)) else tr("建成后暂停"))


def _make(r, cc, rec, sid, home, product):
    if not (ok := _may(r, cc)):
        return
    with ok:
        _made(r, cc, rec, sid, home, product, ok)


def _made(r, cc, rec, sid, home, product, ok):
    brand = r.s.get("brand") or "the collection"
    try:
        deck, said = texts.deck(r.words, ("catalog",), cc, brand, r.s.get("brand", ""), r.day)
        body = deck["bodies"][0]
    except Refusal as e:
        r.bad("creatives", "texts:" + shelf.short(e.text), e.text)
        return
    host = product["url"].partition("://")[2].partition("/")[0]
    path = (r.s["countries"][cc].get("path") or "").strip("/")
    if not home:
        home = {"id": r.ad_set(cc, title(cc), sid), "name": title(cc), "status": ACTIVE}
        r.live[cc]["all_sets"].append(home)
        r.did(cc, tr("建了目录广告组"))
    on = gate.opens(r.store.settings(), cc, r.state["campaigns"].get(cc))
    ad = {"name": title(cc), "adset_id": home["id"], "status": ACTIVE if on else PAUSED,
          "tracking_specs": [{"action.type": ["offsite_conversion"], "fb_pixel": [r.s["pixel_id"]]}]}
    forms = creative.catalog_forms(title(cc), sid, body, link := f"https://{host}/{path}", r.who(), ads.URL_TAGS)
    got = creative.ladder(forms, 0, lambda form: r.meta.post(r.meta.account + "/ads", {**ad, "creative": form}))[0]
    r.state["wrote"][body] = said[body]
    rec.pop("again", None)
    rec.update(seen=True, opened=on, state="there" if on else "waiting", ask=not on)
    ok.noted(got["id"], {"status": PAUSED}, {"status": ad["status"]})
    r.made += 1
    r.did(cc, tr("建了广告「目录广告」，") + (gate.opened_by(r.s) if on else tr("暂停着等人打开")))
    r.as_made(cc, tr("目录广告"), got["id"], {**ad, "link": link})
