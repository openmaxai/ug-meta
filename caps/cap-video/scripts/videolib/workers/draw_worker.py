"""The words of a video, drawn to transparent pictures with Pillow: subtitles turned over page by page, the legal bar, the AI mark, the
large words (`callouts`) and the action button (`cta`). Run by the readers' Python (videolib/readers.py), one call per video:

    python -I draw_worker.py < JOB      JOB is one JSON document on stdin; stdout gets one JSON document back:
        {"job": "draw", "item": ROW, "size": [W, H], "work": DIR, "stem": NAME, "room": ROOM, ...}
            -> {"scenes": {"<scene index>": [[PNG, from, to], ...]}, "tops": [Y, ...], "extras": [[PNG, from, to], ...]}
               ("tops": how far down the frame is free on each page of a subtitle or legal bar, what render.band keeps clear)
        {"job": "tops", "item": ROW, "size": [W, H], "room": ROOM, ...}                     -> {"tops": [Y, ...]}
               (or "extras_refused" in the place of "extras": the large words or the button have no room)
        {"job": "pages", "text": TEXT, "seconds": S, "size": [W, H], "room": ROOM, ...}      -> {"pages": [[TEXT, from, to], ...]}
        {"job": "extras", "item": ROW, "size": [W, H], "work": DIR, "stem": NAME, "room": ROOM, ...} -> {"extras": [[PNG, from, to], ...]}
    Every job also carries "font" (the font file, or null), "limits" (the method numbers it reads) and "install" (how to install
    Pillow). A named refusal is {"refused": {"code", "error", "next", "params"}}, exit 0; any other exit is a failure and stderr says why.

It imports nothing of the pack (the readers' Python has none of it on its path) and reads no environment: everything comes in the job.
The drawing is videolib/render.py's until 0.2.x (moved here so the pack's own process never imports Pillow), unchanged.
"""

import json
import re
import sys
from pathlib import Path

SIZES = {"9x16": (1080, 1920), "4x5": (1080, 1350), "1x1": (1080, 1080), "16x9": (1920, 1080)}   # render.SIZES
AI_MARK = "AI生成"                      # an item's own `ai_mark` takes its place (render.marked: a video that is not Chinese)
CALLOUT_COLOUR, CTA_COLOUR = (255, 221, 51, 255), (229, 57, 53, 255)
PAGE_LINES, PAGE_MIN_S = 2, 0.8
ALL = {"top": 0.0, "bottom": 1.0, "side": 0.0}
NO_START = "，。！？；：、）」』》,.!?;:)%的了吗吧呢啊呀们"   # a line does not start with one of these
SPACELESS = "\u0e00"                     # from here on (Thai, kana, Han) words are not parted by spaces; below it they are
JOB = {"limits": {}, "font": None, "install": ""}


class Refuse(Exception):
    """A refusal the pack names; render.py raises it as its own Refused."""

    def __init__(self, code: str, error: str, next_: list[str] | None = None, **params):
        super().__init__(error)
        self.doc = {"code": code, "error": error, "next": next_ or [], "params": params}


def limit(name: str):
    return JOB["limits"][name]


