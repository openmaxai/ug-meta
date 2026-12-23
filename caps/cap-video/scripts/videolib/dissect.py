"""`export vrec.dissect/1`: take one video apart. The facts a file shows (picture, cuts, loudness, speech), no judgement of whether
the video works.

The working folder `$VIDEO_DATA_DIR/dissect/<sha256>/` holds, written in this order and the card last (a folder with a card is a
finished one):

    cuts.json        every cut time, which reader found it, and the readers that ran. Two readers, because one is not enough:
                     ffmpeg's scene score sees a hard cut and misses a change inside one camera spot; PySceneDetect's
                     AdaptiveDetector (workers/scene_worker.py) is the second. The lists are merged: a union, two cuts within
                     `cut_merge_s` are one. The second reader is optional: without it a coded warning says what that costs.
    transcript.json  the speech, only where there is a voice (speech.py)
    sheet_NN.jpg     contact sheets, 1 frame a second, 6 across, 12 seconds a sheet, for the Agent or a person to look at.
                     The export puts them, the cut list and the transcript beside the card: a reader takes them from there,
                     never from here (vrec.dissect/1, protocol 12.7).
    dissect.json     the card: the contract document.

A stat is measured from the merged cut list. A card made with other numbers, fewer readers, or a speech reader that could not run
then and can now, is made again.

From video-creatives-skill-pack@ee2bb571:recipes/lib/dissect.py, dissectlib/adcut.py (the two ffmpeg filters and their readings).
"""

from __future__ import annotations

import json
import re
import statistics
import subprocess
from pathlib import Path

from videolib import contracts, db, media, readers, speech
from videolib.errors import Refused, warning
from videolib.limits import limit

CONTRACT = "vrec.dissect/1"
CARD = "dissect.json"
CUTS = "cuts.json"
CUTS_DEFINITION = "schemas/cuts-1.schema.json"
SCHEMA_VERSION = "1.1"
SHEET_PER_S = 12                  # 12 frames (seconds) per sheet, 6 x 2
SHEET_MIN_S = 0.5                 # a last window shorter than this gets no sheet: ffmpeg's jpeg encoder refuses it
SHEET_WIDTH = 240
SHEET_MAX = 100                   # sheet_00 .. sheet_99, the names a card may carry: the first 20 minutes
LUFS_GATE = -70.0                 # ebur128's absolute gate: at or below it nothing was measurable
EDGE_S = 0.05                     # a cut this close to the start or the end is not a cut
SCENE_WORKER = Path(__file__).resolve().parent / "workers" / "scene_worker.py"
LIMITS = ("cut_scene_score", "cut_content_threshold", "cut_adaptive_ratio", "cut_min_shot_s", "cut_merge_s", "silence_lufs",
          "voice_min_s", "voice_no_speech_prob", "voice_min_avg_logprob", "voice_max_compression", "voice_gap_s")
READER_ORDER = ("ffmpeg", "scenedetect")      # the order a cut's time is taken in when several readers found it
CUT_FILTER = "select='gt(scene,{})',metadata=mode=print:file=-"
# the meter's integrated loudness as frame metadata printed to stdout, not scraped from its log text
LOUDNESS_FILTER = "ebur128=metadata=1,ametadata=mode=print:key=lavfi.r128.I:file=-"
PROBE_KEYS = ("duration_s", "size_bytes", "width", "height", "fps", "video_codec", "audio_codec", "has_audio", "bit_rate")


def limits_now() -> dict:
    return {k: limit(k) for k in LIMITS}


def scene_reader() -> bool:
    return not readers.missing("scenedetect", "cv2")


def cut_times(printed: str) -> list[float]:
    return [round(float(x), 3) for x in re.findall(r"^frame:\d+\s+pts:\S+\s+pts_time:([0-9.]+)\s*$", printed or "", re.M)]


def integrated_lufs(printed: str) -> float | None:
    """The last `lavfi.r128.I` of what LOUDNESS_FILTER printed, one decimal; None when there is none."""
    m = re.findall(r"^lavfi\.r128\.I=(-?[0-9.]+)\s*$", printed or "", re.M)
    return round(float(m[-1]), 1) if m else None


def ffmpeg_cuts(video: Path) -> list[float]:
    r = media.run([media.need_tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(video), "-an", "-vf",
                   CUT_FILTER.format(limit("cut_scene_score")), "-f", "null", "-"])
    if r.returncode != 0:
        detail = media.tail(r.stderr)
        raise Refused("video_unreadable", f"{media.shown(video.name)} cannot be read as a video: {detail}",
                      file=media.shown(video.name), detail=detail)
    return cut_times(r.stdout)


