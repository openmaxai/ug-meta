"""How an ad is written for Meta: the forms of a creative it may take, and what a creative it gives back shows."""

from .graph import MetaError

# Meta's own changes to a creative, all off: the client approved what they saw.
OFF = {"both": ("advantage_plus_creative cv_transformation site_extensions enhance_cta image_animation image_templates image_text_translation "
                "image_touchups inline_comment pac_relaxation product_extensions text_translation description_automation "
                "reveal_details_over_time").split(),
       "image": "creative_stickers image_background_gen image_brightness_and_contrast image_uncrop".split(),
       "video": "video_auto_crop video_filtering video_uncrop translate_voiceover".split()}
# Fitting the file to a placement's shape. Meta's rule: an ad with an "expand" one (drawn by AI) is made PAUSED and looked at before it runs.
FIT = {"crop": {"image": ["image_touchups", "adapt_to_placement"], "video": ["video_auto_crop"]},
       "expand": {"image": ["image_uncrop"], "video": ["video_uncrop"]}}
STORY = {"publisher_platforms": ["facebook", "instagram"], "facebook_positions": ["story", "facebook_reels"],
         "instagram_positions": ["story", "reels"]}
# In-stream is full screen in Reels too; the next one when Meta does not take the first.
TALL = [dict(STORY, facebook_positions=x) for x in (["story", "facebook_reels", "instream_video"], ["story", "facebook_reels"], ["story"])]
# Where a click may go: the link of the ad and nowhere else. Said in every form, since a creative that says nothing is given Meta's own
# default, "website and shop", when the advertiser has a shop there (changelog of v26.0, "Shops Ads default to WEBSITE_AND_SHOP").
WEBSITE = {"destination_spec": {"destination_type": "WEBSITE_AND_SHOP_OPT_OUT"}}
FEED = {"publisher_platforms": ["facebook", "instagram"], "facebook_positions": ["feed"], "instagram_positions": ["stream", "profile_feed"]}
# For an ad whose one file is 9:16, a rule for each platform: Meta refuses an ad with one rule (100/2446428). Where no rule
# fits, the feed, Meta's preview says there is none to show.
FULL = [[{"publisher_platforms": ["facebook"], "facebook_positions": x}, {"publisher_platforms": ["instagram"], "instagram_positions": ["story", "reels"]}]
        for x in (["story", "facebook_reels"], ["story"])]


# The same said once more for the phone: no app and no shop inside Meta, even where the shop is linked. A campaign of Meta's "web and app" kind
# will stop taking it (Meta's notice for 2026-10-27), so every form has a twin without it lower down.
WEB = {**WEBSITE, "applink_treatment": "web_only"}
# What Meta wants as the link of an ad whose button opens a lead form: the ad goes to no website.
FORM_LINK = "http://fb.me/"
KINDS = {"bodies": "body", "titles": "title", "descriptions": "description"}


def untouched(kind, fit=()):
    """The part of a creative that turns Meta's own changes to it off, but for those of `fit` (names of FIT: "crop", "expand")."""
    on = [k for name in fit for k in FIT[name][kind]]
    return {"degrees_of_freedom_spec": {"creative_features_spec": {
        **{k: {"enroll_status": "OPT_OUT"} for k in OFF["both"] + OFF[kind]}, **{k: {"enroll_status": "OPT_IN"} for k in on}}}}


