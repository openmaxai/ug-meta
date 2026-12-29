"""The pixel work of `--fit`, `place` and `headline`: `fit_worker.py SOURCE OUT JSON` prints one JSON object and, when it made a picture, writes it to OUT.
Nothing here calls a network and nothing is drawn; the one model ("ground", which tells the subject from what is behind it) runs here.

JSON: {op: "size"} | {op: "mask", mode: "cutout"|"unify_background", ring_share, tolerance, alpha_clear} | {op: "page", page} | {op: "fit", ratio: [w, h], how: "whole"|"crop"|"blur", cut?: [pixels of the part], frame?: [left, top, right, bottom], pad?: [r, g, b]} |
{op: "ground", colour: [r, g, b], model: path} | {op: "alone", model: path or null} |
{op: "place", product: path, box: [left, top, right, bottom]} |
{op: "stand", product: path, foot: [x, y], horizon: y, height: mm, camera: mm, frame?: [left, top, right, bottom]} |
{op: "headline", more: [paths], title, line, ground: [r, g, b], ink: [r, g, b], fonts: folder} |
{op: "overlay", keep: [[left, top, right, bottom] shares, ...], title, line, ground: [r, g, b] (what backs the words), ink: [r, g, b], fonts: folder}.
Printed: {kind: "picture"|"pdf"|"unreadable"} and by op {size: [w, h]} (and {how, used} for "fit", {subject} for "ground" and "alone", {scale} for "place",
{scale, outside} for "stand", {plain, subject} for "mask", {images, error} for "page" (of a PDF, the one bitmap its page paints), {scale, title_px} or {why, what} for "headline", {title_px, words: [l, t, r, b shares], backing} or {why, most?} for "overlay")."""

import json
import math
import sys

FORMATS = ("JPEG", "PNG", "TIFF", "WEBP", "BMP", "GIF")     # named, so that no format that runs another program is opened

SEEN = 2048                                                  # the side of the square the model was trained to look at
LARGEST = 4096                                               # the long side of a photo that is cut out: twice what an ad shows
WIDEST = 2160                                                # a picture on its blur: twice what a phone shows


def opened(path):
    """The picture as it is shown (an EXIF quarter turn applied), fully decoded."""
    from PIL import Image, ImageOps
    with Image.open(path, formats=FORMATS) as im:
        im.load()
        return ImageOps.exif_transpose(im)


def mask(im, cfg, out):
    """Takes the background out: what the edge's colour (or transparency) reaches from the edge. Returns {size, plain, subject}."""
    import cv2
    import numpy as np
    from PIL import Image
    icc = im.info.get("icc_profile") if im.mode in ("RGB", "RGBA") else None     # the colours stay what they were
    rgba = np.array(im.convert("RGBA")) if im.has_transparency_data else None
    rgb = rgba[..., :3] if rgba is not None else np.array(im.convert("RGB"))
    h, w = rgb.shape[:2]
    wide = max(1, round(min(w, h) * cfg["ring_share"]))
    ring = np.ones((h, w), bool)
    ring[wide:h - wide, wide:w - wide] = False
    alpha = np.full((h, w), 255, np.uint8)
    cut = rgba is not None and np.median(rgba[..., 3][ring]) < cfg["alpha_clear"]    # it comes with its background taken out
    if cut:
        near = rgba[..., 3] < cfg["alpha_clear"]
        alpha = rgba[..., 3]
    else:
        if rgba is not None:                                  # see-through parts are laid on white first
            share = rgba[..., 3:].astype(np.float32) / 255
            rgb = (rgb * share + 255 * (1 - share)).round().astype(np.uint8)
        colour = np.median(rgb[ring], axis=0)
        near = np.abs(rgb.astype(np.int16) - colour).max(axis=2) <= cfg["tolerance"]
    plain = float(near[ring].mean())
    _, labels = cv2.connectedComponents(near.astype(np.uint8), connectivity=4)
    edge = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    subject = ~np.isin(labels, edge[edge > 0])
    if cfg["mode"] == "cutout":
        made = Image.fromarray(np.dstack([rgb, np.where(subject, alpha, 0).astype(np.uint8)]))
    else:
        share = np.where(subject, alpha, 0).astype(np.float32)[..., None] / 255
        made = Image.fromarray((rgb * share + 255 * (1 - share)).round().astype(np.uint8))
    made.save(out, "PNG", **({"icc_profile": icc} if icc else {}))
    return {"size": [w, h], "plain": plain, "subject": float(subject.mean())}


def frame_of(w, h, ratio):
    """The smallest frame of that ratio the whole w x h picture lies in."""
    a, b = ratio
    return (w, round(w * b / a)) if w * b > h * a else (round(h * a / b), h)


