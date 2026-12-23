#!/usr/bin/env python3
"""scxml_layer.py — the readers correspondence_check.py needs, kept with it while the SCXML machine layer is pending (v0.6.0).

v0.6.0 removed the format tools (format_tables.py, process_view.py, rulings.py; see CHANGELOG 0.6.0). correspondence_check.py stays
until the owner decides whether packs keep machine/*.scxml, and it read three things from those tools. They are here, copied
unchanged from v0.5.80, and nothing else uses them:
  * Proc: one processes/<n>-<slug>.bpmn read as steps, lanes and flows (was process_view.Proc);
  * scxml_rows: the rows a machine/*.scxml says, states, life states, judgement nodes and gates (was format_tables.scxml_rows);
  * madrs, decisions_dir, other_ids, ruling_urls: a pack's ruling files (MADR) and its other ruling sources (was rulings.py).
When the SCXML layer goes, this file goes with correspondence_check.py. Stdlib only.
"""

from __future__ import annotations

import pathlib
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

from format_lib import M, S, fmt, frontmatter, id_list, ruling_entries, ruling_source_names, unquote  # noqa: E402


# ---------------------------------------------------------------- processes/*.bpmn (was process_view.py)

B = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"


PROC_FILE = re.compile(r"^(\d+)-([A-Za-z0-9_.-]+)\.bpmn$")


TASKS = ("task", "userTask", "serviceTask")


STEP_TAGS = TASKS + ("exclusiveGateway", "parallelGateway", "intermediateCatchEvent", "callActivity")


