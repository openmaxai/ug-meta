#!/usr/bin/env python3
"""correspondence_check.py — 对应规则 C1–C4、断点、矛盾的检查器，和 docs/workflows/README.md 的唯一写者（协议仓库，v0.2.0）。

v0.1.x 里 C1–C4 住在各包自己的流程检查器（meta-ads 的 tools/workflow_check.py），它读 tools/machine_map.py，后者又读包的代码和 kit。
v0.2.0 把它们搬进协议：本文件**只读标准文件**——processes/*.bpmn、machine/*.scxml、decisions/*.dmn、docs/decisions/R<n>-*.md（加
`[format] ruling_urls` 的外链）——不读代码、不读登记表，也不再给节点标「已建／部分／未建」（那是代码的状态，协议仓库看不到代码）。

规则（协议第 4 节）：
  C1  每个 task 至少一个 <ug:node ref>，每个 ref 是某个 machine/*.scxml 里元素的 id 或 ug:id，或形如「<迁移 ug:id>:<动词>」的
      <ug:action id>（一条迁移带多个动作，v0.3.1）；<ug:decision ref> 解析到
      decisions/<ref>.dmn；<ug:gate ref> 解析到某个 SCXML 的 <ug:gate gate="<ref>">，或一张叫这个名字的 DMN 决策表。
      没有 ug:node 的 task 是断点：它的 <documentation> 问负责人一句话，以「？」结尾，不带 id 和 issue 号。
  C2  每个 task 带一个现行的 <ug:ruling ref>，或 <ug:pending>。ref 是裁决文件的 id 或别名（旧号）、`[format] rulings` 列的其它来源
      （还留着的登记表、ROADMAP 行）的 id，或匹配 `[format] ruling_urls` 的外部裁决；被别的文件 supersedes 的裁决不是现行的。
  C3  现行裁决没有被任何一步、任何模型元素（DMN 规则、SCXML 元素）引用的，列在 README「没归页的决定」。只列，不拦。
  C4  机器上的节点没有任何一步落在上面的，列在 README「未覆盖」。只列，不拦。机器上的节点 = 区的状态（顶层区的是「账户阶段」，
      子区的是「子机状态」）、生命状态、判断节点（<ug:question node>）、决策（decisions/<键>）、闸（gates/<闸>）。一个 ref 落在它本身，
      或去掉末段后最近的那个节点上（`ad.close_off_window.finding` 落在判断节点 `ad.close_off_window`）；只落在区或生命层的容器上的不算。
      README 里节点的名字是它的显示名 zh（§2.5 的 label 语法；决策是 DMN 的 <description>）；判断节点没写 zh 时用 id（v0.5.3：
      不再读问句 question_zh / question，C9 不收它们）。
  矛盾 一步站在它的第一个节点上；两条流程站在同一个节点上、连线文字相同（或都没写）时，接下来的步骤没有一个共同节点 = 矛盾。
      没有节点、或停在原节点的步骤跳过去看下一步；决策和闸不算站的位置。
另有两条形状检查（照旧）：每条流程有 <ug:status>；步骤和连线的文字里不带 id、反引号、issue 号；task 在某条泳道里、有名字。

拦（退出码 1）：C1、C2、形状；README 与生成的不一致也算（--check）。C3、C4 只写进 README。矛盾默认也只写进 README
（`[format] contradictions = "list"`，同 v0.1.x 的 workflow_check.py）；包把矛盾清到 0 之后写 `contradictions = "block"`，矛盾就拦。

用法：
  python3 <协议仓库>/tools/correspondence_check.py --pack-root <包根> [--check]
  不带 --check：检查，并写 docs/workflows/README.md（没有 processes/*.bpmn 的包什么都不写）。
退出码：0 全过；1 有失败或 README 走样；2 用法错。
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import scxml_layer as layer  # noqa: E402  (v0.6.0: Proc, scxml_rows and the ruling readers of the removed format tools)
import format_lib  # noqa: E402
from format_lib import VENDOR_DIR, D, M, S, fmt  # noqa: E402

PAGE = "docs/workflows/README.md"
KIND = {"exclusiveGateway": "（判断）", "parallelGateway": "（同时都做）", "intermediateCatchEvent": "（等）"}
KINDS = ("账户阶段", "子机状态", "生命状态", "判断节点", "决策", "闸")
NOT_A_PLACE = ("决策", "闸")
GEN_MARK = "<!-- 本页由 correspondence_check.py 生成，不要手改"


class Step:
    def __init__(self, sid: str, what: str, who: str, tag: str, question: str, refs: list[str], rulings: list[str],
                 pending: list[str], gates: list[str], decisions: list[str], order: list[tuple[str, str]]):
        self.id, self.what, self.who, self.tag, self.question = sid, what, who, tag, question
        self.refs, self.rulings, self.pending, self.gates, self.decisions, self.order = refs, rulings, pending, gates, decisions, order
        self.nodes: list[str] = []

    @property
    def task(self) -> bool:
        return self.tag in layer.TASKS


class Workflow:
    def __init__(self, stem: str):
        self.stem, self.file, self.title, self.status = stem, f"{stem}.md", stem, ""
        self.steps: dict[str, Step] = {}
        self.edges: list[tuple[str, str, str]] = []
        self.errors: list[str] = []


def parse(path: pathlib.Path) -> Workflow:
    w = Workflow(path.stem)
    try:
        p = layer.Proc(path)
    except ValueError as exc:
        w.errors.append(str(exc))
        return w
    w.title = p.title
    if p.status is None:
        w.errors.append("流程上没有 <ug:status>")
    else:
        value, by, date = p.status
        who = " ".join(x for x in (by, date) if x)
        w.status = value + (f"（{who}）" if who else "")
    els = {el.get("id", ""): el for el in ET.parse(path).getroot().iter() if el.get("id")}
    for n in p.steps():
        d, sid = p.nodes[n], p.step(n)
        who = p.lanes[p.lane_of[n]][0] if n in p.lane_of else ""
        doc = " ".join((els[n].findtext(layer.B + "documentation") or "").split())
        ext = els[n].find(layer.B + "extensionElements")
        order = [(e.tag[len(M):], e.get("ref", "")) for e in (ext if ext is not None else [])
                 if e.tag in (M + "node", M + "gate", M + "decision")]
        w.steps[sid] = Step(sid, d["name"] or KIND.get(d["tag"], ""), who, d["tag"], doc, d["node"], d["ruling"], d["pending"],
                            d["gate"], d["decision"], order)
    w.edges = [(p.step(s), p.step(t), label) for s, t, label in p.flows]
    return w


# ---------------------------------------------------------------------------
# the machine, from the standard files only

class Node:
    def __init__(self, nid: str, kind: str, zh: str):
        self.id, self.kind, self.zh = nid, kind, zh


class Machine:
    def __init__(self, pack: pathlib.Path):
        self.ids: set[str] = set()          # every SCXML id / ug:id a ug:node may name
        self.boxes: set[str] = set()        # region and level containers: they add up others, cover nothing
        self.nodes: dict[str, Node] = {}
        self.gates: set[str] = set()
        self.decisions: set[str] = set()
        fresh = bool(fmt(pack).get("fresh", True))
        moves: set[str] = set()             # transition ug:ids
        actions: set[str] = set()           # <ug:action id> — named when it is <transition ug:id>:<verb> (第 11 节，v0.3.1)
        for f in sorted((pack / "machine").glob("*.scxml")):
            root = ET.parse(f).getroot()
            top = root.get("name") if root.get(M + "of") == "region" else None
            for el in root.iter():
                self.ids |= {x for x in (el.get("id"), el.get(M + "id")) if x and el.tag.startswith("{") and not el.tag.startswith(M)}
                if el.tag == S + "transition" and el.get(M + "id"):
                    moves.add(el.get(M + "id"))
                elif el.tag == M + "action" and el.get("id"):
                    actions.add(el.get("id"))
                if el.get(M + "of") in ("region", "level", "root") and el.get("id"):
                    self.boxes.add(el.get("id"))
            rows, _ = layer.scxml_rows(f, fresh)
            for r in rows:
                if r.kind == "states":
                    self.add(r.value("id"), "账户阶段" if r.region == top else "子机状态", r.value("zh"))
                elif r.kind == "life_states":
                    self.add(r.value("id"), "生命状态", r.value("zh"))
                elif r.kind == "life_nodes":
                    self.add(r.value("node"), "判断节点", r.value("zh") or r.value("node"))   # 显示名 zh，没有就 id（v0.5.3）
                elif r.kind == "gates":
                    g = r.value("gate")
                    if g:
                        self.gates.add(g)
                        self.add(f"gates/{g}", "闸", r.value("zh") if r.value("reason") == "*" else self.nodes.get(f"gates/{g}", Node("", "", "")).zh)
        self.ids |= {a for a in actions if a.partition(":")[2] and a.rpartition(":")[0] in moves}
        for f in format_lib.dmn_files(pack):   # decisions/ and server/decisions/ (12.22)
            root = ET.parse(f).getroot()
            for dec in root.findall(D + "decision"):
                key = dec.get("name", "")
                if key:
                    self.decisions.add(key)
                    self.add(f"decisions/{key}", "决策", dec.findtext(D + "description") or "")

    def add(self, nid: str, kind: str, zh: str) -> None:
        if nid and nid not in self.nodes:
            self.nodes[nid] = Node(nid, kind, zh)

    def landing(self, ref: str) -> str | None:
        x = ref
        while x:
            if x in self.nodes:
                return x
            if x in self.boxes:
                return None
            x = x.rpartition(".")[0]
        return None


def land(w: Workflow, m: Machine) -> Workflow:
    for s in w.steps.values():
        order = s.order or ([("node", r) for r in s.refs] + [("gate", g) for g in s.gates] + [("decision", k) for k in s.decisions])
        got = [m.landing(r) if kind == "node" else f"{'gates' if kind == 'gate' else 'decisions'}/{r}" for kind, r in order]
        s.nodes = list(dict.fromkeys(g for g in got if g and g in m.nodes))
    return w


def workflows(pack: pathlib.Path, m: Machine) -> list[Workflow]:
    return [land(parse(f), m) for f in sorted((pack / "processes").glob("*.bpmn"))]


# ---------------------------------------------------------------------------
# the rulings

class Ruling:
    def __init__(self, rid: str, date: str, in_force: bool, link: str, replaced_by: list[str], external: bool = False):
        self.id, self.date, self.in_force, self.link, self.replaced_by, self.external = rid, date, in_force, link, replaced_by, external

    def line(self) -> str:
        return f"[{self.id}]({self.link})（{self.date or '外部'}）"


class Rulings:
    def __init__(self, pack: pathlib.Path):
        self.files = layer.madrs(pack)
        self.by: dict[str, Ruling] = {}
        replaced: dict[str, list[str]] = {}
        names = {f.id: f for f in self.files} | {a: f for f in self.files for a in f.aliases}
        for f in self.files:
            for s in f.supersedes:
                replaced.setdefault(names[s].id if s in names else s, []).append(f.id)
        d = layer.decisions_dir(pack)
        for f in self.files:
            r = Ruling(f.id, f.date, f.status == "accepted" and not replaced.get(f.id),
                       f"../{d.relative_to(pack / 'docs').as_posix()}/{f.path.name}" if d.is_relative_to(pack / "docs")
                       else f.path.relative_to(pack).as_posix(), replaced.get(f.id, []))
            for key in [f.id, *[a for a in f.aliases if a != "R+"]]:
                self.by.setdefault(key, r)
        self.urls = layer.ruling_urls(pack)
        for rid in sorted(layer.other_ids(pack)):          # a register row or a ROADMAP row the pack still names in [format] rulings
            if not rid.startswith("R+@"):
                self.by.setdefault(rid, Ruling(rid, "", not replaced.get(rid), "", replaced.get(rid, [])))

    def resolve(self, ref: str) -> Ruling | None:
        if ref in self.by:
            return self.by[ref]
        for rx, tmpl in self.urls:
            mt = rx.search(ref)
            if mt:
                r = Ruling(ref, "", True, tmpl.format(mt.group(0), *mt.groups(), id=ref), [], True)
                self.by[ref] = r
                return r
        return None

    def current(self) -> list[Ruling]:
        return [self.by[f.id] for f in self.files if self.by[f.id].in_force]


def model_citations(pack: pathlib.Path) -> set[str]:
    """Rulings cited by a DMN rule or an SCXML element (C3 counts them as placed: they govern a node of the machine)."""
    got = set()
    for f in [*format_lib.dmn_files(pack), *sorted((pack / "machine").glob("*.scxml"))]:
        got |= {x.get("ref", "") for x in ET.parse(f).getroot().iter(M + "ruling")}
    return got


# ---------------------------------------------------------------------------
# the rules

def problems(flows: list[Workflow], m: Machine, rs: Rulings) -> list[str]:
    out: list[str] = []
    ids = [i for i in m.nodes if re.search(r"[./:+]", i)]
    for w in flows:
        mine = list(w.errors)
        for words in [*(s.what for s in w.steps.values()), *(x for _, _, x in w.edges)]:
            if "`" in words or re.search(r"#\d", words) or any(i in words for i in ids):
                mine.append(f"步骤或连线的文字里写了 id，只许写业务话：`{words}`")
        for s in w.steps.values():
            if s.task and not s.who:
                mine.append(f"{s.id}: task 不在任何泳道里")
            if not s.what:
                mine.append(f"{s.id}: 步骤没有文字")
            if s.task and not s.refs and (not s.question.endswith("？") or re.search(r"`|#\d", s.question)):
                mine.append(f"{s.id}: 没有 ug:node 的 task 是断点，它的 <documentation> 要问一句以「？」结尾的话，不带 id 和 issue 号（C1）")
            mine += [f"{s.id}: ug:node `{r}` 不是 machine/*.scxml 的 id（C1）" for r in s.refs if r not in m.ids]
            mine += [f"{s.id}: ug:gate `{g}` 解析不到（SCXML 的 <ug:gate gate> 或同名 DMN）（C1）" for g in s.gates
                     if g not in m.gates and g not in m.decisions]
            mine += [f"{s.id}: ug:decision `{k}` 解析不到 decisions/{k}.dmn（C1）" for k in s.decisions if k not in m.decisions]
            if s.task and not s.rulings and not s.pending:
                mine.append(f"{s.id}: 没有 ug:ruling 也没有 ug:pending（C2）")
            got = []
            for ref in s.rulings:
                r = rs.resolve(ref)
                if r is None:
                    mine.append(f"{s.id}: `{ref}` 不是裁决（裁决文件的 id 或别名，或 [format] ruling_urls 认的外部裁决；只写 id）（C2）")
                elif not r.in_force:
                    mine.append(f"{s.id}: {r.id} 已被 {', '.join(r.replaced_by) or '?'} 取代，引现行的那条（C2）")
                else:
                    got.append(ref)                         # as written: an old id and the R id it became are two refs
            mine += [f"{s.id}: {i} 引了两次" for i in sorted({i for i in got if got.count(i) > 1})]
        out += [f"{w.file}: {x}" for x in mine]
    return out


def break_points(flows: list[Workflow]) -> list[tuple[Workflow, Step]]:
    return [(w, s) for w in flows for s in w.steps.values() if s.task and not s.refs]


def pending(w: Workflow) -> list[Step]:
    return [s for s in w.steps.values() if s.pending]


def unplaced(flows: list[Workflow], rs: Rulings, pack: pathlib.Path) -> list[Ruling]:
    seen = {r.id for w in flows for s in w.steps.values() for ref in s.rulings if (r := rs.resolve(ref))}
    seen |= {r.id for ref in model_citations(pack) if (r := rs.resolve(ref))}
    return [r for r in rs.current() if r.id not in seen]


def uncovered(flows: list[Workflow], m: Machine) -> list[str]:
    seen = {n for w in flows for s in w.steps.values() for n in s.nodes}
    return [i for i in m.nodes if i not in seen]


def nexts(w: Workflow, m: Machine) -> dict[str, dict[str, tuple[set[str], str, str]]]:
    out: dict[str, dict[str, tuple[set[str], str, str]]] = {}
    after: dict[str, list[tuple[str, str]]] = {}
    for a, b, label in w.edges:
        after.setdefault(a, []).append((b, label))
    for s in w.steps.values():
        if not s.nodes or m.nodes[s.nodes[0]].kind in NOT_A_PLACE:
            continue
        here, todo, seen = s.nodes[0], list(after.get(s.id, [])), set()
        while todo:
            sid, label = todo.pop(0)
            t = w.steps.get(sid)
            if t is None or (sid, label) in seen:
                continue
            seen.add((sid, label))
            if not t.nodes or t.nodes[0] == here:
                todo += [(b, label or more) for b, more in after.get(sid, [])]
                continue
            got, first, then = out.setdefault(here, {}).get(label, (set(), s.id, sid))
            out[here][label] = (got | set(t.nodes), first, then)
    return out


def contradictions(flows: list[Workflow], m: Machine) -> list[dict]:
    every = [(w, nexts(w, m)) for w in flows]
    out = []
    for n, (a, mine) in enumerate(every):
        for b, theirs in every[n + 1:]:
            for node in sorted(set(mine) & set(theirs)):
                for label in sorted(set(mine[node]) & set(theirs[node])):
                    x, y = mine[node][label], theirs[node][label]
                    if not x[0] & y[0]:
                        out.append({"node": node, "label": label, "a": (a, x[1], x[2]), "b": (b, y[1], y[2])})
    return out


# ---------------------------------------------------------------------------
# the README

def render(pack: pathlib.Path, flows: list[Workflow], m: Machine, rs: Rulings) -> str:
    loose = unplaced(flows, rs, pack)
    breaks, clash, left = break_points(flows), contradictions(flows, m), uncovered(flows, m)
    link = lambda w: f"[{w.title}]({w.file})"  # noqa: E731
    box = lambda w, sid: w.steps[sid].what  # noqa: E731
    out = [f"{GEN_MARK}：processes/*.bpmn、machine/*.scxml、decisions/*.dmn、docs/decisions/ 是它的源。 -->",
           "# 业务流程：负责人看和改的这一层", "",
           "[![流程地图](map.svg)](map.svg)", "",
           "↑ 流程地图：按怎么触发分组，线上写一条流程交给另一条的东西（`" + VENDOR_DIR + "/tools/process_view.py` 生成，不手改）。", "",
           f"每条流程只有一份手写的模型：`processes/<n>-<slug>.bpmn`；各流程页（和它的泳道图）是 `{VENDOR_DIR}/tools/process_view.py` "
           f"从 BPMN 生成的视图，本页是 `{VENDOR_DIR}/tools/correspondence_check.py` 从 BPMN、SCXML、DMN 和裁决文件生成的，都不手改。"
           "负责人要改流程，直接说（或改 BPMN），改完重新生成。",
           "每一步的「依据」写管它的现行决定：只写编号，链到 docs/decisions/ 里那条决定的文件，原话和出处只在那个文件里；"
           "还没找到的写「待定」；被取代的决定折在各页最底下。", "",
           f"**断点 {len(breaks)} 个 · 矛盾 {len(clash)} 处 · 机器上有、流程里没有的节点 {len(left)} 个（共 {len(m.nodes)} 个） · "
           f"待定的步骤 {sum(len(pending(w)) for w in flows)} 个 · 没归页的决定 {len(loose)} 条**", "",
           "## 要你回答的问题（断点：流程里有这一步，机器上没有）", ""]
    out += [f"- {link(w)}「{box(w, s.id)}」——{s.question}" for w, s in breaks] or ["暂无。"]
    out += ["", "## 矛盾（两条流程对同一步之后做什么说法不一）", ""]
    for c in clash:
        (a, s, t), (b, u, v) = c["a"], c["b"]
        when = f"（{c['label']}时）" if c["label"] else ""
        out.append(f"- 「{box(a, s)}」之后{when}：{link(a)}接着是「{box(a, t)}」，{link(b)}在「{box(b, u)}」之后接着是「{box(b, v)}」，以哪个为准？")
    if not clash:
        out.append("暂无。")
    out += ["", "## 各条流程", "",
            "BPMN 里写的机器节点是 `machine/*.scxml` 的 id，落到机器上它所在的那个节点（如 `ad.close_off_window.finding` 落在判断节点 "
            "`ad.close_off_window`）；只落在区或生命层容器上的不算。", "",
            "| 流程 | 状态 | 步骤 | 断点 | 待定 | 节点 |", "| --- | --- | --- | --- | --- | --- |"]
    for w in flows:
        named = {n for s in w.steps.values() for n in s.nodes}
        out.append(f"| {link(w)} | {w.status} | {len(w.steps)} | {sum(s.task and not s.refs for s in w.steps.values())} | "
                   f"{len(pending(w))} | {len(named)} |")
    out += ["", "## 没归页的决定（现行的决定，没有哪一步、哪个模型元素引它）", "",
            "每条一行：决定编号和日期，链到它的文件（原话和出处在文件里）。这里的决定要么还没挂到它管的那一步，要么管的东西还不在模型里。", ""]
    out += [f"- {r.line()}" for r in loose] or ["暂无。"]
    out += ["", "## 未覆盖：机器上有、哪条流程都没用到的节点", "",
            "要么还缺一条业务流程，要么某条流程漏了一步，要么这个节点不该在机器上。区和生命层的容器只是里面节点的合计，不单独算。", "",
            "<details><summary>按种类列出（给专员和开发看）</summary>", "", "| 种类 | 节点 |", "| --- | --- |"]
    for kind in KINDS:
        out += [f"| {kind} | {m.nodes[i].zh.replace('|', '/')} `{i}` |" for i in left if m.nodes[i].kind == kind]
    out += ["", "</details>", "", "## 怎么算的", "", "| 名称 | 规则 |", "| --- | --- |",
            "| 步骤 | BPMN 里的一个 task、网关或等待（流程页步骤表的一行） |",
            "| 断点 | BPMN 里没有 `ug:node` 的 task；要问你的那句话写在它的 `<documentation>` 里 |",
            "| 节点 | 机器上的区状态、生命状态、判断节点（`<ug:question>`）、决策表（`decisions/<键>`）、闸（`gates/<闸>`） |",
            "| 未覆盖 | 机器上的节点，没有任何一步落在它上面 |",
            "| 待定 | 带 `ug:pending` 的步骤：还没有找到管它的现行决定，或者一个未了结的 issue 还没定它 |",
            "| 没归页的决定 | 现行（没被取代）的裁决文件，没有任何一步、DMN 规则或 SCXML 元素的 `ug:ruling` 引它 |",
            "| 矛盾 | 两条流程的某一步站在同一个节点上（它落在的第一个节点），在连线文字相同（或都没写字）的情况下，接下来的步骤没有一个共同节点。"
            "没有节点的步骤和停在原节点的步骤会跳过去看下一步；决策表和闸不算站的位置 |", ""]
    return "\n".join(out)


def run(pack: pathlib.Path) -> tuple[list[str], str | None, dict]:
    """→ (hard problems, the README text or None when the pack has no process, counts)."""
    if not sorted((pack / "processes").glob("*.bpmn")):
        return [], None, {}
    m = Machine(pack)
    rs = Rulings(pack)
    flows = workflows(pack, m)
    bad = problems(flows, m, rs)
    clash = contradictions(flows, m)
    if fmt(pack).get("contradictions", "list") == "block":
        bad += [f"矛盾：{c['a'][0].file} 的 {c['a'][1]} 与 {c['b'][0].file} 的 {c['b'][1]} 都站在 {c['node']}，"
                f"之后{'（' + c['label'] + '）' if c['label'] else ''}一个去 {c['a'][2]}、一个去 {c['b'][2]}" for c in clash]
    refs = [r for w in flows for s in w.steps.values() for r in s.refs]
    stats = {"node_refs": len(refs), "node_refs_resolved": sum(r in m.ids for r in refs),
             "decision_refs": sum(len(s.decisions) for w in flows for s in w.steps.values()),
             "decision_refs_resolved": sum(k in m.decisions for w in flows for s in w.steps.values() for k in s.decisions),
             "gate_refs": sum(len(s.gates) for w in flows for s in w.steps.values()),
             "gate_refs_resolved": sum(g in m.gates or g in m.decisions for w in flows for s in w.steps.values() for g in s.gates),
             "breaks": len(break_points(flows)), "contradictions": len(clash), "uncovered": len(uncovered(flows, m)),
             "nodes": len(m.nodes), "pending": sum(len(pending(w)) for w in flows), "unplaced": len(unplaced(flows, rs, pack))}
    return bad, render(pack, flows, m, rs), stats


def drift(pack: pathlib.Path) -> list[str]:
    _, text, _ = run(pack)
    page = pack / PAGE
    if text is None:
        return []
    if not page.is_file() or page.read_text(encoding="utf-8") != text:
        return [f"走样：{PAGE} 与 BPMN / SCXML / DMN / 裁决文件生成的不一致（运行 correspondence_check.py 重生成）"]
    return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="C1–C4、断点、矛盾（只读标准文件），并生成 docs/workflows/README.md")
    ap.add_argument("--pack-root", dest="pack", required=True, type=pathlib.Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    if not args.pack.is_dir():
        print(f"--pack-root {args.pack} 不是目录", file=sys.stderr)
        return 2
    try:
        bad, text, stats = run(args.pack)
    except (layer.ModelError, ET.ParseError) as exc:
        print(f"模型读不了：{exc}", file=sys.stderr)
        return 1
    for b in bad:
        print(b)
    if text is None:
        print("没有 processes/*.bpmn：没有流程可查")
        return 1 if bad else 0
    print(" ".join(f"{k}={v}" for k, v in stats.items()))
    if args.check:
        d = drift(args.pack)
        for x in d:
            print(x)
        return 1 if bad or d else 0
    page = args.pack / PAGE
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(text, encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
