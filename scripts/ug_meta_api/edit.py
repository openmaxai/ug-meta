"""Changing an ad that is there: read it, change the things named, read it back, and put it back when anything else moved.

What can be asked for (`want`, any of them together):
  status        "PAUSED" or "ACTIVE": the ad's own switch. It is written only when it is asked for, so an ad a person paused stays paused.
  pixel         the number of the pixel website events are counted on.
  link          where a click leads.
  url_tags      what is put behind the link.
  website_only  True: a click goes to the website and not to a shop or app, said the way new ads say it (creative.WEB); a campaign that takes
                no word about apps gets the destination alone; asked again it is "same", and `why` holds what Meta said.
  tall          a 9:16 file to stand beside the one picture or video the ad has: {"hash"} of a picture, {"video_id", "thumbnail_url"} of a video.
                Stories and Reels show it, every other placement the ad's own file. The words, the link, the switches and where a click goes stay;
                Meta takes one description only beside a second file, the ad's own. A placement Meta does not take is left out, as creative.forms does.
                With "beside", Meta's name of the file it was made of, an ad that shows another one by now is left as it is.
  feed          the other way round, for an ad whose one file is 9:16: the file to stand beside it, said the same way. Every placement but Stories
                and Reels shows it; an ad that ran in those two alone (creative.forms, `full`) then runs in the others too. Of a film in such an
                ad Meta has a number of its own, so "beside" cannot tell it there: it is told by the label creative.forms gave it.
                Not together with `tall`.
  texts         {"bodies", "titles", "descriptions"}: any of the three, each a list of 1 to 5 different texts, the one to lead first. They replace
                the ad's texts of those kinds wherever it holds them; where it holds one text only, it is the first. The kinds not named, the file,
                the link, the button, the switches, the tracking and the placement rules stay. An ad of one text of each gets the others beside it
                (as creative.forms writes a new ad) when a kind has more than one. An ad with placement rules takes one description only: the
                first. A catalog ad takes `bodies` only, and the first of them. Not together with `tall` or `feed`: ask one after the other.
The last six belong to the creative, and Meta does not change a creative: a copy is made with them, read back, and only then put on the ad.
The ad keeps its number. A copy is a new post: the likes and comments of the old one do not come along. Meta does not say whether a swap
sends the ad to review or to learning again, so a caller changes one ad first and the others when that one runs again.

Keep what `read` gave before the first write: it is what `differences` compares with and what `restore` goes back to.

`change` and `restore` answer {"ad", "code", "why", "wrong", "after"}. `code`:
  done       as asked, read back, nothing else moved
  same       it was so already; nothing written
  moved      it is no longer as it was kept (`wrong` says where); nothing written
  untouched  not done (`why`); the ad is as it was. A copy of its creative may have been left in the account, on no ad
  restored   written, read back wrong (`wrong`), and put back
  stuck      written, read back wrong, and it could not be put back: a person looks at it
  unclear    Meta stopped answering after a write: ask again later with the same `before`
  unopened   all else is as asked, but it is not open (asked again after `unclear`): a new `read` and a new request open it
Asked again with a `before` from earlier, an ad that anything has written to since is never opened: `moved`.
`wrong` holds field names as Meta says them ("status", "tracking_specs", "creative.url_tags")."""

import copy
import json

from .creative import FEED, KINDS, STORY, TALL, WEB, WEBSITE, ladder
from .graph import MetaError, OutOfTime, Unknown

# Of a creative: what makes it, which is what a copy is made with.
COPIED = ("object_story_spec", "asset_feed_spec", "degrees_of_freedom_spec", "url_tags", "destination_spec", "product_set_id", "applink_treatment",
          "contextual_multi_ads", "instagram_user_id", "template_url_spec", "platform_customizations", "interactive_components_spec",
          "format_transformation_spec", "portrait_customizations", "creative_sourcing_spec", "media_sourcing_spec", "threads_user_id",
          "branded_content", "recommender_settings", "authorization_category")
FIELDS = ("id,name,account_id,adset_id,updated_time,status,effective_status,issues_info,tracking_specs,"
          "creative{id,name,object_story_id,effective_object_story_id," + ",".join(COPIED) + "}")
SIDES = {"tall": "feed", "feed": "tall"}          # a second file that can be asked for: what the ad's own file then is
CREATIVE_WANTS = {"link", "url_tags", "website_only", "texts", *SIDES}
WANTS = {"status", "pixel", *CREATIVE_WANTS}
SILENT = (Unknown, OutOfTime)
NOT_THROUGH = {"DISAPPROVED", "WITH_ISSUES", "PENDING_REVIEW", "IN_PROCESS"}          # of effective_status
# Items Meta writes into an ad's tracking by itself: they name the page, the post or a conversion of Meta's own.
META_OWN = {"page", "post", "post.wall", "conversion_id"}
# A creative made before Meta split this switch up reads back with it, and Meta takes no new creative that says it.
RETIRED = "standard_enhancements"
# An ad of one file of its own, by the part that holds it: the file's fields as an asset takes them, and the words. An ad with anything else in it is
# not rebuilt with a second file: what we do not know would be lost.
ONE_FILE = {"link_data": ("image", {"image_hash": "hash"}, {"bodies": "message", "titles": "name", "descriptions": "description"}),
            "video_data": ("video", {"video_id": "video_id", "image_hash": "thumbnail_hash", "image_url": "thumbnail_url"},
                           {"bodies": "message", "titles": "title", "descriptions": "link_description"})}
