#!/usr/bin/env python3
"""format_lib.py — what vendor.py and correspondence_check.py (with scxml_layer.py) share: the copy's folder name, the namespaces,
the pack's `[format]` and its ruling sources. v0.6.0 removed what only the removed format tools used. Stdlib only.

A TSV (a ruling register) is read raw: one line per row, cells split on a tab, nothing unquoted.
"""

from __future__ import annotations

import pathlib
import re
import tomllib

SCXML_NS = "http://www.w3.org/2005/07/scxml"
DMN_NS = "https://www.omg.org/spec/DMN/20211108/MODEL/"
UG_NS = "https://git.coco.xyz/ug/ns/ug/1"
S = "{" + SCXML_NS + "}"
D = "{" + DMN_NS + "}"
M = "{" + UG_NS + "}"

# v0.2.0: the rulings are the MADR files; a pack that still keeps a register or ROADMAP rows names them in `[format] rulings`.
DEFAULT_RULINGS = ["docs/decisions"]
VENDOR_DIR = "protocol"     # the copy's folder in a pack (vendor.py), and the paths the generated pages print (v0.5.0, X10)
# ROADMAP 的裁决行：`- [R<n>] …`，或还没编号的占位行 `- [R+] …`（tools/roadmap_ids.py 合进 main 时编号）。
ROADMAP_ROW = re.compile(r'^- \[(R\d+|R\+)\]([^\n]*)$', re.M)
# 12.22 (v0.5.62): a core decision table lives in server/decisions/, every other one in decisions/; the model tools read both, in this order.
DMN_DIRS = ("decisions", "server/decisions")


def dmn_files(pack: pathlib.Path) -> list[pathlib.Path]:
    """The pack's decision tables: decisions/*.dmn, then server/decisions/*.dmn (12.22), each folder sorted by name."""
    return [f for d in DMN_DIRS for f in sorted((pack / d).glob("*.dmn"))]


def pack_config(pack: pathlib.Path) -> dict:
    path = pack / "skill-pack.toml"
    if not path.exists():
        return {}
    with path.open("rb") as fh:
        return tomllib.load(fh)


def fmt(pack: pathlib.Path) -> dict:
    return pack_config(pack).get("format", {})


def configured_rulings(pack: pathlib.Path) -> list[str]:
    got = fmt(pack).get("rulings")
    return [got] if isinstance(got, str) else list(got or [])


def ruling_source_names(pack: pathlib.Path) -> list[str]:
    """`[format] rulings`, or the default (docs/decisions)."""
    return configured_rulings(pack) or list(DEFAULT_RULINGS)


def frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    head = text.split("\n---", 1)[0]
    out = {}
    for line in head.splitlines()[1:]:
        k, sep, v = line.partition(":")
        if sep and k.strip() and not k.startswith(" "):
            out[k.strip()] = v.strip()
    return out


_QUOTED_THEN_NOTE = re.compile(r"""^(["'])(.*)\1\s*\(.*\)$""", re.S)


def unquote(v: str) -> str:
    """`"原话"` → 原话. A note in brackets after the closing quote is not the owner's words: `"b" (the owner's whole reply in
    the thread: "b")` → b (seo-skill-pack R21–R30). Without that note the outer quotes go, whatever quotes sit inside."""
    v = v.strip()
    m = _QUOTED_THEN_NOTE.match(v)
    if m:
        return m.group(2)
    return v[1:-1] if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"" else v


def id_list(value: str) -> list[str]:
    """`[R1, R2]` → ['R1', 'R2'] (the MADR front matter's list form)."""
    return [x.strip() for x in value.strip().strip("[]").split(",") if x.strip()]


def ruling_entries(src: pathlib.Path) -> list[tuple[str, str, list[str], str, pathlib.Path]]:
    """一处裁决来源里的每条裁决：(id, 正文, aliases, 整行原文, 它住的文件)。
    目录 = docs/decisions/R<n>-*.md（MADR，正文是 owner-words）；.tsv = 裁决登记表（id、ruling 列）；
    别的文件 = ROADMAP，`- [R<n>] …` 行的第一段引号是正文。还没编号的 `- [R+]` 行 id 记成 `R+@<行号>`，各算一条。"""
    out: list[tuple[str, str, list[str], str, pathlib.Path]] = []
    if src.is_dir():
        for f in sorted(src.glob("R[0-9]*.md")):
            fm = frontmatter(f.read_text(encoding="utf-8"))
            rid = fm.get("id") or f.name.split("-", 1)[0]
            out.append((rid, unquote(fm.get("owner-words", "")), id_list(fm.get("aliases", "")), "", f))
    elif src.suffix == ".tsv":
        for row in read_tsv(src):
            out.append((row.get("id", ""), row.get("ruling", ""), [], "", src))
    else:
        text = src.read_text(encoding="utf-8")
        for m in ROADMAP_ROW.finditer(text):
            q = re.search(r'"(.+?)"', m.group(2))
            rid = m.group(1)
            if rid == "R+":
                rid = f"R+@{text.count(chr(10), 0, m.start()) + 1}"
            out.append((rid, q.group(1) if q else "", [], m.group(0), src))
    return out


# ---------------------------------------------------------------------------
# TSV, raw

class Table:
    """A TSV as its bytes say: the header, the rows (lists of cells), and whether the file ends with a newline."""

    def __init__(self, header: list[str], rows: list[list[str]], final_newline: bool = True):
        self.header, self.rows, self.final_newline = header, rows, final_newline

    def dicts(self) -> list[dict[str, str]]:
        return [dict(zip(self.header, r + [""] * (len(self.header) - len(r)))) for r in self.rows]

    def render(self) -> str:
        text = "\n".join("\t".join(r) for r in [self.header, *self.rows])
        return text + ("\n" if self.final_newline else "")


def read_raw(path: pathlib.Path) -> Table:
    text = path.read_text(encoding="utf-8")
    final = text.endswith("\n")
    lines = text[:-1].split("\n") if final else text.split("\n")
    if not lines or lines == [""]:
        return Table([], [], final)
    return Table(lines[0].split("\t"), [ln.split("\t") for ln in lines[1:]], final)


def read_tsv(path: pathlib.Path) -> list[dict[str, str]]:
    """Rows as {column: cell}, raw (no quote handling); a short row's missing cells are ""."""
    return read_raw(path).dicts()