class Proc:
    def __init__(self, path: pathlib.Path):
        m = PROC_FILE.match(path.name)
        if not m:
            raise ValueError(f"{path.name}: 流程文件名要是 <n>-<slug>.bpmn")
        self.stem = path.stem
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as exc:
            raise ValueError(f"{path.name}: XML 不合法：{exc}") from exc
        proc = root.find(B + "process")
        if proc is None:
            raise ValueError(f"{path.name}: 没有 <process>")
        self.pid = proc.get("id", "")
        doc = " ".join((proc.findtext(B + "documentation") or "").split())
        name = (proc.get("name") or "").strip()
        if not name and "：" in doc:
            name, doc = (s.strip() for s in doc.split("：", 1))
        self.title = name or self.stem
        self.summary = doc
        ext = proc.find(B + "extensionElements")
        st = ext.find(M + "status") if ext is not None else None
        self.status = None if st is None else (st.get("value", ""), st.get("by", ""), st.get("date", ""))

        self.lanes: list[tuple[str, list[str]]] = [
            (ln.get("name", ""), [(r.text or "").strip() for r in ln.findall(B + "flowNodeRef")])
            for ln in proc.iter(B + "lane")]
        self.lane_of = {n: i for i, (_, ms) in enumerate(self.lanes) for n in ms}
        self.nodes: dict[str, dict] = {}
        self.order: list[str] = []
        for el in proc:
            tag = el.tag.replace(B, "")
            if not isinstance(el.tag, str) or tag in ("laneSet", "sequenceFlow", "documentation", "extensionElements", "ioSpecification"):
                continue
            x = el.find(B + "extensionElements")
            refs = lambda k, a="ref": [e.get(a, "") for e in (x.findall(M + k) if x is not None else [])]  # noqa: E731
            io = el.find(B + "ioSpecification")
            self.nodes[el.get("id", "")] = dict(
                tag=tag, name=" ".join((el.get("name") or "").split()),
                node=refs("node"), ruling=refs("ruling"), pending=refs("pending", "reason"), fork=refs("fork"),
                gate=refs("gate"), decision=refs("decision"), called=el.get("calledElement", ""),
                inputs=[d.get("name", "") for d in io.findall(B + "dataInput")] if io is not None else [],
                outputs=[d.get("name", "") for d in io.findall(B + "dataOutput")] if io is not None else [],
            )
            self.order.append(el.get("id", ""))
        # 流程地图（12.21）：怎么触发（startEvent 带的事件定义）、收进和交出什么（<process> 一层的 ioSpecification）
        self.triggers: list[dict] = []
        for el in proc.findall(B + "startEvent"):
            kind, body = "human", ""
            for ev, k in (("timerEventDefinition", "timer"), ("conditionalEventDefinition", "condition"), ("messageEventDefinition", "message")):
                d = el.find(B + ev)
                if d is not None:
                    kind = k
                    body = " ".join(("".join(d.itertext())).split())
            self.triggers.append(dict(id=el.get("id", ""), kind=kind, body=body, name=" ".join((el.get("name") or "").split())))
        pio = proc.find(B + "ioSpecification")
        self.takes = [" ".join((d.get("name") or "").split()) for d in pio.findall(B + "dataInput")] if pio is not None else []
        self.gives = [" ".join((d.get("name") or "").split()) for d in pio.findall(B + "dataOutput")] if pio is not None else []
        self.flows = [(f.get("sourceRef", ""), f.get("targetRef", ""), (f.get("name") or "").strip())
                      for f in proc.iter(B + "sequenceFlow")]
        self.flow_ids = [f.get("id", "") for f in proc.iter(B + "sequenceFlow")]
        for s, t, _ in self.flows:
            if s not in self.nodes or t not in self.nodes:
                raise ValueError(f"{path.name}: 连线 {s} → {t} 指向不存在的节点")
        self._rank()

    def step(self, n: str) -> str:
        p = self.pid + "_"
        return n[len(p):] if n.startswith(p) else n

    def _rank(self) -> None:
        """层 = 从开始事件出发的最长路径（往回走的边不算）。DFS 找回边，次序只看文件次序，所以结果是确定的。"""
        out = defaultdict(list)
        for s, t, _ in self.flows:
            out[s].append(t)
        self.back: set[tuple[str, str]] = set()
        state: dict[str, int] = {}

        def dfs(u: str) -> None:
            state[u] = 1
            for v in out[u]:
                if state.get(v) == 1:
                    self.back.add((u, v))
                elif v not in state:
                    dfs(v)
            state[u] = 2

        sys.setrecursionlimit(max(1000, 4 * len(self.order) + 100))
        for n in [n for n in self.order if self.nodes[n]["tag"] == "startEvent"] + self.order:
            if n not in state:
                dfs(n)
        self.rank = {n: 0 for n in self.order}
        for _ in self.order:
            changed = False
            for s, t, _n in self.flows:
                if (s, t) not in self.back and self.rank[t] < self.rank[s] + 1:
                    self.rank[t] = self.rank[s] + 1
                    changed = True
            if not changed:
                break

    def lane(self, n: str, seen: frozenset = frozenset()) -> int:
        """网关和事件不在泳道里：放到第一个进来的、再不然第一个出去的邻居所在的泳道。"""
        if n in self.lane_of:
            return self.lane_of[n]
        for s, t, _ in self.flows:
            if t == n and s in self.lane_of:
                return self.lane_of[s]
        for s, t, _ in self.flows:
            if s == n and t in self.lane_of:
                return self.lane_of[t]
        for s, t, _ in self.flows:
            if t == n and s not in seen and s != n:
                return self.lane(s, seen | {n})
        return 0

    def steps(self) -> list[str]:
        idx = {n: i for i, n in enumerate(self.order)}
        return sorted((n for n in self.order if self.nodes[n]["tag"] in STEP_TAGS),
                      key=lambda n: (self.rank[n], idx[n]))


# ---------------------------------------------------------------- machine/*.scxml (was format_tables.py)

UG_TAGS = {  # ug 元素 → 种类
    "region": "region", "clue": "fact_clues", "clue-source": "clues", "gate": "gates", "event": "events",
    "action": "actions", "routine": "routines", "start": "starts", "question": "life_nodes", "expect": "expects",
}


# 标准元素上，列的值写在哪个 ug 属性（默认同名）
ALIAS = {
    "states": {"number": "n"},
    "life_states": {"number": "n"},
    "transitions": {},
    "life_edges": {"edge": "id"},
    "triggers": {"trigger": "trigger"},
}


COND = re.compile(r"^\s*([^\s=]+)\s*===\s*'([^']*)'\s*$")


NONE = ("-", "—")   # a hand-written cell that says「没有」: agrees with a derived cell that is empty


class ModelError(ValueError):
    pass


def local(tag: str) -> str:
    return tag.rpartition("}")[2] if isinstance(tag, str) else ""


def is_ug(el: ET.Element) -> bool:
    return isinstance(el.tag, str) and el.tag.startswith(M)


