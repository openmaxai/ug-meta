"""One video of an order: the client's clips and photos cut in order, with subtitles, the legal bar and the AI mark drawn by program.

The words are drawn to transparent pictures (Pillow, in the readers' Python: workers/draw_worker.py, one call per video) and laid over
each scene with ffmpeg's overlay, so ffmpeg needs no text filter.
A picture of another shape than the frame lies on a blurred copy of itself, between the AI mark's line and the words, so no word
is written on it; a photo slowly grows or shrinks, and when it comes again it is seen from nearer, moving across; a take fills
the frame. The words keep out of what the platform's interface covers (channels/1 zones); a subtitle too long for two lines is turned
over page by page. A split scene is two pictures, one in each half, under one subtitle. Large words (`callouts`) stand under the AI
mark's line, the action button (`cta`) above the subtitles; where there is no room for them the video is not made. Music is mixed
under everything, again from its start when it is too short. A clip keeps its own sound; a photo, or a clip with none, is silent. A speaking piece plays its take (takes.py) under the
voiceover; a generated scene plays its HappyWan clip (clips.py) with the clip's own sound where there is no voiceover.

The AI mark's place (top right) and the smallest height of its characters (5% of the picture's short side) are from
video-creatives-skill-pack@0d4fefe2:vidc/overlays.py (el_ai_label), vidc/qc.py (ai_label_size) and ssot/constants.tsv
(ai_label_min_height_frac). The rest is new code.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from videolib import channels, contracts, media, readers
from videolib.errors import Refused
from videolib.limits import limit

SIZES = {"9x16": (1080, 1920), "4x5": (1080, 1350), "1x1": (1080, 1080), "16x9": (1920, 1080)}
STILLS = (".jpg", ".jpeg", ".png")
FPS = 30
SPARE_S = 2 / FPS     # an input is read a little past its scene; the scene is cut by frames. Cut on the input, older ffmpeg (5.1) makes one frame fewer
FADE = 0.25                                     # seconds: how the music ends when it is all there is to hear
CHINESE = re.compile(r"\s*(cn|hk|mo|tw|zh|china|中国|中國|香港|澳门|澳門|台湾|台灣|臺灣)(?![a-z])", re.I)      # the markets whose videos are
                                        # marked in Chinese when they have no words; a market is named as each role writes it
OTHER_MARK = "AI-generated"
LOOK = 3                                # raised when the same row is drawn another way
PUSH = 0.05                             # how much a photo grows while it shows
NEAR = 1.4                              # how much larger a photo is drawn when it shows again
SAME_SHAPE = 0.9                        # a picture that fills this much of the frame by itself is left to fill it
BAND_MIN, BAND_GAP = 0.4, 0.02          # the least height left for the picture, and what is kept free above the words
ALL = {"top": 0.0, "bottom": 1.0, "side": 0.0}
DRAW_WORKER = Path(__file__).resolve().parent / "workers" / "draw_worker.py"
TEXT_LIMITS = ("text_ai_label_height", "text_ai_label_top", "text_bottom", "text_callout_size", "text_cta_size", "text_legal_size",
               "text_margin", "text_subtitle_size")
FONTS = ("/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/STHeiti Medium.ttc",
         "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc")


def find_font() -> str | None:
    named = os.environ.get("VIDEO_FONT", "").strip()
    return next((p for p in ((named,) if named else FONTS) if os.path.isfile(p)), None)


def drawable() -> bool:
    return not readers.missing("PIL")


def _draw(job: dict) -> dict:
    """What the draw worker answers to `job`; its named refusal is raised as this pack's."""
    job = {**job, "font": find_font(), "install": readers.install(), "limits": {k: limit(k) for k in TEXT_LIMITS}}
    try:
        r = readers.run([DRAW_WORKER], limit("reader_timeout_s"), input=json.dumps(job, ensure_ascii=False))
    except subprocess.TimeoutExpired:
        raise Refused("render_failed", "drawing the words ran too long") from None
    try:
        doc = json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        doc = None
    if not isinstance(doc, dict):
        raise Refused("render_failed", f"the words could not be drawn: {media.tail(r.stderr) or f'exit {r.returncode}'}")
    if "refused" in doc:
        raise refused(doc["refused"])
    return doc


