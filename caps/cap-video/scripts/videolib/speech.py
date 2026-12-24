"""Speech to text, only where there is a voice: Whisper writes sentences for music-only tracks, and a transcript of nothing is worse
than none.

The reader is faster-whisper (workers/asr_worker.py, a subprocess). It is optional: not installed, the model not fetched, or a
failure of the reader, is `transcript: null` with the reason (`asr_missing`, `asr_model_missing`, `asr_failed`) and a coded warning.

The voice gate, four checks in this order; the first that fails ends it and no transcript is written:

  1. no audio stream            reason `no_audio`
  2. silent track               loudness null or below `silence_lufs`: reason `no_voice`, the reader is not started (not applied
                                when the measurement itself failed)
  3. voice activity             faster-whisper's own VAD keeps only stretches that are speech; less than `voice_min_s`: `no_voice`
  4. the model's own doubt      a segment is dropped when no_speech_prob is above `voice_no_speech_prob` AND its average
                                log-probability below `voice_min_avg_logprob`, when it is a repetition loop (compression ratio above
                                `voice_max_compression`), or when nothing is left once music marks and stage directions are taken
                                away. Less than `voice_min_s` kept: `no_voice`.

A stretch of voice `voice_gap_s` long that no kept word falls in (the reader reads it again by itself first) is a warning,
`transcript_partial`, with the seconds: the transcript is not all that was said.

From video-creatives-skill-pack@ee2bb571:recipes/lib/speech.py, recipes/lib/tools.py (the model folder).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from videolib import contracts, db, media, readers
from videolib.errors import CLI, Refused, warning
from videolib.limits import limit
from videolib.workers.asr_worker import unheard

WORKER = Path(__file__).resolve().parent / "workers" / "asr_worker.py"
DEFINITION = "schemas/transcript-1.schema.json"
FETCH = f"{CLI} pull speech_model"
MODEL_MISSING = 3                       # the worker's exit code for "the model is not in --model-dir"
DEFAULT_MODEL = "small"
NO_SPACE_LANGS = ("zh", "yue", "ja", "th", "lo", "my", "km")      # written without spaces between words
REDO = ("asr_missing", "asr_model_missing", "asr_failed")
LANG = re.compile(r"auto|[a-z]{2,3}")
# faster-whisper's own names for the models that are not `Systran/faster-whisper-<name>`
MODEL_REPOS = {"large": "Systran/faster-whisper-large-v3", "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
               "turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo"}
MODELS = ("base", "small", "medium", "large-v3", "large-v3-turbo")
# what is left of a segment's text once these are gone: bracketed stage directions, music marks, bare punctuation
_STAGE = re.compile(r"[\[(（【][^\])）】]{0,40}[\])）】]")
_MARKS = re.compile(r"[\s♪♫♬♩#*_.…。、,，!！?？~\-–—]+")


def has_words(text: str) -> bool:
    return bool(_MARKS.sub("", _STAGE.sub("", text or "")))


def voice_gate(doc: dict, *, min_s: float, no_speech_prob: float, min_logprob: float, max_compression: float) -> dict:
    """Checks 3 and 4 on a reader's document: {voice, voice_s, vad_voice_s, segments (the kept ones), dropped}."""
    segs = list(doc.get("segments") or [])
    kept = [s for s in segs
            if not (s.get("no_speech_prob", 0.0) > no_speech_prob and s.get("avg_logprob", 0.0) < min_logprob)
            and not s.get("compression_ratio", 0.0) > max_compression and has_words(s.get("text", ""))]
    vad_s = float(doc.get("voice_s") or 0.0)
    # a segment can span a stretch the VAD found little voice in: the voice is the shorter of the two
    voice_s = round(min(vad_s, sum(max(0.0, s["end"] - s["start"]) for s in kept)), 2)
    voice = voice_s >= min_s
    return {"voice": voice, "voice_s": voice_s if voice else 0.0, "vad_voice_s": round(vad_s, 2),
            "segments": kept if voice else [], "dropped": len(segs) - len(kept) if voice else len(segs)}


def reader_version() -> str | None:
    found = readers.version("faster_whisper", "faster-whisper")
    return f"faster-whisper {found}" if found else None


def models_dir() -> Path:
    return db.data_dir() / "models"


def model_present(model: str) -> bool:
    cache = models_dir() / ("models--" + MODEL_REPOS.get(model, f"Systran/faster-whisper-{model}").replace("/", "--"))
    return any(cache.glob("snapshots/*/model.bin"))


def settings(lang: str = "auto", model: str = DEFAULT_MODEL) -> dict:
    """What a run asks of the reader."""
    if not LANG.fullmatch(lang):
        raise Refused("lang_invalid", f"{lang!r} is not a language code (en, zh, yue ... or auto)", value=lang)
    version = reader_version()
    return {"lang": lang, "model": model, "reader": version, "ready": bool(version) and model_present(model)}


