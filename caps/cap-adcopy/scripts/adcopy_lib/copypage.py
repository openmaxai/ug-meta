"""The copy pages: one page a product (and one for every product) in the client's knowledge base, the only place the texts the client
agreed to are kept. The client may change a page by hand at any time.

    write    `change` lays what is to change over the page as it stands and hands a kb.writes/1 order to the capability kb. The page is
             named with the revision that was read, so an edit of the client's is never written over.
    read     `agreed` turns the pages into one adcopy.proposals/1 document with `agreed`: every text the client keeps, in page order.

The pages are read from the folder kb syncs them to (ASSET_SHELF_DIR/.pages, kb's SKILL.md). A row's code is made of its text: a row
whose code is not that of its text was written or rewritten by the client, and counts as their own words.
"""

from __future__ import annotations

import datetime
import hashlib
import html
import json
import os
import re
from pathlib import Path

from . import check, contracts, formulas, proposals, rules, verticals, wording
from .errors import Refused

NAME, SHARED, ANY = "广告文案", "_shared", "default"
FIELDS = {"primary_text": "正文", "headline": "标题", "description": "描述"}
CALLED = {**{zh: f for f, zh in FIELDS.items()}, "primary text": "primary_text", "headline": "headline", "description": "description"}
HEAD = ("编号", "栏位", "文字", "国家", "来源", "最后一天")
CLIENT, OURS = "client", "producer"
OWN = "只用您自己写的，不用我们补"
_OWN = re.compile(r"^\W*只用您自己写的[^：:\n]*[：:]\W*(是|否)", re.M)
_LABEL = re.compile(r"^\s*(primary text|headline|description|正文|标题|描述)\s*[：:]\s*", re.I)
_FOLDER = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_MARKS = re.compile(r"([\\|*_`\[\]~])")


