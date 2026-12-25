"""Measures one still: `still_worker.py IMAGE` prints {size, flat_share, lines, faces, eyes}. Runs in the reader's Python
(pyproject.toml's dependencies). What the numbers mean is the core's (tools.json `still_check`).

From ug/shared/video-creatives-skill-pack@34b95fbe:tools/still_look.py (OCR of the whole picture and of three bands blown up
3x), :tools/still_eyes.py (the eyes) and :vidc/blankness.py (the flat share). No face detector: the old one was macOS only.

A floor of 0 and a blown-up band also make the engine "read" letters in floor tiles, shelves and leaves, at times with high
confidence. What tells them from writing is that they do not read the same twice, so a line is handed on only when further looks
at its spot read much the same."""

import contextlib
import json
import re
import sys
from collections import Counter
from difflib import SequenceMatcher

BANDS = ((0.0, 0.4), (0.3, 0.7), (0.6, 1.0))       # a caption is smaller than the whole-picture read sees; they overlap
BLOWUP = 3
LOOKS = ((2.4, .10, .07), (2.8, .06, .05), (3.3, .13, .09), (3.8, .08, .06))       # blow-up, margin across, margin down
LOOK_SIDE = 2200                                    # no further look is blown up past this many pixels on its long side
AGREE = 2                                           # this many of LOOKS have to read the line
ALIKE = 0.6                                         # SequenceMatcher's ratio from which two readings are much the same
FLAT_TOL = 24
MIN_FACE_PX = 120


