"""A file of the caller's as Meta names it, for the `media` and `tall` of creative.forms and the `tall` of edit."""

import os

from . import listing
from .graph import MetaError


def media(meta, file, have, save, tries=1):
    """{"hash"} of a picture, {"video_id", "thumbnail_url"} of a video; None while Meta still works on the video, asked up to `tries` times.
    `file`: its kind ("image", "video"), path and sha (of its bytes). `have`: {sha: Meta's name}, the caller's to keep: a file named there is
    not sent again. `save` is called as soon as a file is sent, before anything else can fail."""
    sha = file["sha"]
    if sha not in have:
        with open(file["path"], "rb") as f:
            raw = f.read()
        have[sha] = meta.upload_image(raw) if file["kind"] == "image" else meta.upload_video(raw, sha[:16] + os.path.splitext(file["path"])[1].lower())
        save()
    if file["kind"] == "image":
        return {"hash": have[sha]}
    try:
        cover = listing.cover(meta, have[sha], tries)
    except MetaError as e:
        if not (e.fatal or e.throttled):        # this upload is no use: the next try sends the file again
            have.pop(sha, None)
        raise
    return cover and {"video_id": have[sha], "thumbnail_url": cover}
