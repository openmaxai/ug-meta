"""The speech reader: faster-whisper, run in the venv's Python, one audio file per call.

    python -I asr_worker.py --audio WAV --lang en|auto --model small --model-dir DIR     one JSON document on stdout
    python -I asr_worker.py --warm --model small --model-dir DIR                          fetch the model, print nothing

The document:
    {"language": "en", "language_probability": 0.98, "duration_s": 31.2, "voice_s": 12.4,
     "segments": [{"start": 0.4, "end": 3.1, "text": "...", "no_speech_prob": 0.01, "avg_logprob": -0.21,
                   "compression_ratio": 1.3, "words": [{"text": "hello", "start": 0.4, "end": 0.7}]}],
     "speech": [[0.2, 5.1], [7.0, 14.4]],
     "versions": {"faster_whisper": "1.2.1", "model": "small"}}

`voice_s` is the length of the audio faster-whisper's voice-activity filter (Silero VAD, the first gate) kept as speech.
`speech` is where that filter hears a voice, to half a second of silence. A stretch of it --gap-s long with no word is read again
by itself, piece by piece, and the new reading is kept when it holds more text: in one run over the whole audio a long stretch can
come back empty, or as one short sentence.
Every segment carries the model's own doubts (no_speech_prob, avg_logprob, compression_ratio); what to drop is the
pack's decision, made in videolib/speech.py with the numbers in videolib/limits.json, not here: this file only reads.

It imports nothing of the pack and reads no environment; everything arrives as arguments. The model is read from
--model-dir only (local files): fetching is `--warm`, which `pull speech_model` runs, so a dissect never reaches
the network. Exit codes: 0 done; 3 the model is not in --model-dir (run the setup command); 1 anything else, the
last line of stderr says why.

Settings that matter and why: CPU, int8 (a host with no GPU runs it in about the length of the clip);
condition_on_previous_text=False (a made-up line is not fed forward and repeated); word timestamps on; the VAD on, so
stretches with no voice are never shown to the decoder (music-only tracks give Whisper nothing to invent from).

From video-creatives-skill-pack@ee2bb571:recipes/lib/workers/asr_worker.py.
"""

import argparse
import json
import sys

MODEL_MISSING = 3
WORD_S, NEAR_S = 2.0, 1.0               # a word is said in this long at most (one drawn out over a hole fills no hole); the
#                                         silence beside a word that is no gap
PIECE_S = 25                            # the longest piece read again in one go


def unheard(speech: list, segments: list[dict], gap_s: float) -> list[tuple[float, float]]:
    """The stretches of voice at least `gap_s` long in which no word was read."""
    heard = []
    for s in segments:
        words = s.get("words") or [s]                    # a segment with no word times counts whole
        long = WORD_S if s.get("words") else float("inf")
        heard += [(w["start"] - NEAR_S, min(w["end"], w["start"] + long) + NEAR_S) for w in words]
    out = []
    for a, b in speech:
        for x, y in sorted(heard):
            if y <= a:
                continue
            if x >= b:
                break
            out.append((a, x))
            a = max(a, y)
        out.append((a, b))
    return [(round(a, 2), round(b, 2)) for a, b in out if b - a >= gap_s]


def read_again(speech: list, segments: list[dict], gap_s: float, read) -> list[dict]:
    """The segments, with every unheard stretch (and the segments that reach into it) read again by `read(start, end)`."""
    ranges: list[list[float]] = []
    for a, b in unheard(speech, segments, gap_s):
        for s in segments:
            if s["start"] < b and s["end"] > a:
                a, b = min(a, s["start"]), max(b, s["end"])
        if ranges and a < ranges[-1][1]:
            ranges[-1][1] = max(b, ranges[-1][1])
        else:
            ranges.append([a, b])
    for a, b in ranges:
        old = [s for s in segments if s["start"] < b and s["end"] > a]
        new = [s for x, y in speech if min(y, b) - max(x, a) >= 0.5 for s in read(max(x, a), min(y, b))]
        if sum(len(s["text"]) for s in new) > sum(len(s["text"]) for s in old):
            segments = sorted([s for s in segments if s not in old] + new, key=lambda s: s["start"])
    return segments


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--audio")
    p.add_argument("--lang", default="en")
    p.add_argument("--model", default="small")
    p.add_argument("--model-dir", required=True)
    p.add_argument("--gap-s", type=float, default=3.0)
    p.add_argument("--warm", action="store_true")
    a = p.parse_args(argv[1:])
    import faster_whisper
    from faster_whisper import WhisperModel
    from faster_whisper.audio import decode_audio
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    from faster_whisper.utils import download_model

    if a.warm:
        try:
            download_model(a.model, cache_dir=a.model_dir)
        except Exception as e:  # noqa: BLE001 - the caller shows the last line
            print(f"{type(e).__name__}: {e}", file=sys.stderr)
            return 1
        return 0
    if not a.audio:
        print("usage: asr_worker.py --audio WAV --lang en|auto --model NAME --model-dir DIR", file=sys.stderr)
        return 2
    try:
        model = WhisperModel(a.model, device="cpu", compute_type="int8", download_root=a.model_dir,
                             local_files_only=True)
    except Exception as e:  # noqa: BLE001
        print(f"the speech model {a.model!r} is not in {a.model_dir}: {type(e).__name__}: {e}", file=sys.stderr)
        return MODEL_MISSING
    opts = dict(language=None if a.lang == "auto" else a.lang, word_timestamps=True, vad_filter=True,
                condition_on_previous_text=False, beam_size=5)
    rate = 16000
    audio = decode_audio(a.audio, sampling_rate=rate)

    def rows(segments, at: float = 0.0) -> list[dict]:
        return [{"start": round(at + s.start, 2), "end": round(at + s.end, 2), "text": s.text.strip(),
                 "no_speech_prob": round(s.no_speech_prob, 3), "avg_logprob": round(s.avg_logprob, 3),
                 "compression_ratio": round(s.compression_ratio, 3),
                 "words": [{"text": w.word.strip(), "start": round(at + w.start, 2), "end": round(at + w.end, 2)}
                           for w in (s.words or []) if w.word.strip()]} for s in segments]

    def read(start: float, end: float) -> list[dict]:
        piece = audio[round(start * rate):round(end * rate)]
        return rows(model.transcribe(piece, **{**opts, "language": info.language, "vad_filter": False})[0], start)

    segments, info = model.transcribe(audio, **opts)
    out = rows(segments)
    said = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=500, max_speech_duration_s=PIECE_S))
    speech = [[round(x["start"] / rate, 2), round(x["end"] / rate, 2)] for x in said]
    out = read_again(speech, out, a.gap_s, read)
    print(json.dumps({"language": info.language, "language_probability": round(info.language_probability, 3),
                      "duration_s": round(info.duration, 2), "voice_s": round(info.duration_after_vad, 2),
                      "segments": out, "speech": speech, "versions": {"faster_whisper": faster_whisper.__version__, "model": a.model}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