def shape(w, h, ratio, keep):
    """What a w x h picture can become in another ratio: ("whole", None), ("crop", box) holding `keep`, or ("blur", None) where no
    cut holds it."""
    a, b = ratio
    if abs(w * b / (h * a) - 1) <= 0.02:
        return "whole", None
    wide = w * b > h * a
    cw, ch = (round(h * a / b), h) if wide else (w, round(w * b / a))
    left, top, right, bottom = keep[0] * w, keep[1] * h, keep[2] * w, keep[3] * h
    if right - left <= cw and bottom - top <= ch:
        x, y = round(min(max((left + right - cw) / 2, 0), w - cw)), round(min(max((top + bottom - ch) / 2, 0), h - ch))
        return "crop", (x, y, x + cw, y + ch)
    return "blur", None


def part_of(width, height, frame):
    """The pixels of the part `frame` (shares) names: (left, top, right, bottom)."""
    left, top, right, bottom = frame
    return math.ceil(left * width), math.ceil(top * height), math.floor(right * width), math.floor(bottom * height)


def within(box, frame):
    """A box of the picture as a box of the part `frame` names, both in shares."""
    left, top, right, bottom = frame
    w, h = right - left, bottom - top
    return [(box[0] - left) / w, (box[1] - top) / h, (box[2] - left) / w, (box[3] - top) / h]


def plain(im):
    """(the picture in RGB as it looks, its colour profile)"""
    from PIL import Image
    if im.has_transparency_data:                              # see-through parts are laid on white
        im = im.convert("RGBA")
        white = Image.new("RGBA", im.size, "white")
        white.alpha_composite(im)
        white.info, im = im.info, white
    icc = im.info.get("icc_profile") if im.mode in ("RGB", "RGBA") else None
    if im.mode.startswith("I"):                               # 16 bits a pixel: converting alone would make it white
        im = im.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    return im.convert("RGB"), icc


def smaller(im):
    """No larger than an ad has any use for."""
    from PIL import Image
    im.thumbnail((LARGEST, LARGEST), Image.LANCZOS)
    return im


def own(rgb, alpha):
    """The subject's own colours (alpha: its share of each pixel). Where it is all of a pixel, the pixel stays what it was. A pixel at
    the edge is part wall, and the old wall would show as a rim: there the colours of the subject and of the wall are estimated from what
    lies round it, first widely, then close by (blur-fusion foreground estimation, Forte 2021; the model's authors use it the same way)."""
    import cv2
    import numpy as np
    share = alpha[..., None]
    front = behind = rgb
    for reach in (90, 6):
        near = cv2.blur(alpha, (reach, reach))[..., None]
        mean = cv2.blur(front * share, (reach, reach)) / (near + 1e-5)
        behind = cv2.blur(behind * (1 - share), (reach, reach)) / (1 - near + 1e-5)
        front = np.clip(mean + share * (rgb - share * mean - (1 - share) * behind), 0, 255)
    return np.where(share == 1, rgb, front)


def laid(rgb, alpha, colour):
    """The subject on one colour."""
    import numpy as np
    share = alpha[..., None]
    return own(rgb, alpha) * share + np.array(colour, np.float32) * (1 - share)


class Short(Exception):
    """Less free memory than the model needs: nothing was loaded."""


def free_memory():
    """Bytes this process may still take: the host's free memory, or the container's limit if that is lower. None where it cannot be told."""
    import re
    import subprocess
    found = []
    try:
        with open("/proc/meminfo") as f:
            found.append(int(re.search(r"MemAvailable:\s+(\d+) kB", f.read()).group(1)) * 1024)
    except (OSError, AttributeError, ValueError):
        pass
    for limit, used in (("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory.current"),
                        ("/sys/fs/cgroup/memory/memory.limit_in_bytes", "/sys/fs/cgroup/memory/memory.usage_in_bytes")):
        try:
            with open(limit) as f, open(used) as g:
                found.append(int(f.read()) - int(g.read()))
        except (OSError, ValueError):
            pass                                              # no limit ("max") or no such file
    if sys.platform == "darwin":
        try:
            text = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=10).stdout
            size = int(re.search(r"page size of (\d+) bytes", text).group(1))
            pages = sum(int(m.group(1)) for k in ("free", "inactive", "speculative", "purgeable")
                        if (m := re.search(rf"Pages {k}:\s+(\d+)", text)))
            found.append(pages * size)
        except (OSError, AttributeError, ValueError, subprocess.SubprocessError):
            pass
    return min(found) if found else None


def enough(cfg):
    """Before the model is loaded: refuses with Short when the host has less free memory than it needs, so that the system does not end
    the work half way. Where the free memory cannot be told, it goes on."""
    have = free_memory()
    if have is not None and have < cfg.get("need", 0):
        raise Short(have)


