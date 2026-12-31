"""What an ad account holds, as Meta lists it: campaigns, ad sets, ads, product sets. Only reads; what to make of the rows is the caller's."""

import base64
import json
import re

from . import creative
from .graph import MetaError, OutOfTime, Unknown
from .insights import LISTED

CAMPAIGN = "id,name,status,daily_budget,spend_cap,created_time,promoted_object"
AD = "id,name,adset_id,status,effective_status"
REVIEW = "ad_review_feedback,issues_info"          # what Meta said in review: its policy names with its words, and the errors of an ad with issues


def get(meta, thing, fields):
    """These fields of one object, by its number."""
    return meta.get(thing, fields=fields)


def campaigns(meta, fields=CAMPAIGN, archived=False):
    """The account's campaigns. Meta leaves the archived ones out unless they are asked for, and then gives only those."""
    return meta.all(meta.account + "/campaigns", fields=fields, **({"effective_status": ["ARCHIVED"]} if archived else {}))


def ad_sets(meta, campaign=None, fields="id,name,status"):
    """The ad sets of a campaign; of the whole account without one."""
    return meta.all((campaign or meta.account) + "/adsets", fields=fields)


STATES = {"campaign": ("campaigns", "id,name,effective_status,daily_budget,spend_cap"),
          "adset": ("adsets", "id,name,campaign_id,effective_status,daily_budget,learning_stage_info,targeting{geo_locations}"),
          "ad": ("ads", "id,name,adset_id,campaign_id,effective_status,created_time,creative.thumbnail_width(320).thumbnail_height(320){image_hash,video_id,"
                 "product_set_id,thumbnail_url,object_story_spec,asset_feed_spec{images,videos}}")}
ANY = {"campaign": ("ACTIVE", "PAUSED", "DELETED", "ARCHIVED", "IN_PROCESS", "WITH_ISSUES"),
       "adset": ("ACTIVE", "PAUSED", "DELETED", "ARCHIVED", "CAMPAIGN_PAUSED", "IN_PROCESS", "WITH_ISSUES"), "ad": (*LISTED, "DELETED")}


def states(meta, kind, ids=()):
    """{number: how it is now} of the account's campaigns, ad sets or ads (`kind`: "campaign", "adset", "ad") that run, and of those of `ids`,
    whatever became of them; one Meta no longer knows is not there. All have "name" and "status" (Meta's effective_status); a campaign also
    "daily_budget" and "cap", an ad set "campaign", "daily_budget", "learning" ("LEARNING", "SUCCESS", "FAIL" or None) and "countries" (the
    codes it is aimed at, sorted; None when it is aimed at a group of countries, which Meta does not take apart), an ad "campaign", "adset",
    "made" (Meta's created_time) and "picture" (`creative.picture`). Amounts are in the currency's smallest unit, None for none."""
    edge, fields = STATES[kind]
    path, ids = f"{meta.account}/{edge}", sorted({str(i) for i in ids})
    rows = meta.all(path, fields=fields, effective_status=["ACTIVE"], limit=50)
    left = [i for i in ids if i not in {str(r["id"]) for r in rows}]
    for at in range(0, len(left), 50):
        rows += meta.all(path, fields=fields, limit=50, filtering=[{"field": f"{kind}.id", "operator": "IN", "value": left[at:at + 50]},
                                                                  {"field": f"{kind}.effective_status", "operator": "IN", "value": list(ANY[kind])}])
    return {str(r["id"]): _state(kind, r) for r in rows}


def _state(kind, r):
    amount = lambda k: int(r.get(k) or 0) or None  # noqa: E731
    out = {"name": r.get("name") or "", "status": r.get("effective_status") or ""}
    if kind != "campaign":
        out["campaign"] = str(r["campaign_id"])
    if kind != "ad":
        out["daily_budget"] = amount("daily_budget")
    if kind == "campaign":
        out["cap"] = amount("spend_cap")
    elif kind == "adset":
        out.update(learning=(r.get("learning_stage_info") or {}).get("status"), countries=_countries((r.get("targeting") or {}).get("geo_locations") or {}))
    else:
        out.update(adset=str(r["adset_id"]), made=r.get("created_time") or "", picture=creative.picture(r.get("creative") or {}))
    return out