def scene_cuts(video: Path) -> tuple[list[float] | None, dict | None]:
    """(the second reader's cut times, None), or (None, a warning) when it is not there or gave no answer."""
    if not scene_reader():
        return None, warning("scene_reader_missing", next=readers.install())
    try:
        r = readers.run([SCENE_WORKER, video, limit("cut_content_threshold"), limit("cut_adaptive_ratio"), limit("cut_min_shot_s")],
                        limit("reader_timeout_s"))
        if r.returncode == 0:
            return sorted(float(t) for t in json.loads(r.stdout)["cuts"]), None
        why = media.tail(r.stderr, 2) or f"exit {r.returncode}"
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
        why = f"{type(e).__name__}: {e}"
    return None, warning("scene_reader_failed", name=media.shown(video.name), detail=why)


def merge_cuts(found: dict[str, list[float]], dur: float, merge_s: float) -> list[dict]:
    """The union of every reader's cut times, as [{t, found_by}] by time. A cut of a later reader (READER_ORDER) within `merge_s` of
    a cut of an earlier one is that cut. The pairing is one to one and nearest first, so two cuts of one reader are never merged.
    A cut within EDGE_S of the start or the end is dropped."""
    order = [r for r in READER_ORDER if r in found] + sorted(r for r in found if r not in READER_ORDER)
    kept: list[dict] = []
    for r in order:
        mine = sorted(x for x in found[r] if EDGE_S <= x <= dur - EDGE_S)
        pairs = sorted((abs(c["t"] - t), c["t"], t, i, j) for i, c in enumerate(kept) for j, t in enumerate(mine)
                       if abs(c["t"] - t) <= merge_s)
        used_kept: set[int] = set()
        used_mine: set[int] = set()
        for _, _, _, i, j in pairs:
            if i not in used_kept and j not in used_mine:
                used_kept.add(i)
                used_mine.add(j)
                kept[i]["found_by"].append(r)
        kept += [{"t": t, "found_by": [r]} for j, t in enumerate(mine) if j not in used_mine]
    return [{"t": round(c["t"], 3), "found_by": c["found_by"]} for c in sorted(kept, key=lambda c: c["t"])]


def by_reader(cuts: list[dict], readers: list[str]) -> dict:
    out = {r: sum(1 for c in cuts if r in c["found_by"]) for r in readers}
    out["both"] = sum(1 for c in cuts if len(c["found_by"]) > 1)
    return out


def shot_stats(times: list[float], dur: float) -> dict:
    edges = [0.0, *times, dur]
    shots = [b - a for a, b in zip(edges, edges[1:]) if b - a > 0]
    return {"cuts": len(times), "shots": len(shots), "cuts_first_3s": sum(1 for c in times if c < 3.0),
            "cuts_per_10s": round(len(times) / dur * 10, 2) if dur else None,
            "avg_shot_s": round(sum(shots) / len(shots), 2) if shots else None,
            "median_shot_s": round(statistics.median(shots), 2) if shots else None,
            "min_shot_s": round(min(shots), 2) if shots else None,
            "max_shot_s": round(max(shots), 2) if shots else None}


def sheet_names(dur: float) -> list[str]:
    out, k = [], 0
    while k < SHEET_MAX and dur - k * SHEET_PER_S >= SHEET_MIN_S:
        out.append(f"sheet_{k:02d}.jpg")
        k += 1
    return out


def sheets(video: Path, work: Path, dur: float) -> tuple[list[str], list[str], list]:
    """Write the contact sheets: (written, not written, a warning per sheet ffmpeg could not write)."""
    for old in work.glob("sheet_*.jpg"):
        old.unlink()
    done, missing, notes = [], [], []
    if dur - SHEET_MAX * SHEET_PER_S >= SHEET_MIN_S:
        notes.append(warning("sheets_capped", seconds=SHEET_MAX * SHEET_PER_S))
    for k, name in enumerate(sheet_names(dur)):
        f = work / name
        r = media.run([media.need_tool("ffmpeg"), "-v", "error", "-y", "-ss", str(k * SHEET_PER_S), "-t", str(SHEET_PER_S), "-i",
                       str(video), "-vf", f"fps=1,scale={SHEET_WIDTH}:-2,tile=6x2", "-frames:v", "1", str(f)])
        if f.is_file() and f.stat().st_size > 0:
            done.append(name)
        else:
            f.unlink(missing_ok=True)
            missing.append(name)
            notes.append(warning("sheet_missing", name=name, detail=media.tail(r.stderr, 1) or "ffmpeg gave no frame"))
    return done, missing, notes