def refused(doc: dict) -> Refused:
    return Refused(doc["code"], doc["error"], doc["next"], **doc["params"])


def pages(text: str, seconds: float, size: tuple[int, int], room: dict = ALL) -> list[tuple[str, float, float]]:
    """(what is written, from, to) of a subtitle: whole when it fits in two lines, otherwise turned over between clauses, each
    page for its share of the characters. One that would turn over too fast to read stays whole."""
    got = _draw({"job": "pages", "text": text, "seconds": seconds, "size": list(size), "room": room})
    return [tuple(p) for p in got["pages"]]


def extras(item: dict, work: Path, stem: str, room: dict = ALL) -> list[tuple[Path, float, float]]:
    """(a transparent picture, from, to) of each large word and of the action button. Words on screen at the same time stand one
    under the other."""
    if not item.get("callouts") and not item.get("cta"):
        return []
    got = _draw({"job": "extras", "item": item, "size": list(SIZES[item["size"]]), "work": str(work), "stem": stem, "room": room})
    return [(Path(p), a, b) for p, a, b in got["extras"]]


def pictures(scene: dict) -> list[str]:
    """The sha256 of what a scene shows, or is generated from."""
    return ([scene["source"]] + ([scene["second"]["source"]] if scene.get("second") else [])
            + [p["source"] for p in (scene.get("generate") or {}).get("pictures") or [] if isinstance(p, dict) and p.get("source")]
            + [sha for sha in [(scene.get("generate") or {}).get("last")] if isinstance(sha, str) and sha])


def worded(item: dict) -> bool:
    """Whether a scene of `item` has a subtitle or the video a legal bar: words the pictures keep out of."""
    return bool(item.get("legal")) or any(scene.get("text") for scene in item["scenes"])


def marked(item: dict, market: str) -> dict:
    """`item` with the words of its AI mark when the mark is not the Chinese one: the mark is in the language of the video's own
    words, and of its market when it has none."""
    words = "".join([*(s.get("text") or "" for s in item["scenes"]), *(c["text"] for c in item.get("callouts") or []),
                     (item.get("cta") or {}).get("text") or "", item.get("legal") or ""])
    chinese = bool(re.search(r"[\u4e00-\u9fff]", words)) if words.strip() else bool(CHINESE.match(market))
    return {**item, "ai_mark": OTHER_MARK} if item["ai_label"] and not chinese else item


def band(item: dict, size: tuple[int, int], room: dict, tops: list[float] | None = None) -> tuple[int, int]:
    """(from, to) down the frame: where a picture has no words on it. One band for the whole video, so it does not jump; the
    whole frame when the words leave too little. `tops` is how far down the frame is free on each page of words, as the draw
    worker measured it; not given, it is asked."""
    w, h = size
    if tops is None:
        tops = _draw({"job": "tops", "item": item, "size": list(size), "room": room})["tops"] if worded(item) else []
    low = min(tops) - h * BAND_GAP if tops else h * room["bottom"]
    top = h * room["top"]
    if item["ai_label"]:
        top = h * max(limit("text_ai_label_top"), room["top"]) + min(w, h) * limit("text_ai_label_height") * 2
    return (round(top), round(low)) if low - top >= h * BAND_MIN else (0, h)


