"""`music`: the music a video without a voice is cut to. It measures a file (how fast it is, where to start it, how loud to play it on
its own) and lists the tracks of music.json, which anyone may use in a video or an advert on the web without naming the maker. A
listed track is not in this pack: `pull music` downloads it from its maker's site once it is wanted. Which track a video takes, and
where it is cut, is the caller's to say.

The beat: the loudness of a mono 8 kHz copy every 10 ms, its rises (onsets), and the comb of evenly spaced beats that the rises fit
best. The start: the first beat after the drums came in that is a bar's first one, told by the bass drum."""

from __future__ import annotations

import array
import functools
import http.client
import json
import math
import os
import re
import subprocess
import urllib.request
from pathlib import Path

from videolib import contracts, db, media
from videolib.errors import CLI, Refused, warning
from videolib.limits import limit

FILE = Path(__file__).resolve().parent / "music.json"
DEFINITION = contracts.PACK_ROOT / "schemas" / "music-1.schema.json"
HEARD_S = 60                                    # how much of a file is listened to
STEP = 100                                      # loudness readings per second
FASTEST, SLOWEST = 180, 80                      # beats a minute looked for; a track outside is found at twice or half its speed
LOUDNESS = -14                                  # LUFS of a video on the web when the music is all there is to hear


def _samples(path: Path, rate: int, how: str = "anull") -> array.array:
    done = subprocess.run([media.need_tool("ffmpeg"), "-v", "error", "-t", str(HEARD_S), "-i", str(path), "-vn", "-af", how, "-ac", "1",
                           "-ar", str(rate), "-f", "f32le", "-"], capture_output=True, timeout=limit("reader_timeout_s"))
    heard = array.array("f")
    heard.frombytes(done.stdout[:len(done.stdout) // 4 * 4])
    if done.returncode != 0 or len(heard) < rate * 4:
        raise Refused("music_unreadable", f"{media.shown(path.name)} cannot be read as a piece of music of 4 s or longer",
                      ["give an mp3, wav, m4a or flac file"], file=media.shown(path.name))
    return heard


def _rises(heard: array.array, rate: int) -> list[float]:
    n = rate // STEP
    loud = [math.log(1e-3 + math.sqrt(sum(x * x for x in heard[i:i + n]) / n)) for i in range(0, len(heard) - n, n)]
    return [0.0, 0.0] + [max(0.0, loud[i] - loud[i - 2]) for i in range(2, len(loud))]


def _comb(rises: list[float], speeds: list[float]) -> tuple[float, float, float]:
    """The best (how much stronger the beats are than the rest, beats a minute, second of the first beat)."""
    near = [max(rises[max(0, i - 1):i + 2]) for i in range(len(rises))]
    mean = sum(rises) / len(rises)
    if not mean:
        return 0.0, speeds[0], 0.0
    best = (0.0, speeds[0], 0.0)
    for bpm in speeds:
        beat = STEP * 60 / bpm
        for first in range(int(beat)):
            hits = [near[round(first + k * beat)] for k in range(int((len(near) - 1 - first) / beat))]
            best = max(best, (sum(hits) / len(hits) / mean, bpm, first / STEP))
    return best


def _start(path: Path, beat: float, first: float) -> float:
    """The bar's first beat where the drums are in: the bass drum is loud there, louder than on the beat after, and stays."""
    rate = 2000
    bass = _samples(path, rate, "lowpass=f=120")
    count = int((len(bass) / rate - first - .12) / beat)
    hit = []
    for k in range(count):
        a = max(0, int((first + k * beat) * rate))
        cut = bass[a:a + int(.12 * rate)]
        hit.append(math.sqrt(sum(x * x for x in cut) / len(cut)))
    top = max(hit, default=0)
    for k in range(max(0, count - 16)):
        if hit[k] > .6 * top and hit[k] > 1.3 * hit[k + 1] and sum(h > .4 * top for h in hit[k:k + 16]) >= 4:
            return first + k * beat
    return first


def _loudness(path: Path, start: float) -> float | None:
    done = media.run([media.need_tool("ffmpeg"), "-nostats", "-ss", f"{start:.3f}", "-t", "30", "-i", str(path), "-vn", "-af", "ebur128",
                      "-f", "null", "-"], limit("reader_timeout_s"))
    said = re.findall(r"I:\s+(-?[\d.]+) LUFS", done.stderr)
    return float(said[-1]) if said else None


def measure(path: Path) -> dict:
    """What the caller needs to cut a video to this file: {sha256, bpm, beat_s, start_s, seconds, volume_alone}, with `bpm` and
    `beat_s` null where no steady beat is heard."""
    if not path.is_file():
        raise Refused("file_missing", f"no file {media.shown(path)}", file=media.shown(path))
    rises = _rises(_samples(path, 8000), 8000)
    _, about, _ = _comb(rises, [s / 2 for s in range(SLOWEST * 2, FASTEST * 2 + 1)])
    clear, bpm, first = _comb(rises, [round(about + k / 20, 2) for k in range(-10, 11)])
    steady = clear >= limit("music_min_clear")
    beat = 60 / bpm
    start = _start(path, beat, first) if steady else 0.0
    lufs = _loudness(path, start)
    volume = 1.0 if lufs is None else round(min(1.0, 10 ** ((LOUDNESS - lufs) / 20)), 3)
    return {"sha256": contracts.file_sha(path), "bpm": bpm if steady else None, "beat_s": round(beat, 4) if steady else None,
            "clear": round(clear, 2), "start_s": round(start, 2), "seconds": seconds(path), "volume_alone": volume}


def seconds(path: Path) -> float:
    done = media.run([media.need_tool("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], 60)
    return round(float(done.stdout.strip()), 2)


@functools.lru_cache(maxsize=None)
def book() -> dict:
    doc, schema = json.loads(FILE.read_text("utf-8")), json.loads(DEFINITION.read_text("utf-8"))
    found = contracts.contract_check.validate(doc, schema, schema)
    if found:
        raise ValueError(f"{FILE.name}: {'; '.join(found[:5])}")
    return doc


def _kept(track: dict) -> Path:
    return db.data_dir() / "music" / f"{track['id']}.mp3"


def library() -> dict:
    """The listed tracks, `path` null for one not downloaded yet, and what their licence does not allow."""
    tracks = [{**t, "path": str(_kept(t)) if _kept(t).is_file() else None} for t in book()["tracks"]]
    return {"license": book()["license"], "tracks": tracks, "warnings": []}


def files(paths: list[Path]) -> dict:
    tracks = [{**measure(p), "path": str(p.resolve())} for p in paths]
    return {"tracks": tracks, "warnings": [warning("no_steady_beat", file=media.shown(p.name)) for p, t in zip(paths, tracks, strict=True)
                                           if t["beat_s"] is None]}


def fetch(ids: list[str]) -> list[dict]:
    """Download listed tracks into the data folder. One that is not the file that was measured is refused: its beat is not known."""
    listed = {t["id"]: t for t in book()["tracks"]}
    unknown = [i for i in ids if i not in listed]
    if unknown or not ids:
        raise Refused("bad_arguments", f"pull music needs --id, a track `{CLI} music` lists" + (f": not {' '.join(unknown)}" if unknown else ""),
                      [f"{CLI} music"])
    got = []
    for track in (listed[i] for i in ids):
        path = _kept(track)
        if not path.is_file() or contracts.file_sha(path) != track["sha256"]:
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            try:
                with urllib.request.urlopen(urllib.request.Request(track["url"], headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as answer:
                    part.write_bytes(answer.read(limit("music_max_bytes")))
                if contracts.file_sha(part) != track["sha256"]:
                    raise Refused("music_changed", f"{track['id']}: the file at {track['url']} is no longer the one that was measured",
                                  ["take another track"], id=track["id"])
                os.replace(part, path)
            except (OSError, http.client.HTTPException) as e:     # a download cut off halfway is an HTTPException, not an OSError
                raise Refused("music_fetch_failed", f"{track['id']} was not fetched: {e}", [f"{CLI} pull music --id {track['id']}"],
                              id=track["id"]) from None
            finally:
                part.unlink(missing_ok=True)
        got.append({**track, "path": str(path)})
    return got