def decode_cond(cond: str) -> str:
    """ECMAScript cond `a === 'b' && c === 'd'` → guard `a=b;c=d`."""
    if not cond.strip():
        return ""
    out = []
    for clause in cond.split("&&"):
        m = COND.match(clause)
        if not m:
            raise ModelError(f"cond 反译不了：{cond!r}（只认 `字段 === '值'` 用 && 连起来；别的写法在元素上写 ug:guard）")
        out.append(f"{m.group(1)}={m.group(2)}")
    return ";".join(out)


def _guard_cells(guard: str) -> set[str]:
    return {c.strip().replace(" ", "") for c in guard.split(";") if c.strip()}


class Row:
    def __init__(self, kind: str, region: str | None, cells: dict[str, str], order: str | None, src: pathlib.Path,
                 el: ET.Element, std: bool):
        self.kind, self.region, self.cells, self.src, self.el, self.std = kind, region, cells, src, el, std
        self.order = int(order) if order not in (None, "") else None
        self.seq = 0
        self.derived: set[str] = set()   # cells the tool derives that a hand-written ug:<列> must agree with (v0.3.2)
        self.standard: dict[str, str] = {}   # cells a standard attribute gives, ahead of any ug one (v0.5.3: <decision label> → zh)

    def value(self, col: str) -> str:
        """The cell: what the element writes for it (ug:<col> on a standard element, <col> on a ug one), else what its place says.
        A column declared `name=source` is headed `name` and, when the element writes no ug:<name>, takes the derived cell `source`."""
        name, _, source = col.partition("=")
        if (source or name) in self.standard:
            return self.standard[source or name]
        got = self.el.get(M + ALIAS.get(self.kind, {}).get(name, name)) if self.std else self.el.get(name)
        if got is not None:
            derived, said = self.cells.get(source or name, ""), got.strip()
            if (source or name) in self.derived and said != derived and not (derived == "" and said in NONE):
                raise ModelError(f"{self.src.name}: {self.kind} 的一行（{self.cells.get('id') or self.cells.get('state', '?')}）"
                                 f"写了 ug:{name}={got!r}，可它推出来是 {derived!r}（两处写成一样，或删掉 ug:{name}）")
            return got
        cell = self.cells.get(source or name, "")
        if isinstance(cell, ModelError):
            raise cell   # v0.5.7: a cond that does not decode fails only when a flat table asks for this cell
        return cell


class Flat:
    def __init__(self, el: ET.Element, src: pathlib.Path):
        self.kind = el.get("kind", "")
        self.columns = el.get("columns", "").split()   # a column is `name`, or `name=source`: headed name, filled from cell source
        self.path = el.get("path") or None
        self.each = el.get("each") or None
        self.regions = el.get("regions", "").split()
        self.src = src
        if not self.kind or not self.columns:
            raise ModelError(f"{src.name}: <ug:flat> 要有 kind 和 columns")
        if any(c.startswith("=") or c.endswith("=") or c.count("=") > 1 for c in self.columns):
            raise ModelError(f"{src.name}: <ug:flat kind={self.kind!r}> 的列 {self.columns} 里有写不全的 `列=来源`")
        if self.each and "{region}" not in self.each:
            raise ModelError(f"{src.name}: <ug:flat kind={self.kind!r}> 的 each 要含 {{region}}")


def _row_order(el: ET.Element, std: bool) -> str | None:
    return el.get(M + "row") if std else el.get("row")


