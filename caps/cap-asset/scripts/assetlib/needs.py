"""The needs ledger: what a role asks of the client's material, what the pulled files already answer, what is missing and what to ask.

A need is one piece of material (a class of vocab/need-classes.jsonld and a subject). A look is what the agent saw in one file: its class,
subject, verdict and, for a document, the facts read from it. A file answers a need only through a look, and covered means the file is there
and passes the class's check, never that it is true.

State of a need, the first that holds: waived (a person confirmed it), covered, thin (footage: some but fewer than a maker likes),
on_drive (only a file outside the pulled folders passes), spec (files exist and every one fails), missing.

From asset-skill-pack@3c0559c2:scripts/_lib/need_core.py and scripts/_lib/b2b_core.py (proof_problem).
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

DATA = json.loads((Path(__file__).resolve().parent / "need_classes.json").read_text("utf-8"))
CLASSES, TH = DATA["classes"], DATA["thresholds"]
VERDICTS = ("best", "usable", "reject")
BLOCKING = ("missing", "spec", "on_drive")
FOOTAGE = ("take", "wide", "detail", "still", "video")
KEY_FACT = {"take": "width", "wide": "duration_s", "detail": "duration_s", "still": "width", "video": "duration_s"}
VECTOR = (".svg", ".ai", ".eps", ".pdf")
DOC_TYPES = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".jpg", ".jpeg", ".png", ".dwg", ".dxf", ".step", ".stp", ".md", ".txt")
INPUT_CHECKS = ("input", "client_input")
NOTE = "company_note"
REQUIRED_PROOF = {"company_licence": ("holder", "number"), "certificate": ("holder", "number", "standard", "issued", "expires"),
                  "test_report": ("holder", "number", "standard", "issued"), "case": ("scope",)}
PROOF_KEYS = ("holder", "standard", "number", "issued", "expires", "covers", "lines", "scope", "case")
SCOPES = ("name", "photos", "site", "sales", "ads")
SHA = re.compile(r"[0-9a-f]{64}")
NAME = re.compile(r"[^\s/‪-‮⁦-⁩\x00-\x1f]{1,200}")
REASONS = {
    "unmeasured": ("cannot be measured (MP4, MOV, JPEG and PNG are read)", "读不出尺寸或时长（能读 MP4、MOV、JPEG、PNG）"),
    "not_vertical": ("{got} is not vertical", "{got} 不是竖屏"),
    "too_narrow": ("{got} px wide, under {min}", "宽 {got} 像素，不到 {min}"),
    "no_sound": ("no sound track", "没有声音"),
    "too_short": ("{got} s, under {min} s", "{got} 秒，不到 {min} 秒"),
    "not_still": ("a video, not a still", "是视频，不是照片"),
    "not_video": ("not a video", "不是视频"),
    "not_vector": ("not a vector file", "不是矢量文件"),
    "doc_type_unread": ("{suffix} is not a document type that can be read", "{suffix} 不是读得了的文件类型"),
    "proof_unread": ("no facts were read from the document", "没能从文件里读出证件上的信息"),
    "proof_no_holder": ("no holder was read from the document", "文件里读不到持有人"),
    "proof_no_number": ("no number was read from the document", "文件里读不到编号"),
    "proof_no_standard": ("no standard was read from the document", "文件里读不到标准"),
    "proof_no_issued": ("no issue date was read from the document", "文件里读不到签发日"),
    "proof_no_expires": ("no expiry date was read from the document", "文件里读不到有效期"),
    "proof_no_scope": ("no scope of consent was read from the document", "文件里读不到同意的范围"),
    "proof_holders_unset": ("the company's names are not confirmed yet, so no holder can be checked", "公司的证件持有人名单还没有确认，没法核对持有人"),
    "proof_holder_other": ("the holder is {holder}, not the company", "持有人是「{holder}」，不是公司"),
    "proof_standard_other": ("it states {stated}, the need is {wanted}", "文件写的是 {stated}，要的是 {wanted}"),
    "proof_other_line": ("it tests {lines}, not {line}", "报告测的是 {lines}，不是 {line}"),
    "proof_issued_future": ("it was issued on {issued}, which is in the future", "签发日 {issued} 在未来，读错了或有问题"),
    "proof_expired": ("it expired on {expires}", "已于 {expires} 过期"),
    "proof_not_for_site": ("the consent covers {scope}, not the website", "同意的范围是 {scope}，不包括网站"),
}


def reason(code: str, **params) -> dict:
    return {"code": code, "params": params}


def said(why: dict, lang: str = "en") -> str:
    return REASONS[why["code"]][lang == "zh"].format(**why["params"])


def norm(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def _line(v, limit: int = 200) -> bool:
    return isinstance(v, str) and v.strip() != "" and len(v) <= limit and not any(unicodedata.category(c) in ("Cc", "Cf") for c in v)


def _name(v) -> bool:
    return isinstance(v, str) and NAME.fullmatch(v) is not None


def needs_problem(doc: dict) -> str | None:
    """What a handoff.needs/1 document asks beyond its schema."""
    if not _name(doc["campaign"]):
        return "campaign is a name with no slash and no space"
    ids, keys = set(), set()
    for n in doc["needs"]:
        nid = n["id"]
        if not _name(nid) or not _name(n["subject"]):
            return f"need {nid!r}: id and subject are names with no slash and no space"
        if "label" in n and not _line(n["label"]):
            return f"need {nid}: label is one line"
        if n["class"] not in CLASSES:
            return f"need {nid}: unknown class {n['class']}"
        if n["class"] == NOTE or CLASSES[n["class"]]["check"] in INPUT_CHECKS:
            return f"need {nid}: {n['class']} covers no need"
        if n.get("want", 1) < 1:
            return f"need {nid}: want is at least 1"
        if nid in ids:
            return f"need {nid} appears twice"
        if (n["class"], n["subject"]) in keys:
            return f"need {nid}: {n['class']} for {n['subject']} is asked twice; make it one need with a larger want"
        ids.add(nid)
        keys.add((n["class"], n["subject"]))
    return None


def look_problem(look) -> str | None:
    """None when one look is well formed."""
    if not isinstance(look, dict):
        return "a look is an object"
    where, ref = look.get("where"), look.get("ref")
    if where not in ("intake", "shelf", "drive"):
        return "where is intake, shelf or drive"
    if not isinstance(ref, str) or not ref or len(ref) > 1024 or (where != "drive" and not SHA.fullmatch(ref)):
        return "ref is the file's sha256 (intake, shelf) or its path on the drive (drive)"
    if look.get("class") not in CLASSES or CLASSES[look["class"]]["check"] in INPUT_CHECKS:
        return "class is a class of file"
    if not _name(look.get("subject")):
        return "subject is the id the needs use"
    if look.get("verdict") not in VERDICTS:
        return f"verdict is one of {', '.join(VERDICTS)}"
    proof = look.get("proof")
    if proof is None:
        return None
    if not isinstance(proof, dict) or set(proof) - set(PROOF_KEYS):
        return f"proof is an object with some of {', '.join(PROOF_KEYS)}"
    for key in ("holder", "standard", "number", "case"):
        if key in proof and not _line(proof[key]):
            return f"proof.{key} is one line of text"
    for key in ("issued", "expires"):
        if key in proof and not (key == "expires" and proof[key] == "long-term"):
            try:
                date.fromisoformat(proof[key])
            except (TypeError, ValueError):
                return f"proof.{key} is a day, YYYY-MM-DD" + (", or long-term" if key == "expires" else "")
    for key in ("covers", "lines", "scope"):
        if key in proof and not (isinstance(proof[key], list) and proof[key] and all(_name(x) for x in proof[key])):
            return f"proof.{key} is a list of ids"
    if set(proof.get("scope", ())) - set(SCOPES):
        return f"proof.scope is among {', '.join(SCOPES)}"
    return None


def proof_problem(cls: str, subject: str, standard: dict | None, proof: dict | None, holders: set[str], today: date) -> dict | None:
    """Whether a document stands for its need: the agent writes what it read, the rules here decide (the first that fails)."""
    required = REQUIRED_PROOF.get(cls)
    if required is None:
        return None
    if not proof:
        return reason("proof_unread")
    for key in required:
        if not proof.get(key):
            return reason(f"proof_no_{key}")
    if cls != "case":
        if not holders:
            return reason("proof_holders_unset")
        if norm(proof["holder"]) not in {norm(h) for h in holders}:
            return reason("proof_holder_other", holder=proof["holder"])
    if cls in ("certificate", "test_report"):
        wanted = (standard or {}).get("id") or subject.split("@")[-1]
        if norm(wanted) not in norm(proof["standard"]):
            return reason("proof_standard_other", stated=proof["standard"], wanted=wanted)
    line = subject.split("@")[0]
    if cls == "test_report" and proof.get("lines") and line not in proof["lines"]:
        return reason("proof_other_line", lines=", ".join(proof["lines"]), line=line)
    if proof.get("issued") and date.fromisoformat(proof["issued"]) > today:
        return reason("proof_issued_future", issued=proof["issued"])
    if proof.get("expires") not in (None, "long-term") and date.fromisoformat(proof["expires"]) < today:
        return reason("proof_expired", expires=proof["expires"])
    if cls == "case" and "site" not in proof["scope"]:
        return reason("proof_not_for_site", scope=", ".join(proof["scope"]))
    return None


def file_problem(check: str, f: dict, measured: bool) -> dict | None:
    """A file against its class's check. A file in a pulled folder must be measurable for footage; one only on the drive cannot fail on a fact nobody knows."""
    suffix = PurePosixPath(f["path"]).suffix.lower()
    if check == "doc":
        return None if suffix in DOC_TYPES else reason("doc_type_unread", suffix=suffix or "-")
    if check == "vector":
        return None if suffix in VECTOR else reason("not_vector")
    w, h, d = f.get("width"), f.get("height"), f.get("duration_s")
    if check in FOOTAGE and measured and f.get(KEY_FACT[check]) is None and not (check == "still" and suffix == ".pdf"):
        return reason("unmeasured")
    if check == "take":
        if w is not None and h is not None and h <= w:
            return reason("not_vertical", got=f"{w}x{h}")
        if w is not None and w < TH["take_min_width"]:
            return reason("too_narrow", got=w, min=TH["take_min_width"])
        if f.get("audio") == 0:
            return reason("no_sound")
    elif check in ("wide", "detail"):
        low = TH["wide_min_s" if check == "wide" else "detail_min_s"]
        if d is not None and d < low:
            return reason("too_short", got=round(d, 1), min=low)
    elif check == "still":
        if d is not None:
            return reason("not_still")
        if w is not None and w < TH["still_min_px"]:
            return reason("too_narrow", got=w, min=TH["still_min_px"])
    elif check == "video" and w is not None and d is None:
        return reason("not_video")
    return None


