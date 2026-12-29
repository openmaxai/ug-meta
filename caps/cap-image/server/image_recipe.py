"""Tool `image_recipe` (tools.json): the forms of an image.recipe/1 from the analyses of the library pictures, and the contract's
cross-field problems of the document. Protocol 12.22: reached only through protocol/tools/server_call.py."""

from __future__ import annotations

from ._lib import forms, params


def run(args: dict) -> dict:
    p = params.merged(args.get("overrides"))
    doc = forms.build(args["analyses"], args["library"], niche=args["niche"], zones=args["zones"], min_images=p["form_min_images"],
                      unread=args["unread"], produced_at=args["produced_at"])
    return {"recipe": doc, "problems": forms.problems(doc)}