# What of an object_story_spec says who speaks; the rest of it is the ad.
WHO = {"page_id", "instagram_user_id", "instagram_actor_id"}


def read(meta, ad):
    """The ad as it is: its switch, state, problems, tracking and whole creative. Plain JSON, to keep on disk."""
    return meta.get(ad, fields=FIELDS)


def pixels(snapshot):
    """The pixels an ad's website events are counted on."""
    return {str(p) for item in snapshot.get("tracking_specs") or () for p in item.get("fb_pixel") or ()}


def brief(snapshot):
    """The ad in the words the client is told it: {"ad", "name", "status", "effective_status", "pixel", "link", "url_tags"}; {} for none."""
    if not snapshot:
        return {}
    creative = snapshot.get("creative") or {}
    link = next((place[key] for place, key in _links(_body(creative))), None)
    return {"ad": str(snapshot.get("id")), "name": snapshot.get("name"), "status": snapshot.get("status"), "effective_status": snapshot.get("effective_status"),
            "pixel": sorted(pixels(snapshot)), "link": link, "url_tags": creative.get("url_tags") or None}


def held(snapshot):
    """Why Meta has something against an ad, however well it reads back: what it lists as issues, or a state it has not let through. None:
    nothing."""
    snapshot = snapshot or {}
    issues, state = snapshot.get("issues_info") or [], snapshot.get("effective_status")
    said = [x.get("error_message") or x.get("error_summary") or "Meta 记了一个问题，没说是什么" for x in issues]
    if state in NOT_THROUGH:
        said.append(f"Meta 上的状态是 {state}")
    return "；".join(dict.fromkeys(said)) or None


def wants(items):
    """A `want` from the way a person types it: ["status=paused", "pixel=123", "link=https://…", "url_tags=a=b&c=d", "website_only=true"].
    Raises ValueError for anything that cannot be asked."""
    want = {}
    for item in items:
        key, sign, value = item.partition("=")
        if not sign or key in want:
            raise ValueError(f"write each thing once, as name=value, not {item!r}")
        want[key] = value.upper() if key == "status" else True if (key, value) == ("website_only", "true") else value
    _check(want)
    return want


def plan(snapshot, want):
    """What `want` means for this ad, to tell the client before anything is done: {"cannot", "new_creative", "new_post", "adds_website_only",
    "drops_descriptions"}. `drops_descriptions`: how many descriptions are left out, as Meta takes one only with placement rules: of the ad's own
    when a second file comes, of those asked with `texts` for an ad that has such rules.
    `adds_website_only`: not asked for, but the new creative will say the click goes to the website only, as the old one says nothing.
    `cannot`: None, or why this ad cannot be changed so: "no_creative" (Meta does not say what it is made of), "post_link" (it is a post of the
    page, and the link is the post's), "links" (it has no one link: none, or one on each card); for `tall` and `feed`: "one_file" (it is not made of one picture or video that
    leads to a website: a catalog, cards, a post, a form, or something in it we do not know), "sized" (it has a file for some placements already),
    "kind" (a picture for a video or the other way round), "other_file" (its file is not the one said in "beside"); for `texts`: "post_text" (it
    is a post of the page, and the texts are the post's), "catalog_text" (a catalog ad: its title and description are the product's, only
    `bodies` can be asked), "text_shape" (it holds its texts in a way we do not rebuild: cards, other texts for some placements or languages,
    a kind the placement rules do not name, or something in it we do not know)."""
    _check(want)
    old = snapshot.get("creative") or {}
    body = _body(old)
    cannot = None
    if CREATIVE_WANTS & set(want):
        if "object_story_spec" not in body and "object_story_id" not in body:
            cannot = "no_creative"
        elif "link" in want and "object_story_id" in body:
            cannot = "post_link"
        elif "link" in want and (body.get("template_url_spec") or len({place[key] for place, key in _links(body)}) != 1):
            cannot = "links"
        elif "texts" in want and (why := _no_texts(body, want["texts"])):
            cannot = why
        elif (side := _side(want)) and not _has(body, want[side], side):
            cannot = _no_second(body, want[side], side)
    new = not cannot and (_wanted(body, want) != body or bool(want.get("website_only")) and not _website_only(old))
    unasked = new and not want.get("website_only") and "destination_spec" in body and not old.get("destination_spec")
    said = 0          # the descriptions there would be, where only one can stay
    if new and (side := _side(want)) and not _has(body, want[side], side):
        said = len(_descriptions(body))
    elif new and _rules(body):
        said = len((want.get("texts") or {}).get("descriptions", ()))
    return {"cannot": cannot, "new_creative": new, "new_post": new and "object_story_spec" in body, "adds_website_only": bool(unasked),
            "drops_descriptions": max(0, said - 1)}


