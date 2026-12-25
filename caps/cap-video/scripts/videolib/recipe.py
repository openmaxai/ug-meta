"""`export recipe/2`: the forms a set of taken-apart videos show (video-creative flow 13, `p13_B4`).

In: a beats reading (`beats/1`, protocol/contracts/beats-1.schema.json: per video its beats, read by an agent or a person from the contact
sheets and the transcript) and, for each video, what `export vrec.dissect/1` and `export vrec.elements/1` left in its working
folder. Which videos are one form and what varies is the core's (`video_group_recipe_forms`); how the client's own films did is
`video_rank_forms`, from the `ads.results/2` file given or else the imported rows, written into each form's `results` (with neither
a form has none).

`$VIDEO_DATA_DIR/recipes/<niche>.json` keeps every video read and every form written: a video already in a form keeps that form
and its first reading (recipe/2: the same video always gives the same form). A video in no form may be read again.

Input checks (a beat starts before it ends, after the one before) from
ug/shared/video-recipes-skill-pack@22de98f:scripts/_lib/recipe_write.py (validate).
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

from videolib import contracts, core, db, dissect, elements_run, feedback
from videolib.errors import CLI, Refused, warning


CONTRACT = "recipe/2"
BEATS = "beats/1"
NICHE = r"[a-z0-9][a-z0-9_-]{0,39}"
LOOK_NUMBERS = ("radius_px", "pad_x", "pad_y", "w_frac", "h_frac", "size_frac")
SILENT, HELD = ("no_audio", "no_voice"), ("link", "account", "campaign", "creative_code")


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as e:
        raise Refused("file_unreadable", f"{path} cannot be read: {e.__class__.__name__}", file=str(path)) from None


def read_reading(path: Path) -> list[dict]:
    try:
        text = path.read_text("utf-8-sig")
        doc = json.loads(text.partition("\n")[2] if text.startswith("# ") else text)      # the mark line is optional
    except (OSError, ValueError) as e:
        raise Refused("file_unreadable", f"{path} cannot be read: {e.__class__.__name__}", file=str(path)) from None
    schema = contracts.schema(BEATS)
    found = contracts.contract_check.validate(doc, schema, schema)
    if not found:
        shas = [v["sha256"] for v in doc["videos"]]
        found = [f"video {s[:12]} is given twice" for s in sorted({s for s in shas if shas.count(s) > 1})]
        for i, v in enumerate(doc["videos"]):
            last = 0.0
            for j, b in enumerate(v["beats"]):
                if not (math.isfinite(b["end_s"]) and b["start_s"] < b["end_s"] and b["start_s"] + 1e-6 >= last):
                    found.append(f"videos[{i}].beats[{j}]: starts before it ends, and after the beat before it")
                last = b["end_s"]
    if found:
        raise Refused("invalid_reading", f"{path} is not a beats/1 reading: {'; '.join(found[:5])}", ["see protocol/contracts/beats-1.schema.json"],
                      file=str(path))
    return doc["videos"]


def measured(sha: str) -> dict:
    """What the two readers left of one video: its text elements (kind and, for a plate, its look) and whether someone speaks."""
    work = dissect.work_dir(sha)
    try:
        card = json.loads((work / dissect.CARD).read_text("utf-8"))
        found = json.loads((work / elements_run.FILE).read_text("utf-8"))
    except (OSError, ValueError):
        card = found = {}
    if card.get("sha256") != sha or found.get("sha256") != sha:
        raise Refused("not_taken_apart", f"video {sha[:12]} has no dissect card and elements here",
                      [f"{CLI} export vrec.dissect/1 --video FILE --hub DIR",
                       f"{CLI} export vrec.elements/1 --video FILE --hub DIR"], sha256=sha)
    texts = []
    for e in found.get("elements", []):
        look = e.get("look")
        whole = look and all(isinstance(look.get(k), (int, float)) for k in LOOK_NUMBERS)
        texts.append({"kind": e["kind"], **({"look": look} if whole else {})})
    said = card.get("speech") or {}
    return {"texts": texts, "speech": True if said.get("transcript") else False if said.get("reason") in SILENT else None}


def _results(fid: str, ranking: list) -> dict:
    """recipe/2 `results` of one form: no creative, account or client is named."""
    row = next((r for r in ranking if r["formId"] == fid), None)
    if row is None:
        return {"status": "unknown"}
    return {"status": row["state"], **({"place": row["place"]} if row["state"] == "ranked" else {})}


def _wire_video(record: dict) -> dict:
    """One video as the core takes it: no creative code, no speech key when nobody listened."""
    keys = [k for k in ("sha256", "beats", "texts", "link", "account", "campaign") if k in record]
    return {**{k: record[k] for k in keys}, **({"speech": record["speech"]} if record.get("speech") is not None else {})}


def _wire_result(row: dict) -> dict:
    """One ads.results/2 row as the ranking reads it: a cell left blank is left out."""
    cells = {"creativeCode": row.get("creative_code"), "settled": row.get("settled"), "fission": row.get("fission"),
             "scoredTime": row.get("scored_at")}
    cells = {k: v for k, v in cells.items() if v not in (None, "")}
    return {**cells, **({"fission": float(cells["fission"])} if "fission" in cells else {})}


def export(reading: Path, *, niche: str, platforms: list[str], results: Path | None, out: Path | None, hub: Path | None) -> dict:
    if not re.fullmatch(NICHE, niche):
        raise Refused("bad_arguments", f"--niche is {NICHE}", niche=niche)
    given = read_reading(reading)
    scored = feedback.parse_results(results)[0] if results else feedback.results()
    state_file = db.data_dir() / "recipes" / f"{niche}.json"
    state = read_json(state_file) if state_file.is_file() else {"videos": {}, "forms": []}
    formed = {sha for f in state["forms"] for sha in f["videos_sha256"]}
    warnings = []
    for v in given:
        sha = v["sha256"]
        old = state["videos"].get(sha)
        record = {"sha256": sha, "beats": v["beats"], **{k: v[k] for k in HELD if k in v}, **measured(sha)}
        if sha in formed:
            if old["beats"] != v["beats"]:
                warnings.append(warning("reading_kept", sha256=sha))
            record = {**old, **record, "beats": old["beats"]}
        state["videos"][sha] = record
    door = core.connect()
    wire = [_wire_video(r) for r in state["videos"].values()]
    done = door.call("video_group_recipe_forms", {"videos": wire, **({"knownForms": state["forms"]} if state["forms"] else {})})
    ranking = None
    if scored is not None:
        home = {sha: f["id"] for f in done["forms"] for sha in f["videos_sha256"]}
        links = [{"formId": home[sha], "clientKey": "client", "creativeCode": r["creative_code"]}
                 for sha, r in state["videos"].items() if sha in home and r.get("creative_code")]
        named = {x["creativeCode"] for x in links}                      # the core takes the rows of the creatives the links name
        rows = [_wire_result(r) for r in scored if r["creative_code"] in named]
        ranking = door.call("video_rank_forms", {"links": links, "results": rows, "own": True})["forms"] if links else []
    doc = {"contract": CONTRACT, "trust": "draft", "producer": contracts.PACK, "produced_at": contracts.stamp(), "niche": niche,
           "coverage": {"taken": done["taken"], "covered": done["covered"]},
           "forms": done["forms"] if ranking is None else [{**f, "results": _results(f["id"], ranking)} for f in done["forms"]]}
    if platforms:
        doc["platforms"] = sorted(set(platforms))
    standing = state.get("document")
    if standing and {**standing, "produced_at": doc["produced_at"]} == doc:
        doc = standing                                  # nothing changed: the same bytes, no new revision
    files = contracts.deliver(CONTRACT, doc, out=out, hub=hub, key=contracts.partition(niche))
    state.update(forms=done["forms"], document=doc)
    contracts.put(state_file, (json.dumps(state, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    answer = {"files": files, "forms": [{"id": f["id"], "name": f["name"], "videos": f["evidence"]["videos"]} for f in done["forms"]],
              "singles": done["singles"], "near": done["nearPairs"], "warnings": warnings}
    if ranking is not None:
        answer["ranking"] = ranking
    return answer