def told(rgb, path):
    """How much of each pixel is the subject, as the model says."""
    import cv2
    import numpy as np
    import onnxruntime as ort
    h, w = rgb.shape[:2]
    options = ort.SessionOptions()
    options.enable_cpu_mem_arena = False                      # less memory at once, for a small host
    options.log_severity_level = 3
    model = ort.InferenceSession(path, options, providers=["CPUExecutionProvider"])
    seen = cv2.resize(rgb, (SEEN, SEEN), interpolation=cv2.INTER_AREA if min(w, h) > SEEN else cv2.INTER_LINEAR) / 255
    seen = ((seen - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)).astype(np.float32).transpose(2, 0, 1)[None]
    raw = model.run(None, {model.get_inputs()[0].name: seen})[-1].reshape(SEEN, SEEN).astype(np.float32)
    alpha = cv2.resize(1 / (1 + np.exp(-raw)), (w, h), interpolation=cv2.INTER_LINEAR)
    return np.clip((alpha - 0.02) / 0.96, 0, 1)


def ground(im, cfg, out):
    """One colour behind the subject, as a PNG: {size, subject}."""
    import numpy as np
    from PIL import Image
    im, icc = plain(im)
    enough(cfg)
    im = smaller(im)
    rgb = np.asarray(im, np.float32)
    alpha = told(rgb, cfg["model"])
    made = laid(rgb, alpha, cfg["colour"])
    Image.fromarray(made.round().clip(0, 255).astype(np.uint8)).save(out, "PNG", **({"icc_profile": icc} if icc else {}))
    return {"size": [im.width, im.height], "subject": float(alpha.mean())}


SOLID = 10, 0.99                                            # a side is of one colour when this much (a share) of its strip lies within this of the median


def plain_sides(front, w, h):
    """[(box, colour)] of the sides of a w x h frame, round `front` laid in its middle, whose edge of `front` is all one colour: a title bar
    on top, a white floor under. The frame is only ever wider than `front` on two opposite sides."""
    import numpy as np
    pixels = np.asarray(front, np.int16)
    x0, y0 = (w - front.width) // 2, (h - front.height) // 2
    thick = max(1, round(min(front.size) * 0.01))
    cells = [((0, 0, w, y0), pixels[:thick].reshape(-1, 3)), ((0, y0 + front.height, w, h), pixels[-thick:].reshape(-1, 3)),
             ((0, 0, x0, h), pixels[:, :thick].reshape(-1, 3)), ((x0 + front.width, 0, w, h), pixels[:, -thick:].reshape(-1, 3))]
    found = []
    for box, strip in cells:
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        colour = np.median(strip, axis=0)
        if (np.abs(strip - colour).max(axis=1) <= SOLID[0]).mean() >= SOLID[1]:
            found.append((box, tuple(int(v) for v in colour)))
    return found


