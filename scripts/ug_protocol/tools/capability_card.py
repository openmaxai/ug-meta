#!/usr/bin/env python3
"""capability_card.py — 能力卡（协议 12.25）：每个能力一张，六栏，全部从已有的来源生成，不手写第二份说明。

    python3 tools/contract_check.py --card <能力仓>... [--role <岗位仓>...]     Markdown 到 stdout

来源：能力仓的 host.json（verbs、connections、tasks、可选的 card）、skill-pack.toml（accepts、provides、pull、apply）、params/、
README.md（标题；库类仓首列叫「模块」或「名字」的两列表）；协议的合约 schema（x-label、x-producer、x-consumers）；岗位仓 processes/*.bpmn 的
<ug:capability> 和 pyproject.toml（库依赖）。用到哪些岗位仓由 --role 给：没给的岗位不会出现在「谁在用」里。
"""

from __future__ import annotations

import json
import pathlib
import re
import sys
import tomllib
import xml.etree.ElementTree as ET

import contract_check as cc

COLUMNS = ("能做什么", "输入", "必须先有什么", "交出什么", "不做什么", "哪条岗位流程的哪一步在用")
TABLE_HEADS = ("模块", "名字")   # a library's function table in its README
MODE = {"run": "让它跑", "apply": "让它写"}
UNSET = "（还没写：host.json 的 card.{}）"