def days_left(proof: dict | None, today: date) -> int | None:
    if not proof or proof.get("expires") in (None, "long-term"):
        return None
    return (date.fromisoformat(proof["expires"]) - today).days


def _day(at: str) -> date:
    return datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(timezone.utc).date()


def ask_state(asked: list[dict], wait_days: int, today: date) -> tuple[str, int]:
    """(to_ask | waiting | due | exhausted, how many times asked). The wait counts days, and there is no third ask."""
    rounds = len(asked)
    if not rounds:
        return "to_ask", 0
    if today < _day(asked[-1]["at"]) + timedelta(days=wait_days):
        return "waiting", rounds
    return ("due" if rounds == 1 else "exhausted"), rounds


def renewal_day(value: str) -> date | None:
    """The day a renewal answer expects the new document: YYYY-MM-DD, the first of YYYY-MM, or None for `pending`. ValueError otherwise."""
    if value == "pending":
        return None
    if re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", value):
        return date.fromisoformat(value if len(value) == 10 else f"{value}-01")
    raise ValueError(value)


def renewal_state(asked: list[dict], answer: dict | None, every_days: int, today: date) -> str:
    """A renewal reminder never ends and is never exhausted: sent on the expected day when that is later than the last word, else every so many days."""
    written = [*asked[-1:], *([answer] if answer else [])]
    if not written:
        return "to_ask"
    last = max(_day(x["at"]) for x in written)
    expected = renewal_day(answer["value"]) if answer else None
    on = expected if expected and expected > last else last + timedelta(days=every_days)
    if today >= on:
        return "due"
    return "renewal_pending" if answer else "waiting"


