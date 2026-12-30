"""Protocol checks."""

from __future__ import annotations

import json
import shutil
import tempfile
import tomllib
from pathlib import Path

from .common import Finding, read

# --------------------------------------------------------------------------------------------------------------- verify-protocol


def _protocol():
    from .. import ROOT, contract_check

    return ROOT, contract_check


def protocol(root: Path) -> list[Finding]:
    """Run the protocol checker and a seed that proves it is not vacuous: a contract the protocol does not have, put into
    accepts, must fail P2 (the protocol's templates/test_protocol.py.tmpl does the same)."""
    protocol_root, cc = _protocol()
    contracts = protocol_root / "contracts"
    out = []
    for code, where, msg in cc.check_pack(root, contracts).items:
        file = "skill-pack.toml" if where.startswith("[") else where.split()[0]
        out.append(Finding(file, f"{code} {where}: {msg}。改 {file} 让它满足这条协议要求，再跑 make verify-protocol。"))
    text = read(root, "skill-pack.toml") or ""
    accepts = tomllib.loads(text).get("contracts", {}).get("accepts", []) if text else []
    marker = "accepts = " + json.dumps(accepts)
    if marker not in text:
        return out + [Finding("skill-pack.toml", f"协议种子用例找不到单行的 [contracts] accepts：写成 {marker}", allowable=False)]
    tmp = Path(tempfile.mkdtemp(prefix="seed-"))
    try:
        copy = tmp / "pack"
        shutil.copytree(root, copy, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", "node_modules"))
        seeded = json.dumps(sorted(set(accepts) | {"seed.not_a_contract/1"}))
        (copy / "skill-pack.toml").write_text(text.replace(marker, "accepts = " + seeded, 1), encoding="utf-8")
        got = {code for code, _, _ in cc.check_pack(copy, contracts).items}
        if "P2" not in got:
            lock = "tools/checks/uv.lock" if (root / "package.json").is_file() and cc.node_only(read(root, "host.json")) else "uv.lock"
            out.append(Finding("skill-pack.toml", f"种子用例加了未知合约，contract_check 却没报错：跑 make install-tools，按 {lock} 重装 ug-protocol 后重试",
                               allowable=False))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out
