"""What every check shares: the repository's files, the allowlist, and the output format.

A check is a function `check(root: Path) -> list[Finding]`. `run(name, root)` runs it, takes out the findings the allowlist registers,
fails on an allowlist entry that no longer matches (stale), prints one line per finding and a last line `RESULT: ...`, and returns the
exit status (0 ok, 1 failed). Output: `FAIL <file>[:<line>] <message>`.
The matching common.py is in agent-flow/kit (kit/tools/pack_checks/common.py) and ug/base/protocol
(packaging/ug_protocol/pack_checks/common.py); update both together.

Tests: kit/tests/test_pack_checks.py in agent-flow/kit; tests/test_pack_checks.py in ug/base/protocol.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

ALLOWLIST = "tools/allowlist.json"
ENTRY_KEYS = ("check", "file", "why", "until")
OPTIONAL_ENTRY_KEYS = ("match", "rule")


@dataclass(frozen=True)
class Finding:
    file: str
    msg: str
    line: int = 0
    allowable: bool = True

    def where(self) -> str:
        return f"{self.file}:{self.line}" if self.line else self.file


def git(root: Path, *args: str, check: bool = True) -> str:
    p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout


def files(root: Path) -> list[str]:
    """The repository's files: tracked, plus new ones git does not ignore (so a check sees a file before its first commit)."""
    out = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    return sorted({f for f in out.split("\0") if f and (root / f).is_file()})


def read(root: Path, rel: str) -> str | None:
    try:
        return (root / rel).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def mainline() -> bool:
    """A pipeline whose result lands on the default branch: the default branch, a tag, a merge request into the default branch.
    Off CI (no CI_DEFAULT_BRANCH) a local run counts as mainline: `make ci` before a push checks what the merge request will."""
    default = os.environ.get("CI_DEFAULT_BRANCH")
    if not default:
        return True
    if os.environ.get("CI_COMMIT_TAG"):
        return True
    if os.environ.get("CI_MERGE_REQUEST_TARGET_BRANCH_NAME"):
        return os.environ["CI_MERGE_REQUEST_TARGET_BRANCH_NAME"] == default
    return os.environ.get("CI_COMMIT_BRANCH") == default


def load_allowlist(root: Path) -> tuple[list[dict], list[Finding]]:
    text = read(root, ALLOWLIST)
    if text is None:
        return [], []
    try:
        doc = json.loads(text)
    except ValueError as e:
        return [], [Finding(ALLOWLIST, f"不是有效的 JSON（{e}）：修正解析错误后保存为 JSON 数组")]
    if not isinstance(doc, list):
        return [], [Finding(ALLOWLIST, "顶层不是数组：改成对象数组，每条写 check、file、why、until 和 match（旧条目可用 rule）")]
    good, bad = [], []
    for i, entry in enumerate(doc, start=1):
        if not isinstance(entry, dict):
            bad.append(Finding(ALLOWLIST, f"第 {i} 条格式无效：写成含有 {'、'.join(ENTRY_KEYS)} 和 match（旧条目可用 rule）的对象"))
            continue
        keys = (*ENTRY_KEYS, *(k for k in OPTIONAL_ENTRY_KEYS if k in entry))
        invalid = [k for k in keys if not isinstance(entry.get(k), str) or not entry[k].strip()]
        if not any(k in entry for k in OPTIONAL_ENTRY_KEYS) or any(k in invalid for k in OPTIONAL_ENTRY_KEYS):
            bad.append(Finding(ALLOWLIST, f"第 {i} 条格式无效：添加非空字符串 match，填写失败信息里的一段（如协议码 P5）；"
                                          "修正或删除无效的 rule，并补齐 check、file、why、until"))
        elif invalid:
            bad.append(Finding(ALLOWLIST, f"第 {i} 条格式无效：{'、'.join(invalid)} 都要填非空字符串"))
        else:
            good.append(entry)
    return good, bad


def apply_allowlist(name: str, found: list[Finding], entries: list[dict]) -> tuple[list[Finding], list[tuple[Finding, dict]]]:
    """Apply matching registrations in order, tracking every entry that allowed a finding."""
    registrations = []
    for entry in entries:
        if entry["check"] != name:
            continue
        match = entry["match"] if "match" in entry else entry["rule"]
        # Match literal text delimited by anything other than a letter or digit.
        pattern = re.compile(rf"(?<![^\W_]){re.escape(match)}(?![^\W_])")
        registrations.append((entry, match, pattern))

    left, allowed, used = [], [], set()
    for finding in found:
        first = None
        if finding.allowable:
            for index, (entry, _, pattern) in enumerate(registrations):
                if entry["file"] == finding.file and pattern.search(finding.msg):
                    used.add(index)
                    if first is None:
                        first = entry
        if first is None:
            left.append(finding)
        else:
            allowed.append((finding, first))
    for index, (entry, match, _) in enumerate(registrations):
        if index not in used:
            left.append(Finding(ALLOWLIST, f"登记的 {name} 在 {entry['file']} 上（match {match}）已经没有命中：删掉这一条"))
    return left, allowed


def run(name: str, fn, root: Path) -> int:
    try:
        found = list(fn(root))
    except RuntimeError as e:
        print(f"FAIL {name}: {e}")
        print(f"RESULT: {name} failed")
        return 1
    entries, bad = load_allowlist(root)
    left, allowed = apply_allowlist(name, found, entries)
    left += bad
    for f, e in allowed:
        print(f"ALLOWED {f.where()} {f.msg}（登记：{e['why']}；收回：{e['until']}）")
    for f in left:
        print(f"FAIL {f.where()} {f.msg}")
    print(f"RESULT: {name} ok" if not left else f"RESULT: {name} {len(left)} failed")
    return 1 if left else 0
