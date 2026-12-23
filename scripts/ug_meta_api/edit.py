"""Changing an ad that is there: read it, change the things named, read it back, and put it back when anything else moved.

What can be asked for (`want`, any of them together):
  status        "PAUSED" or "ACTIVE": the ad's own switch. It is written only when it is asked for, so an ad a person paused stays paused.
  pixel         the number of the pixel website events are counted on.
  link          where a click leads.
  url_tags      what is put behind the link.
  website_only  True: a click goes to the website and not to a shop or app, said the way new ads say it (creative.WEB); a campaign that takes
                no word about apps gets the destination alone.
The last three belong to the creative, and Meta does not change a creative: a copy is made with them, read back, and only then put on the ad.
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

from .creative import WEB, WEBSITE
from .graph import MetaError, OutOfTime, Unknown

# Of a creative: what makes it, which is what a copy is made with.
COPIED = ("object_story_spec", "asset_feed_spec", "degrees_of_freedom_spec", "url_tags", "destination_spec", "product_set_id", "applink_treatment",
          "contextual_multi_ads", "instagram_user_id", "template_url_spec", "platform_customizations", "interactive_components_spec",
          "format_transformation_spec", "portrait_customizations", "creative_sourcing_spec", "media_sourcing_spec", "threads_user_id",
          "branded_content", "recommender_settings", "authorization_category")
FIELDS = ("id,name,account_id,adset_id,updated_time,status,effective_status,issues_info,tracking_specs,"
          "creative{id,name,object_story_id,effective_object_story_id," + ",".join(COPIED) + "}")
CREATIVE_WANTS = {"link", "url_tags", "website_only"}
WANTS = {"status", "pixel", *CREATIVE_WANTS}
SILENT = (Unknown, OutOfTime)
NOT_THROUGH = {"DISAPPROVED", "WITH_ISSUES", "PENDING_REVIEW", "IN_PROCESS"}          # of effective_status
# Items Meta writes into an ad's tracking by itself: they name the page, the post or a conversion of Meta's own.
META_OWN = {"page", "post", "post.wall", "conversion_id"}
# A creative made before Meta split this switch up reads back with it, and Meta takes no new creative that says it.
RETIRED = "standard_enhancements"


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
    """What `want` means for this ad, to tell the client before anything is done: {"cannot", "new_creative", "new_post", "adds_website_only"}.
    `adds_website_only`: not asked for, but the new creative will say the click goes to the website only, as the old one says nothing.
    `cannot`: None, or why this ad cannot be changed so: "no_creative" (Meta does not say what it is made of), "post_link" (it is a post of the
    page, and the link is the post's), "links" (it has no one link: none, or one on each card)."""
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
    new = not cannot and _wanted(body, want) != body
    unasked = new and not want.get("website_only") and "destination_spec" in body and not old.get("destination_spec")
    return {"cannot": cannot, "new_creative": new, "new_post": new and "object_story_spec" in body, "adds_website_only": bool(unasked)}


def differences(before, after, want):
    """Where `after` is not `before` with `want` done to it, as field names. Empty: the things named changed and nothing else.
    Not counted: the creative's number and name, addresses Meta signs anew at every read, numbers it gives labels, the items it writes into
    the tracking itself, and switches of its own changes to a creative that it adds turned off."""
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
    if CREATIVE_WANTS & set(want) and not plan(before, want)["cannot"]:
        expected = _wanted(_body(old), want)
        if expected == _body(old):
            expected = _as_read(old)
        if copied and want.get("website_only") and not new.get("applink_treatment") and not old.get("applink_treatment"):
            expected.pop("applink_treatment", None)          # Meta took the copy without it (see change)
    else:
        expected = _as_read(old)
        if CREATIVE_WANTS & set(want):          # what cannot be asked of this ad is never "as asked"
            out.append("creative")
    _compare(_bare(expected), _bare(_as_read(new)), "creative", out)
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

    body, copied = {}, None
    if means["new_creative"]:
        spec = _wanted(_body(before["creative"]), want)
        path, name = f"act_{before['account_id']}/adcreatives", before["creative"].get("name") or before["name"]
        try:
            try:
                copied = str(meta.post(path, {"name": name, **spec})["id"])
            except MetaError as e:
                if e.fatal or e.throttled or not want.get("website_only") or "applink_treatment" in _body(before["creative"]):
                    raise
                del spec["applink_treatment"]           # refused, so nothing was made: asked once more without the word about apps
                copied = str(meta.post(path, {"name": name, **spec})["id"])
            made = meta.get(copied, fields=",".join(("id", "object_story_id", *COPIED)))
        except MetaError as e:
            if e.fatal or e.throttled:
                raise
            return _answer(ad, "untouched", why=str(e), after=now)
        except SILENT as e:
            return _answer(ad, "untouched", why=str(e), after=now)
        wrong = []
        _compare(_bare(spec), _bare(_as_read(made)), "creative", wrong)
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
    `one_first`: the first ad goes alone when `want` changes the creative and the first has just got a new one, or Meta holds it (`held`):
    "waiting" says why; asked again later, the others follow once the first is fine. A first that does not run tries nothing out, so others
    that do run wait then too (unless `want` stops them all). And a first that already has its new creative but is closed is not opened here (`unopened`): somebody may
    have closed it since."""
    _check(want)
    out, ads = [], list(ads)
    for i, ad in enumerate(ads):
        try:
            before = read(meta, ad)
            tried = one_first and not i and bool(ads[1:]) and bool(CREATIVE_WANTS & set(want))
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
        if one_first and not i and ads[1:] and CREATIVE_WANTS & set(want):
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


def _own_tracking(snapshot):
    """The items of the ad's tracking that a person or a program put there."""
    return [copy.deepcopy(x) for x in snapshot.get("tracking_specs") or () if not META_OWN & set(x)]


def _as_read(creative):
    """What a creative is made of, from the way Meta gives it back."""
    out = {k: copy.deepcopy(creative[k]) for k in COPIED if creative.get(k) not in (None, "", [], {})}
    if "object_story_spec" not in out and creative.get("object_story_id"):
        out["object_story_id"] = creative["object_story_id"]
    switches = (out.get("degrees_of_freedom_spec") or {}).get("creative_features_spec")
    if switches:
        switches.pop(RETIRED, None)
    return out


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


def _wanted(body, want):
    out = copy.deepcopy(body)
    if "link" in want:
        for place, key in _links(out):
            place[key] = want["link"]
    if "url_tags" in want:
        if want["url_tags"]:
            out["url_tags"] = want["url_tags"]
        else:
            out.pop("url_tags", None)
    if want.get("website_only") and not _website_only(body):          # one that is so already is not copied for the word about apps
        out.update(copy.deepcopy(WEB))
        feed = out.get("asset_feed_spec")
        if feed:
            feed.pop("onsite_destinations", None)
            if not feed:
                del out["asset_feed_spec"]
    return out


def _website_only(body):
    return body.get("destination_spec") == WEBSITE["destination_spec"] and not (body.get("asset_feed_spec") or {}).get("onsite_destinations")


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


def _labels(x):
    for part in _dicts(x):
        for key, v in part.items():
            if key == "adlabels" and isinstance(v, list):
                yield from (y for y in v if isinstance(y, dict))
            elif key.endswith("_label") and isinstance(v, dict):
                yield v


def _bare(made_of):
    """A creative's parts without what differs between two reads of the same thing."""
    out = copy.deepcopy(made_of)
    for part in _dicts(out):
        for key in ("image_url", "picture", "thumbnail_url", *(["url"] if "hash" in part else [])):
            part.pop(key, None)
    for label in _labels(out):
        label.pop("id", None)
    return out


def _turned_off(x):
    """Nothing but switches, all off: what Meta adds to a creative by itself."""
    return x == {"enroll_status": "OPT_OUT"} or isinstance(x, dict) and bool(x) and all(map(_turned_off, x.values()))


def _compare(expected, got, path, out):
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
