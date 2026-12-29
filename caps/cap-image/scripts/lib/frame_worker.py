"""One frame of a video as a PNG: `frame_worker.py VIDEO OUT SECOND WIDTH HEIGHT`. The frame is scaled to cover WIDTH x HEIGHT and
cropped in the middle. Runs in the reader's Python (pyproject.toml's dependencies)."""

import sys


def main(video: str, out: str, second: float, width: int, height: int) -> int:
    import cv2
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS)
    frame = None
    for _ in range(round(second * fps) + 1 if fps > 0 else 0):     # read on to it: a seek lands on a key frame
        ok, got = cap.read()
        if not ok:
            frame = None
            break
        frame = got
    if frame is None:
        raise ValueError(f"the video has no frame at {second} s")
    h, w = frame.shape[:2]
    scale = max(width / w, height / h)
    nw, nh = max(width, round(w * scale)), max(height, round(h * scale))
    frame = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LANCZOS4)
    x, y = (nw - width) // 2, (nh - height) // 2
    if not cv2.imwrite(out, frame[y:y + height, x:x + width]):
        raise ValueError("the picture could not be written")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1], sys.argv[2], float(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])))
    except Exception as e:
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        raise SystemExit(1)