def _countries(places):
    """Of whole countries, and of the regions, cities, postcodes and places that name theirs."""
    if places.get("country_groups"):
        return None
    inside = [x.get("country") for k, rows in places.items() if isinstance(rows, list) for x in rows if isinstance(x, dict)]
    return sorted({*(places.get("countries") or ()), *(c for c in inside if c)})


def ads(meta, campaign, fields=None, review=False):
    """The ads of a campaign. Without `fields`: their state, and for a catalog ad the product set it draws from, left out when Meta
    will not say it (100): the list itself does not depend on that. `review`: also what Meta said in review (`refusals` reads it)."""
    if fields:
        return meta.all(campaign + "/ads", fields=fields)
    own = AD + ("," + REVIEW if review else "")
    try:
        return meta.all(campaign + "/ads", fields=own + ",creative{product_set_id}")
    except MetaError as e:
        if e.fatal or e.throttled or e.code != 100:
            raise
        return meta.all(campaign + "/ads", fields=own)


def refusals(rows):
    """The ads of `rows` (as `ads(..., review=True)` lists them) that Meta refused or limits: [{"id", "name", "verdict", "reasons"}], in
    the order given. `verdict` is "disapproved" (Meta's DISAPPROVED) or "limited" (not refused, but Meta said something in review or names an issue, as of WITH_ISSUES). Each of
    `reasons` is {"code", "text", "where"}: Meta's name of the policy and its words, `where` "global" or the placement Meta names; an error
    of `issues_info` comes as its code, its summary and "issue". Nothing is placed or judged here: an answer in a shape nobody expected is
    kept as words with no name. A refused ad Meta gave no reason for has none."""
    out = []
    for a in rows:
        said, refused = a.get("ad_review_feedback"), a.get("effective_status") == "DISAPPROVED"
        issues = a.get("issues_info") or []
        reasons = _feedback(said) + [_issue(x) for x in (issues if isinstance(issues, list) else [issues]) if x]
        if not (refused or reasons):
            continue
        out.append({"id": str(a["id"]), "name": a.get("name") or "", "verdict": "disapproved" if refused else "limited", "reasons": reasons})
    return out


def _issue(x):
    if not isinstance(x, dict):
        return {"code": "", "text": _words(x), "where": "issue"}
    return {"code": str(x.get("error_code") or ""), "text": str(x.get("error_summary") or x.get("error_message") or ""), "where": "issue"}


def _feedback(said):
    """Meta's review feedback as [{code, text, where}]. A shape not known at any level keeps its words: no reason is dropped or breaks the rest."""
    out = []

    def keep(code, text, where):
        if (one := {"code": str(code), "text": _words(text), "where": str(where)}) not in out:
            out.append(one)

    if not said:
        return out
    if not isinstance(said, dict):
        keep("", said, "global")
        return out
    places = said.get("placement_specific")
    pairs = [("global", said.get("global"))]
    if isinstance(places, dict):
        pairs += sorted(places.items())
    elif places:
        pairs.append(("placement_specific", places))
    for place, policies in pairs:
        if isinstance(policies, dict):
            for code, text in policies.items():
                keep(code, text, place)
        elif policies:
            keep("", policies, place)
    return out


def _words(text):
    """Meta's own words, whatever shape they came in."""
    if isinstance(text, (list, tuple)):
        return "; ".join(_words(t) for t in text if t)
    return str(text or "")


def shown(meta, ad_set):
    """The ads of a set with what creative.shows needs to tell which files each one shows."""
    return meta.all(ad_set + "/ads", fields="id,name,creative{image_hash,video_id,object_story_spec,asset_feed_spec}")


def showing(meta, ad_set, hashes, films, skip):
    """The first ad of the set, but for the numbers in `skip`, that shows one of these files; None when none does. A picture is told by its hash
    in `hashes`; a video has no such name, so by (seconds, width, height) in `films`: the length within 0.1 s and the same size."""
    for a in shown(meta, ad_set):
        if a["id"] in skip:
            continue
        pictures, videos = creative.shows(a.get("creative") or {})
        if pictures & set(hashes):
            return a
        for one in videos if films else ():
            try:
                seconds, size = video(meta, one)
            except MetaError as e:
                if e.throttled or e.code == 190:
                    raise
                continue          # one Meta does not show cannot be compared
            if any(abs(seconds - long) <= 0.1 and size == (width, height) for long, width, height in films):
                return a
    return None


