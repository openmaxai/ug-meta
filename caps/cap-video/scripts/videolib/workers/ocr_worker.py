"""The on-screen text reader: RapidOCR, run in the venv's Python, one video per call.

    python -I ocr_worker.py VIDEO FPS FFMPEG      prints one JSON document on stdout:
        [{"t": 0.25, "lines": [{"text": "...", "conf": 0.98, "box": [x, y, w, h]}]}, ...]     (box: fractions, y from the top)

It imports nothing of the pack and reads no environment: everything it is told comes as arguments. FFMPEG cuts the frames at
FPS a second, scaled to 720 wide, and hands them over a pipe as PPM pictures: nothing is written to disk, so a worker that is
killed at its time limit leaves no frame behind (and ffmpeg ends with the pipe). A frame that did not move since the one before
is not read again (a held card or a fixed strip is read once). The words are returned because the caller tells lines apart by
them; the caller never keeps them.

Exit 0 and the document on success; 3 when the reader itself does not load (a host's fault, not the video's); any other exit is a failure and the last line of stderr says why.

From video-creatives-skill-pack@ee2bb571:recipes/lib/workers/ocr_worker.py.
"""

import json
import subprocess
import sys
import threading

WIDTH = 720
READER_BROKEN = 3


def frames(proc):
    """Each PPM picture ffmpeg writes to its stdout: (width, height, bytes of RGB)."""
    out = proc.stdout
    while True:
        magic = out.readline()
        if not magic:
            return
        if magic.strip() != b"P6":
            raise ValueError("ffmpeg gave something that is not a PPM picture")
        size = out.readline().split()
        out.readline()                                   # the maximum value, 255
        w, h = int(size[0]), int(size[1])
        data = out.read(w * h * 3)
        if len(data) != w * h * 3:
            return
        yield w, h, data


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print("usage: ocr_worker.py VIDEO FPS FFMPEG", file=sys.stderr)
        return 2
    video, fps, ffmpeg = argv[1], float(argv[2]), argv[3]
    try:
        import numpy as np
        from rapidocr import RapidOCR
    except (ImportError, OSError) as e:                   # OSError: a shared library of theirs is not on this host
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        return READER_BROKEN

    engine = RapidOCR()
    proc = subprocess.Popen([ffmpeg, "-v", "error", "-i", video, "-vf", f"fps={fps},scale={WIDTH}:-2", "-f", "image2pipe",
                             "-c:v", "ppm", "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    tail: list[bytes] = []

    def drain():                                          # ffmpeg's stderr is read as it comes: a full pipe would stop it
        for ln in proc.stderr:
            tail.append(ln)
            del tail[:-20]

    threading.Thread(target=drain, daemon=True).start()
    out, before, lines = [], None, []
    for i, (w, h, data) in enumerate(frames(proc)):
        img = np.frombuffer(data, dtype=np.uint8).reshape(h, w, 3)
        grey = img[::8, ::8].mean(axis=2)
        if before is None or before.shape != grey.shape or float(np.abs(before - grey).mean()) >= 0.5:
            res = engine(np.ascontiguousarray(img[:, :, ::-1]))          # RapidOCR reads BGR, as OpenCV does
            boxes = getattr(res, "boxes", None)
            lines = []
            for box, text, conf in zip(boxes if boxes is not None else [], getattr(res, "txts", None) or [],
                                       getattr(res, "scores", None) or []):
                xs, ys = [float(q[0]) for q in box], [float(q[1]) for q in box]            # numpy floats are not JSON
                lines.append({"text": str(text), "conf": round(float(conf), 3),
                              "box": [min(xs) / w, min(ys) / h, (max(xs) - min(xs)) / w, (max(ys) - min(ys)) / h]})
        before = grey
        out.append({"t": round(i / fps, 2), "lines": lines})
    proc.stdout.close()
    proc.wait()
    err = b"".join(tail).decode("utf-8", "replace")
    if proc.returncode != 0 or not out:
        print((err.strip().splitlines() or ["ffmpeg decoded no frame of this video"])[-1], file=sys.stderr)
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
