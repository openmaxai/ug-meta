"""DMN 1.4 decision tables, read and evaluated by their hit policy (agent-flow/engine#2, the executor's decisions).

A pack's `decisions/*.dmn` are DMN 1.4 files (namespace https://www.omg.org/spec/DMN/20211108/MODEL/, formal-21-12-04). This
reads every `<decision>` whose logic is a `<decisionTable>` and evaluates it over the run's data (DMN 8.2, 8.3):

  inputs   each `<inputExpression><text>` is a field path of the run's data (the portability walk requires a contract field);
           a missing field is null
  rules    each `<inputEntry>` is a FEEL unary test (feel.unary), each `<outputEntry>` a FEEL literal
  outputs  each `<output name>`; a table with one output and no name takes the decision's name (as the portability walk)
  hit      UNIQUE (two matches are an error), FIRST (the first in rule order), ANY (all matches must agree), COLLECT (every
           match, in rule order, one output) with or without SUM / MIN / MAX / COUNT; no match is null for every output
           (COLLECT: an empty list; COUNT 0; SUM, MIN, MAX null), as DMN 8.2.10 says

Anything else in the file that would change the result (another hit policy, a non-table logic, an input that is not a path,
an entry that is not read) is refused when the pack is loaded, naming the element. Extension elements and attributes (any
namespace that is not DMN's, e.g. `ug:`) are never read: they are annotations (agent-flow/engine#7).

    load(folder) -> {decision name: Table}, plus {id: Table}; Refused flow_model_refused with every finding
    Table.evaluate(data) -> {output name: value}; DecisionError when the hit policy is broken by the data

Test: tests/test_flow_runner.py (the DMN cases).
"""

from __future__ import annotations

import dataclasses
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Mapping

from . import feel
from .refusal import Refused

NS = "https://www.omg.org/spec/DMN/20211108/MODEL/"
HIT = ("UNIQUE", "FIRST", "ANY", "COLLECT")
AGGREGATIONS = ("SUM", "MIN", "MAX", "COUNT")
LOGIC = ("literalExpression", "context", "invocation", "relation", "list", "functionDefinition", "conditional", "filter",
         "for", "every", "some")


class DecisionError(ValueError):
    """The data broke the table's hit policy (UNIQUE: two rules match; ANY: matches disagree)."""


def _q(tag: str) -> str:
    return f"{{{NS}}}{tag}"


@dataclasses.dataclass(frozen=True)
class Rule:
    id: str
    tests: tuple[Callable[[Any], bool], ...]
    values: tuple[Any, ...]


@dataclasses.dataclass(frozen=True)
class Table:
    id: str
    name: str
    hit: str
    aggregation: str | None
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    rules: tuple[Rule, ...]

    def evaluate(self, data: Mapping[str, Any]) -> dict[str, Any]:
        given = [feel.lookup(data, p) for p in self.inputs]
        hits = [r for r in self.rules if all(t(v) for t, v in zip(r.tests, given))]
        if self.hit == "COLLECT":
            values = [r.values[0] for r in hits]
            out = self.outputs[0]
            if self.aggregation is None:
                return {out: values}
            if self.aggregation == "COUNT":
                return {out: len(values)}
            if not values:
                return {out: None}
            if any(not feel.number(v) for v in values):
                raise DecisionError(f"decision {self.name}: {self.aggregation} over a value that is not a number")
            return {out: {"SUM": sum, "MIN": min, "MAX": max}[self.aggregation](values)}
        if not hits:
            return {o: None for o in self.outputs}
        if self.hit == "UNIQUE" and len(hits) > 1:
            raise DecisionError(f"decision {self.name}: rules {', '.join(r.id for r in hits)} all match; UNIQUE allows one")
        if self.hit == "ANY" and len({repr(r.values) for r in hits}) > 1:
            raise DecisionError(f"decision {self.name}: rules {', '.join(r.id for r in hits)} match with different outputs; "
                                "ANY needs them equal")
        return dict(zip(self.outputs, hits[0].values))


def _named(el: ET.Element) -> str:
    tag = el.tag.split("}", 1)[-1]
    return f"{tag} {el.get('id')}" if el.get("id") else tag


def _lang(el: ET.Element | None, default: str) -> str:
    """The expression language an element names, else the one around it (DMN 1.4 6.3.2: definitions' expressionLanguage
    is the default, FEEL when none)."""
    return el.get("expressionLanguage") if el is not None and el.get("expressionLanguage") is not None else default


