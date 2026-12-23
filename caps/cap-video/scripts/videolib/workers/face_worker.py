"""The faces of a take: OpenCV's frontal Haar box on a grey frame at each of the times asked, run by the readers' Python
(videolib/readers.py), one take per call.

    python -I face_worker.py TAKE FFMPEG WIDTH HEIGHT LEAST AT [AT ...]      prints one JSON document on stdout:
        {"found": [[[x, y, w, h], ...] for each AT]}        each box in fractions of the picture, the biggest first
        {"unread": WHY}                                     OpenCV is not there, or ffmpeg cannot read the take

It imports nothing of the pack and reads no environment: everything comes as arguments. Exit 0 with either document; any other exit
is a failure and stderr says why. Which face is the presenter's is videolib/takecheck.py's (face_box).
The measure is videolib/takecheck.py's until 0.2.x (moved here so the pack's own process never imports OpenCV or numpy), unchanged.
"""

import json
import subprocess
import sys


class Unread(Exception):
    """A take that could not be read: why."""


def tail(text: str) -> str:
    lines = [x.strip() for x in (text or "").splitlines() if x.strip()]
    return lines[-1] if lines else ""


def grey(take: str, ffmpeg: str, vf: str, w: int, h: int) -> bytes:
    """The first grey picture (`w` x `h` bytes) the filter `vf` cuts from `take`."""
    try:
        done = subprocess.run([ffmpeg, "-v", "error", "-i", take, "-an", "-vf", vf, "-frames:v", "1", "-f", "rawvideo",
                               "-pix_fmt", "gray", "-"], capture_output=True, timeout=300)
    except subprocess.TimeoutExpired:
        raise Unread("ffmpeg ran too long") from None
    if done.returncode != 0 or len(done.stdout) < w * h:
        raise Unread("ffmpeg could not read it: " + tail(done.stderr.decode("utf-8", "replace"))[:120])
    return done.stdout[:w * h]


def faces(take: str, ffmpeg: str, w: int, h: int, least: int, times: list[float]) -> list[list[list[float]]]:
    """The faces found at each time, the biggest first."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        raise Unread("OpenCV is not installed: no face can be looked for") from None
    if not hasattr(cv2, "CascadeClassifier"):                          # OpenCV 5 dropped it
        raise Unread(f"OpenCV {cv2.__version__} has no CascadeClassifier: no face can be looked for")
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    found = []
    for at in times:
        frame = grey(take, ffmpeg, f"trim=start={at:.2f},scale={w}:{h}", w, h)
        picture = cv2.equalizeHist(np.frombuffer(frame, np.uint8).reshape(h, w))
        seen = cascade.detectMultiScale(picture, scaleFactor=1.1, minNeighbors=6, minSize=(least, least))
        boxes = [[x / w, y / h, wide / w, tall / h] for x, y, wide, tall in seen]
        found.append(sorted(boxes, key=lambda b: b[2] * b[3], reverse=True))
    return found


def main(argv: list[str]) -> int:
    if len(argv) < 7:
        print("usage: face_worker.py TAKE FFMPEG WIDTH HEIGHT LEAST AT [AT ...]", file=sys.stderr)
        return 2
    take, ffmpeg, w, h, least, times = argv[1], argv[2], int(argv[3]), int(argv[4]), int(argv[5]), [float(t) for t in argv[6:]]
    try:
        doc = {"found": faces(take, ffmpeg, w, h, least, times)}
    except Unread as e:
        doc = {"unread": str(e)}
    print(json.dumps(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
