"""The image reader: Pillow, numpy and RapidOCR, one image per call, in its own process.

    python3 -I reader_worker.py IMAGE CONFIG_JSON      prints one JSON document on stdout

CONFIG_JSON holds the measuring numbers and the block-kind patterns (reader.json, chip.patterns.json); nothing else is read.
The document:

    {"size": {"w": 1080, "h": 1350},
     "colours": {"dominant": 3, "largest_share": 0.41},
     "text": {"area_share": 0.07, "blocks": [{"box": [x, y, w, h], "lines": 1, "cell": "r0c1", "kind": "claim",
                                                "chip": {"style": "dark"} | null}, ...]}}

A box is fractions of the picture (y from the top). The words the reader sees name a block's kind and are then dropped: the
document never holds a letter of them, unless CONFIG_JSON says `"words": true` (a picture of our own that is being delivered):
then it also holds `"words"`, the text of each block, and `"unsure"`, how many pieces of text were seen but not read. A line on an opaque chip is never merged with another; other lines that overlap sideways
and stand close are one block.

Exit 0 and the document; any other exit is a failure and the last line of stderr says why.

From ug/shared/image-creatives-skill-pack@6a40c8b7:scripts/_lib/workers/analyze_worker.py
"""

import contextlib
import json
import re
import sys


def _strip(arr, x0, y0, x1, y1):
    """The pixels of arr inside the box, clipped to the picture; None when nothing is left."""
    h, w = arr.shape[:2]
    x0, x1 = max(0, int(round(x0))), min(w, int(round(x1)))
    y0, y1 = max(0, int(round(y0))), min(h, int(round(y1)))
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None
    return arr[y0:y1, x0:x1].reshape(-1, 3)


def chip_of(np, arr, box, cfg):
    """{"style": "dark"|"light"} when the line at `box` (x0, y0, x1, y1 in pixels) sits on an opaque chip, else None.

    A chip is a line whose box is mostly one colour (`chip_bg_share`: the glyphs are the rest) that differs from the pixels well outside
    the box (a flat ground the words stand on has the same colour all around: that is a poster, not a chip)."""
    x0, y0, x1, y1 = box
    lh = max(1.0, y1 - y0)
    region = _strip(arr, x0, y0, x1, y1)
    if region is None:
        return None
    bins = (region >> 4).astype(np.int32)
    idx = bins[:, 0] * 256 + bins[:, 1] * 16 + bins[:, 2]
    mode = int(np.bincount(idx).argmax())
    near = region[idx == mode]
    colour = np.median(near, axis=0)
    close = (np.abs(region.astype(np.int32) - colour).max(axis=1) <= cfg["tol"]).mean()
    if close < cfg["bg_share"]:
        return None
    c, d = cfg["ring_gap"] * lh, (cfg["ring_gap"] + 0.6) * lh
    wide = [_strip(arr, x0, y0 - d, x1, y0 - c), _strip(arr, x0, y1 + c, x1, y1 + d),
            _strip(arr, x0 - d, y0, x0 - c, y1), _strip(arr, x1 + c, y0, x1 + d, y1)]
    deltas = [float(np.abs(np.median(s, axis=0) - colour).max()) for s in wide if s is not None]
    if not deltas or max(deltas) < cfg["ring_delta"]:
        return None
    luma = 0.299 * colour[0] + 0.587 * colour[1] + 0.114 * colour[2]
    return {"style": "dark" if luma < 128 else "light"}


def kind_of(text, patterns):
    for kind, rx in patterns:
        if re.search(rx, text, re.I | re.ASCII):
            return kind
    return "claim"


def joined(parts):
    """The lines of one block as one text: a space between them, none between two Chinese or Japanese characters."""
    out = ""
    for part in (p.strip() for p in parts):
        if out and not (out[-1] >= "\u2e80" and part[0] >= "\u2e80"):
            out += " "
        out += part
    return out