def framed(n: int, i: int, scene: dict, size: tuple[int, int], still: bool, half: str = "", free: tuple[int, int] | None = None,
           seen: int = 0) -> str:
    """The filters that turn input `n` into the picture of scene `i`, [p<i>], or into one half of a split one, [p<i><half>].
    `free` is (from, to) of the part with no words, `seen` how many scenes of this video showed the same picture before."""
    back = (i + seen // 2) % 2 == 1
    i = f"{i}{half}"
    (w, h), seconds = size, scene["seconds"]
    end = f"setsar=1,fps={FPS},trim=end_frame={max(1, round(seconds * FPS))},setpts=PTS-STARTPTS[p{i}]"     # counted in frames: ffmpeg versions round a duration differently
    cover = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
    if scene.get("speaks") or scene.get("generate"):     # a made clip fills the frame
        if half:                                        # a head is in the upper part of a portrait: keep it when cutting to a half
            cover += ":(iw-ow)/2:(ih-oh)/5"
        return f"[{n}:v]{cover},{end}"
    top, low = free or (0, h)
    tall, middle = low - top, (top + low) / 2
    small = f"{w // 8 * 2}:{h // 8 * 2}"
    same = f"gte(min(iw/ih/{w / h},{w / h}/(iw/ih)),{SAME_SHAPE})"
    near = still and seen % 2 == 1
    grow = NEAR if near else 1 / (1 + PUSH) if still else 1     # what grows by PUSH still ends above the words
    ratio = f"if({same},{NEAR if near else 1}*min({w}/iw,{h}/ih),{grow}*min({w * (1 if near or not still else 1 + PUSH)}/iw,{tall}/ih))"
    front = f"fps={FPS},format=yuva444p,scale=w='round(iw*{ratio})':h='round(ih*{ratio})':flags=lanczos"
    last = max(1, round(seconds * FPS) - 1)
    if near:                                            # drawn big, so it does not shake
        across = f"min(n/{last},1)" if not seen // 2 % 2 else f"max(1-n/{last},0)"
        front += (f",scale=iw*2:ih*2,crop=w='min({w * 2},iw)':h='min(if({same},{h * 2},{tall * 2}),ih)':"
                  f"x='(iw-ow)*{across}':y='(ih-oh)*if(gt(iw,ow),0.5,{across})',scale=w='round(iw/2)':h='round(ih/2)'")
    front += f",pad={w}:{h}:(ow-iw)/2:'if({same},(oh-ih)/2,{middle}-ih/2)':color=black@0"
    if still and not near:
        step = f"min(on/{last},1)" if not back else f"max(1-on/{last},0)"
        front += (f",scale={w * 2}:{h * 2},zoompan=z='1+{PUSH}*{step}':x='iw/2-iw/zoom/2':y='{middle * 2}*(1-1/zoom)'"
                  f":d=1:s={w}x{h}:fps={FPS}")
    return (f"[{n}:v]split[b{i}][f{i}];[b{i}]scale={small}:force_original_aspect_ratio=increase,crop={small},"
            f"boxblur=12:2,scale={w}:{h},eq=brightness=-0.08,fps={FPS}[g{i}];"
            f"[f{i}]{front}[o{i}];[g{i}][o{i}]overlay=0:0:shortest=1,{end}")


def on_frames(scenes: list[dict]) -> list[dict]:
    """Each scene as long as the frames from its cut to the next: a cut falls on the frame nearest to where the order puts it,
    however many scenes came before. Rounding each scene by itself would add up, and a video cut to music would run off its beat."""
    out, at, before = [], 0.0, 0
    for scene in scenes:
        at += scene["seconds"]
        frames, before = max(1, round(at * FPS) - before), max(before + 1, round(at * FPS))
        whole = abs(scene["seconds"] * FPS - frames) < 1e-6
        out.append(scene if whole else {**scene, "seconds": frames / FPS})
    return out


def command(item: dict, found: dict[str, Path], work: Path, out: Path, spoken: dict[int, Path] | None = None,
            room: dict = ALL) -> list[str]:
    """The one ffmpeg run that makes this video. `spoken` is {scene index: the take of a speaking piece}, which plays in the
    place of the picture it was made from."""
    size, item = SIZES[item["size"]], {**item, "scenes": on_frames(item["scenes"])}
    inputs, graph, ends, n = [], [], [], 0

    def show(path: Path, i: int, start: float, seconds: float) -> tuple[bool, bool]:
        """One picture or clip of scene `i` as the next input: (a still, it has sound)."""
        if path.suffix.lower() in STILLS:
            inputs.extend(["-loop", "1", "-t", f"{seconds + SPARE_S}", "-i", str(path)])
            return True, False
        facts = media.probe(path)
        if start + seconds > facts["duration_s"] + 0.1:
            raise Refused("scene_too_long", f"{item['id']}: scene {i + 1} asks for {start}-{start + seconds} s of a "
                                            f"{facts['duration_s']} s clip", item=item["id"])
        inputs.extend(["-ss", f"{start}", "-t", f"{seconds + SPARE_S}", "-i", str(path)])
        return False, facts["has_audio"]

    drawn: dict = {}

    def words() -> dict:
        """Every picture of this video's words, drawn once, when the first one is wanted."""
        if not drawn:
            drawn.update(_draw({"job": "draw", "item": item, "size": list(size), "work": str(work), "stem": out.stem, "room": room}))
        return drawn

    clear, shown = band(item, size, room, words()["tops"] if worded(item) else []), []

    def seen(sha: str) -> int:
        shown.append(sha)
        return shown.count(sha) - 1

    def part(top: int, bottom: int) -> tuple[int, int]:
        """What of the free band lies in one half of a split scene, from the half's own top."""
        a, b = max(clear[0], top) - top, min(clear[1], bottom) - top
        return (a, b) if b - a >= (bottom - top) * BAND_MIN else (0, bottom - top)

    voice = item.get("voiceover")                       # it takes the place of the clips' own sound
    for i, scene in enumerate(item["scenes"]):
        path, seconds, start = found[scene["source"]], scene["seconds"], scene.get("start_s", 0)
        if scene.get("speaks") or scene.get("generate"):    # the take or the generated clip, never the still it was made from
            if i not in (spoken or {}):
                what = "speaks" if scene.get("speaks") else "is generated"
                raise Refused("take_missing", f"{item['id']}: scene {i + 1} {what} and there is no take of it", item=item["id"])
            path, start = spoken[i], 0 if scene.get("generate") else start
        still, sound = show(path, i, start, seconds)
        sound = sound and not voice and item.get("scene_sound") is not False
        picture, n = n, n + 1
        second = scene.get("second")
        if second:
            upper = size[1] // 4 * 2                    # even: the picture's colours come in pairs of lines
            tall = {"top": upper, "bottom": size[1] - upper}
            first = "bottom" if second["place"] == "top" else "top"
            still_too, _ = show(found[second["source"]], i, second.get("start_s", 0), seconds)
            halves = {"top": part(0, upper), "bottom": part(upper, size[1])}
            graph.append(framed(picture, i, scene, (size[0], tall[first]), still, first, halves[first], seen(scene["source"])))
            graph.append(framed(n, i, {"seconds": seconds}, (size[0], tall[second["place"]]), still_too, second["place"],
                                halves[second["place"]], seen(second["source"])))
            graph.append(f"[p{i}top][p{i}bottom]vstack=inputs=2[p{i}]")
            n += 1
        else:
            graph.append(framed(picture, i, scene, size, still, "", clear, seen(scene["source"])))
        text, legal = scene.get("text"), item.get("legal")
        if text or legal or item["ai_label"]:
            turned = words()["scenes"][str(i)]
            under = f"p{i}"
            for k, (picture_file, a, b) in enumerate(turned):
                over = f"v{i}" if k == len(turned) - 1 else f"t{i}_{k}"
                inputs += ["-i", picture_file]
                when = f":enable='gte(t,{a})*lt(t,{b})'" if len(turned) > 1 else ""
                graph.append(f"[{under}][{n}:v]overlay=0:0{when}[{over}]")
                under, n = over, n + 1
        else:
            graph.append(f"[p{i}]null[v{i}]")
        source = f"[{picture}:a]aresample=48000,aformat=channel_layouts=stereo,apad" if sound else "anullsrc=r=48000:cl=stereo"
        graph.append(f"{source},atrim=end_sample={round(seconds * 48000)},asetpts=PTS-STARTPTS[a{i}]")     # as long as its frames: concat lines the next scene up after the sound
        ends.append(f"[v{i}][a{i}]")
    graph.append(f"{''.join(ends)}concat=n={len(ends)}:v=1:a=1[v][a]")
    picture, sound = "v", "a"                           # what the picture and the sound are called so far
    told = []
    if item.get("callouts") or item.get("cta"):
        if "extras_refused" in words():
            raise refused(words()["extras_refused"])
        told = words()["extras"]
    for k, (picture_file, a, b) in enumerate(told):
        inputs += ["-i", picture_file]
        graph.append(f"[{picture}][{n}:v]overlay=0:0:enable='gte(t,{a})*lt(t,{b})'[x{k}]")
        picture, n = f"x{k}", n + 1
    if voice:
        inputs += ["-i", str(found[voice])]
        graph.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo[vo];[{sound}][vo]amix=inputs=2:duration=first:normalize=0[s]")
        sound, n = "s", n + 1
    music = item.get("music")
    if music:
        total = sum(s["seconds"] for s in item["scenes"])
        start = music.get("start_s", 0)                 # what is heard again when it is short is the part from there, not the file
        inputs += ["-i", str(found[music["source"]])] if start else ["-stream_loop", "-1", "-i", str(found[music["source"]])]
        part_of = f"atrim=start={start},asetpts=PTS-STARTPTS,aloop=loop=-1:size=2147483647," if start else ""
        out_soft = f",afade=t=out:st={max(0, total - FADE):.3f}:d={FADE}" if item.get("scene_sound") is False else ""
        graph.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,{part_of}volume={music['volume']},atrim=duration={total},"
                     f"asetpts=PTS-STARTPTS{out_soft}[mu];[{sound}][mu]amix=inputs=2:duration=first:normalize=0[m]")
        sound, n = "m", n + 1
    return [media.need_tool("ffmpeg"), "-v", "error", "-y", *inputs, "-filter_complex", ";".join(graph), "-map", f"[{picture}]", "-map", f"[{sound}]",
            "-r", str(FPS), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart",     # said: ffmpeg 7.0 forgets it after setpts and writes 25
            "-metadata", f"comment={item['channel']}", str(out)]    # one cut for two channels is two files, each with its code