def differences(before, after, want):
    """Where `after` is not `before` with `want` done to it, as field names. Empty: the things named changed and nothing else.
    Not counted: the creative's number and name, addresses Meta signs anew at every read, numbers it gives labels, the items it writes into
    the tracking itself, switches of its own changes to a creative that it adds turned off, and the product tag it puts in the middle."""
    out = []
    for field in ("name", "adset_id"):
        if before.get(field) != after.get(field):
            out.append(field)
    if after.get("status") != want.get("status", before.get("status")):
        out.append("status")
    tracked = [want["pixel"]] if "pixel" in want else sorted(pixels(before))
    kept = [x for x in _own_tracking(before) if "fb_pixel" not in x]
    if not {*tracked} <= pixels(after) or tracked and pixels(after) - {*tracked} or any(x not in (after.get("tracking_specs") or []) for x in kept):
        out.append("tracking_specs")
    old, new = before.get("creative") or {}, after.get("creative") or {}
    copied = old.get("id") != new.get("id")
    means = plan(before, want) if CREATIVE_WANTS & set(want) else None
    if means and not means["cannot"]:
        forms = [_wanted(_body(old), want, places) for places in TALL]          # with a tall file: whichever of them Meta took
        expected = next((x for x in forms if _rules(_bare(x)) == _rules(_bare(_as_read(new)))), forms[0])
        if expected == _body(old) and not means["new_creative"]:
            expected = _as_read(old)
        if copied and want.get("website_only") and not new.get("applink_treatment") and not old.get("applink_treatment"):
            expected.pop("applink_treatment", None)          # Meta took the copy without it (see change)
        _not_given_back(expected, new)
    else:
        expected = _as_read(old)
        if means:          # what cannot be asked of this ad is never "as asked"
            out.append("creative")
    found = len(out)
    _compare(_bare(expected, copied), _bare(_as_read(new), copied), "creative", out)
    if copied and _other_post(old, new):
        out.append("creative.effective_object_story_id")
    # Lists are compared in any order, as Meta may give them back so. The creative the ad had all along is not "as asked" for that: texts in
    # another order are another creative (not with placement rules, where Meta keeps no order).
    if "texts" in want and not copied and len(out) == found and means["new_creative"]:
        out.append("creative.asset_feed_spec")
    return out


def change(meta, before, want):
    """Do `want` to the ad that `before` (from `read`, kept by the caller) is. See the module for the answer.
    Raises what `graph` raises only while nothing has been written (a dead token, too many requests)."""
    ad = before["id"]
    means = plan(before, want)
    now = read(meta, ad)
    if not differences(before, now, want):
        return _answer(ad, "same", after=now)
    opening = want.get("status") == "ACTIVE" and before.get("status") != "ACTIVE"
    first = {k: v for k, v in want.items() if k != "status" or not opening}
    if moved := differences(before, now, {}):
        if opening and first and not differences(before, now, first):
            return _answer(ad, "unopened", wrong=["status"], after=now)
        return _answer(ad, "moved", wrong=moved, after=now)
    if opening and now.get("updated_time") != before.get("updated_time"):
        return _answer(ad, "moved", wrong=["updated_time"], after=now)          # someone wrote to it since: it may have been paused again
    if means["cannot"]:
        return _answer(ad, "untouched", why=means["cannot"], after=now)

    body, copied, rest = {}, None, {k: v for k, v in want.items() if k != "website_only"}
    if means["new_creative"]:
        old, side = _body(before["creative"]), _side(want)
        forms = [_wanted(old, want, places) for places in (TALL if side and not _has(old, want[side], side) else TALL[:1])]
        unsaid = bool(want.get("website_only")) and "applink_treatment" not in old
        others = {k: v for k, v in rest.items() if k in CREATIVE_WANTS}
        only_apps = unsaid and _no_shop(before["creative"]) and not (others and plan(before, others)["new_creative"])
        if unsaid and not only_apps:          # and each without the word about apps
            forms = [y for x in forms for y in (x, {k: v for k, v in x.items() if k != "applink_treatment"})]
        path, name = f"act_{before['account_id']}/adcreatives", before["creative"].get("name") or before["name"]
        try:
            made, form = ladder(forms, 0, lambda x: meta.post(path, {"name": name, **x}))          # refused, nothing was made: the next form
            copied, spec = str(made["id"]), forms[form]
            made = meta.get(copied, fields=",".join(("id", "object_story_id", "effective_object_story_id", *COPIED)))
        except MetaError as e:
            if e.fatal or e.throttled:
                raise
            # All it lacks is the word Meta does not take: as far as it goes, so the ads after it have their turn.
            return _answer(ad, "same" if only_apps and not differences(before, now, rest) else "untouched", why=str(e), after=now)
        except SILENT as e:
            return _answer(ad, "untouched", why=str(e), after=now)
        wrong = []
        _not_given_back(spec, made)
        _compare(_bare(spec, True), _bare(_as_read(made), True), "creative", wrong)
        if _other_post(before["creative"], made):
            wrong.append("creative.effective_object_story_id")
        if wrong:
            return _answer(ad, "untouched", why="the copy of the creative is not the creative", wrong=wrong, after=now)
        body["creative"] = {"creative_id": copied}
    if "pixel" in want and pixels(before) != {want["pixel"]}:
        body["tracking_specs"] = [x for x in _own_tracking(before) if "fb_pixel" not in x] + [{"action.type": ["offsite_conversion"], "fb_pixel": [want["pixel"]]}]
    elif copied and _own_tracking(before):
        body["tracking_specs"] = _own_tracking(before)          # said again: a new creative must not cost the ad its pixel
    if want.get("status") == "PAUSED" and before.get("status") != "PAUSED":
        body["status"] = "PAUSED"

    after = now
    if body:
        after, why, silent = _write(meta, ad, body)
        if after is None:
            return _answer(ad, "unclear", why=why)
        wrong = differences(before, after, first) if first else []
        if wrong:
            if not differences(before, after, {}):          # refused, never arrived, or taken and not done
                return _answer(ad, "untouched", why=why or "Meta said yes and did not do it", after=after)
            return _back(meta, before, wrong, why)
    if opening:
        after, why, silent = _write(meta, ad, {"status": "ACTIVE"})
        if after is None:
            return _answer(ad, "unclear", why=why)
        if wrong := differences(before, after, want):
            if not differences(before, after, {}):
                return _answer(ad, "untouched", why=why or "Meta did not open it", after=after)
            return _back(meta, before, wrong, why)
    return _answer(ad, "done", after=after)


