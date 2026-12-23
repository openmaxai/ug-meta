"""The text reader: Pillow and RapidOCR, one picture per call.

    python3 -I reader_worker.py IMAGE CONFIG_JSON      prints [{"box": [x, y, w, h], "text": ...}, ...]

A box is in shares of the picture as it is shown (y from the top). CONFIG_JSON: {"max_side", "min_conf"}. Exit 0 and the list; any
other exit is a failure and the last line of stderr says why.
"""

import contextlib
import json
import sys

FORMATS = ("JPEG", "PNG", "TIFF", "WEBP", "BMP", "GIF")     # named, so that no format that runs another program is opened


def main(path, cfg):
    import numpy as np
    from PIL import Image, ImageOps
    from rapidocr import RapidOCR

    with Image.open(path, formats=FORMATS) as found:
        im = ImageOps.exif_transpose(found)
        if im.has_transparency_data:
            im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im.convert("RGBA"))
        if im.mode.startswith("I"):                           # 16 bits a pixel: converting alone would make it white
            im = im.convert("I").point(lambda v: v * (1 / 256)).convert("L")
        im = im.convert("RGB")
    scale = min(1.0, cfg["max_side"] / max(im.size))
    if scale < 1.0:
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
    with contextlib.redirect_stdout(sys.stderr):              # the engine logs; stdout is the answer's alone
        res = RapidOCR()(np.ascontiguousarray(np.asarray(im)[:, :, ::-1]))      # it reads BGR, as OpenCV does
    out = []
    boxes = getattr(res, "boxes", None)
    for box, text, conf in zip(boxes if boxes is not None else [], getattr(res, "txts", None) or [], getattr(res, "scores", None) or []):
        if float(conf) >= cfg["min_conf"] and str(text).strip():
            xs, ys = [float(q[0]) for q in box], [float(q[1]) for q in box]
            out.append({"box": [min(xs) / im.width, min(ys) / im.height, (max(xs) - min(xs)) / im.width,
                                (max(ys) - min(ys)) / im.height], "text": str(text)})
    sys.stdout.write(json.dumps(out))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1], json.loads(sys.argv[2])))
    except SystemExit:
        raise
    except Exception as e:                                  # one last line on stderr says why, as the caller reads it
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        raise SystemExit(1)
