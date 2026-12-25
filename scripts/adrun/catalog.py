"""The catalog ads (DPA): in each country's campaign one ad set of its own with one ad, whose cards Meta draws from the shop's catalog. It
is made once and never switched by us: its name carries no code of ours, so the rules that stop ads leave it alone. What we keep up to date
is its product set, once a day and when the client asks. A catalog ad that is there already, whoever made it, is the country's catalog
ad."""

import re

from promotion import kept
from ug_meta_api import creative, listing
from ug_meta_api.graph import MetaError, Unknown

from . import Refusal, ads, shelf, texts
from .ads import ACTIVE, PAUSED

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
                raise Unknown(f"商品目录读不到：{e.text}") from None
            if got:
                r.state["catalog_id"] = got
                break
    return got


def in_catalog_campaign(r, cc):
    return bool((r.live[cc]["campaign"].get("promoted_object") or {}).get("product_catalog_id"))


def set_of(r, cc):
    """The product set the country's ad sets name: the client's or the old pack's; else ours, in a campaign made for the catalog."""
    return r.s["countries"][cc].get("catalog_set") or ((r.state["catalog"].get(cc) or {}).get("set") if in_catalog_campaign(r, cc) else None)


def keep(r, cc, wanted, products):
    """Once a day, or now when asked: bring the product set to what may be advertised, and make the country's catalog ad when it has none."""
    ids = sorted(p for p in wanted if p.isdigit())
    camp = r.live[cc]["campaign"]["id"]
    rec = r.state["catalog"].get(cc) or {}
    if rec.get("campaign") != camp:                 # a campaign made anew starts with nothing
        rec = {"campaign": camp}
    r.state["catalog"][cc] = rec
    mark = [r.day.isoformat(), r.s.get("sync_asked", 0)]     # a new day, or a word of the client since: due until it went through
    made = {v["id"] for v in r.state["made"].values()}
    there = [a for a in r.live[cc]["all_ads"] if a["name"].startswith(title(cc)) or          # a product's ad is never taken for it
             (a.get("creative") or {}).get("product_set_id") and not ads.key(a["name"]) and a["id"] not in made]
    homes = r.live[cc]["all_sets"]
    ours = next((s for s in homes if s["name"] == title(cc)), None)
    other = any(NAMED.search(s["name"]) and any(a["adset_id"] == s["id"] for a in r.live[cc]["all_ads"]) for s in homes)
    if there or other:
        rec["seen"] = True
        rec["opened"] = rec.get("opened", False) or any(a["status"] == ACTIVE for a in there)
    if ids and in_catalog_campaign(r, cc) and not set_of(r, cc):
        _find_set(r, cc, rec, ids)                  # the products' own ad sets need it too, whoever made the catalog ad
    if rec.get("synced") != mark and set_of(r, cc) and ids:          # an empty set is not taken by Meta
        _refresh(r, cc, rec, ids)
        rec["synced"] = mark                        # only once it went through: what failed is tried again within the hour
        rec["refused"] = kept(lambda: [[x["name"], x["reasons"]] for x in listing.refused(r.meta, catalog_id(r))])          # None: not to be read
    if rec.get("seen"):
        mine = [a for a in there if a["name"] == title(cc)]
        rec["state"] = "deleted" if not (there or other) else "waiting" if mine and mine[0]["status"] == PAUSED and not rec["opened"] else "there"
        return
    rec["state"] = "none"
    if not ((r.make or r.sync) and ids) or cc in r.s["stopped"]:
        return
    if not (home := in_catalog_campaign(r, cc)) or not (sid := set_of(r, cc)):
        rec["state"] = "campaign" if not home and catalog_id(r) else "no_id"       # Meta takes a catalog ad only in a campaign made for the catalog
        return
    _make(r, cc, rec, sid, ours, products[ids[0]])


def _refresh(r, cc, rec, ids):
    sid = set_of(r, cc)
    have = listing.products_in(r.meta, sid)
    if have != set(ids):
        r.meta.post(sid, {"filter": creative.in_stock(ids)})
        r.did(cc, f"目录广告换成现在能投的 {len(ids)} 款：加了 {len(set(ids) - have)} 款，拿掉 {len(have - set(ids))} 款")


def _find_set(r, cc, rec, ids):
    """Our own product set, by its name (our record may be lost); made when there is none. A person's set is never taken for it."""
    if not (top := catalog_id(r)):
        return
    name = f"OpenMax {cc} in stock"
    sid = listing.product_set(r.meta, top, name)
    if not (sid or r.make or r.sync):
        return
    sid = sid or r.meta.post(f"{top}/product_sets", {"name": name, "filter": creative.in_stock(ids)})["id"]
    rec["set"] = sid
    r.store.save()


def _make(r, cc, rec, sid, home, product):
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
        r.did(cc, "建了目录广告组")
    on = bool(r.store.settings().get("auto_open"))
    ad = {"name": title(cc), "adset_id": home["id"], "status": ACTIVE if on else PAUSED,
          "tracking_specs": [{"action.type": ["offsite_conversion"], "fb_pixel": [r.s["pixel_id"]]}]}
    forms = creative.catalog_forms(title(cc), sid, body, f"https://{host}/{path}", r.who(), ads.URL_TAGS)
    got = creative.ladder(forms, 0, lambda form: r.meta.post(r.meta.account + "/ads", {**ad, "creative": form}))[0]
    r.state["wrote"][body] = said[body]
    rec.update(seen=True, opened=on, state="there" if on else "waiting")
    r.made += 1
    r.did(cc, "建了广告「目录广告」，" + ("直接打开了（客户说过新广告自动打开）" if on else "暂停着等人打开"))
    r.as_made(cc, "目录广告", got["id"])