def restore(meta, before):
    """Give the ad the creative and the tracking it had when `before` was read, and close it if it was closed then. Never opens an ad: one we
    paused stays paused. `code`: same, restored, stuck or unclear."""
    ad = before["id"]
    try:
        now = read(meta, ad)
    except (MetaError, *SILENT) as e:
        return _answer(ad, "unclear", why=str(e))
    body = {}
    swapped = (now.get("creative") or {}).get("id") != before["creative"]["id"]
    if swapped:
        body["creative"] = {"creative_id": before["creative"]["id"]}
    if pixels(now) != pixels(before) or swapped and _own_tracking(before):
        body["tracking_specs"] = _own_tracking(before)
    if before.get("status") == "PAUSED" and now.get("status") == "ACTIVE":
        body["status"] = "PAUSED"
    if not body:
        return _answer(ad, "same", after=now)
    after, why, _silent = _write(meta, ad, body)
    if after is None:
        return _answer(ad, "unclear", why=why)
    wrong = [f for f, ok in (("creative", (after.get("creative") or {}).get("id") == before["creative"]["id"]), ("tracking_specs", pixels(after) == pixels(before)),
                             ("status", before.get("status") != "PAUSED" or after.get("status") != "ACTIVE")) if not ok]
    return _answer(ad, "stuck" if wrong else "restored", why=why if wrong else None, wrong=wrong, after=after)


def each(meta, ads, want, keep, one_first=False):
    """`want` done to these ads one after the other, stopping at the first that is not done or same. `keep(before)` is called with each ad as it
    is, before anything is written to it: the caller puts it away. {"ads": [the answers], "left": [the ads not tried], "waiting": None}.
    `want` may be a function that gives the want of an ad's number, asked when it is that ad's turn: each ad may have a tall file of its own,
    and {} is for one that was done before (it still has to run before the others follow).
    `one_first`: the first ad goes alone when `want` changes the creative and the first has just got a new one, or Meta holds it (`held`):
    "waiting" says why; asked again later, the others follow once the first is fine. A first that does not run tries nothing out, so others
    that do run wait then too (unless `want` stops them all). And a first that already has its new creative but is closed is not opened here (`unopened`): somebody may
    have closed it since."""
    asked = want
    if not callable(asked):
        _check(asked)
    out, ads = [], list(ads)
    for i, ad in enumerate(ads):
        want = {}
        try:
            want = asked(ad) if callable(asked) else asked
            before = read(meta, ad)
            tried = one_first and not i and bool(ads[1:]) and (callable(asked) or bool(CREATIVE_WANTS & set(want)))
            if tried and want.get("status") == "ACTIVE" and before.get("status") != "ACTIVE" and not plan(before, want)["new_creative"] \
                    and not differences(before, before, {k: v for k, v in want.items() if k != "status"}):
                return {"ads": [_answer(ad, "unopened", wrong=["status"], after=before)], "left": ads[1:],
                        "waiting": "第一条的创意已经换过、现在停着，可能是有人停的：不替它打开。要打开它请单独说"}
            if not differences(before, before, want):
                got = _answer(ad, "same", after=before)
            else:
                keep(before)
                got = change(meta, before, want)
        except (MetaError, *SILENT) as e:           # nothing was written to this one
            got = _answer(ad, "untouched", why=str(e))
        out.append(got)
        if got["code"] not in ("done", "same"):
            return {"ads": out, "left": ads[i + 1:], "waiting": None}
        if one_first and not i and ads[1:] and (callable(asked) or CREATIVE_WANTS & set(want)):
            swapped = got["code"] == "done" and (got["after"]["creative"] or {}).get("id") != (before["creative"] or {}).get("id")
            why = "第一条刚换了新创意，等它在 Meta 上重新跑起来再改其余的" if swapped else held(got["after"]) or (want.get("status") != "PAUSED" and _no_trial(meta, got["after"], ads[1:]) or None)
            if why:
                return {"ads": out, "left": ads[1:], "waiting": why}
    return {"ads": out, "left": [], "waiting": None}


