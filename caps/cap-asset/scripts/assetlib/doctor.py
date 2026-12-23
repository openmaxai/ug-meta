"""`doctor`: the protocol package holds the contracts this pack takes and gives, the data folder and database work, the hub is named."""

from __future__ import annotations

import os
import tomllib

from assetlib import store
from assetlib.core import PROTOCOL, ROOT, Refusal, data_dir


def checks() -> list[dict]:
    out = []

    def check(cid: str, ok: bool, detail: str):
        out.append({"id": cid, "ok": ok, "detail": detail})

    declared = tomllib.loads((ROOT / "skill-pack.toml").read_text("utf-8"))["contracts"]
    missing = [c for c in declared["provides"] + declared["accepts"]
               if not (PROTOCOL / "contracts" / f"{c.replace('/', '-')}.schema.json").is_file()]
    version = (PROTOCOL / "VERSION").read_text("utf-8").strip()
    check("protocol", not missing, f"ug-protocol {version}" + (f", no schema for {', '.join(missing)}" if missing else ""))
    try:
        folder = data_dir()
        check("data_dir", os.access(folder, os.W_OK), str(folder))
        store.open_db().close()
        check("database", True, str(store.path()))
    except Refusal as r:
        check("database" if out[-1]["id"] == "data_dir" else "data_dir", False, r.error)
    hub = os.environ.get("UG_HUB_DIR")
    check("hub_dir", not hub or not os.path.isfile(hub), hub or "UG_HUB_DIR is not set: export needs --out")
    return out