def drawing():
    """Pillow's modules and the font file, or a named refusal."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        raise Refuse("tool_missing", "Pillow is not installed: text cannot be drawn", [JOB["install"]], tool="pillow") from None
    font = JOB["font"]
    if not font:
        raise Refuse("font_missing", "no font with Chinese characters was found", ["export VIDEO_FONT=/absolute/path/to/font"])
    return Image, ImageDraw, ImageFont, font


def wrap(draw, text: str, font, width: float) -> list[str]:
    """Lines no wider than `width`; Latin words are kept whole where they fit; other scripts break anywhere but
    between a number and what it counts, or before a mark or a particle."""
    lines = []
    for part in text.split("\n"):
        line = ""
        for ch in part:
            if line and draw.textlength(line + ch, font=font) > width:
                if ch == " ":                               # the line ends here by itself
                    lines.append(line.rstrip())
                    line = ""
                    continue
                cut = line.rfind(" ") if ch.isascii() or ch in "’‘”“…—–" or ch.isalpha() and ch < SPACELESS else -1
                if cut <= 0:
                    cut = len(line)
                    while cut > len(line) - 4 and (line[cut - 1].isdigit() or (line[cut:] + ch)[0] in NO_START):
                        cut -= 1
                    cut = cut if cut > len(line) // 2 else len(line)
                    head, rest = line[:cut], line[cut:]
                else:
                    head, rest = line[:cut], line[cut + 1:]
                lines.append(head.rstrip())
                line = rest
            line += ch
        lines.append(line.strip())
    return [x for x in lines if x]


def _subtitle(size: tuple[int, int], room: dict):
    """(the subtitle's font, the width it may take)."""
    _, _, ImageFont, font_file = drawing()
    w = size[0]
    return ImageFont.truetype(font_file, round(w * limit("text_subtitle_size"))), w * (1 - 2 * max(limit("text_margin"), room["side"]))


def pages(text: str, seconds: float, size: tuple[int, int], room: dict = ALL) -> list[tuple[str, float, float]]:
    """(what is written, from, to) of a subtitle: whole when it fits in two lines, otherwise turned over between clauses, each
    page for its share of the characters. One that would turn over too fast to read stays whole."""
    Image, ImageDraw, _, _ = drawing()
    font, width = _subtitle(size, room)
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    lines = lambda s: wrap(draw, s, font, width)  # noqa: E731
    whole = [(text, 0.0, seconds)]
    if len(lines(text)) <= PAGE_LINES:
        return whole
    out = [""]
    for clause in re.split(r"(?<=[，。！？；!?;\n])|(?<=,)(?!\d)|(?<=[.])(?=\s)", text):
        if out[-1] and len(lines(out[-1] + clause)) > PAGE_LINES:
            out.append("")
        out[-1] += clause
        if len(rest := lines(out[-1])) > PAGE_LINES:                    # one clause longer than a page
            out[-1:] = ["\n".join(rest[i:i + PAGE_LINES]) for i in range(0, len(rest), PAGE_LINES)]
    out = [p.strip() for p in out if p.strip()]
    total, at, told = sum(map(len, out)), 0.0, []
    for page in out:
        end = at + seconds * len(page) / total
        told.append((page, round(at, 3), round(end, 3)))
        at = end
    return told if min(b - a for _, a, b in told) >= PAGE_MIN_S else whole


def ai_mark(image, draw, ImageFont, font_file: str, room: dict = ALL, says: str = AI_MARK) -> None:
    """The AI mark in the top right corner, its characters at least `text_ai_label_height` of the picture's short side."""
    w, h = image.size
    need = min(w, h) * limit("text_ai_label_height")
    size = round(need)
    while True:
        font = ImageFont.truetype(font_file, size)
        left, top, right, bottom = draw.textbbox((0, 0), says, font=font)
        if bottom - top >= need:
            break
        size += 1
    pad = round(size * 0.25)
    x = w - w * max(limit("text_margin"), room["side"]) - (right - left) - 2 * pad
    y = h * max(limit("text_ai_label_top"), room["top"])
    draw.rounded_rectangle((x, y, x + (right - left) + 2 * pad, y + (bottom - top) + 2 * pad), radius=pad, fill=(0, 0, 0, 128))
    draw.text((x + pad - left, y + pad - top), says, font=font, fill=(255, 255, 255, 255))


def _legal(size: tuple[int, int], legal: str, floor: float):
    """(the bar's lines, its font, its step, the top of its first line)."""
    Image, ImageDraw, ImageFont, font_file = drawing()
    font = ImageFont.truetype(font_file, round(size[0] * limit("text_legal_size")))
    lines = wrap(ImageDraw.Draw(Image.new("L", (1, 1))), legal, font, size[0] * (1 - 2 * limit("text_margin")))
    step = round(font.size * 1.35)
    return lines, font, step, floor - step * len(lines)


def words_top(size: tuple[int, int], text: str | None, legal: str | None, room: dict = ALL) -> float:
    """How far down the frame is free: the top of the subtitle, or of the legal bar."""
    Image, ImageDraw, _, _ = drawing()
    top = size[1] * min(1 - limit("text_bottom"), room["bottom"])
    if legal:
        _, _, step, first = _legal(size, legal, top)
        top = first - step
    if text:
        font, width = _subtitle(size, room)
        top -= round(font.size * 1.3) * len(wrap(ImageDraw.Draw(Image.new("L", (1, 1))), text, font, width))
    return top


def extras(item: dict, work: Path, stem: str, room: dict = ALL) -> list[tuple[Path, float, float]]:
    """(a transparent picture, from, to) of each large word and of the action button. Words on screen at the same time stand one
    under the other."""
    callouts, cta = item.get("callouts") or [], item.get("cta")
    if not callouts and not cta:
        return []
    Image, ImageDraw, ImageFont, font_file = drawing()
    size = w, h = SIZES[item["size"]]
    width = w * (1 - 2 * max(limit("text_margin"), room["side"]))
    blank = lambda: Image.new("RGBA", size, (0, 0, 0, 0))  # noqa: E731
    scenes, at = [], 0.0
    for scene in item["scenes"]:                            # (from, to, how far down it is free)
        text = scene.get("text")
        told = pages(text, scene["seconds"], size, room) if text else [(None, 0.0, scene["seconds"])]
        scenes += [(at + a, at + b, words_top(size, page, item.get("legal"), room)) for page, a, b in told]
        at += scene["seconds"]
    free = lambda a, b: min(top for x, y, top in scenes if x < b and a < y)  # noqa: E731
    out, taken = [], []                                     # taken: (from, to, bottom) of the large words drawn so far
    button = None                                           # (from, its top)

    def no_room(text: str):
        return Refuse("no_room", f"{item['id']}: there is no room on the picture for “{text}”", item=item["id"])

    if cta:
        image = blank()
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(font_file, round(w * limit("text_cta_size")))
        pad, step = round(font.size * 0.6), round(font.size * 1.3)
        lines = wrap(draw, cta["text"], font, width - 4 * pad)
        wide = max(draw.textlength(x, font=font) for x in lines) + 4 * pad
        bottom = free(cta["from_s"], at) - pad
        top = bottom - step * len(lines) - pad
        draw.rounded_rectangle(((w - wide) / 2, top, (w + wide) / 2, bottom), radius=(bottom - top) / 2 if len(lines) == 1 else pad,
                               fill=CTA_COLOUR)
        for n, line in enumerate(lines):
            draw.text((w / 2, top + pad / 2 + step * n), line, font=font, fill=(255, 255, 255, 255), anchor="ma")
        path = work / f"{stem}-cta.png"
        image.save(path)
        out.append((path, cta["from_s"], at))
        button = cta["from_s"], top
    font = ImageFont.truetype(font_file, round(w * limit("text_callout_size")))
    step = round(font.size * 1.25)
    roof = h * max(limit("text_ai_label_top"), room["top"]) + min(w, h) * limit("text_ai_label_height") * 2
    for k, said in enumerate(callouts):
        image = blank()
        draw = ImageDraw.Draw(image)
        a, b = said["from_s"], said["to_s"]
        top = max([roof, *(low for x, y, low in taken if x < b and a < y)])
        lines = wrap(draw, said["text"], font, width)
        bottom = top + step * len(lines)
        floor = min(free(a, b), button[1] if button and b > button[0] else h)
        if bottom > floor:
            raise no_room(said["text"])
        for n, line in enumerate(lines):
            draw.text((w / 2, top + step * n), line, font=font, fill=CALLOUT_COLOUR, anchor="ma",
                      stroke_width=max(3, round(font.size * 0.1)), stroke_fill=(0, 0, 0, 255))
        taken.append((a, b, bottom))
        path = work / f"{stem}-say{k}.png"
        image.save(path)
        out.append((path, a, b))
    if button and button[1] < roof:
        raise no_room(cta["text"])
    return out


def layer(size: tuple[int, int], text: str | None, legal: str | None, path: Path, mark: str | None = None,
          room: dict = ALL) -> None:
    """The words of one scene on a transparent picture: the legal bar across the bottom, the subtitle above it, the AI mark on top."""
    Image, ImageDraw, ImageFont, font_file = drawing()
    w, h = size
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if mark:
        ai_mark(image, draw, ImageFont, font_file, room, mark)
    floor = h * min(1 - limit("text_bottom"), room["bottom"])
    if legal:
        lines, font, step, top = _legal(size, legal, floor)
        draw.rectangle((0, top - step * 0.3, w, floor + step * 0.3), fill=(0, 0, 0, 170))
        for n, line in enumerate(lines):
            draw.text((w / 2, top + step * n), line, font=font, fill=(255, 255, 255, 255), anchor="ma")
        floor = top - step
    if text:
        font, width = _subtitle(size, room)
        lines = wrap(draw, text, font, width)
        step = round(font.size * 1.3)
        top = floor - step * len(lines)
        for n, line in enumerate(lines):
            draw.text((w / 2, top + step * n), line, font=font, fill=(255, 255, 255, 255), anchor="ma",
                      stroke_width=max(2, round(font.size * 0.09)), stroke_fill=(0, 0, 0, 255))
    image.save(path)


def free(item: dict, size: tuple[int, int], room: dict) -> list[float]:
    """How far down the frame is free on each page of a subtitle or legal bar of one video (render.band keeps the pictures above)."""
    tops = []
    for scene in item["scenes"]:
        text = scene.get("text")
        if text or item.get("legal"):
            told = pages(text, scene["seconds"], size, room) if text else [(None, 0.0, 0.0)]
            tops += [words_top(size, page, item.get("legal"), room) for page, _, _ in told]
    return tops


def draw(item: dict, size: tuple[int, int], work: Path, stem: str, room: dict) -> dict:
    """Every picture of one video's words: each scene's pages (what render.command overlays), then the large words and the button."""
    scenes = {}
    for i, scene in enumerate(item["scenes"]):
        text, legal, seconds = scene.get("text"), item.get("legal"), scene["seconds"]
        if text or legal or item["ai_label"]:
            turned = pages(text, seconds, size, room) if text else [(None, 0.0, seconds)]
            scenes[str(i)] = []
            for k, (page, a, b) in enumerate(turned):
                words = work / f"{stem}-{i}-{k}.png"
                layer(size, page, legal, words, item.get("ai_mark", AI_MARK) if item["ai_label"] else None, room)
                scenes[str(i)].append([str(words), a, b])
    tops = free(item, size, room)
    try:
        return {"scenes": scenes, "tops": tops, "extras": [[str(p), a, b] for p, a, b in extras(item, work, stem, room)]}
    except Refuse as e:
        return {"scenes": scenes, "tops": tops, "extras_refused": e.doc}


def main() -> int:
    job = json.loads(sys.stdin.read())
    JOB.update(limits=job["limits"], font=job["font"], install=job["install"])
    size, room = tuple(job["size"]), job.get("room") or ALL
    try:
        if job["job"] == "pages":
            doc = {"pages": [list(p) for p in pages(job["text"], job["seconds"], size, room)]}
        elif job["job"] == "tops":
            doc = {"tops": free(job["item"], size, room)}
        elif job["job"] == "extras":
            doc = {"extras": [[str(p), a, b] for p, a, b in extras(job["item"], Path(job["work"]), job["stem"], room)]}
        else:
            doc = draw(job["item"], size, Path(job["work"]), job["stem"], room)
    except Refuse as e:
        doc = {"refused": e.doc}
    print(json.dumps(doc, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