def _toml(path: pathlib.Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _json(path: pathlib.Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def function_rows(readme: str) -> list[tuple[str, str]]:
    """(name, what it does) of every row of the README's two-column tables whose first header cell is one of TABLE_HEADS
    (a wider table of that head is a list of settings, not of functions)."""
    rows: list[tuple[str, str]] = []
    inside = False
    head = True
    for line in readme.splitlines():
        if not line.startswith("|"):
            inside, head = False, True
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]
        if head:
            inside, head = len(cells) == 2 and cells[0] in TABLE_HEADS, False
        elif inside and len(cells) == 2 and not set(cells[0]) <= set("-: "):
            rows.append((cells[0], cells[1]))
    return rows


def label(cid: str, schema: dict | None) -> str:
    """`id` and what it is: the schema's x-label, else the first sentence of its description."""
    schema = schema or {}
    text = schema.get("x-label") or re.split(r"(?<=[.。])\s|。", str(schema.get("description", "")), maxsplit=1)[0]
    return f"`{cid}` {text}".rstrip()


def _others(schema: dict | None, key: str, short: str) -> str:
    """The packs on the other side the contract registers as wired up; none: the planned ones, said as such."""
    refs = [(n, planned) for n, planned in cc.pack_refs((schema or {}).get(key)) if n != short]
    real = "、".join(n for n, planned in refs if not planned)
    return real or (f"登记里还没接上代码：{'、'.join(n for n, _ in refs)}" if refs else "还没登记")


def steps(roles: list[pathlib.Path], short: str, repo: str, takes: set[str]) -> list[str]:
    """One line per role process step that marks this capability; a role that only depends on it as a library gets one line."""
    out: list[str] = []
    for role in roles:
        if not (role / "processes").is_dir() and not (role / "pyproject.toml").is_file():
            print(f"capability_card: {role} has no processes/ (a folder that holds role checkouts, not a role?): no steps read from it", file=sys.stderr)
        name = _toml(role / "skill-pack.toml").get("contracts", {}).get("short") or role.name
        found: list[str] = []
        for path in sorted((role / "processes").glob("*.bpmn")):
            for el in ET.parse(path).getroot().iter():
                marks = [m for m in el.findall(f"{cc.BPMN}extensionElements/{cc.UGNS}capability") if m.get("ref") == short]
                if marks:
                    what = "、".join(_verb(m, takes) for m in marks)
                    found.append(f"{name} · `{path.name}` · `{el.get('id')}` {el.get('name', '')}（{what}）")
        if not found and repo and f"{repo}.git" in _text(role / "pyproject.toml"):
            found.append(f"{name} · 作库依赖（pyproject.toml）；流程步骤上没有标记，看不出是哪一步")
        out += found
    return out


def _verb(mark: ET.Element, takes: set[str]) -> str:
    """What the step does with the contract, and the contract: a read marker on a contract the capability takes in is the role handing it
    over. A library marker names no contract (12.6)."""
    mode = mark.get("mode", "read")
    if mode == cc.LIBRARY:
        return "用它的代码"
    if mode == "read":
        verb = "交给它" if mark.get("contract", "").replace("@", "/") in takes else "读它的"
    else:
        verb = MODE.get(mode, mode)
    return f"{verb} `{mark.get('contract')}`"


def card(pack: pathlib.Path, roles: list[pathlib.Path], contracts: pathlib.Path = cc.CONTRACTS) -> str:
    """The card of the capability checked out at `pack`, as Markdown. ValueError: not a capability, or its card is not P30-clean."""
    conf = _toml(pack / "skill-pack.toml")
    sec = conf.get("contracts", {})
    if sec.get("kind") != "capability":
        raise ValueError(f"{pack}: skill-pack.toml does not say it is a capability")
    short = sec.get("short") or pack.name
    found = cc.Findings()
    cc.check_card(pack, "capability", found)
    if found.items:
        raise ValueError(f"{pack}: " + "; ".join(why for _, _, why in found.items))
    host = _json(pack / "host.json")
    if not isinstance(host, dict):
        raise ValueError(f"{pack}: host.json is not an object")
    extra = host.get("card") or {}
    readme = _text(pack / "README.md")
    packs = cc.read_packs(contracts)
    schemas = {cid: s for cid, (_, s, _) in cc.load_schemas(contracts).items() if s}
    title = next((line[2:].strip() for line in readme.splitlines() if line.startswith("# ")), short)
    version = host.get("version") or _text(pack / "VERSION").strip()

    can = [f"- `{v.get('name', '?')}`：{v.get('means', '')}" + ("（写数据目录以外）" if v.get("writes") else "") for v in host.get("verbs", [])]
    can += [f"- {name}：{means}" for name, means in function_rows(readme)]

    inputs = [f"- {label(c, schemas.get(c))}（来自 {_others(schemas.get(c), 'x-producer', short)}）" for c in sec.get("accepts", [])]
    inputs += [f"- `pull {source}`：从外部只读地拉" for source in conf.get("pull", {})]
    params = _json(pack / "params" / cc.params_name(short)).get("properties", {})
    inputs += [f"- 可调参数 `{k}`：{v.get('description', '')}" for k, v in params.items()]

    needs = [f"- {c.get('means', '')}（`{c.get('env', '?')}`" + ("" if c.get("required") else "，可选") + "）" for c in host.get("connections", [])]
    listed = {c.get("env") for c in host.get("connections", [])}   # said above, with whether it is optional
    for verb in ("pull", "apply"):
        for target, v in conf.get(verb, {}).items():
            envs = [e for e in v.get("env", []) if e not in listed]
            if envs:
                needs.append(f"- `{verb} {target}` 的凭据：{'、'.join(f'`{e}`' for e in envs)}")
    needs += [f"- {line}" for line in extra.get("needs", [])] or [f"- {UNSET.format('needs')}"]

    gives = [f"- {label(c, schemas.get(c))}（给 {_others(schemas.get(c), 'x-consumers', short)}）" for c in sec.get("provides", [])]

    # Only what the manifest says for certain: "writes no external system" cannot be derived (packs write without [apply]).
    nots = [] if host.get("tasks") else ["- host.json 里没有定时任务"]
    nots += [f"- {line}" for line in extra.get("not", [])] or [f"- {UNSET.format('not')}"]

    used = [f"- {line}" for line in steps(roles, short, packs.get(short, {}).get("repo", ""), set(sec.get("accepts", [])))]

    body = (can or ["- （host.json 没有 verbs，README 也没有「模块」或「名字」表）"],
            inputs or ["- 没有合约输入（调用时直接给参数或文件）"],
            needs,
            gives or ["- 不交出合约文件（结果直接返回给调用方）"],
            nots,
            used or ["- 给的岗位仓里没有找到"])
    out = [f"## {title}", "", f"短名 `{short}` · 版本 {version or '未知'}"]
    for head, lines in zip(COLUMNS, body):
        out += ["", f"### {head}", "", *lines]
    return "\n".join(out) + "\n"


def render(packs: list[pathlib.Path], roles: list[pathlib.Path], contracts: pathlib.Path = cc.CONTRACTS) -> str:
    return "\n".join(card(p, roles, contracts) for p in packs)