def scxml_rows(path: pathlib.Path, fresh: bool) -> tuple[list[Row], list[Flat]]:
    root = ET.parse(path).getroot()
    rows: list[Row] = []
    flats: list[Flat] = []

    def ug_row(el: ET.Element, region: str | None, extra: dict[str, str]) -> None:
        kind = UG_TAGS.get(local(el.tag))
        if kind is None:
            return
        cells = dict(extra)
        reg = el.get("region") or extra.get("region") or None
        rows.append(Row(kind, reg, cells, _row_order(el, False), path, el, False))

    def agree(el: ET.Element, pre: str, history: str, parent_row: bool) -> None:
        """A verbatim ug:to / ug:kind / ug:from must not contradict the standard attributes it sits beside: otherwise a hand
        edit of target, or moving the transition, would leave the flat table saying the old thing (C8 could not see it)."""
        target, rid = el.get("target"), el.get(M + "id") or el.get(M + "trigger") or "?"
        to, kind, frm = el.get(M + "to"), el.get(M + "kind"), el.get(M + "from")
        if to is not None and target:
            local_target = "@history" if target == history else target.removeprefix(pre)
            if not (to == local_target or (local_target == "@history" and to.startswith("@history"))):
                raise ModelError(f"{path.name}: 迁移 {rid} 的 ug:to={to!r} 与 target={target!r} 说的不一样（两处写成一样，或删掉 ug:to）")
        if (kind in ("ignore", "refuse") and target) or (kind in ("move", "act") and not target and to is None):
            raise ModelError(f"{path.name}: 迁移 {rid} 的 ug:kind={kind!r} 与{'有' if target else '没有'} target 对不上"
                             "（ignore / refuse 没有 target；move / act 有 target，或用 ug:to 写明去哪，如 *）")
        if frm is not None and parent_row:
            raise ModelError(f"{path.name}: 迁移 {rid} 写了 ug:from={frm!r}，却放在一个状态里（from 由它所在的状态给出；"
                             "from 不是状态的迁移放在容器上）")

    def transition(el: ET.Element, parent: ET.Element, region: str | None, level: str | None, parent_row: bool) -> None:
        pid = parent.get("id", "")
        target = el.get("target")
        if el.get("event") is not None:
            agree(el, (level or region or "") + ".", (level or region or "") + ".history", parent_row and bool(level))
        raises = "|".join(r.get("event", "") for r in el.findall(S + "raise"))
        if el.get("event") is None:                                   # a trigger: an eventless transition on a region
            fact, when = "", ""
            if el.get("cond") and (el.get(M + "fact") is None or el.get(M + "when") is None):
                try:
                    g = decode_cond(el.get("cond", ""))
                except ModelError as exc:
                    g, fact, when = "", exc, exc   # v0.5.7: raised only when a flat table asks for the cell (Row.value)
                if g and ";" not in g:
                    fact, when = g.split("=", 1)
            cells = {"region": region or "", "fact": fact, "when": when, "event": raises}
            rows.append(Row("triggers", region, cells, _row_order(el, True), path, el, True))
            return
        if level:
            pre = level + "."
            frm = pid[len(pre):] if parent_row and pid.startswith(pre) else ""
            if target == level + ".history":
                to = "@history"
            elif target:
                to = target[len(pre):] if target.startswith(pre) else target
            else:
                to = frm
            kind = ("act" if target == pid else "move") if target else ""
            cells = {"node": el.get("event", ""), "from": frm, "to": to, "kind": kind}
            reg = el.get(M + "region") or None
            rows.append(Row("life_edges", reg, cells, _row_order(el, True), path, el, True))
            return
        pre = (region or "") + "."
        frm = pid[len(pre):] if pid.startswith(pre) else pid
        if target == (region or "") + ".history":
            to = "@history"
        elif target:
            to = target[len(pre):] if target.startswith(pre) else target
        else:
            to = frm
        kind = ("act" if target == pid else "move") if target else ""
        try:
            guard = decode_cond(el.get("cond", "")) if el.get("cond") and el.get(M + "guard") is None else ""
        except ModelError as exc:
            guard = exc   # v0.5.7: raised only when a flat table asks for the guard cell (Row.value)
        if el.get(M + "guard") is not None and el.get("cond") and COND.match(el.get("cond", "").split("&&")[0]):
            try:
                said = decode_cond(el.get("cond", ""))
            except ModelError:
                said = None   # v0.5.7: a hand-written ug:guard is there exactly for a cond that does not decode — nothing to compare
            if said is not None and _guard_cells(el.get(M + "guard", "")) != _guard_cells(said):
                raise ModelError(f"{path.name}: 迁移 {el.get(M + 'id')} 的 ug:guard 与 cond 说的不一样（两处写成一样，或删掉 ug:guard）")
        reopens = "|".join(r.get("ref", "") for r in el.findall(M + "reopens"))
        cells = {"id": el.get(M + "id", ""), "region": region or "", "from": frm, "event": el.get("event", ""), "to": to,
                 "kind": kind, "guard": guard, "emits": raises, "reopens": reopens}
        rows.append(Row("transitions", region, cells, _row_order(el, True), path, el, True))
        for a in el.findall(M + "action"):
            ug_row(a, region, {"id": el.get(M + "id", ""), "region": region or ""})

    def visit(el: ET.Element, parent: ET.Element, region: str | None, level: str | None, parent_row: bool) -> None:
        if is_ug(el):
            if local(el.tag) == "flat":
                flats.append(Flat(el, path))
            else:
                ug_row(el, region, {})
            return
        tag = local(el.tag)
        if tag == "state":
            of = el.get(M + "of")
            if of == "region":
                for c in el:
                    visit(c, el, el.get("id"), None, False)
                return
            if of == "level":
                for c in el:
                    visit(c, el, region, el.get("id"), False)
                return
            if of == "root":
                for c in el:
                    visit(c, el, region, level, False)
                return
            sid = el.get("id", "")
            if level:
                pre = level + "."
                cells = {"id": sid, "level": level, "state": sid[len(pre):] if sid.startswith(pre) else sid}
                rows.append(Row("life_states", el.get(M + "region") or None, cells, _row_order(el, True), path, el, True))
            else:
                pre = (region or "") + "."
                cells = {"id": sid, "region": region or "", "state": sid[len(pre):] if sid.startswith(pre) else sid,
                         "initial": "yes" if parent.get("initial") == sid else "no"}
                rows.append(Row("states", region, cells, _row_order(el, True), path, el, True))
            for c in el:
                visit(c, el, region, level, True)
            return
        if tag == "parallel":
            for c in el:
                visit(c, el, region, level, False)
            return
        if tag == "transition":
            transition(el, parent, region, level, parent_row)
            return
        if tag == "datamodel":
            for d in el:
                if local(d.tag) != "data":
                    visit(d, el, region, level, False)
                    continue
                if any(k.startswith(M) for k in d.attrib):
                    reg = d.get(M + "region") or None
                    rows.append(Row("facts", reg, {"fact": d.get("id", "")}, _row_order(d, True), path, d, True))
                for c in d:
                    if is_ug(c) and local(c.tag) == "clue":
                        ug_row(c, region, {"fact": d.get("id", "")})
            return
        # history, raise, final, initial and the rest hold no row

    top_region = root.get("name") if root.get(M + "of") == "region" else None
    for c in root:
        visit(c, root, top_region, None, False)
    came: dict[tuple[str | None, str], list[str]] = {}   # (region, state) → the states a move comes from, in document order
    for r in rows:
        if r.kind == "transitions" and r.cells["kind"] == "move" and r.cells["to"] != "@history":
            came.setdefault((r.region, r.cells["to"]), [])
            if r.cells["from"] not in came[(r.region, r.cells["to"])]:
                came[(r.region, r.cells["to"])].append(r.cells["from"])
    for r in rows:
        if r.kind == "states":
            r.cells["from"] = "|".join(came.get((r.region, r.cells["state"]), []))
            r.derived.add("from")
    return rows, flats


