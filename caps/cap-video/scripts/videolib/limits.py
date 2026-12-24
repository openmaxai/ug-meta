"""The method numbers, read from limits.json and checked against its definition: `limit("cut_merge_s")`."""

from __future__ import annotations

import functools
import json
from pathlib import Path

from videolib import contracts

FILE = Path(__file__).resolve().parent / "limits.json"
DEFINITION = contracts.PACK_ROOT / "schemas" / "limits-1.schema.json"


@functools.lru_cache(maxsize=None)
def numbers() -> dict:
    doc = json.loads(FILE.read_text("utf-8"))
    schema = json.loads(DEFINITION.read_text("utf-8"))
    found = contracts.contract_check.validate(doc, schema, schema)
    if found:
        raise ValueError(f"{FILE.name}: {'; '.join(found[:5])}")
    return {k: v for k, v in doc.items() if k != "$schema"}


def limit(name: str):
    return numbers()[name]
