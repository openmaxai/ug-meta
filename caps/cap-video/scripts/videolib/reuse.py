"""`export video.reuse_result/1`: whether a batch a role is about to order reuses too many shots.

The role writes video.reuse_order/1 (the shot keys of every film, the delivered films to compare against, the client's cap); the
core tool `video_check_shot_reuse` (mcp-server, module video) names the reused shots, the pack counts them against the order's cap and the
answer repeats the check id and the cap. Nothing is stored.

New code, from protocol/contracts/video.reuse_order-1.schema.json and video.reuse_result-1.schema.json (v0.5.78).
"""

from __future__ import annotations

from pathlib import Path

from videolib import contracts, core

ORDER = "video.reuse_order/1"
CONTRACT = "video.reuse_result/1"


def _by_film(entries: list) -> dict:
    """{film: its shot keys, each once}: the channel versions of one film together, in the order the films first appear."""
    films: dict = {}
    for entry in entries:
        films.setdefault(entry["film"], {}).update(dict.fromkeys(entry["shots"]))
    return films


def export(order: Path, *, out: Path | None, hub: Path | None) -> dict:
    doc, _ = contracts.read(order, ORDER)
    films = {side: [{"film": f["film"], "shots": f["shots"]} for f in doc.get(side, [])]    # the tool takes these two keys only
             for side in ("batch", "delivered")}
    cap = doc["shot_reuse_max_share"]                                        # always the role's, never the core's default
    got = core.connect().call("video_check_shot_reuse", {k: v for k, v in films.items() if v})
    reused = {f["filmId"]: f["reusedShots"] for f in got["films"]}
    rows = [{"film": f, "shots": len(keys), "reused": reused[f]} for f, keys in _by_film(films["batch"]).items()]
    total, again = sum(r["shots"] for r in rows), sum(len(r["reused"]) for r in rows)
    share = again / total
    over = share > cap                                                       # the cap is the order's: the core holds the role's own
    body = {"contract": CONTRACT, "producer": contracts.PACK, "produced_at": contracts.stamp(), "check": doc["check"],
            "shot_reuse_max_share": cap, "over": over, "share": share, "shots": total, "reused": again, "films": rows}
    files = contracts.deliver(CONTRACT, body, out=out, hub=hub, key=doc["check"])
    return {"files": files, "check": doc["check"], "over": over}