def flat_share(rgb: bytes) -> float:
    """The share of pixels within FLAT_TOL of the dominant colour (the mean of the busiest 16-level cell)."""
    seen = Counter(zip(rgb[0::3], rgb[1::3], rgb[2::3]))
    cells = Counter()
    for c, k in seen.items():
        cells[tuple(v >> 4 for v in c)] += k
    top = max(cells, key=lambda c: (cells[c], c))
    mine = [(c, k) for c, k in seen.items() if tuple(v >> 4 for v in c) == top]
    total = sum(k for _, k in mine)
    mean = [sum(c[i] * k for c, k in mine) / total for i in range(3)]
    return sum(k for c, k in seen.items() if max(abs(c[i] - mean[i]) for i in range(3)) <= FLAT_TOL) / (len(rgb) // 3)


def same_line(a, b) -> bool:
    overlap = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    return abs((a[1] + a[3] / 2) - (b[1] + b[3] / 2)) < 0.02 and overlap > 0.5 * min(a[2], b[2])


def ocr(engine, np, im) -> list:
    res = engine(np.ascontiguousarray(np.asarray(im)[:, :, ::-1]), text_score=0.0)       # RapidOCR reads BGR
    boxes = getattr(res, "boxes", None)
    out = []
    for box, text, conf in zip(boxes if boxes is not None else [], getattr(res, "txts", None) or [],
                               getattr(res, "scores", None) or []):
        xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
        out.append({"text": str(text), "conf": float(conf),
                    "box": [min(xs) / im.width, min(ys) / im.height, (max(xs) - min(xs)) / im.width, (max(ys) - min(ys)) / im.height]})
    return out


def letters(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).lower()


def read_again(engine, np, Image, im, row, look) -> bool:
    """Whether one more look at where `row` was read, cropped and blown up another way, reads much the same there."""
    blow, px, py = look
    bx, by, bw, bh = row["box"]
    left, top = int(max(0, bx - px) * im.width), int(max(0, by - py) * im.height)
    right, bottom = int(min(1, bx + bw + px * .8) * im.width), int(min(1, by + bh + py * .8) * im.height)
    crop = im.crop((left, top, max(right, left + 1), max(bottom, top + 1)))
    blow = min(blow, LOOK_SIDE / max(crop.size))
    big = crop.resize((max(1, int(crop.width * blow)), max(1, int(crop.height * blow))), Image.LANCZOS)
    for x in ocr(engine, np, big):
        cx, cy, cw, ch = x["box"]
        cx, cw = (left + cx * crop.width) / im.width, cw * crop.width / im.width          # back to the whole picture
        cy, ch = (top + cy * crop.height) / im.height, ch * crop.height / im.height
        if (min(bx + bw, cx + cw) - max(bx, cx) > 0.5 * min(bw, cw) and min(by + bh, cy + ch) - max(by, cy) > 0.4 * min(bh, ch)
                and SequenceMatcher(None, letters(row["text"]), letters(x["text"])).ratio() >= ALIKE):
            return True
    return False


def steady(engine, np, Image, im, row) -> bool:
    """AGREE of the further looks read the line; no more looks once that is settled either way."""
    seen = 0
    for i, look in enumerate(LOOKS):
        if seen == AGREE or seen + len(LOOKS) - i < AGREE:
            break
        seen += read_again(engine, np, Image, im, row, look)
    return seen >= AGREE


def lines_of(engine, np, Image, im) -> list:
    out = ocr(engine, np, im)
    w, h = im.size
    for a, b in BANDS:
        top, bottom = round(a * h), round(b * h)
        if bottom - top < 8 or w < 8:
            continue
        band = im.crop((0, top, w, bottom)).resize((w * BLOWUP, (bottom - top) * BLOWUP), Image.LANCZOS)
        for x in ocr(engine, np, band):
            bx, by, bw, bh = x["box"]
            row = {**x, "box": [bx, a + by * (b - a), bw, bh * (b - a)]}
            twin = next((o for o in out if same_line(o["box"], row["box"])), None)
            if twin is None:
                out.append(row)
            elif row["conf"] > twin["conf"]:
                twin.update(text=row["text"], conf=row["conf"])
    # only a line the check would count is looked at again: two letters or more, above noise confidence
    return [x for x in out if len(letters(x["text"])) < 2 or x["conf"] <= 0.1 or steady(engine, np, Image, im, x)]


def open_eyes(path: str):
    """How many open eyes the Haar cascades find in the biggest frontal face; None when there is none to read."""
    try:
        import cv2
        img = cv2.imread(path)
        grey = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
        load = lambda name: cv2.CascadeClassifier(cv2.data.haarcascades + name)          # noqa: E731
        m = max(24, round(0.06 * img.shape[0]))
        found = load("haarcascade_frontalface_default.xml").detectMultiScale(grey, 1.1, 6, minSize=(m, m))
        if not len(found):
            return None
        x, y, w, h = max(found, key=lambda f: f[2] * f[3])
        if w < MIN_FACE_PX:
            return None
        roi, boxes = grey[y:y + int(h * 0.6), x:x + w], []
        for name in ("haarcascade_eye.xml", "haarcascade_eye_tree_eyeglasses.xml"):
            for e in load(name).detectMultiScale(roi, 1.1, 5, minSize=(max(8, w // 8),) * 2):
                if not any(abs(e[0] - b[0]) < w / 4 and abs(e[1] - b[1]) < h / 4 for b in boxes):
                    boxes.append(e)
        return min(2, len(boxes))
    except Exception:                                    # no reading is an honest answer, a wrong one is not
        return None


def main(path: str) -> int:
    import numpy as np
    from PIL import Image, ImageOps
    from rapidocr import RapidOCR
    with Image.open(path) as opened:
        im = ImageOps.exif_transpose(opened).convert("RGB")
    thumb = im.resize((192, max(2, round(192 * im.height / im.width))), Image.NEAREST)
    with contextlib.redirect_stdout(sys.stderr):         # the engine logs; stdout is the document's alone
        lines = lines_of(RapidOCR(), np, Image, im)
    sys.stdout.write(json.dumps({"size": {"w": im.width, "h": im.height}, "flat_share": flat_share(thumb.tobytes()),
                                 "lines": lines, "faces": None, "eyes": open_eyes(path)}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1]))
    except Exception as e:
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        raise SystemExit(1)