def _no_trial(meta, first, rest):
    """Why a first ad that does not run says nothing about the others; None when it runs, or none of the others does either."""
    if first.get("effective_status") == "ACTIVE":
        return None
    try:
        if not any(read(meta, ad).get("effective_status") == "ACTIVE" for ad in rest):
            return None
    except (MetaError, *SILENT) as e:
        return f"其余广告在不在投放读不到：{e}"
    return "第一条没在投放，试不出来：把一条在投的排在第一个"


def _answer(ad, code, why=None, wrong=(), after=None):
    return {"ad": str(ad), "code": code, "why": why, "wrong": list(wrong), "after": after}


def _write(meta, ad, body):
    """(the ad as it reads afterwards or None when it cannot be read, why the write gave no yes, whether it gave no answer at all).
    Sent once: whether it took effect is read, not guessed."""
    why, silent = None, False
    try:
        meta.post(ad, body)
    except MetaError as e:
        why = str(e)
    except SILENT as e:
        why, silent = str(e), True
    try:
        return read(meta, ad), why, silent
    except (MetaError, *SILENT) as e:
        return None, why or str(e), silent


def _back(meta, before, wrong, why):
    got = restore(meta, before)
    code = {"same": "restored"}.get(got["code"], got["code"])
    if code == "restored":          # what cannot be put back is not restored; a stop that stays is no harm
        after = got["after"]
        if [f for f in differences(before, after, {}) if not (f == "status" and after.get("status") == "PAUSED")]:
            code = "stuck"
    return _answer(before["id"], code, why=why or got["why"], wrong=wrong, after=got["after"])


def _check(want):
    if not want or set(want) - WANTS:
        raise ValueError(f"an ad can be asked for {', '.join(sorted(WANTS))}, not {sorted(want)}")
    if "status" in want and want["status"] not in ("ACTIVE", "PAUSED"):
        raise ValueError(f"status is ACTIVE or PAUSED, not {want['status']!r}")
    if "pixel" in want and not (isinstance(want["pixel"], str) and want["pixel"].isdigit()):
        raise ValueError(f"pixel is a pixel's number as text, not {want['pixel']!r}")
    if "link" in want and not (isinstance(want["link"], str) and want["link"].startswith(("https://", "http://"))):
        raise ValueError(f"link is a web address, not {want['link']!r}")
    if "url_tags" in want and not isinstance(want["url_tags"], str):
        raise ValueError(f"url_tags is text, not {want['url_tags']!r}")
    if "website_only" in want and want["website_only"] is not True:
        raise ValueError("website_only can only be asked for: True")
    if "texts" in want:
        texts = want["texts"]
        if not (isinstance(texts, dict) and texts and not set(texts) - set(KINDS) and all(
                isinstance(v, list) and 1 <= len(v) <= 5 and all(isinstance(x, str) and x.strip() for x in v) and len(set(v)) == len(v)
                for v in texts.values())):
            raise ValueError(f"texts is any of {', '.join(KINDS)}, each a list of 1 to 5 different texts, not {texts!r}")
        if _side(want):
            raise ValueError("texts and a second file are asked for one after the other, not together")
    if {*SIDES} <= set(want):
        raise ValueError("an ad has one file of its own: ask for tall or for feed, not both")
    side = _side(want)
    if side and not (isinstance(want[side], dict) and set(want[side]) - {"beside"} in ({"hash"}, {"video_id", "thumbnail_url"}) and all(want[side].values())):
        raise ValueError(f"{side} is {{'hash'}} of a picture or {{'video_id', 'thumbnail_url'}} of a video, with or without 'beside', not {want[side]!r}")


def _side(want):
    """Which second file is asked for: "tall", "feed" or None."""
    return next((x for x in SIDES if x in want), None)


def _own_tracking(snapshot):
    """The items of the ad's tracking that a person or a program put there."""
    return [copy.deepcopy(x) for x in snapshot.get("tracking_specs") or () if not META_OWN & set(x)]


def _as_read(creative):
    """What a creative is made of, from the way Meta gives it back."""
    out = {k: copy.deepcopy(creative[k]) for k in COPIED if creative.get(k) not in (None, "", [], {})}
    if creative.get("object_story_id"):     # a creative on a post is that post, also where Meta gives the post's own make back beside it
        out.pop("object_story_spec", None)
        out["object_story_id"] = creative["object_story_id"]
    switches = (out.get("degrees_of_freedom_spec") or {}).get("creative_features_spec")
    if switches:
        switches.pop(RETIRED, None)
    if _meta_tag(out.get("interactive_components_spec")):
        del out["interactive_components_spec"]
    return out


def _meta_tag(spec):
    """The product tag Meta puts on a new creative by itself, whatever the switches say: one, in the very middle of the picture (read on a live
    account, 2026-12-25). It is neither asked for in a copy nor compared. Tags a person placed, several or elsewhere, are the ad's own."""
    parts = spec.get("components") if isinstance(spec, dict) else None
    return isinstance(parts, list) and len(parts) == 1 and set(spec) == {"components"} and set(parts[0]) == {"type", "position_spec", "product_tag_spec"} \
        and parts[0]["type"] == "PRODUCT_TAG" and parts[0]["position_spec"] == {"x": 0.5, "y": 0.5}