def loudness(video: Path) -> tuple[float | None, dict | None]:
    """(integrated loudness in LUFS, None for silence; a warning when it could not be measured, which is not silence)."""
    r = media.run([media.need_tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(video), "-vn", "-af", LOUDNESS_FILTER,
                   "-f", "null", "-"])
    lufs = integrated_lufs(r.stdout)
    if r.returncode != 0 or lufs is None:
        return None, warning("loudness_failed", name=media.shown(video.name),
                             detail=media.tail(r.stderr, 1) or f"exit {r.returncode}, no loudness printed")
    return (lufs if lufs > LUFS_GATE else None), None


def work_dir(sha: str) -> Path:
    return db.data_dir() / "dissect" / sha


def standing(work: Path, sha: str, name: str, cfg: dict) -> dict | None:
    """The finished card of exactly this file, when nothing it was made with has changed; else None."""
    try:
        card = json.loads((work / CARD).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    speech_ = card.get("speech") or {}
    files = [CUTS, *card.get("sheets", {}).get("files", []), *([speech_["transcript"]] if speech_.get("transcript") else [])]
    if (card.get("sha256") != sha or card.get("video") != name or card.get("limits") != limits_now()
            or any(not (work / f).is_file() for f in files)
            or (scene_reader() and "scenedetect" not in card.get("cuts", {}).get("readers", []))
            or speech.stale(speech_, cfg)):
        return None
    return card


def take_apart(video: Path, sha: str, cfg: dict) -> dict:
    """Dissect one video into its working folder and return the card."""
    work = work_dir(sha)
    name = media.shown(video.name)
    card = standing(work, sha, name, cfg)
    if card:
        return card
    facts = media.probe(video)                    # before any folder is made: an unreadable file leaves none
    work.mkdir(parents=True, exist_ok=True)
    for old in (CARD, CUTS, "transcript.json"):          # a card marks a finished folder: none until the end
        (work / old).unlink(missing_ok=True)
    dur = facts["duration_s"]
    warnings: list[dict] = []
    found = {"ffmpeg": ffmpeg_cuts(video)}
    second, why = scene_cuts(video)
    if second is None:
        warnings.append(why)
    else:
        found["scenedetect"] = second
    cuts = merge_cuts(found, dur, limit("cut_merge_s"))
    ran = list(found)
    cut_doc = {"readers": ran, "cuts": cuts, "by_reader": by_reader(cuts, ran)}
    schema = json.loads((contracts.PACK_ROOT / CUTS_DEFINITION).read_text("utf-8"))
    if contracts.contract_check.validate(cut_doc, schema, schema):
        raise ValueError("cuts.json does not fit its definition")
    contracts.put(work / CUTS, (json.dumps(cut_doc, indent=1) + "\n").encode("utf-8"))
    names, missing, notes = sheets(video, work, facts["raw_duration"])     # the length ffprobe gave, not its two decimals
    warnings += notes
    lufs, lufs_warning = loudness(video) if facts["has_audio"] else (None, None)
    if lufs_warning:
        warnings.append(lufs_warning)
    spoken, spoken_warnings = speech.read_speech(video, work, facts["has_audio"], lufs, cfg, loudness_known=lufs_warning is None)
    warnings += spoken_warnings
    card = {"schema": CONTRACT, "schema_version": SCHEMA_VERSION, "layout": "vrec", "shot_count": len(cuts) + 1, "video": name,
            "sha256": sha, "made_at": contracts.stamp(), "limits": limits_now(), "probe": {k: facts[k] for k in PROBE_KEYS},
            "stats": shot_stats([c["t"] for c in cuts], dur),
            "cuts": {"file": CUTS, "readers": ran, "count": len(cuts), "by_reader": by_reader(cuts, ran)},
            "loudness_lufs": lufs, "speech": spoken, "sheets": {"files": names, "internal": True, "missing": missing},
            "warnings": warnings}
    contracts.render(CONTRACT, card)              # a card that does not fit never marks the folder finished
    contracts.put(work / CARD, (json.dumps(card, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return card


def export(video: Path, *, lang: str, model: str, out: Path | None, hub: Path | None) -> dict:
    video = media.video_file(video)
    cfg = speech.settings(lang, model)
    sha = contracts.file_sha(video)
    card = take_apart(video, sha, cfg)
    work = work_dir(sha)
    told = card["speech"].get("transcript")
    named = [card["cuts"]["file"], *card["sheets"]["files"], *([told] if told else [])]   # what the card names lies beside it
    beside = [(n, work / n, contracts.file_sha(work / n)) for n in named]
    files = contracts.deliver(CONTRACT, card, out=out, hub=hub, key=sha, beside=tuple(beside))
    return {"files": files, "work": str(work), "sha256": sha, "warnings": card["warnings"]}