def evaluate(campaign: str, needs: list[dict], looks: list[dict], files: list[dict], records: dict, params: dict, today: date,
             photos: dict | None = None) -> dict:
    """needs: [{doc, status, relaxed}] of one campaign; records: {key: {entity: [record]}} (store.records); photos: {item: (usable, needed)}."""
    by_sha: dict[str, dict] = {}
    for f in files:
        by_sha.setdefault(f["sha256"], f)
    holders = set(records.get("holder", {}))
    by_key = defaultdict(list)
    stale = 0
    for look in looks:
        row = None
        if look["where"] != "drive":
            row = by_sha.get(look["ref"])
            if row is None:
                stale += 1
                continue
        elif look.get("fetched") in by_sha:
            continue
        for subject in {look["subject"], *(look.get("proof") or {}).get("covers", ())}:
            by_key[(look["class"], subject)].append((look, row))
    rows, findings = [], []

    def finding(severity: str, code: str, **p):
        findings.append({"check": code, "severity": severity, "params": p})

    for held in (n for n in needs if n["status"] == "current"):
        need = held["doc"]
        cls, subject, nid = need["class"], need["subject"], need["id"]
        spec = CLASSES[cls]
        entity = f"{campaign}/{cls}:{subject}"
        candidates = []
        for look, row in sorted(by_key[(cls, subject)], key=lambda x: (x[0]["verdict"] != "best", x[1]["path"] if x[1] else x[0]["ref"])):
            layer = row["path"].split("/")[0] if row else None
            if look["verdict"] == "reject" or layer == "archive" or (row and spec["roles"] and layer not in spec["roles"]):
                continue
            accepted = (records.get("proof", {}).get(look["ref"]) or [{}])[-1]
            if accepted.get("value") == "rejected":
                continue
            facts = row or {**look, "path": look["ref"], "audio": None}
            if spec["check"] == "proof":
                why = proof_problem(cls, subject, need.get("standard"), look.get("proof"), holders, today)
            else:
                why = file_problem(spec["check"], facts, measured=row is not None)
            if why and accepted.get("value") == "accepted" and accepted.get("confirmed_by"):
                why = None
            candidates.append({"ref": look["ref"], "where": look["where"], "path": facts["path"], "why": why,
                               "bytes": row["bytes"] if row else None, "node_id": row["node_id"] if row else None, "proof": look.get("proof")})
        ok_here = [c for c in candidates if c["where"] != "drive" and c["why"] is None]
        ok_drive = [c for c in candidates if c["where"] == "drive" and c["why"] is None]
        footage = spec["check"] in FOOTAGE
        want = need.get("want", 1)
        full = max(want, TH["thin_below"]) if footage else want
        usable, needed = (photos or {}).get(subject.split("@")[0], (0, params["photo_min_images"]))
        if spec["check"] == "photos":
            want = full = needed
        waiver = (records.get("waiver", {}).get(entity) or [None])[-1]
        if waiver and waiver["value"] == "waived" and waiver["confirmed_by"]:
            state = "waived"
        elif spec["check"] == "photos":
            state = "covered" if usable >= needed else "missing"
        elif spec["check"] == "answered":
            state = "covered" if records.get("answer", {}).get(entity) else "missing"
        elif len(ok_here) >= full:
            state = "covered"
        elif ok_here and footage:
            state = "thin"
        elif ok_drive:
            state = "on_drive"
        elif candidates and not ok_here:
            state = "spec"
        else:
            state = "missing"
        required = need.get("required", True)
        answer = (records.get("renewal", {}).get(entity) or [None])[-1]
        answer = answer if answer and answer["value"] != "none" else None
        ending = [c for c in ok_here if (left := days_left(c["proof"], today)) is not None and 0 <= left <= params["proof_expiry_warn_days"]]
        renews = cls == "certificate" and state != "waived" and (
            (bool(ok_here) and len(ending) == len(ok_here)) if state == "covered"
            else bool(answer) or any(c["why"] and c["why"]["code"] == "proof_expired" for c in candidates))
        row = {"id": nid, "class": cls, "subject": subject, "label": need.get("label", subject), "required": required, "want": want,
               "have": usable if spec["check"] == "photos" else len(ok_here), "state": state, "blocks": required and state in BLOCKING and not renews, "renews": renews,
               "answer": answer, "standard": need.get("standard"), "candidates": candidates, "entity": entity}
        rows.append(row)
        for c in ending:
            finding("warn", "proof_expiring", need=nid, path=c["path"], days=days_left(c["proof"], today), expires=c["proof"]["expires"])
        if waiver and waiver["value"] == "waived" and not waiver["confirmed_by"]:
            finding("warn", "need_waiver_pending", need=nid)
        if state not in ("covered", "waived"):
            code = {"missing": "need_missing", "spec": "need_spec", "on_drive": "need_on_drive", "thin": "need_thin"}[state]
            finding("block" if row["blocks"] else "warn", code, need=nid, subject=subject, have=len(ok_here), want=full)
    for status, code, picked in (("dropped", "need_dropped", [n for n in needs if n["status"] == "dropped"]),
                                 ("relaxed", "need_relaxed", [n for n in needs if n["status"] == "current" and n["relaxed"]])):
        if picked:
            finding("warn", code, needs=[f"{n['doc']['class']}:{n['doc']['subject']}" for n in picked])
    looked = {look["ref"] for look in looks}
    unlooked = [f["path"] for f in files if f["sha256"] not in looked]
    if unlooked:
        finding("warn", "need_files_unlooked", files=len(unlooked), sample=unlooked[:5])
    if stale:
        finding("warn", "need_look_stale", looks=stale)
    return {"campaign": campaign, "needs": rows, "asks": asks(rows, records, params, today, read=bool(files or looks)),
            "blocking": [r["id"] for r in rows if r["blocks"]], "findings": findings}