def _body(creative):
    """The same, as Meta takes it for a new creative. A creative from before destinations were said is copied as website only: without a word
    Meta would give the copy its own default, the website and the shop."""
    out = _as_read(creative)
    for part in _dicts(out):
        if part.get("image_hash"):                  # read back with its address beside it, and Meta takes only one of the two
            part.pop("image_url", None)
            part.pop("picture", None)
        if part.get("thumbnail_hash"):
            part.pop("thumbnail_url", None)
        if part.get("hash"):
            part.pop("url", None)
    for label in _labels(out):
        label.pop("id", None)
    if out and "destination_spec" not in out and not (out.get("asset_feed_spec") or {}).get("onsite_destinations"):
        out.update(copy.deepcopy(WEBSITE))
    return out


def _wanted(body, want, places=TALL[0]):
    out = copy.deepcopy(body)
    if "link" in want:
        for place, key in _links(out):
            place[key] = want["link"]
    if "url_tags" in want:
        if want["url_tags"]:
            out["url_tags"] = want["url_tags"]
        else:
            out.pop("url_tags", None)
    if want.get("website_only") and not _website_only(body):
        out.update(copy.deepcopy(WEB))
        feed = out.get("asset_feed_spec")
        if feed:
            feed.pop("onsite_destinations", None)
            if not feed:
                del out["asset_feed_spec"]
    if "texts" in want:
        _put_texts(out, want["texts"])
    if (side := _side(want)) and not _has(body, want[side], side):
        _add_second(out, want[side], side, places)
    return out


def _other_post(old, new):
    """Whether `new`, made for an ad that is on a post already (_body says the post), shows another post than `old` did: the number it was made
    with may read back the same while the post people see (effective_object_story_id) is not."""
    was, now = ((x.get("effective_object_story_id") or x.get("object_story_id")) for x in (old, new))
    return "object_story_id" in _body(old) and was != now


def _label(body, kind):
    """The one label all placement rules give the texts of a kind; None when they name none, or not all the same."""
    names = {(rule.get(KINDS[kind] + "_label") or {}).get("name") for rule in _rules(body)}
    return names.pop() if len(names) == 1 else None


def _no_texts(body, texts):
    """Why an ad's texts cannot be replaced (see plan); None when they can."""
    if "object_story_id" in body:
        return "post_text"
    story, feed, rules = body.get("object_story_spec") or {}, body.get("asset_feed_spec") or {}, _rules(body)
    parts = [k for k in story if k not in WHO]
    if parts == ["template_data"]:
        if set(texts) != {"bodies"}:
            return "catalog_text"
        return "text_shape" if story["template_data"].get("child_attachments") or any(feed.get(k) for k in KINDS) else None
    known = {"text", "adlabels"} if rules else {"text"}
    if any(set(x) - known for k in KINDS for x in feed.get(k) or ()):
        return "text_shape"
    if rules:
        ok = not parts and feed.get("optimization_type") == "PLACEMENT" and all(_label(body, k) for k in texts)
    else:
        ok = len(parts) == 1 and parts[0] in ONE_FILE and not story[parts[0]].get("child_attachments") \
            and feed.get("optimization_type", "DEGREES_OF_FREEDOM") == "DEGREES_OF_FREEDOM"
    return None if ok else "text_shape"


def _put_texts(body, texts):
    """Write `texts` wherever an ad that can take them (_no_texts says so) holds texts of those kinds."""
    feed = body.get("asset_feed_spec") or {}
    if _rules(body):
        for k, new in texts.items():
            new = new[:1] if k == "descriptions" else new
            if sorted(x.get("text") or "" for x in feed.get(k) or ()) != sorted(new):          # Meta gives them back in no order of ours
                feed[k] = [{"text": x, "adlabels": [{"name": _label(body, k)}]} for x in new]
        return
    story = body["object_story_spec"]
    if story.get("template_data"):
        story["template_data"]["message"] = texts["bodies"][0]
        return
    part = next(k for k in ONE_FILE if story.get(k))
    one, words = story[part], ONE_FILE[part][2]
    if not any(feed.get(k) for k in KINDS) and any(len(v) > 1 for v in texts.values()):
        texts = beside = {**{k: [one[w]] for k, w in words.items() if one.get(w)}, **texts}          # all its texts, as creative.forms writes them
    else:
        beside = {k: v for k, v in texts.items() if k in feed or len(v) > 1}
    if beside:
        body["asset_feed_spec"] = {"optimization_type": "DEGREES_OF_FREEDOM", **feed, **{k: [{"text": x} for x in v] for k, v in beside.items()}}
    for k, v in texts.items():
        if words[k] in one or k not in feed:          # beside a list Meta does not give the ad's own text back: it is not missing then
            one[words[k]] = v[0]


