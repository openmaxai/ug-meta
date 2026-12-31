"""Files this pack hands over to the workbench."""

import json
import re
from pathlib import Path

from creative_order import read_marked
from adrun.store import Store, put


def hand_over(hub, contract, doc, now, part=""):
    """Write a daily snapshot or return the latest path if its contents already match."""
    if not re.fullmatch(r"[a-z][a-z0-9_.-]*/[1-9][0-9]*", contract):
        raise ValueError("Invalid contract name or version")
    if not re.fullmatch(r"[a-z0-9_]*", part):
        raise ValueError("Invalid partition key")
    if now.utcoffset() is None:
        raise ValueError("The handover time must include an offset")

    top = Path(hub) / "exchange" / contract
    producer = f"meta.{part}" if part else "meta"
    filename = f"{now:%Y-%m-%d}.json"
    body = {**doc, "producer": "meta", "produced_at": now.isoformat(timespec="seconds")}
    text = f"# {contract}\n" + json.dumps(body, ensure_ascii=False, allow_nan=False) + "\n"
    revisions = re.compile(rf"{re.escape(producer)}(?:-r([0-9]{{2,}}))?")

    with Store(top).lock(wait=10, name="workbench"):
        latest, version = None, 0
        for path in top.glob(f"{producer}*/{filename}"):
            if match := revisions.fullmatch(path.parent.name):
                revision = int(match[1] or 1)
                if revision > version:
                    latest, version = path, revision
        if latest is not None:
            previous = read_marked(latest, contract)
            if {**previous, "produced_at": body["produced_at"]} == body:
                return latest
        directory = producer if version == 0 else f"{producer}-r{version + 1:02d}"
        path = top / directory / filename
        put(path, text)
        return path