def asks(rows: list[dict], records: dict, params: dict, today: date, read: bool) -> list[dict]:
    """One message per subject, with the items to send now in both languages. Nothing is sent while no folder and no look has been read:
    the needs were computed against nothing. This capability never contacts anyone."""
    groups = defaultdict(list)
    for r in rows:
        if r["state"] in ("missing", "spec", "thin") or (r["state"] == "covered" and r["renews"] and r["answer"]):
            groups[r["subject"]].append(r)
    out = []
    for subject, picked in sorted(groups.items()):
        items = []
        for r in picked:
            spec = CLASSES[r["class"]]
            asked = records.get("ask", {}).get(r["entity"], [])
            reasons = [c["why"] for c in r["candidates"] if c["why"]] if r["state"] == "spec" else []
            tails = {lang: sorted({said(w, lang) for w in reasons}) for lang in ("en", "zh")}
            why = {"en": f" (the one we have: {'; '.join(tails['en'])})" if reasons else "",
                   "zh": f"（现有的一份：{'；'.join(tails['zh'])}）" if reasons else ""}
            if r["renews"]:
                state, rounds = renewal_state(asked, r["answer"], params["renewal_remind_days"], today), len(asked)
                text = {"en": f"when the renewed {r['label']} certificate is out, please send it{why['en']}",
                        "zh": f"「{r['label']}」续期后的新证书出来后，请发给我们{why['zh']}"}
            else:
                state, rounds = ask_state(asked, params["need_ask_wait_days"], today)
                values = {"subject": r["label"], "n": max(r["want"] - r["have"], 1), "px": TH["still_min_px"],
                          "min_s": TH["wide_min_s" if spec["check"] == "wide" else "detail_min_s"], "side": params["photo_min_side_px"]}
                text = {lang: spec["ask"][lang].format(**values, why=why[lang]) for lang in ("en", "zh")}
            items.append({"need": r["id"], "class": r["class"], "who": spec["who"], "blocks": r["blocks"], "state": state, "round": rounds,
                          "send": read and state in ("to_ask", "due"), "entity": r["entity"], "text_en": text["en"], "text_zh": text["zh"]})
        send = [i for i in items if i["send"]]
        label = picked[0]["label"]
        out.append({"subject": subject, "label": label, "blocks": any(r["blocks"] for r in picked), "items": items,
                    "text_en": f"{label}:\n" + "\n".join(f"- {i['text_en']}" for i in send) if send else "",
                    "text_zh": f"{label}：\n" + "\n".join(f"- {i['text_zh']}" for i in send) if send else ""})
    return out