def _has(body, file, side):
    """Whether a file is one of those a creative shows by placement. Meta gives its copy of a film another number: that is told by its label."""
    feed = body.get("asset_feed_spec") or {}
    if "hash" in file:
        return bool(_rules(body)) and any(x.get("hash") == file["hash"] for x in feed.get("images") or ())
    return bool(_rules(body)) and any(y.get("name") == _name(file, side) for x in feed.get("videos") or () for y in x.get("adlabels") or ())


def _name(file, side):
    """The label of a second file. Of a film it holds the number it was uploaded under."""
    return side if "hash" in file else f"{side} {file['video_id']}"


def _rules(body):
    return (body.get("asset_feed_spec") or {}).get("asset_customization_rules")


def _full(body):
    """("image" or "video", the file) of an ad of one 9:16 file for Stories and Reels alone, as creative.forms writes it; None for any other."""
    feed, rules = body.get("asset_feed_spec") or {}, _rules(body) or ()
    files = [(kind, x) for kind in ("image", "video") for x in feed.get(kind + "s") or ()]
    same = [{k: v for k, v in rule.items() if k not in ("customization_spec", "priority")} for rule in rules]
    if len(files) != 1 or not rules or any(x != same[0] for x in same) or files[0][1].get("adlabels") != [{"name": "tall"}] \
            or same[0].get(files[0][0] + "_label") != {"name": "tall"}:
        return None
    # Every rule names placements, and only those: one more, or a rule for everything, and it is not that ad.
    named = [[(k, x) for k, v in (rule.get("customization_spec") or {}).items() if k.endswith("_positions") for x in v] for rule in rules]
    return files[0] if all(named) and all(x in STORY.get(k, ()) for rule in named for k, x in rule) else None


def _no_second(body, file, side):
    """Why an ad cannot take a second file beside its own (see plan); None when it can."""
    story, feed = body.get("object_story_spec") or {}, body.get("asset_feed_spec") or {}
    if _rules(body):
        if side != "feed" or not (full := _full(body)):
            return "sized"
        if (full[0] == "image") != ("hash" in file):
            return "kind"
        return "other_file" if "hash" in file and file.get("beside", full[1]["hash"]) != full[1]["hash"] else None
    part = next((k for k in ONE_FILE if story.get(k)), None)
    if not part or set(story) - {part, "page_id", "instagram_user_id", "instagram_actor_id"} \
            or set(feed) - {*KINDS, "optimization_type", "onsite_destinations"} or feed.get("optimization_type", "DEGREES_OF_FREEDOM") != "DEGREES_OF_FREEDOM":
        return "one_file"
    kind, own, words = ONE_FILE[part]
    one, button = story[part], story[part].get("call_to_action") or {}
    known = {"link", "call_to_action", *own, *words.values()}
    if set(one) - known or next(iter(own)) not in one or set(button.get("value") or {}) - {"link"} or not button.get("type") or len({p[k] for p, k in _links(body)}) != 1 \
            or any(set(x) - {"text"} for k in KINDS for x in feed.get(k) or ()):
        return "one_file"
    if (kind == "image") != ("hash" in file):
        return "kind"
    return "other_file" if file.get("beside", one[next(iter(own))]) != one[next(iter(own))] else None


def _descriptions(body):
    """The descriptions of an ad of one file, the ad's own first."""
    story = body.get("object_story_spec") or {}
    own = [story[k][words["descriptions"]] for k, (_kind, _file, words) in ONE_FILE.items() if (story.get(k) or {}).get(words["descriptions"])]
    return list(dict.fromkeys([*own, *(x["text"] for x in (body.get("asset_feed_spec") or {}).get("descriptions") or () if x.get("text"))]))


def _add_second(body, new, side, places):
    """Turn an ad of one file (_no_second says it is) into one of two: the same rules as creative.forms writes for a new ad."""
    name, new = _name(new, side), {k: v for k, v in new.items() if k != "beside"}
    shown = [(places, "tall"), (FEED, "feed"), ({}, "feed")]
    if _rules(body):
        feed, (kind, _own) = body["asset_feed_spec"], _full(body)
        rest = {k: v for k, v in _rules(body)[0].items() if k not in ("customization_spec", "priority")}
        feed[kind + "s"].append({**new, "adlabels": [{"name": name}]})
    else:
        part = next(k for k in ONE_FILE if body["object_story_spec"].get(k))
        kind, file, words = ONE_FILE[part]
        link = next(place[key] for place, key in _links(body))
        one, old = body["object_story_spec"].pop(part), body.get("asset_feed_spec") or {}
        texts = {k: [x["text"] for x in old.get(k) or ()] or [one.get(words[k])] * bool(one.get(words[k])) for k in KINDS}
        texts["descriptions"] = _descriptions({"object_story_spec": {part: one}, "asset_feed_spec": old})[:1]
        texts = {k: v for k, v in texts.items() if v}
        rest = {KINDS[k] + "_label": {"name": "words"} for k in texts}
        files = [{**x, "adlabels": [{"name": n}]} for n, x in ((SIDES[side], {to: one[k] for k, to in file.items() if one.get(k)}), (name, new))]
        feed = body["asset_feed_spec"] = {
            **{k: v for k, v in old.items() if k not in KINDS}, "ad_formats": ["SINGLE_" + kind.upper()], "optimization_type": "PLACEMENT",
            kind + "s": files, "link_urls": [{"website_url": link}],
            "call_to_action_types": [one["call_to_action"]["type"]], **{k: [{"text": x, "adlabels": [{"name": "words"}]} for x in v] for k, v in texts.items()}}
    feed["asset_customization_rules"] = [{"customization_spec": copy.deepcopy(spec), **rest, kind + "_label": {"name": name if at == side else at}, "priority": n}
                                         for n, (spec, at) in enumerate(shown, 1)]