def stale(speech: dict, cfg: dict) -> bool:
    """Whether a finished card's speech is out of date: the reader could not run then and can now, or another language or model
    is asked."""
    if speech.get("reason") == "no_audio":
        return False
    if speech.get("reason") in REDO:
        return cfg["ready"]
    return cfg["ready"] and (speech.get("language_requested"), speech.get("model")) != (cfg["lang"], cfg["model"])


def _row(reason: str | None, cfg: dict, **more) -> dict:
    base = {"transcript": None, "reason": reason, "reason_code": None, "language": None, "language_requested": cfg["lang"],
            "reader": cfg["reader"], "model": cfg["model"], "voice_s": None}
    return {**base, **more}


def fetch(model: str) -> list[Path]:
    """Download the speech model into the data folder (`pull speech_model`); the files it holds."""
    if not reader_version():
        raise Refused("asr_missing", "the speech reader (faster-whisper) is not installed", [readers.install()])
    root = models_dir()
    root.mkdir(parents=True, exist_ok=True)
    r = readers.run([WORKER, "--warm", "--model", model, "--model-dir", root], 3600)
    if r.returncode != 0 or not model_present(model):
        detail = media.tail(r.stderr, 1) or f"exit {r.returncode}"
        raise Refused("model_fetch_failed", f"the speech model {model!r} was not fetched: {detail}", [FETCH], model=model)
    cache = root / ("models--" + MODEL_REPOS.get(model, f"Systran/faster-whisper-{model}").replace("/", "--"))
    return sorted(p for p in cache.glob("snapshots/*/*") if p.is_file())


def check(doc: dict) -> None:
    schema = json.loads((contracts.PACK_ROOT / DEFINITION).read_text("utf-8"))
    found = contracts.contract_check.validate(doc, schema, schema)
    if found:
        raise ValueError(f"not a transcript: {'; '.join(found[:5])}")


def read_speech(video: Path, work: Path, has_audio: bool, lufs: float | None, cfg: dict, loudness_known: bool = True) -> tuple[dict, list]:
    """(the card's `speech` object, warnings). Writes work/transcript.json only when there is a voice."""
    transcript = work / "transcript.json"
    transcript.unlink(missing_ok=True)
    name = media.shown(video.name)
    if not has_audio:
        return _row("no_audio", cfg), []
    if not cfg["reader"]:
        return _row("asr_missing", cfg), [warning("asr_missing", next=readers.install())]
    if loudness_known and (lufs is None or lufs < limit("silence_lufs")):
        return _row("no_voice", cfg, voice_s=0.0), []
    if not cfg["ready"]:
        return _row("asr_model_missing", cfg), [warning("asr_model_missing", model=cfg["model"], next=FETCH)]
    wav = work / "audio16k.wav"
    try:
        r = media.run([media.need_tool("ffmpeg"), "-v", "error", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(wav)])
        if r.returncode != 0 or not wav.is_file():
            raise RuntimeError(media.tail(r.stderr, 2) or "ffmpeg wrote no audio")
        r = readers.run([WORKER, "--audio", wav, "--lang", cfg["lang"], "--model", cfg["model"], "--model-dir", models_dir(),
                         "--gap-s", limit("voice_gap_s")], limit("reader_timeout_s"))
        if r.returncode == MODEL_MISSING:
            return _row("asr_model_missing", cfg), [warning("asr_model_missing", model=cfg["model"], next=FETCH)]
        if r.returncode != 0:
            raise RuntimeError(media.tail(r.stderr, 2) or f"exit {r.returncode}")
        doc = json.loads(r.stdout)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as e:
        return _row("asr_failed", cfg), [warning("asr_failed", name=name, detail=str(e))]
    finally:
        wav.unlink(missing_ok=True)
    gate = voice_gate(doc, min_s=limit("voice_min_s"), no_speech_prob=limit("voice_no_speech_prob"),
                      min_logprob=limit("voice_min_avg_logprob"), max_compression=limit("voice_max_compression"))
    info = {"language": doc.get("language"), "voice_s": gate["voice_s"],
            "gate": {"vad_voice_s": gate["vad_voice_s"], "segments_kept": len(gate["segments"]), "segments_dropped": gate["dropped"]}}
    if not gate["voice"]:
        return _row("no_voice", cfg, **info), []
    segs = gate["segments"]
    joiner = "" if doc.get("language") in NO_SPACE_LANGS else " "
    out = {"language": doc.get("language"), "voice_s": gate["voice_s"], "text": joiner.join(s["text"] for s in segs),
           "segments": [{"start": s["start"], "end": s["end"], "text": s["text"]} for s in segs],
           "words": [w for s in segs for w in s.get("words", [])]}
    check(out)
    contracts.put(transcript, (json.dumps(out, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    holes = unheard(doc.get("speech") or [], segs, limit("voice_gap_s"))
    short = [warning("transcript_partial", name=name, voice_s=gate["vad_voice_s"], unheard_s=round(sum(b - a for a, b in holes), 1),
                     stretches=", ".join(f"{a:.0f}-{b:.0f}" for a, b in holes))] if holes else []
    return _row(None, cfg, transcript=transcript.name, **info), short