def _hash(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def code(item: str, row: dict) -> str:
    return _hash(item, row["field"], row["text"])[:6]


# ---------------------------------------------------------------- one page
def _cell(text: str) -> str:
    text = _MARKS.sub(r"\\\1", html.escape(text, quote=False))
    return text.replace("\n", "<br>")


def _neat(text: str) -> str:
    """The text as a page gives it back: the same words and line breaks, without blanks at either end of a line."""
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def _plain(cell: str) -> str:
    text = re.sub(r"\s*<br\s*/?>\s*", "\n", cell, flags=re.I)
    return html.unescape(re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", text)).strip()


def _countries(words: list[str]) -> tuple[list[str], list[str]]:
    """(the country codes, the words that name none)."""
    found, lost = [], []
    for word in words:
        name = rules.market_words().get(word.lower()) or (word if re.fullmatch(r"[A-Za-z]{2}", word) else None)
        (found if name else lost).append(name.upper() if name else word)
    return list(dict.fromkeys(found)), lost


def _day(text: str) -> str | None:
    m = re.fullmatch(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?", text)
    try:
        return datetime.date(*map(int, m.groups())).isoformat() if m else None
    except ValueError:
        return None


def _bad(check_id: str, message: str) -> dict:
    return {"check": check_id, "severity": "block", "message": message}


def parse(item: str, body: str) -> dict | None:
    """{"rows", "own_only", "unread": the fields nobody knows}, or None when the page has no table of texts any more."""
    lines = [ln.strip() for ln in body.split("\n")]
    tables = [[c.strip() for c in re.split(r"(?<!\\)\|", ln.strip("|") if not ln.endswith("\\|") else ln.lstrip("|"))] for ln in lines if ln.startswith("|")]
    heads = [i for i, cells in enumerate(tables) if {"栏位", "文字"} <= set(cells)]
    if not heads:
        return None
    at = {name: tables[heads[0]].index(name) for name in HEAD if name in tables[heads[0]]}
    rows, unread = {}, []
    for cells in tables[heads[0] + 1:]:
        got = {name: _plain(cells[i]) if i < len(cells) else "" for name, i in at.items()}
        if not got["文字"] or re.fullmatch(r"[:\-\s]+", got["文字"]) and re.fullmatch(r"[:\-\s]+", got["栏位"]):
            continue
        field = CALLED.get(got["栏位"].lower())
        if field is None:
            unread.append(got["栏位"] or got["文字"][:20])
            continue
        row = {"field": field, "text": got["文字"], "origin": CLIENT, "wrong": []}
        if got.get("编号") == code(item, row) and got.get("来源", "").startswith("我们写的"):
            row["origin"] = OURS
            named = got["来源"].partition("：")[2]
            row["formula"] = next((f["id"] for f in formulas.registry().values() if f["label_zh"] == named), None)
        where = [w for w in re.split(r"\s*[,，、;；\n]\s*", got.get("国家", "")) if w and w not in ("全部", "所有")]
        row["countries"], lost = _countries(where)
        if lost:
            row["wrong"].append(_bad("page_country_unknown", f"{', '.join(lost)}: not a country anybody knows"))
        if got.get("最后一天"):
            row["until"] = _day(got["最后一天"])
            if not row["until"]:
                row["wrong"].append(_bad("page_day_unknown", f"{got['最后一天']}: not a day (YYYY-MM-DD)"))
        twin = rows.setdefault((field, row["text"]), row)
        if twin is not row:                                           # the same text twice: in the countries of both
            twin["countries"] = list(dict.fromkeys(twin["countries"] + row["countries"])) if twin["countries"] and row["countries"] else []
            twin["wrong"] += row["wrong"]
    own = _OWN.search(_plain(body))
    return {"rows": [_tidy(r) for r in rows.values()], "own_only": bool(own and own.group(1) == "是"), "unread": unread}


def _tidy(row: dict) -> dict:
    return {k: v for k, v in row.items() if v or k == "text"}


def _sorted(rows: list[dict]) -> list[dict]:
    """The client's own above ours, field by field; the rest of the order is the page's."""
    return sorted(rows, key=lambda r: (list(FIELDS).index(r["field"]), r["origin"] != CLIENT))


def render(item: str, title: str, rows: list[dict], own_only: bool) -> str:
    def source(row):
        name = (formulas.registry().get(row.get("formula")) or {}).get("label_zh")
        return "您写的" if row["origin"] == CLIENT else "我们写的" + (f"：{name}" if name else "")
    out = [f"{'所有商品通用' if item == ANY else _cell(title)}的广告文案。新广告从这一页取文字，您可以直接改、加、删，之后的新广告就用新的。", "",
           "- 您写的一个字不改，排在最前；不够平台的条数上限时，再用我们写的补。",
           "- 国家写 SG、AU 这样的代码，几个用逗号隔开；空着就是都能用。",
           "- 最后一天写 2026-12-31 这样；空着就是一直能用。",
           "- 新加一行时，编号和来源空着就行。", "",
           f"{OWN}：{'是' if own_only else '否'}", "",
           "| " + " | ".join(HEAD) + " |", "|" + " --- |" * len(HEAD)]
    for row in _sorted(rows):
        cells = (code(item, row), FIELDS[row["field"]], _cell(row["text"]), ", ".join(row.get("countries") or []), source(row), row.get("until") or "")
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- the folder the knowledge base is synced to
class Shelf:
    def __init__(self):
        where = os.environ.get("ASSET_SHELF_DIR")
        if not where or not Path(where).expanduser().is_dir():
            raise Refused("shelf_missing", "the folder the client's knowledge base is synced to is not there (ASSET_SHELF_DIR)",
                          ["set ASSET_SHELF_DIR to the folder kb syncs to"])
        self.top = Path(where).expanduser() / ".pages"
        try:
            self.index = json.loads((self.top / ".index.json").read_text("utf-8"))["pages"]
        except FileNotFoundError:
            self.index = None                                         # no page in the knowledge base yet
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise Refused("pages_missing", f"the list of synced pages cannot be read ({type(e).__name__})", ["run kb's sync"]) from None

    def items(self) -> dict[str, str]:
        """{product: the path of its page}."""
        found = {m.group(1): path for path in self.index or {} if (m := re.fullmatch(rf"products/([^/]+)/{NAME}\.md", path))}
        return {ANY if folder == SHARED else folder: found[folder] for folder in sorted(found)}

    def body(self, path: str) -> str | None:
        """The page's text, or None while what lies here is not the text the list names."""
        try:
            data = (self.top / path).read_bytes()
        except OSError:
            return None
        return data.decode("utf-8") if contracts.sha256(data) == self.index[path]["sha256"] else None


def _waiting(hub: Path, folder: str, seen: dict | None) -> str | None:
    """The body of our newest order for this page while the folder does not show it yet: the next change builds on it."""
    best = None
    for path in (hub / "exchange" / "kb.writes" / "1").glob("adcopy.*/*.json"):
        doc = contracts.parse(path.read_bytes(), contracts.WRITES, path.name)
        op = doc["ops"][0]
        same = op["page_id"] == (seen or {}).get("page_id") if "page_id" in op else op["path"] == folder
        if same and (best is None or doc["produced_at"] > best[0]["produced_at"]):
            best = (doc, path)
    if not best or (seen and best[0]["ops"][0].get("base_revision_id") != seen["revision_id"]):
        return None
    return (best[1].parent / f"{best[0]['ops'][0]['body_sha256']}.md").read_text("utf-8")


# ---------------------------------------------------------------- what is held against a text
def judge(row: dict, limit: dict, law: str) -> tuple[int, list[dict]]:
    """(length, findings). A text on the page is one the client wrote or agreed to: only what cannot run at all stops it, the rest is said once."""
    n = check.length(row["text"], limit.get("count_rule"))
    out, most = list(row.get("wrong") or []), limit.get("max_chars")
    refused = limit.get("refused_above", most if limit.get("limit_kind") == "hard" else None)
    if refused is not None and n > refused:
        out.append({**_bad("check_over_limit", f"{n} characters, the platform takes {refused}"), "over": n - refused})
    elif row["origin"] == CLIENT:
        if most is not None and n > most:
            out.append({"check": "check_over_limit", "severity": "warn", "message": f"{n} characters, more than the {most} advised"})
        out += [{**f, "severity": "warn"} for f in check.check(row["text"], None, category=law, market=None)["findings"]
                if f["check"] not in ("check_limit_unsourced", "check_markup")]
    return n, out


def _law(pages: dict, item: str) -> str:
    return verticals.law_category(verticals.resolve((pages.get(item) or {}).get("category")))


def _limits(db) -> check.Channels:
    declared = check.Channels(db.newest(contracts.CHANNELS))
    if not declared.placements():
        raise Refused("channels_missing", "no channels/1 was imported: the limits a text must keep are the channel's", [f"import {contracts.CHANNELS} FILE"])
    return declared


def _said_country(text: str) -> str | None:
    return next((market.upper() for word, market in rules.market_words().items() if len(word) > 1 + word.isascii() and wording.carries(text, word)), None)


# ---------------------------------------------------------------- write
def _given(db, hub: Path, item: str, wanted: list[dict]) -> list[dict]:
    """The rows of the texts of ours the client said yes to."""
    offered = contracts.newest(hub, contracts.PROPOSALS, contracts.PACK) or {"proposals": []}
    by_id = {p.get("base_id") or p["id"]: p for p in offered["proposals"] if p.get("item") == item}
    by_id |= {p["id"]: p for p in offered["proposals"] if p.get("item") == item}
    out = []
    for w in wanted:
        if "id" in w:
            p = by_id.get(w["id"])
            if p is None or p["field"] not in FIELDS:
                raise Refused("text_unknown", f"{w['id']} is not a text offered for {item}", [f"export {contracts.PROPOSALS}"], id=w["id"])
            w = {"field": p["field"], "text": p["text"], "formula": p.get("angle"), "until": (p.get("source") or {}).get("until")}
        elif not {"field", "text"} <= set(w):
            raise Refused("change_invalid", "a text of ours is named by its id, or by field and text", ["see schemas/adcopy.page_change-1.schema.json"])
        out.append(_tidy({"origin": OURS, **w, "text": _neat(w["text"])}))
    return out


def _theirs(row: dict) -> dict:
    text = _neat(_LABEL.sub("", row["text"]))
    if not text:
        raise Refused("text_empty", "a text of the client's is only a label", ["give the text"])
    found, lost = _countries(row.get("countries") or [])
    if lost:
        raise Refused("change_invalid", f"{', '.join(lost)}: not a country anybody knows", ["give two-letter codes (SG, AU)"], countries=lost)
    return _tidy({"field": row["field"], "text": text, "origin": CLIENT, "countries": found, "until": row.get("until")})


def change(db, hub: Path, wanted: dict, produced_at: str) -> dict:
    """{"order": the kb.writes/1 document or None when the page says it all already, "body", "rows", "warnings"}."""
    item, shelf, pages = wanted["item"], Shelf(), db.pages()
    if item != ANY and item not in pages:
        raise Refused("item_unknown", f"{item} is not in the shop's last pull", ["pull storefront --shop-url https://HOST"], item=item)
    if item != ANY and not _FOLDER.fullmatch(item):
        raise Refused("item_no_folder", f"{item} cannot name a folder of the knowledge base", ["ask the owner of the pack"], item=item)
    folder = f"products/{SHARED if item == ANY else item}"
    path = shelf.items().get(item)
    seen = shelf.index[path] if path else None
    old = _waiting(hub, folder, seen) or (shelf.body(path) if path else "")
    now = parse(item, old) if old else {"rows": [], "own_only": False, "unread": []}
    if old is None or now is None or now["unread"]:
        raise Refused("page_unread", "the page cannot be read as it stands, so nothing is written over it",
                      ["wait for kb's next sync", "ask the client to put the table back"], item=item, rows=now["unread"] if now else [])
    rows = {(r["field"], r["text"]): r for r in now["rows"]}
    codes = {code(item, r): key for key, r in rows.items()}
    if lost := [c for c in wanted.get("drop") or [] if c not in codes]:
        raise Refused("row_unknown", f"no row {', '.join(lost)} on the page", ["take the code from the `rows` of this verb"], codes=lost)
    for c in wanted.get("drop") or []:
        rows.pop(codes[c], None)
    new = [_theirs(r) for r in wanted.get("client") or []]
    rows.update({(r["field"], r["text"]): r for r in new})
    for r in _given(db, hub, item, wanted.get("ours") or []):
        rows.setdefault((r["field"], r["text"]), r)
    declared, law, shown, warnings = _limits(db), _law(pages, item), [], []
    limits = {f: [declared.limits.get((p, f), {}) for p in declared.placements()] for f in FIELDS}
    for r in _sorted(list(rows.values())):
        held = [f for limit in limits[r["field"]] for f in judge(r, limit, law)[1]]
        stop = next((f for f in held if f["severity"] == "block"), None)
        if stop and r in new:
            raise Refused("text_refused", f"{r['field']}: {stop['message']}", ["tell the client; they choose what to cut"],
                          field=r["field"], text=r["text"], over=stop.get("over", 0))
        shown.append({"code": code(item, r), **{k: v for k, v in r.items() if k != "wrong"}, "findings": list({f["message"]: f for f in held}.values())})
        if r in new and not r.get("countries") and (country := _said_country(r["text"])):
            warnings.append({"code": "country_in_text", "params": {"field": r["field"], "text": r["text"], "country": country}})
    for f, rs in limits.items():
        most = min((r["max_count"] for r in rs if r.get("max_count")), default=None)
        have = sum(r["field"] == f and r["origin"] == CLIENT for r in rows.values())
        if most and have > most:
            warnings.append({"code": "more_than_one_ad_holds", "params": {"field": f, "texts": have, "most": most}})
    own = wanted.get("own_only", now["own_only"])
    body = render(item, (pages.get(item) or {}).get("title", ""), list(rows.values()), own)
    done = {"order": None, "body": body, "rows": shown, "own_only": own, "warnings": warnings}
    if body == old:
        return done
    sha = contracts.sha256(body.encode("utf-8"))
    op = {"op": "1", "kind": "page", "format": "markdown", "body_sha256": sha}
    op |= {"page_id": seen["page_id"], "base_revision_id": seen["revision_id"]} if seen else {
        "path": folder, "key": f"ad-copy-{_hash(item)[:12]}", "title": NAME}
    request = "ad_copy_" + _hash(item, json.dumps(op, sort_keys=True), produced_at)[:12]
    return {**done, "order": {"contract": contracts.WRITES, "producer": contracts.PACK, "produced_at": produced_at, "request": request, "root": "main", "ops": [op]}}


# ---------------------------------------------------------------- read
def agreed(db, hub: Path, produced_at: str) -> dict:
    """{"document": None when there is no page and never was one, "unread": the products whose page cannot be read, "rows": the rows}."""
    shelf, before = Shelf(), contracts.newest(hub, contracts.PROPOSALS, contracts.AGREED)
    if shelf.index is None and before:
        raise Refused("pages_missing", "the synced pages are gone; what was agreed before still stands", ["run kb's sync"])
    if not shelf.items() and not before:
        return {"document": None, "unread": [], "rows": []}
    declared, pages, unread, odd, out, own = _limits(db), db.pages(), [], [], [], []
    for item, path in shelf.items().items():
        body = shelf.body(path)
        page = parse(item, body) if body is not None else None
        if page is None:
            unread.append(item)
            out += [p for p in (before or {}).get("proposals", []) if p["item"] == item]
            own += [i for i in (before or {}).get("own_only", []) if i == item]
            continue
        odd += [f"{item}: {name}" for name in page["unread"]]
        own += [item] if page["own_only"] else []
        for placement in declared.placements():
            for r in _sorted(page["rows"]):
                n, found = judge(r, declared.limits.get((placement, r["field"]), {}), _law(pages, item))
                direction = "client_written" if r["origin"] == CLIENT else proposals.WRITTEN
                out.append({"id": proposals.base_id(direction, item, placement, r["field"], r["text"]), "item": item, "placement": placement,
                            "field": r["field"], "text": r["text"], "length": n, "status": check.status(found), "direction": direction,
                            "origin": r["origin"], "findings": [{k: v for k, v in f.items() if k != "over"} for f in found],
                            **({"angle": r["formula"]} if r.get("formula") else {}), **{k: r[k] for k in ("countries", "until") if r.get(k)}})
    document = {"producer": contracts.PACK, "produced_at": produced_at, "agreed": True, "proposals": out, **({"own_only": own} if own else {})}
    return {"document": document, "unread": unread, "rows": odd}