def _no_shop(creative):
    """It says it stays out of the shop. Switches Meta adds beside the destination do not count."""
    return ((creative.get("destination_spec") or {}).get("destination_type") == WEB["destination_spec"]["destination_type"]
            and not (creative.get("asset_feed_spec") or {}).get("onsite_destinations"))


def _website_only(creative):
    """Said in full: out of the shop and out of apps. Without the word about apps Ads Manager shows "App" as where the ad leads (2026-12-25)."""
    return _no_shop(creative) and creative.get("applink_treatment") == WEB["applink_treatment"]


def _links(body):
    """Every (dict, key) of a creative that holds where a click leads."""
    story = body.get("object_story_spec") or {}
    out = []
    for kind in ("link_data", "video_data", "template_data"):
        ad = story.get(kind) or {}
        for part in (ad, *(ad.get("child_attachments") or ())):
            out += [(part, "link")] if part.get("link") else []
            value = (part.get("call_to_action") or {}).get("value") or {}
            out += [(value, "link")] if value.get("link") else []
    out += [(x, "website_url") for x in (body.get("asset_feed_spec") or {}).get("link_urls") or () if x.get("website_url")]
    return out


def _dicts(x):
    if isinstance(x, dict):
        yield x
    for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
        yield from _dicts(v)


def _not_given_back(expected, got):
    """Take out of `expected` the ad's own text of a kind that a list beside it holds, where Meta leaves it out of what it gives back: it takes
    the text with the ad and then shows the list only (tried on our test account, 2026-12-24)."""
    lists = got.get("asset_feed_spec") or {}
    for part, (_, _, words) in ONE_FILE.items():
        own, back = (x.get("object_story_spec", {}).get(part) or {} for x in (expected, got))
        for k, word in words.items():
            if lists.get(k) and word not in back:
                own.pop(word, None)


def _labels(x):
    for part in _dicts(x):
        for key, v in part.items():
            if key == "adlabels" and isinstance(v, list):
                yield from (y for y in v if isinstance(y, dict))
            elif key.endswith("_label") and isinstance(v, dict):
                yield v


def _bare(made_of, copy_of=False):
    """A creative's parts without what differs between two reads of the same thing; with `copy_of`, between a creative and a copy of it: Meta
    copies every film of a list for a new creative, under a number of its own. Such a film is then told by its cover and its placements only."""
    out = copy.deepcopy(made_of)
    for part in _dicts(out):
        for key in ("image_url", "picture", "thumbnail_url", *(["url"] if "hash" in part else [])):
            part.pop(key, None)
        if isinstance(rule := part.get("customization_spec"), dict):          # read back with every age filled in and the positions in Meta's order
            for key, everyone in (("age_min", 13), ("age_max", 65)):
                if rule.get(key) == everyone:
                    del rule[key]
            for key in [k for k, v in rule.items() if isinstance(v, list)]:
                rule[key] = sorted(rule[key], key=str)
    for label in _labels(out):
        label.pop("id", None)
    feed = out.get("asset_feed_spec") or {}
    for one in (feed.get("videos") or ()) if copy_of else ():
        one.pop("video_id", None)
    for key in {*KINDS, "images", "videos"} & set(feed):          # Meta gives them back in an order of its own; which goes where is said by the labels
        feed[key] = sorted(feed[key], key=lambda x: json.dumps(x, sort_keys=True))
    return out


def _turned_off(x):
    """Nothing but switches, all off: what Meta adds to a creative by itself."""
    return x is False or x == {"enroll_status": "OPT_OUT"} or isinstance(x, dict) and bool(x) and all(map(_turned_off, x.values()))


def _covers(expected, got):
    """The films as Meta gives them back, without the cover's number where we knew only its address: Meta stores that picture for the copy."""
    return [{k: v for k, v in b.items() if k != "thumbnail_hash" or k in a} for a, b in zip(expected, got)]


def _compare(expected, got, path, out):
    if path.endswith("asset_feed_spec.videos") and isinstance(expected, list) and isinstance(got, list) and len(expected) == len(got):
        got = _covers(expected, got)
    if isinstance(expected, dict) and isinstance(got, dict):
        for key in sorted({*expected, *got}):
            here = f"{path}.{key}"
            if key not in expected:
                added = got[key]
                if _turned_off(added):
                    continue
                if (path == "creative" or path.endswith(".object_story_spec")) and key in ("instagram_user_id", "instagram_actor_id"):
                    continue          # Meta fills in the page's Instagram account some time after a creative is made
                out.append(here)
            elif key not in got:
                out.append(here)
            else:
                _compare(expected[key], got[key], here, out)
    elif expected != got:
        out.append(path)