# ---------------------------------------------------------------- ruling files (was rulings.py)

FILE = re.compile(r"^(R\d+)-[a-z0-9][a-z0-9-]*\.md$")


def decisions_dir(pack: pathlib.Path) -> pathlib.Path:
    for name in ruling_source_names(pack):
        if (pack / name).is_dir():
            return pack / name
    return pack / "docs" / "decisions"


class Madr:
    def __init__(self, path: pathlib.Path):
        self.path = path
        text = path.read_text(encoding="utf-8")
        self.front = frontmatter(text)
        m = FILE.match(path.name)
        self.file_id = m.group(1) if m else ""
        self.id = self.front.get("id", "")
        self.aliases = id_list(self.front.get("aliases", ""))
        self.supersedes = id_list(self.front.get("supersedes", ""))
        self.status = self.front.get("status", "")
        self.date = self.front.get("date", "")
        self.words = unquote(self.front.get("owner-words", ""))
        t = re.search(r"^# (.+)$", text, re.M)
        self.title = t.group(1).strip() if t else ""


def madrs(pack: pathlib.Path) -> list[Madr]:
    d = decisions_dir(pack)
    return [Madr(p) for p in sorted(d.glob("R[0-9]*.md"))] if d.is_dir() else []


def other_ids(pack: pathlib.Path) -> set[str]:
    """Ruling ids of the pack's other configured sources (a register, ROADMAP rows): a MADR may supersede one of those."""
    got: set[str] = set()
    d = decisions_dir(pack)
    for name in ruling_source_names(pack):
        src = pack / name
        if src.exists() and src != d:
            got |= {rid for rid, *_ in ruling_entries(src)}
    return got


def ruling_urls(pack: pathlib.Path) -> list[tuple[re.Pattern, str]]:
    return [(re.compile(p), t) for p, t in fmt(pack).get("ruling_urls") or []]