def _table(dec: ET.Element, dt: ET.Element, findings: list[str], where: str, lang: str = "") -> Table | None:
    name = dec.get("name") or dec.get("id") or ""
    hit = dt.get("hitPolicy") or "UNIQUE"
    agg = dt.get("aggregation")
    bad = len(findings)
    if hit not in HIT:
        findings.append(f"{where}: {_named(dt)}: hit policy {hit} is not one the executor reads ({', '.join(HIT)})")
    if agg is not None and (hit != "COLLECT" or agg not in AGGREGATIONS):
        findings.append(f"{where}: {_named(dt)}: aggregation {agg} with hit policy {hit} is not one the executor reads")
    inputs = []
    for i in dt.findall(_q("input")):
        text = (i.findtext(f"{_q('inputExpression')}/{_q('text')}") or "").strip()
        il = _lang(i.find(_q("inputExpression")), lang)
        if il not in feel.FEEL_LANGS:
            findings.append(f"{where}: {_named(i)}: input expression in language {il!r}: the executor reads FEEL only")
        elif not feel.PATH.match(text) or any(p in feel.WORDS for p in text.split(".")):
            findings.append(f"{where}: {_named(i)}: input expression {text!r} is not a field path")
        inputs.append(text)
    outs = dt.findall(_q("output"))
    outputs = [o.get("name") or (name if len(outs) == 1 else "") for o in outs]
    for o, n in zip(outs, outputs):
        if not n or not feel.PATH.match(n):
            findings.append(f"{where}: {_named(o)}: an output needs a name that is a field path, not {n!r}")
    if not outs:
        findings.append(f"{where}: {_named(dt)}: no output")
    if hit == "COLLECT" and len(outs) > 1:
        findings.append(f"{where}: {_named(dt)}: COLLECT over more than one output is not one the executor reads")
    rules = []
    for r in dt.findall(_q("rule")):
        rid = r.get("id") or "?"
        ins = [(e.findtext(_q("text")) or "", _lang(e, lang)) for e in r.findall(_q("inputEntry"))]
        oes = [(e.findtext(_q("text")) or "", _lang(e, lang)) for e in r.findall(_q("outputEntry"))]
        if len(ins) != len(inputs) or len(oes) != len(outs):
            findings.append(f"{where}: rule {rid}: {len(ins)} input and {len(oes)} output entries for {len(inputs)} inputs "
                            f"and {len(outs)} outputs")
            continue
        try:
            rules.append(Rule(rid, tuple(feel.read("unary", t, ln) for t, ln in ins),
                              tuple(feel.read("literal", t, ln) for t, ln in oes)))
        except feel.Unsupported as e:
            findings.append(f"{where}: rule {rid}: {e}")
    if len(findings) > bad:
        return None
    return Table(dec.get("id") or name, name, hit, agg, tuple(inputs), tuple(outputs), tuple(rules))


def load(folder: str | Path) -> dict[str, Table]:
    """Every decision table under `folder` (`*.dmn`), by decision name and by decision id; {} when there is no folder."""
    folder = Path(folder)
    findings: list[str] = []
    out: dict[str, Table] = {}
    for path in sorted(folder.glob("*.dmn")) if folder.is_dir() else []:
        where = path.name
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as e:
            findings.append(f"{where}: not XML ({e})")
            continue
        if root.tag != _q("definitions"):
            findings.append(f"{where}: not a DMN 1.4 file ({root.tag})")
            continue
        for dec in root.findall(_q("decision")):
            dt = dec.find(_q("decisionTable"))
            other = [c for c in dec if c.tag.split("}", 1)[-1] in LOGIC and c.tag.startswith(f"{{{NS}}}")]
            if dt is None:
                if other:
                    findings.append(f"{where}: {_named(dec)}: {other[0].tag.split('}', 1)[-1]} is not decision logic the "
                                    "executor reads (a decision table is)")
                continue
            t = _table(dec, dt, findings, where, _lang(root, ""))
            if t is None:
                continue
            for key in dict.fromkeys((t.name, t.id)):
                if key in out:
                    findings.append(f"{where}: {_named(dec)}: the decision {key!r} is defined twice")
                out[key] = t
    if findings:
        raise Refused("flow_model_refused", f"{len(findings)} finding(s) in the decisions: {'; '.join(findings[:8])}",
                      {"problems": findings})
    return out