def blocks_of(lines, cfg):
    """Group lines (dicts with box x0,y0,x1,y1, chip, text) into blocks: a chip's line is its own block."""
    parent = list(range(len(lines)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(lines):
        for j in range(i + 1, len(lines)):
            b = lines[j]
            if a["chip"] or b["chip"]:
                continue
            ha, hb = a["y1"] - a["y0"], b["y1"] - b["y0"]
            if min(ha, hb) / max(ha, hb) < 0.5:
                continue
            over = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
            if over < 0.3 * min(a["x1"] - a["x0"], b["x1"] - b["x0"]):
                continue
            gap = max(a["y0"], b["y0"]) - min(a["y1"], b["y1"])
            if gap <= cfg["merge_gap"] * max(ha, hb):
                parent[find(i)] = find(j)
    groups = {}
    for i in range(len(lines)):
        groups.setdefault(find(i), []).append(lines[i])
    return list(groups.values())


def main(argv):
    if len(argv) != 3:
        print("usage: analyze_worker.py IMAGE CONFIG_JSON", file=sys.stderr)
        return 2
    path, cfg = argv[1], json.loads(argv[2])
    import numpy as np
    from PIL import Image, ImageOps

    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            ground = Image.new("RGBA", im.size, (255, 255, 255, 255))
            im = Image.alpha_composite(ground, im)
        im = im.convert("RGB")
        w0, h0 = im.size
        scale = min(1.0, cfg["max_side"] / max(w0, h0))
        if scale < 1.0:
            im = im.resize((max(1, round(w0 * scale)), max(1, round(h0 * scale))), Image.LANCZOS)
        arr = np.asarray(im, dtype=np.uint8)
    h, w = arr.shape[:2]

    bins = (arr >> 5).astype(np.int32)
    idx = (bins[:, :, 0] * 64 + bins[:, :, 1] * 8 + bins[:, :, 2]).ravel()
    shares = np.bincount(idx, minlength=512) / idx.size
    colours = {"dominant": int((shares >= cfg["colour_min_share"]).sum()), "largest_share": round(float(shares.max()), 4)}

    from rapidocr import RapidOCR
    with contextlib.redirect_stdout(sys.stderr):                       # the engine logs; stdout is the document's alone
        engine = RapidOCR()
        extra = {"text_score": 0.0} if cfg.get("words") else {}       # our own words: a poor reading is counted, not hidden
        res = engine(np.ascontiguousarray(arr[:, :, ::-1]), **extra)   # RapidOCR reads BGR, as OpenCV does
    unsure, words = 0, []
    lines = []
    boxes = getattr(res, "boxes", None)
    for box, text, conf in zip(boxes if boxes is not None else [], getattr(res, "txts", None) or [], getattr(res, "scores", None) or []):
        if float(conf) < cfg["min_conf"] or not str(text).strip():
            unsure += 1
            continue
        xs, ys = [float(q[0]) for q in box], [float(q[1]) for q in box]
        line = {"x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys), "text": str(text)}
        line["chip"] = chip_of(np, arr, (line["x0"], line["y0"], line["x1"], line["y1"]), cfg)
        lines.append(line)
    mask = np.zeros((h, w), dtype=bool)
    out_blocks = []
    for grp in blocks_of(lines, cfg):
        x0, y0 = min(g["x0"] for g in grp), min(g["y0"] for g in grp)
        x1, y1 = max(g["x1"] for g in grp), max(g["y1"] for g in grp)
        for g in grp:
            mask[max(0, int(g["y0"])):min(h, int(g["y1"]) + 1), max(0, int(g["x0"])):min(w, int(g["x1"]) + 1)] = True
        kind = kind_of(" ".join(g["text"] for g in grp), cfg["patterns"])
        words.append((round(y0 / h / 0.03), x0, joined([g["text"] for g in sorted(grp, key=lambda g: (g["y0"], g["x0"]))])))
        cx, cy = (x0 + x1) / 2 / w, (y0 + y1) / 2 / h
        out_blocks.append({"box": [round(x0 / w, 4), round(y0 / h, 4), round((x1 - x0) / w, 4), round((y1 - y0) / h, 4)],
                           "lines": len(grp), "cell": f"r{min(2, int(cy * 3))}c{min(2, int(cx * 3))}", "kind": kind,
                           "chip": grp[0]["chip"] if len(grp) == 1 else None})
    out_blocks.sort(key=lambda b: (round(b["box"][1] / 0.03), b["box"][0]))
    doc = {"size": {"w": w0, "h": h0}, "colours": colours, "text": {"area_share": round(float(mask.mean()), 4), "blocks": out_blocks}}
    if cfg.get("words"):
        doc["words"], doc["unsure"] = [text for _, _, text in sorted(words)], unsure
    sys.stdout.write(json.dumps(doc))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv))
    except SystemExit:
        raise
    except Exception as e:                                  # one last line on stderr says why, as the caller reads it
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        raise SystemExit(1)