def forms(title, kind, media, texts, link, who, tall=None, url_tags="", fit=(), full=False, form=None, button=None):
    """The same ad in the forms Meta may take, the fullest first. With `tall` (the 9:16 file): it in Stories and Reels, the other elsewhere.
    `texts`: {"bodies", "titles", "descriptions"}, at least one of each and at most five, in the caller's order: where a form holds one text of a
    kind (a single-text ad, the description beside a tall file), it is the first. Meta takes one description only beside a tall file.
    `fit`: what Meta may do to the file's shape (see untouched). `full`: `media` is a 9:16 file and the only one; every form names Stories
    and Reels alone, since the feed would cut it. `form`, `button`: for a lead ad, the number of the form its button opens and Meta's name of the
    button ("SIGN_UP"); such an ad has no `link` (None)."""
    if full and tall:
        raise ValueError("full is for one 9:16 file alone")
    if bool(form) != bool(button) or bool(form) == bool(link):
        raise ValueError("an ad has a link, or a form and its button")
    base = {"name": title, "url_tags": url_tags, **({} if form else WEB)}
    off = untouched(kind, fit)
    files, cta = kind + "s", {"type": button, "value": {"lead_gen_form_id": str(form)}} if form else {"type": "SHOP_NOW", "value": {"link": link}}
    link = link or FORM_LINK
    # The form is said in call_to_actions alone: with call_to_action_types beside it Meta takes the creative and drops the form, saying nothing
    # (tried on our test account, 2026-12-21).
    feed = {"ad_formats": ["SINGLE_" + kind.upper()], files: [media], "link_urls": [{"website_url": link}],
            **({"call_to_actions": [cta]} if form else {"call_to_action_types": ["SHOP_NOW"]}), "optimization_type": "DEGREES_OF_FREEDOM", **{k: [{"text": x} for x in rows] for k, rows in texts.items()}}
    body, head, desc = (texts[k][0] for k in KINDS)
    if kind == "image":
        one = {"link_data": {"image_hash": media["hash"], "link": link, "message": body, "name": head, "description": desc, "call_to_action": cta}}
    else:
        one = {"video_data": {"video_id": media["video_id"], "image_url": media["thumbnail_url"], "message": body, "title": head,
                              "link_description": desc, "call_to_action": cta}}
    single = dict(base, object_story_spec={**who, **one})
    # The whole ad, and the other texts beside it. The link is the ad's own (link_data, video_data): without the ad Meta refuses the texts for
    # want of a link. No link_urls here: Meta takes it and drops it, even one that names another page (tried on our test account, 2026-12-15).
    more = {k: feed[k] for k in (*texts, "optimization_type")}
    multi = dict(single, asset_feed_spec=more)
    plain = {k: v for k, v in single.items() if k != "applink_treatment"}
    out = [dict(multi, **off), multi, dict(single, **off), single] + ([] if form else [dict(plain, **off), plain])
    if not (tall or full):
        return out
    words = {k: [{"text": x, "adlabels": [{"name": "words"}]} for x in (texts[k] if k != "descriptions" else [desc])] for k in texts}
    if full:
        named, plans = [dict(media, adlabels=[{"name": "tall"}])], [[(spec, "tall") for spec in x] for x in FULL]
    else:
        named = [dict(media, adlabels=[{"name": "feed"}]), dict(tall, adlabels=[{"name": "tall"}])]
        plans = [[(story, "tall"), (FEED, "feed"), ({}, "feed")] for story in TALL]
    sized = []
    for places in plans:
        rules = [{"customization_spec": spec, kind + "_label": {"name": x}, **{KINDS[k] + "_label": {"name": "words"} for k in texts}, "priority": n}
                 for n, (spec, x) in enumerate(places, 1)]
        sized.append(dict(feed, **{files: named}, **words, optimization_type="PLACEMENT", asset_customization_rules=rules))
    return [dict(base, object_story_spec=who, asset_feed_spec=x, **off) for x in sized] + ([] if full else out)


def catalog_forms(title, product_set, body, link, who, url_tags=""):
    """The same catalog ad in the forms Meta may take, the fullest first; the cards are drawn from the product set."""
    one = {"name": title, "product_set_id": product_set, "url_tags": url_tags, **WEBSITE, "object_story_spec": {**who, "template_data": {
        "message": body, "name": "{{product.name}}", "description": "{{product.current_price}}", "link": link, "call_to_action": {"type": "SHOP_NOW"}}}}
    web = {**one, "applink_treatment": "web_only"}
    return [{**web, **untouched("image")}, web, one]


def words(creative):
    """{"bodies": [text], "titles": [text]} a creative carries, as Meta gives it back, whoever made it."""
    story, feed = creative.get("object_story_spec") or {}, creative.get("asset_feed_spec") or {}
    one = next((story[k] for k in ("link_data", "video_data", "template_data") if story.get(k)), {})
    alone = {"bodies": one.get("message") or creative.get("body"), "titles": one.get("title") or one.get("name") or creative.get("title")}
    return {k: [x["text"] for x in feed.get(k) or () if x.get("text")] or [v] * bool(v) for k, v in alone.items()}


def links(creative):
    """The addresses a creative sends its viewer to, as Meta gives it back, whoever made it; each once, in the order found. An ad built on a
    post, a catalog ad (its address is each product's) and one that opens a lead form send to none of their own."""
    if form_of(creative):                       # by the form it opens, not by the placeholder address: Meta may give back a real one with it
        return []
    story, feed = creative.get("object_story_spec") or {}, creative.get("asset_feed_spec") or {}
    link, film = story.get("link_data") or {}, story.get("video_data") or {}
    # The picture and the button may go to two pages: both are told.
    button = lambda x: ((x.get("call_to_action") or {}).get("value") or {}).get("link")  # noqa: E731
    found = [u for x in (link, *(link.get("child_attachments") or ()), film) for u in (x.get("link"), button(x))]
    found += [x.get("website_url") for x in feed.get("link_urls") or ()] + [button({"call_to_action": x}) for x in feed.get("call_to_actions") or ()]
    return list(dict.fromkeys(u for u in found if isinstance(u, str) and u.strip() and u != FORM_LINK))


