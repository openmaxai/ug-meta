"""`export remake.brief/1`: one taken-apart video as a remake brief (video-creative flow 13, `p13_B5`).

In: the beats reading of that one video (`beats/1`) and the judgment of the agent as the brief's own body (`remake.brief/1`
without `producer` and `produced_at`): whom the film speaks to, every layer with whether it carries the value, whether the product
can do its job, the options. A reference with no public link is named by the video's sha256. This verb holds what must come out the same for any agent: nothing a person alone may set, every
layer once, a public link, then the contract's own rules. How each shot is made is the core's (`remake_route`), written into the
first option's plan and returned with what the client supplies.

From ug/shared/video-recipes-skill-pack@22de98f:scripts/_lib/brief_write.py (agent_claims, check's empty and media-link rules,
build). The old comment and origin analysis (replication_point.py, replication.py causes and levels) is not moved: flow 13 takes
apart only what the client sent.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from videolib import contracts, core, dissect, recipe
from videolib.errors import Refused


CONTRACT = "remake.brief/1"
MEDIA_SUFFIXES = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".mp3", ".wav", ".m4a", ".jpg", ".jpeg", ".png", ".gif", ".webp")


def _empty(node, where: str, out: list) -> None:
    """An absent optional key means unknown, never null and never an empty string."""
    if node is None or (isinstance(node, str) and not node.strip()):
        out.append(f"{where}: leave it out rather than null or an empty word")
    elif isinstance(node, dict):
        for k, v in node.items():
            _empty(v, f"{where}.{k}", out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _empty(v, f"{where}[{i}]", out)


def problems(body: dict) -> list[str]:
    """What an agent's body breaks that the contract's schema and rules do not say."""
    out = [f"{k}: the pack writes it, leave it out" for k in ("producer", "produced_at", "shots", "text_styles", "cuts_s") if k in body]
    if "chosen" in body:
        out.append("chosen: only a person picks an option")
    layers = [x for x in body.get("layers", []) if isinstance(x, dict)] if isinstance(body.get("layers"), list) else []
    for x in layers:
        if x.get("status") != "guess" or "confirmed_by" in x or "confirmed_at" in x:
            out.append(f"layer {x.get('layer')}: an agent writes `guess`; only a person confirms")
    every = contracts.schema(CONTRACT)["$defs"]["layer"]["enum"]
    gone = [n for n in every if n not in {x.get("layer") for x in layers}]
    if gone:
        out.append(f"layers: every layer appears once; missing {', '.join(gone)}")
    ref = body.get("reference")
    link = ref.get("link") if isinstance(ref, dict) else None
    if isinstance(link, str) and urlsplit(link).path.lower().endswith(MEDIA_SUFFIXES):
        out.append("reference.link: the public post or ad-library link, never a media file")
    _empty(body, "$", out)
    return out


def _refuse(found: list, path: Path) -> Refused:
    return Refused("invalid_brief", f"{path} is not a brief: {'; '.join(found[:5])}", file=str(path))


def _named(body: dict, sha: str, path: Path) -> dict:
    """The reference with no public link is the file the client sent: its sha256."""
    ref = body.get("reference") if isinstance(body.get("reference"), dict) else {}
    if ref.get("video_sha256", sha) != sha:
        raise _refuse(["reference.video_sha256: not the video of the reading"], path)
    return ref if ref.get("link") else {**ref, "video_sha256": sha}


def export(reading: Path, brief: Path, *, out: Path | None, hub: Path | None) -> dict:
    videos = recipe.read_reading(reading)
    if len(videos) != 1:
        raise Refused("invalid_reading", f"a brief is for one video; {reading} holds {len(videos)}", file=str(reading))
    sha, beats = videos[0]["sha256"], videos[0]["beats"]
    body = recipe.read_json(brief)
    if not isinstance(body, dict):
        raise _refuse(["not an object"], brief)
    found = problems(body)
    if found:
        raise _refuse(found, brief)
    doc = {**body, "reference": _named(body, sha, brief), "producer": contracts.PACK, "produced_at": contracts.stamp()}
    schema = contracts.schema(CONTRACT)
    found = contracts.contract_check.validate(doc, schema, schema) or contracts.contract_rules.problems(CONTRACT, doc)
    if found:
        raise _refuse(found, brief)
    texts = recipe.measured(sha)["texts"]
    work = dissect.work_dir(sha)
    card = recipe.read_json(work / dissect.CARD)
    done = core.connect().call(
        "video_plan_remake_shots", {"beats": beats, "texts": texts, "hasSound": bool(card.get("probe", {}).get("has_audio"))})
    doc["shots"] = [{"n": x["shotNumber"], "start_s": beats[x["shotNumber"] - 1]["start_s"], "end_s": beats[x["shotNumber"] - 1]["end_s"],
                     "kind": x["kind"], "route": x["route"]} for x in done["shots"]]
    if done["textStyles"]:
        doc["text_styles"] = done["textStyles"]
    if doc["options"][0]["kind"] == "verbatim":
        doc["cuts_s"] = [c["t"] for c in recipe.read_json(work / dissect.CUTS)["cuts"]]
    try:
        was = contracts.read(work / "brief.json", CONTRACT)[0] if (work / "brief.json").is_file() else None
    except Refused:
        was = None
    if was and {**was, "produced_at": doc["produced_at"]} == doc:
        doc = was                                       # nothing changed: the same bytes, no new revision
    files = contracts.deliver(CONTRACT, doc, out=out, hub=hub, key=sha)
    contracts.put(work / "brief.json", contracts.render(CONTRACT, doc))
    return {"files": files, "sha256": sha, **done, "warnings": []}