def fit(im, cfg, out):
    """The picture, or the part of it in `frame`, made as `how` says (the verb has chosen; nothing is chosen here), as a JPEG:
    {size, how, used}. With `pad` a frame wider or taller than the picture is filled with that colour, not with a blur."""
    from PIL import Image, ImageFilter
    im, icc = plain(im)
    if cfg.get("frame"):                                      # first, so that nothing outside it can come back, in a blur either
        part = part_of(im.width, im.height, cfg["frame"])
        if part[0] >= part[2] or part[1] >= part[3]:
            return {"used": [max(0, part[2] - part[0]), max(0, part[3] - part[1])]}
        im = im.crop(part)
    used = [im.width, im.height]
    how = cfg["how"]
    if how == "crop":
        im = im.crop(tuple(cfg["cut"]))
    elif how == "blur":
        to = frame_of(im.width, im.height, cfg["ratio"])
        if to[0] > WIDEST:                                    # a long strip would need a frame of hundreds of megapixels
            im = im.resize([max(1, round(x * WIDEST / to[0])) for x in im.size])
            to = WIDEST, round(WIDEST * cfg["ratio"][1] / cfg["ratio"][0])
        (w, h), front = to, im
        if cfg.get("pad"):
            how, im = "ground", Image.new("RGB", (w, h), tuple(cfg["pad"]))
    if how == "blur":
        s = max(w / im.width, h / im.height)
        back = im.resize((max(w, round(im.width * s)), max(h, round(im.height * s))))
        x, y = (back.width - w) // 2, (back.height - h) // 2
        im = back.crop((x, y, x + w, y + h)).filter(ImageFilter.GaussianBlur(w / 25)).point(lambda v: int(v * 0.8))
        for box, colour in plain_sides(front, w, h):          # a side of one colour goes on in that colour: a blur would show a seam and a ghost of its words
            im.paste(colour, box)
    if how in ("blur", "ground"):
        im.paste(front, ((w - front.width) // 2, (h - front.height) // 2))
    im.save(out, "JPEG", quality=95, **({"icc_profile": icc} if icc else {}))
    return {"size": [im.width, im.height], "how": how, "used": used}


def alone(im, cfg, out):
    """The subject on nothing, as a PNG: {size, subject}. A picture that comes see-through round its subject is taken as it is; of any
    other the model says what the subject is, and without the model nothing is made and `subject` is None."""
    import numpy as np
    from PIL import Image
    icc = im.info.get("icc_profile") if im.mode in ("RGB", "RGBA") else None
    if im.has_transparency_data:
        made = np.asarray(im.convert("RGBA"))
        if (made[..., 3] < 8).mean() > 0.02:
            Image.fromarray(made).save(out, "PNG", **({"icc_profile": icc} if icc else {}))
            return {"size": [im.width, im.height], "subject": float((made[..., 3] / 255 * (made[..., 3] > 8)).mean())}
    if cfg["model"] is None:
        return {"size": [im.width, im.height], "subject": None}
    im, icc = plain(im)
    enough(cfg)
    im = smaller(im)
    rgb = np.asarray(im, np.float32)
    alpha = told(rgb, cfg["model"])
    made = np.dstack([own(rgb, alpha), alpha * 255]).round().clip(0, 255).astype(np.uint8)
    Image.fromarray(made).save(out, "PNG", **({"icc_profile": icc} if icc else {}))
    return {"size": [im.width, im.height], "subject": float(alpha.mean())}


def product_of(path):
    """(colours, its share of each pixel) of a cut-out, nothing empty round it."""
    import numpy as np
    cut = np.asarray(opened(path).convert("RGBA"), np.float32)
    ys, xs = np.where(cut[..., 3] > 8)
    cut = cut[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return cut[..., :3], cut[..., 3:] / 255


def resized(cut, share, size):
    """Colours weighted by their share, and the share: weighted first, so nothing behind it bleeds in."""
    import cv2
    import numpy as np
    way = cv2.INTER_AREA if size[0] < cut.shape[1] else cv2.INTER_LINEAR
    return cv2.resize(np.dstack([cut * share, share]), size, interpolation=way)


def place(im, cfg, out):
    """A cut-out product laid into a box of the picture, whole and in its own shape, with a faint shadow: {size, scale}."""
    import cv2
    import numpy as np
    from PIL import Image
    im, icc = plain(im)
    plate = np.asarray(im, np.float32)
    H, W = plate.shape[:2]
    cut, share = product_of(cfg["product"])
    left, top, right, bottom = cfg["box"][0] * W, cfg["box"][1] * H, cfg["box"][2] * W, cfg["box"][3] * H
    scale = min((right - left) / cut.shape[1], (bottom - top) / cut.shape[0])
    size = max(1, round(cut.shape[1] * scale)), max(1, round(cut.shape[0] * scale))
    small = resized(cut, share, size)
    x, y = min(max(0, round((left + right - size[0]) / 2)), W - 1), min(max(0, round((top + bottom - size[1]) / 2)), H - 1)
    small = small[:H - y, :W - x]
    over = np.zeros((H, W, 4), np.float32)
    over[y:y + small.shape[0], x:x + small.shape[1]] = small
    soft = cv2.GaussianBlur(over[..., 3], (0, 0), W / 55)
    down = max(1, round(W / 180))
    shadow = np.zeros_like(soft)
    shadow[down:] = soft[:-down]
    made = plate * (1 - 0.28 * shadow[..., None]) * (1 - over[..., 3:]) + over[..., :3]
    Image.fromarray(made.round().clip(0, 255).astype(np.uint8)).save(out, "PNG", **({"icc_profile": icc} if icc else {}))
    return {"size": [W, H], "scale": round(scale, 3)}


def stand(im, cfg, out):
    """A cut-out product standing on the floor of the picture, as big as it is there: {size, scale, outside}. A thing on the floor is
    as many camera heights tall as it reaches from its foot to the horizon. It gets the dark line under it, a soft shadow and a faint
    mirror image; its own pixels are only scaled. With `frame` only that part of the picture is kept. One that does not fit in what is
    kept is not made: `outside`."""
    import cv2
    import numpy as np
    from PIL import Image
    im, icc = plain(im)
    made = np.asarray(im, np.float32)
    H, W = made.shape[:2]
    cut, share = product_of(cfg["product"])
    floor = round(cfg["foot"][1] * H)
    h = max(1, round((cfg["foot"][1] - cfg["horizon"]) * H * cfg["height"] / cfg["camera"]))
    w = max(1, round(cut.shape[1] * h / cut.shape[0]))
    x, y, scale = round(cfg["foot"][0] * W - w / 2), floor - h, round(h / cut.shape[0], 3)
    left, top, right, bottom = part_of(W, H, cfg["frame"]) if cfg.get("frame") else (0, 0, W, H)
    if x < left or y < top or x + w > right or floor > bottom:
        return {"size": [W, H], "scale": scale, "outside": True}
    small = resized(cut, share, (w, h))

    def layer(piece, top):
        """That piece at the product's place across and `top`, on an empty picture."""
        whole = np.zeros((H, W, piece.shape[2]), np.float32)
        piece = piece[:H - top]
        whole[top:top + piece.shape[0], x:x + w] = piece
        return whole

    def soft(a, by):
        return cv2.GaussianBlur(a, (0, 0), max(by, 0.3))

    fade = np.clip(1 - np.arange(h, dtype=np.float32) / (h * 0.45), 0, 1)[:, None, None]
    mirror = soft(layer(small[::-1] * 0.16 * fade, floor - round(h * 0.035)), h / 90)
    made = made * (1 - mirror[..., 3:]) + mirror[..., :3]
    round_it = np.zeros((H, W), np.float32)
    middle = (round((x + w * 0.55) * 16), round((floor - w * 0.075) * 16))
    cv2.ellipse(round_it, middle, (round(w * 0.57 * 16), round(w * 0.125 * 16)), 0, 0, 360, 0.49, -1, cv2.LINE_AA, 4)
    foot = (small[round(h * 0.86):, :, 3:] > 0.24).astype(np.float32)
    under = soft(layer(foot, min(H - 1, floor - foot.shape[0] + max(3, round(h * 0.012)))), max(2, h * 0.008)).reshape(H, W) * 0.7
    dark = np.maximum(soft(round_it, w * 0.05), under)[..., None]
    made = made * (1 - dark) + np.array((18, 17, 16), np.float32) * dark
    over = layer(small, y)
    made = made * (1 - over[..., 3:]) + over[..., :3]
    made = made[top:bottom, left:right].round().clip(0, 255).astype(np.uint8)
    Image.fromarray(made).save(out, "PNG", **({"icc_profile": icc} if icc else {}))
    return {"size": [right - left, bottom - top], "scale": scale, "outside": False}


def lines_of(text, font, width):
    """The text in as few lines as hold it, as even as they can be; None when a word is wider than a line. A line ends at a plain space;
    a word is broken, at a soft hyphen it carries, only when no line holds it whole."""
    def put(wide):
        lines, line = [], ""
        for word in text.split(" "):
            whole = word.replace("\u00ad", "")
            if line and font.getlength(f"{line} {whole}") <= wide:
                line = f"{line} {whole}"
                continue
            if line:
                lines.append(line)
            parts = [p for p in word.split("\u00ad") if p]
            while font.getlength("".join(parts)) > wide:
                n = next((n for n in range(len(parts) - 1, 0, -1) if font.getlength("".join(parts[:n]) + "-") <= wide), None)
                if n is None:
                    return None
                lines.append("".join(parts[:n]) + "-")
                parts = parts[n:]
            line = "".join(parts)
        return lines + [line]

    def broken(lines):
        return sum(x.endswith("-") for x in lines)

    best, low, high = put(width), 0, width
    while best is not None and high - low > 4:
        mid = (low + high) / 2
        got = put(mid)
        if got is not None and len(got) == len(best) and broken(got) <= broken(best):
            best, high = got, mid
        else:
            low = mid
    return best


def faces(folder):
    from pathlib import Path
    return {n: str(Path(folder) / f"inter-{n}.woff") for n in (400, 700)}


def letters_missing(cfg, face):
    """{why, what} when the font has no glyph for a letter of the words, else None."""
    from PIL import ImageFont
    for n, text in ((700, cfg["title"]), (400, cfg["line"])):
        probe = ImageFont.truetype(face[n], 40)
        none = bytes(probe.getmask("\uffff"))
        lost = sorted({c for c in text if c not in " \u00a0\u00ad" and bytes(probe.getmask(c)) == none})
        if lost:
            return {"why": "letters_missing", "what": "".join(lost)}
    return None


def headline(im, cfg, out):
    """A 1080 x 1350 picture: a title and a line on one colour, under them one picture or four: {size, scale, title_px}. `scale` is how
    much the pictures were enlarged at most. {why, what} when a letter is not in the font, or the words do not fit."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    W, H, TOP, SIDE, GAP, BREAK = 1080, 1350, 470, 64, 26, 8
    face = faces(cfg["fonts"])
    if lost := letters_missing(cfg, face):
        return lost
    for px in range(68, 45, -2):
        big, small = ImageFont.truetype(face[700], px), ImageFont.truetype(face[400], px // 2)
        title = lines_of(cfg["title"], big, W - 2 * SIDE)
        line = lines_of(cfg["line"], small, W - 2 * SIDE) if cfg["line"] else []
        if title is None or line is None:
            continue
        tall = round(px * 1.1) * len(title) + (GAP + round(px // 2 * 1.3) * len(line) if line else 0)
        if tall <= TOP - 2 * SIDE:
            break
    else:
        return {"why": "words_too_long", "what": cfg["title"]}
    made = Image.new("RGB", (W, H), tuple(cfg["ground"]))
    draw, y = ImageDraw.Draw(made), (TOP - tall) // 2
    for text in title:
        draw.text((SIDE, y + px * 0.95), text, font=big, fill=tuple(cfg["ink"]), anchor="ls")
        y += round(px * 1.1)
    y += GAP
    quiet = tuple(round(a * 0.8 + b * 0.2) for a, b in zip(cfg["ink"], cfg["ground"]))
    for text in line:
        draw.text((SIDE, y + px // 2), text, font=small, fill=quiet, anchor="ls")
        y += round(px // 2 * 1.3)
    shown = [plain(im)[0]] + [plain(opened(p))[0] for p in cfg["more"]]
    across = 1 if len(shown) == 1 else 2
    w, h = (W - BREAK * (across - 1)) // across, (H - TOP - BREAK * (across - 1)) // across
    for n, one in enumerate(shown):
        made.paste(ImageOps.fit(one, (w, h), Image.LANCZOS), (n % across * (w + BREAK), TOP + n // across * (h + BREAK)))
    made.save(out, "PNG")
    return {"size": [W, H], "scale": round(max(max(w / o.width, h / o.height) for o in shown), 3), "title_px": px}


SIDE_SHARE, GAP_SHARE = 0.06, 0.02                           # of the picture's width: the margin to its edge, and the air round a keep box
TITLE_SHARES = 0.075, 0.042                                  # of its width: the largest and the smallest title the words may be set in
LEGIBLE, ILLEGIBLE = 3.0, 0.05                               # a contrast of 3 is enough for large words; more than 5 % of them under it wants a backing
WIDE = 0.6                                                   # of the picture's inner width: a room this wide is a band, not a column
BACKING = 0.45, 0.6, 0.75, 0.9                               # how strong it is made, the weakest that reads first


def brightness(rgb):
    """The relative luminance (WCAG) of each pixel of an array of colours."""
    import numpy as np
    c = rgb / 255
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return c @ np.array([0.2126, 0.7152, 0.0722], np.float32)


def contrast(a, b):
    import numpy as np
    return (np.maximum(a, b) + 0.05) / (np.minimum(a, b) + 0.05)


def free_rooms(width, height, keeps, side, gap):
    """The rectangles (left, top, right, bottom, in pixels) that lie inside the picture's margin and touch no keep box nor the air round
    it, each as large as it can be among those the keep boxes' edges bound."""
    inflated = [(max(0, k[0] - gap), max(0, k[1] - gap), min(width, k[2] + gap), min(height, k[3] + gap)) for k in keeps]
    xs = sorted({side, width - side, *(min(max(v, side), width - side) for k in inflated for v in (k[0], k[2]))})
    ys = sorted({side, height - side, *(min(max(v, side), height - side) for k in inflated for v in (k[1], k[3]))})
    found = []
    for i, x1 in enumerate(xs):
        for x2 in xs[i + 1:]:
            for j, y1 in enumerate(ys):
                for y2 in ys[j + 1:]:
                    if not any(k[0] < x2 and k[2] > x1 and k[1] < y2 and k[3] > y1 for k in inflated):
                        found.append((x1, y1, x2, y2))
    return [r for r in found if not any(o != r and o[0] <= r[0] and o[1] <= r[1] and o[2] >= r[2] and o[3] >= r[3] for o in found)]


def set_words(cfg, face, wide, high, px):
    """The words set at title size `px` in a room `wide` x `high`: (title lines, line lines, block height, the widest line), or None."""
    from PIL import ImageFont
    big, small = ImageFont.truetype(face[700], px), ImageFont.truetype(face[400], px // 2)
    title = lines_of(cfg["title"], big, wide)
    line = lines_of(cfg["line"], small, wide) if cfg["line"] else []
    if title is None or line is None:
        return None
    tall = round(px * 1.1) * len(title) + (round(px * 0.3) + round(px // 2 * 1.3) * len(line) if line else 0)
    if tall > high:
        return None
    most = max([big.getlength(t) for t in title] + [small.getlength(t) for t in line])
    return title, line, tall, most


def readability(rgb, box, ink):
    """The share of the pixels in `box` (left, top, right, bottom) on which the ink is under LEGIBLE contrast."""
    import numpy as np
    left, top, right, bottom = box
    behind = brightness(rgb[top:bottom, left:right].astype(np.float32))
    return float((contrast(behind, float(brightness(np.array(ink, np.float32)))) < LEGIBLE).mean())


def backing_mask(shape, area, block, edge, px, edges):
    """How much of the backing each pixel gets, 0 to 1: a fade from the picture's top or bottom edge that holds the block (`edge`),
    or a soft panel round it. Nothing outside `area` gets any; `edges` says which sides of the area (left, top, right, bottom) are a
    keep box's air, not the picture's own edge: the panel is feathered out before it gets there."""
    import numpy as np
    from cv2 import GaussianBlur
    height, width = shape
    left, top, right, bottom = area
    mask = np.zeros((height, width), np.float32)
    x1, y1, x2, y2 = block

    def eased(n, down):
        t = np.linspace(0, 1, n, endpoint=False, dtype=np.float32)
        t = t * t * (3 - 2 * t)
        return (1 - t if down else t)[:, None]

    if edge == "top":
        solid = min(bottom, y2 + round(px * 0.15))
        end = min(bottom, solid + round(px * 2.5))
        mask[top:solid, left:right] = 1
        if end > solid:
            mask[solid:end, left:right] = eased(end - solid, True)
    elif edge == "bottom":
        solid = max(top, y1 - round(px * 0.15))
        end = max(top, solid - round(px * 2.5))
        mask[solid:bottom, left:right] = 1
        if solid > end:
            mask[end:solid, left:right] = eased(solid - end, False)
    else:
        sigma, pad = px * 0.2, round(px * 0.4)
        reach = round(sigma * 2.5)
        inner = [left + reach * edges[0], top + reach * edges[1], right - reach * edges[2], bottom - reach * edges[3]]
        mask[max(inner[1], y1 - pad):min(inner[3], y2 + pad), max(inner[0], x1 - pad):min(inner[2], x2 + pad)] = 1
        mask = GaussianBlur(mask, (0, 0), sigma)
        clear = np.ones_like(mask, bool)
        clear[top:bottom, left:right] = False
        mask[clear] = 0
    return mask


def overlay(im, cfg, out):
    """The words laid straight on the picture, in a room no keep box reaches: {size, title_px, words, backing}. `words` is the box the
    words fill (shares), `backing` none, gradient or panel: only where the words would not read is the photo darkened (or lightened) under
    them, and never inside a keep box. {why: "words_too_long"} when a word is wider than the picture; {why: "no_room_for_words", most} when
    no room is left, `most` the height (a share) of the largest box that would leave room wherever it stood."""
    import numpy as np
    from PIL import Image, ImageDraw
    face = faces(cfg["fonts"])
    if lost := letters_missing(cfg, face):
        return lost
    rgb, icc = plain(im)
    width, height = rgb.size
    side, gap = round(width * SIDE_SHARE), round(width * GAP_SHARE)
    keeps = [(int(k[0] * width), int(k[1] * height), -int(-k[2] * width // 1), -int(-k[3] * height // 1)) for k in cfg["keep"]]
    sizes = range(round(width * TITLE_SHARES[0]) // 2 * 2, round(width * TITLE_SHARES[1]) // 2 * 2 - 1, -2)
    least = sizes[-1]
    whole = set_words(cfg, face, width - 2 * side, height - 2 * side, least)
    if whole is None:
        return {"why": "words_too_long"}
    fits = []
    for room in free_rooms(width, height, keeps, side, gap):
        for px in sizes:
            if put := set_words(cfg, face, room[2] - room[0], room[3] - room[1], px):
                fits.append((px, room, put))
                break
    if not fits:
        band = whole[2] + side + gap + 1                    # a band of the full width above or below the box: one of the two is there
        return {"why": "no_room_for_words", "most": max(0, int((1 - 2 * band / height) * 1000) / 1000)}
    base = np.asarray(rgb, np.float32)
    wide = [f for f in fits if f[1][2] - f[1][0] >= WIDE * (width - 2 * side)]       # a band across the picture first; a column beside a box if none holds the words
    fits = wide or fits
    best = max(f[0] for f in fits)
    ink = tuple(cfg["ink"])
    chosen = None
    for px, room, (title, line, tall, most) in sorted((f for f in fits if f[0] == best), key=lambda f: (f[1][1], f[1][0])):
        x1 = room[0]
        y1 = room[1] if room[1] == side else room[3] - tall if room[3] == height - side else (room[1] + room[3] - tall) // 2
        block = (x1, y1, min(width, x1 + round(most)), y1 + tall)
        bad = readability(base, block, ink)
        if chosen is None or bad < chosen[0] - 0.01:
            chosen = bad, px, room, title, line, block
    bad, px, room, title, line, block = chosen
    made, backing = base, "none"
    if bad > ILLEGIBLE:
        area = (0 if room[0] == side else room[0], 0 if room[1] == side else room[1], width if room[2] == width - side else room[2],
                height if room[3] == height - side else room[3])
        across = room[0] == side and room[2] == width - side
        edge = "top" if across and room[1] == side and block[1] - side < height / 4 else \
            "bottom" if across and room[3] == height - side and block[3] > height * 3 / 4 else None
        backing = "panel" if edge is None else "gradient"
        air = (room[0] != side, room[1] != side, room[2] != width - side, room[3] != height - side)
        mask = backing_mask((height, width), area, block, edge, px, air)[..., None]
        colour = np.array(cfg["ground"], np.float32)
        for strength in BACKING:
            made = base * (1 - mask * strength) + colour * mask * strength
            if readability(made, block, ink) <= ILLEGIBLE:
                break
    picture = Image.fromarray(made.round().clip(0, 255).astype(np.uint8))
    from PIL import ImageFont
    draw, y = ImageDraw.Draw(picture), block[1]
    big, small = ImageFont.truetype(face[700], px), ImageFont.truetype(face[400], px // 2)
    for text in title:
        draw.text((block[0], y + px * 0.95), text, font=big, fill=ink, anchor="ls")
        y += round(px * 1.1)
    y += round(px * 0.3)
    for text in line:
        draw.text((block[0], y + px // 2), text, font=small, fill=ink, anchor="ls")
        y += round(px // 2 * 1.3)
    picture.save(out, "PNG", **({"icc_profile": icc} if icc else {}))
    return {"size": [width, height], "title_px": px, "backing": backing,
            "words": [round(block[0] / width, 4), round(block[1] / height, 4), round(block[2] / width, 4), round(block[3] / height, 4)]}


def painted(pdf, stream, resources, found, seen):
    """The bitmaps a content stream paints, forms included: {object number: image object}, an inline one under its own key.
    A one-bit stencil is paint, not a bitmap."""
    from pypdf.generic import ContentStream
    for operands, op in ContentStream(stream, pdf).operations:
        if op == b"INLINE IMAGE":
            found[("inline", len(found))] = None
        if op != b"Do":
            continue
        xobject = resources["/XObject"][operands[0]]
        number = xobject.indirect_reference.idnum
        if xobject.get("/Subtype") == "/Image":
            if not xobject.get("/ImageMask"):
                found[number] = xobject
        elif xobject.get("/Subtype") == "/Form" and number not in seen:
            inner = xobject.get("/Resources")
            painted(pdf, xobject, inner.get_object() if inner is not None else resources, found, seen | {number})


def page(path, number, out):
    """The one bitmap page `number` paints, written to OUT; {images, error} says why there is none to give."""
    from pypdf import PdfReader
    pdf = PdfReader(path)
    if pdf.is_encrypted and not pdf.decrypt(""):
        return {"error": "encrypted"}
    if number > len(pdf.pages):
        return {"error": "page_missing", "pages": len(pdf.pages)}
    sheet = pdf.pages[number - 1]
    found = {}
    stream = sheet.get_contents()
    if stream is not None:
        resources = sheet.get("/Resources")
        painted(pdf, stream, resources.get_object() if resources is not None else {}, found, frozenset())
    if len(found) != 1:
        return {"images": len(found)}
    [xobject] = found.values()
    if xobject is None:
        return {"images": 1, "error": "inline_image"}
    im = xobject.decode_as_image()
    if im.mode not in ("RGB", "RGBA", "L", "LA", "1"):
        im = im.convert("RGBA" if im.has_transparency_data else "RGB")
    im.save(out, "PNG")
    return {"images": 1, "size": [im.width, im.height]}


WORK = {"mask": mask, "alone": alone, "fit": fit, "ground": ground, "headline": headline, "overlay": overlay, "place": place, "stand": stand}


def main(source, out, cfg):
    with open(source, "rb") as f:
        pdf = f.read(5) == b"%PDF-"
    kind, got, op = "pdf" if pdf else "picture", {}, cfg["op"]
    try:
        if pdf:
            got = page(source, cfg["page"], out) if op == "page" else {}
        elif op != "page":
            im = opened(source)
            got = {"size": [im.width, im.height]} if op == "size" else WORK[op](im, cfg, out)
    except Short as e:                           # this host's trouble, said before anything was loaded
        kind, got = "picture", {"short": int(e.args[0])}
    except (ImportError, MemoryError):           # this host's trouble, not the picture's
        raise
    except Exception as e:                       # a file from outside: whatever is wrong with it, it does not read
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        kind, got = "unreadable", {}
    sys.stdout.write(json.dumps({"kind": kind, **got}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], sys.argv[2], json.loads(sys.argv[3])))