def video(item: dict, found: dict[str, Path], listed: list[str], work: Path, spoken: dict[int, Path] | None = None) -> Path:
    """The file of one video. A file made before from the same row is used again: the same bytes keep the same code."""
    used = [sha for s in item["scenes"] for sha in pictures(s)] + ([item["music"]["source"]] if item.get("music") else [])
    stray = [sha for sha in used if sha not in listed]
    if stray:
        raise Refused("source_not_listed", f"{item['id']}: it uses a file the order does not list", item=item["id"])
    room = channels.room(item["channel"], item["size"])
    told = [LOOK, room, item, {i: contracts.file_sha(p) for i, p in (spoken or {}).items()}]
    key = hashlib.sha256(json.dumps(told, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    out = work / f"{key}.mp4"
    if out.is_file():
        return out
    work.mkdir(parents=True, exist_ok=True)
    part = work / f"{key}.part.mp4"
    try:
        done = media.run(command(item, found, work, part, spoken, room), limit("reader_timeout_s"))
        if done.returncode != 0:
            raise Refused("render_failed", f"{item['id']}: ffmpeg could not make it: {media.tail(done.stderr)}", item=item["id"])
        os.replace(part, out)
    except subprocess.TimeoutExpired:
        raise Refused("render_failed", f"{item['id']}: ffmpeg ran too long", item=item["id"]) from None
    finally:
        part.unlink(missing_ok=True)
    return out