def form_of(creative):
    """The number of the lead form a creative opens, as Meta gives it back, whoever made it; None when it opens none."""
    story, feed = creative.get("object_story_spec") or {}, creative.get("asset_feed_spec") or {}
    ones = [story[k] for k in ("link_data", "video_data", "template_data") if story.get(k)]
    buttons = [x.get("call_to_action") for one in ones for x in (one, *(one.get("child_attachments") or ()))] + list(feed.get("call_to_actions") or ())
    return next((str(n) for b in buttons if b and (n := (b.get("value") or {}).get("lead_gen_form_id"))), None)


def strays(creative, url_tags, fit=()):
    """In what a creative Meta gives back differs from what `forms` writes: some of "destination", "url_tags", "button", "changes" (one of Meta's
    own changes is on, but for those of `fit`) and "texts" (one body or one title only; a catalog ad has no more). Empty: as we make them."""
    story, feed = creative.get("object_story_spec") or {}, creative.get("asset_feed_spec") or {}
    one = next((story[k] for k in ("link_data", "video_data", "template_data") if story.get(k)), {})
    buttons = {(one.get("call_to_action") or {}).get("type"), creative.get("call_to_action_type"), *(feed.get("call_to_action_types") or ())} - {None}
    on = {k for k, v in ((creative.get("degrees_of_freedom_spec") or {}).get("creative_features_spec") or {}).items() if (v or {}).get("enroll_status") == "OPT_IN"}
    ours = {*OFF["both"], *OFF["image"], *OFF["video"]} - {k for name in fit for rows in FIT[name].values() for k in rows}
    wrong = {"destination": ((creative.get("destination_spec") or {}).get("destination_type"), creative.get("applink_treatment"))
             != (WEB["destination_spec"]["destination_type"], WEB["applink_treatment"]),
             "url_tags": (creative.get("url_tags") or "") != url_tags, "button": buttons != {"SHOP_NOW"}, "changes": bool(on & ours),
             "texts": "template_data" not in story and min(map(len, words(creative).values())) < 2}
    return {k for k, v in wrong.items() if v}


def in_stock(product_ids):
    """The filter of a product set: these products, those of their variants that are in stock."""
    return {"and": [{"availability": {"eq": "in stock"}}, {"retailer_product_group_id": {"is_any": product_ids}}]}


def shows(creative):
    """(the pictures, the videos) a creative shows, as Meta gives it back, whoever made it."""
    story, feed = creative.get("object_story_spec") or {}, creative.get("asset_feed_spec") or {}
    link, film = story.get("link_data") or {}, story.get("video_data") or {}
    pictures = {creative.get("image_hash"), link.get("image_hash"), *(x.get("image_hash") for x in link.get("child_attachments") or ()), *(x.get("hash") for x in feed.get("images") or ())}
    films = {creative.get("video_id"), film.get("video_id"), *(x.get("video_id") for x in feed.get("videos") or ())}
    return pictures - {None}, films - {None}


def picture(creative):
    """{"kind", "key", "thumb"} of what a creative shows, whoever made it: "image" with its hash or "video" with its number, of several files
    the first, or "catalog" (Meta picks the products) with neither. `thumb` is the small picture's address, left out when Meta gave none; it
    expires. None when Meta names no file."""
    story, feed = creative.get("object_story_spec") or {}, creative.get("asset_feed_spec") or {}
    link, film = story.get("link_data") or {}, story.get("video_data") or {}
    if creative.get("product_set_id") or story.get("template_data"):
        return {"kind": "catalog"}
    first = lambda rows, k: next((x[k] for x in rows or () if x.get(k)), None)  # noqa: E731
    video = creative.get("video_id") or film.get("video_id") or first(feed.get("videos"), "video_id")
    key = video or creative.get("image_hash") or link.get("image_hash") or first(link.get("child_attachments"), "image_hash") or first(feed.get("images"), "hash")
    if not key:
        return None
    url = str(creative.get("thumbnail_url") or "")
    return {"kind": "video" if video else "image", "key": str(key), **({"thumb": url} if url.startswith("https://") else {})}


def ladder(rows, start, send):
    """(what `send` gave, the number of the form Meta took). Starts at the form it took last time."""
    for i in range(min(start, len(rows) - 1), len(rows)):
        try:
            return send(rows[i]), i
        except MetaError as e:
            if e.fatal or e.throttled or i == len(rows) - 1:
                raise
    raise AssertionError("unreachable")