def cover(meta, video_id, tries):
    """The address of a video's cover, asked up to `tries` times, 15 s apart; None while Meta still works on the video."""
    for i in range(tries):
        if i:
            meta.sleep(15)
        if got := meta.video_cover(video_id):
            return got
    return None


def running(meta):
    """The ads of the account that run now, with what creative.strays and creative.words need, and how their ad set is set up."""
    return meta.all(meta.account + "/ads", limit=25, effective_status=["ACTIVE"], fields=(
        "id,name,campaign_id,adset{optimization_goal,promoted_object,attribution_spec},creative{body,title,call_to_action_type,url_tags,"
        "destination_spec,applink_treatment,degrees_of_freedom_spec,object_story_spec,asset_feed_spec}"))


def setups(meta, url_tags, event, fit=()):
    """Every ad that runs: its name, the texts it carries (creative.words), the pages it sends its viewer to (creative.links) and in what it
    differs from the way we make ads: creative.strays, and "goal" when its ad set is not aimed at `event` (Meta's name for it, as PURCHASE)."""
    out = []
    for a in running(meta):
        made, home = a.get("creative") or {}, a.get("adset") or {}
        wrong = set(creative.strays(made, url_tags, fit)) | ({"goal"} if (home.get("promoted_object") or {}).get("custom_event_type") != event else set())
        out.append({"id": str(a["id"]), "name": a.get("name") or "", "wrong": sorted(wrong), "links": creative.links(made), **creative.words(made)})
    return out


def video(meta, video_id):
    """(seconds, (width, height) of the file as uploaded or None) of a video Meta holds."""
    got = meta.get(video_id, fields="length,format")
    size = next(((f["width"], f["height"]) for f in got.get("format") or () if f.get("filter") == "native"), None)
    return float(got.get("length") or 0), size


def catalog_of(meta, product_set):
    """The number of the catalog a product set draws from, None when Meta names none."""
    return (meta.get(product_set, fields="product_catalog").get("product_catalog") or {}).get("id")


def products_in(meta, product_set):
    """The product numbers a product set's filter names."""
    return set(re.findall(r"\d{6,}", json.dumps(meta.get(product_set, fields="filter").get("filter") or "")))


def product_set(meta, catalog, name):
    """The number of the catalog's product set of this name (the first listed), None when there is none."""
    return next((x["id"] for x in meta.all(f"{catalog}/product_sets", fields="id,name") if x["name"] == name), None)


def refused(meta, catalog):
    """The products of the catalog that Meta refused in review: {"id", "retailer_id", "name", "reasons"}; `reasons` are Meta's own codes.
    Reading needs catalog_management. A MetaError of any code here, fatal ones (10, 200) too, means "the catalog cannot be read": the caller
    goes on with its round and must not stop it for that."""
    return [{"id": str(p["id"]), "retailer_id": p.get("retailer_id") or "", "name": p.get("name") or "",
             "reasons": list(p.get("review_rejection_reasons") or [])}
            for p in meta.all(f"{catalog}/products", fields="id,retailer_id,name,review_status,review_rejection_reasons")
            if str(p.get("review_status") or "").lower() == "rejected"]


def thumbnails(meta, ad_ids, size):
    """{ad number: the address of a square picture of it, `size` pixels, or None} for the ads of these numbers that Meta still lists."""
    rows = meta.all(meta.account + "/ads", fields=f"id,creative.thumbnail_width({size}).thumbnail_height({size}){{thumbnail_url}}",
                    effective_status=list(LISTED), filtering=[{"field": "ad.id", "operator": "IN", "value": list(ad_ids)}])
    return {str(a["id"]): (a.get("creative") or {}).get("thumbnail_url") for a in rows}


def pictures(meta, ad_ids, size):
    """({ad number: its small picture as a data address}, why the asking ended early or ""). Three downloads in a row that fail end it."""
    out, missed = {}, 0
    for at in range(0, len(ad_ids), 50):
        try:
            listed = thumbnails(meta, ad_ids[at:at + 50], size)
        except (MetaError, Unknown, OutOfTime) as e:
            return out, getattr(e, "text", None) or str(e)
        for ad, url in listed.items():
            got = meta.picture(url) if url and missed < 3 else None
            missed = 0 if got else missed + bool(url)
            if got:
                out[ad] = f"data:{got[0]};base64,{base64.b64encode(got[1]).decode()}"
    return out, ""
