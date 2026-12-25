"""Makes the pictures of one image.edit_order/1 and records what was paid. What is drawn, which grant pays and whether a still
may be used are the core's (tools.json `draw_plan`, `grant_pick`, `still_check`); this module holds the pictures, the record of
money paid and the call. The files taken and written are scripts/lib/orders.py's.

Money (spend.grant/1): no grant, no payment; what is spent under a grant is this pack's own `draws` rows, written before the
call; one order, item and take is paid once. A `sent` call's lost answer counts and is never sent again by itself. An `asked` one
is at the video gateway, which makes one task of one idempotency key: the same request is asked again until it is answered.

From ug/shared/video-creatives-skill-pack@34b95fbe:vidc/cast.py (make_paid) and :vidc/autostill.py (count, then call, then
check)."""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import hashlib
import json
import os
import subprocess
from pathlib import Path

from lib import contracts, core, db, frames, gateway, pictures, providers as catalog, reader
from lib.errors import Refused

GRANT = "spend.grant/1"
WORKER = Path(__file__).resolve().parent / "still_worker.py"


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def store() -> Path:
    """Where the pack keeps the pictures it holds, each named by its sha256."""
    return db.data_dir() / "pictures"


def keep(data: bytes) -> str:
    sha = hashlib.sha256(data).hexdigest()
    contracts.put(store() / sha, data)
    return sha


def kept(sha: str) -> Path | None:
    """The held picture of that sha256, None when it is not held or its bytes changed."""
    path = store() / sha
    return path if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sha else None


def measure(path: Path) -> dict:
    """What the still worker reads of one picture; whatever it cannot read is null."""
    out = {"bytes": path.stat().st_size, "size": None, "flat_share": None, "lines": None, "faces": None, "eyes": None}
    try:
        r = subprocess.run([reader.python(), str(WORKER), str(path)], capture_output=True, text=True, timeout=300)
        if r.returncode == 0:
            out |= json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return out


def _canon(doc) -> str:
    return json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def key_of(producer: str, order: str, item: str, take: int) -> str:
    return hashlib.sha256(_canon([producer, order, item, take]).encode()).hexdigest()


def known_grants(producer: str) -> tuple[list[dict], dict]:
    """(the usable grants of this role's newest spend.grant/1, {id: why} of those that are not). A grant id never changes its
    content: one that did is paid nothing more (spend.grant/1 x-rules)."""
    usable, changed = [], {}
    with db.session() as con:
        held_doc = con.execute("SELECT doc FROM grant_documents WHERE producer = ?", (producer,)).fetchone()
        for g in json.loads(held_doc["doc"])["grants"] if held_doc else []:
            held = con.execute("SELECT doc, blocked FROM grants WHERE producer = ? AND id = ?", (producer, g["id"])).fetchone()
            doc = _canon({k: g.get(k) for k in ("scope", "cap", "validity", "granted_by", "step")})
            if held is None:
                con.execute("INSERT INTO grants VALUES (?,?,?,0)", (producer, g["id"], doc))
            elif held["blocked"] or held["doc"] != doc:
                con.execute("UPDATE grants SET blocked = 1 WHERE producer = ? AND id = ?", (producer, g["id"]))
                changed[g["id"]] = "its content changed since it was first seen"
                continue
            usable.append(g)
    return usable, changed


def paid(con, key: str):
    return con.execute("SELECT * FROM draws WHERE key = ?", (key,)).fetchone()


def _reserve(key: str, order: tuple, request: dict, grants: list, provider: catalog.Provider, ask=None) -> dict:
    """Counts one call against a grant before it is made, in one transaction, or says why it may not be made. `ask` writes down the
    request of a call that can be asked again: before the call counts, so a counted one always has it."""
    producer = request["producer"]
    with db.session() as con:
        con.execute("BEGIN IMMEDIATE")
        if paid(con, key) is not None:                          # another run counted it meanwhile
            return {"grant": None, "code": "call_unsettled", "why": "a call for this item and take is already counted"}
        spent = dict(con.execute("SELECT grant_id, SUM(amount) FROM draws WHERE producer = ? GROUP BY grant_id", (producer,)).fetchall())
        got = core.call("grant_pick", {"grants": grants, "request_id": request["request_id"], "amount": provider.unit_amount,
                                       "currency": provider.currency, "spent": spent, "now": now()})
        if got["grant"] is None:
            return got
        if ask is not None:
            ask()
        con.execute("INSERT INTO draws VALUES (?,?,?,?,?,?,NULL,?,?,?)",
                    (key, producer, got["grant"], provider.unit_amount, provider.currency, "asked" if ask else "sent", now(), *order))
    return got


def _generate(item: dict, row: dict, order: tuple, provider, grants: list) -> dict:
    """{sha} of the picture, or {state, code, why}. One made at the video gateway was sent before (`_send`)."""
    key = key_of(*order, row["item"], row["take"])
    with db.session() as con:
        held = paid(con, key)
    if held is not None:                                        # paid once: handed back, or looked at by a person
        if held["state"] != "made":
            return {"state": "failed", "code": "call_unsettled", "why": "an earlier call for this item and take ended without a "
                    "picture and may have been billed; it is not sent again (order another take)"}
        if kept(held["sha256"]) is None:
            return {"state": "failed", "code": "picture_lost", "why": "the picture was paid for and is gone or changed here"}
        return {"sha": held["sha256"]}
    if provider is None and item["provider"] == frames.ID:
        return {"state": "refused", "code": "provider_unknown", "why": "the video gateway's account has no SKU for a clip"}
    if provider is None:
        return {"state": "refused", "code": "provider_unknown", "why": f"this installation has no provider {item['provider']!r}"}
    if "unit_amount" not in provider.public():
        return {"state": "refused", "code": "price_unconfirmed", "why": f"{provider.id} has no confirmed price"}
    wanted, size = item.get("references") or [], item["size"]
    if len(wanted) > provider.references:
        return {"state": "refused", "code": "references_too_many", "why": f"{provider.id} draws from {provider.references} pictures at most"}
    given = {r: path.read_bytes() for r in wanted if (path := kept(r)) is not None}      # read before any of it is paid for
    lost = [r for r in wanted if r not in given]
    if lost:
        return {"state": "refused", "code": "references_missing", "why": f"not held here, nothing is drawn without: {', '.join(lost)}"}
    if provider.work == "empty_scene" and (item["job"] != "still" or item["person"] != "none"):
        return {"state": "refused", "code": "person_unsupported", "why": f"{provider.id} draws an empty scene only: a still with nobody in it"}
    if provider.pixels and not provider.pixels[0] <= size["width"] * size["height"] <= provider.pixels[1]:
        return {"state": "refused", "code": "size_unsupported", "why": f"{provider.id} does not draw {size['width']}x{size['height']}"}
    secret = os.environ.get(provider.key_env, "").strip()
    if not secret:
        return {"state": "refused", "code": "provider_key_missing", "why": f"{provider.key_env} is not set"}
    got = _reserve(key, order, item["request"], grants, dataclasses.replace(provider, unit_amount=provider.price(len(wanted))))
    if got.get("grant") is None:
        return {"state": "refused", "code": got["code"], "why": got["why"]}
    try:
        sha = keep(provider.make({**row, "references": [given[r] for r in wanted]}, secret))
    except catalog.ProviderError as e:
        with db.session() as con:
            if e.charged and provider.billed_on_failure:
                con.execute("UPDATE draws SET state = 'failed' WHERE key = ?", (key,))
            else:                                               # surely not billed: the same take may be asked again
                con.execute("DELETE FROM draws WHERE key = ?", (key,))
        return {"state": "failed", "code": "call_failed", "why": e.why}
    with db.session() as con:
        con.execute("UPDATE draws SET state = 'made', sha256 = ? WHERE key = ?", (sha, key))
    return {"sha": sha}


@contextlib.contextmanager
def _open_try(key: str, asked: dict):
    """The database, locked, while that try is still the open one at its picture; None when another run has settled it."""
    with db.session() as con:
        con.execute("BEGIN IMMEDIATE")
        row = paid(con, key)
        mine = row is not None and row["state"] == "asked" and frames.asked(key)["attempt"] == asked["attempt"]
        yield con if mine else None


def _over(key: str, asked: dict) -> None:
    """That try made nothing and is not billed: nothing is counted for it, and the picture may be asked for anew."""
    with _open_try(key, asked) as con:
        if con is not None:
            con.execute("DELETE FROM draws WHERE key = ?", (key,))


def _uncovered(key: str, request: dict, currency: str) -> dict | None:
    """{code, why} when no grant pays any more for a call already counted: it ended, or the role took it back. None while one does: the
    one it is counted under, else another of the same request, which it is counted under from then on."""
    producer = request["producer"]
    grants = known_grants(producer)[0]
    with db.session() as con:
        con.execute("BEGIN IMMEDIATE")
        row = paid(con, key)
        spent = dict(con.execute("SELECT grant_id, SUM(amount) FROM draws WHERE producer = ? AND key != ? GROUP BY grant_id",
                                 (producer, key)).fetchall())
        got = core.call("grant_pick", {"grants": sorted(grants, key=lambda g: g["id"] != row["grant_id"]), "request_id": request["request_id"],
                                       "amount": row["amount"], "currency": currency, "spent": spent, "now": now()})
        if got["grant"] is None:
            return {"code": got["code"], "why": got["why"]}
        con.execute("UPDATE draws SET grant_id = ? WHERE key = ? AND state = 'asked'", (got["grant"], key))
    return None


def _send(item: dict, row: dict, order: tuple, provider, route: frames.Route) -> dict | None:
    """Asks the gateway for one picture: {asked}, the try to collect, or {state, code, why}. None when the picture is not waiting to be
    made there. While the gateway cannot answer, or bars the account, its refusal goes through: the order waits whole, what was sent
    stays counted and the next run asks the same again."""
    key = key_of(*order, row["item"], row["take"])
    with db.session() as con:
        held = paid(con, key)
    fresh = held is None                                        # never asked before this run
    if (provider is None or provider.id != frames.ID or "unit_amount" not in provider.public()) if fresh else held["state"] != "asked":
        return None
    route.left()
    if fresh:
        way, wanted = frames.way_of(item), item.get("references") or []
        amount, held_here = route.price(way), [kept(r) for r in wanted]
        if len(wanted) > provider.references:
            return {"state": "refused", "code": "references_too_many", "why": f"{provider.id} starts from one picture"}
        if None in held_here:
            return {"state": "refused", "code": "references_missing", "why": f"not held here, nothing is drawn without: {wanted[0]}"}
        if held_here and frames.kind(held_here[0].read_bytes()) is None:
            return {"state": "refused", "code": "references_unsupported", "why": f"{provider.id} starts from a PNG or a JPEG only"}
        if amount is None:
            return {"state": "refused", "code": "price_unconfirmed", "why": f"the video gateway's account has no price for {way}"}
        got = _reserve(key, order, item["request"], known_grants(item["request"]["producer"])[0], dataclasses.replace(provider, unit_amount=amount),
                       lambda: frames.ask(key, row["prompt"], route, *wanted))
        if got.get("code") == "call_unsettled":                 # another run asked for it since: the same task is collected here too
            fresh = False
        elif got.get("grant") is None:
            return {"state": "refused", "code": got["code"], "why": got["why"]}
    asked = frames.asked(key)
    if asked is None:
        return {"state": "failed", "code": "call_unsettled", "why": "what was asked of the video gateway for this item and take is gone "
                "here and may have been billed; it is not asked again (order another take)"}
    unpaid = None if fresh else _uncovered(key, item["request"], held["currency"] if held else provider.currency)
    if asked["task"] is None:
        if unpaid:                                              # it may have been taken: what was set aside stays counted, so not `refused`
            return {"state": "failed", **unpaid}
        try:
            first = kept(asked["body"]["inputs"].get("first_frame", "").removeprefix("sha256:"))
            if first is not None:                               # gone since it was asked: the gateway may still have it, and says
                data = first.read_bytes()
                route.gateway.put(data, frames.kind(data))
            task = route.gateway.submit(asked["body"])
            asked["task"] = task["task_id"]
        except gateway.Barred:
            if fresh:                                           # refused at the door: there is no task of it
                _over(key, asked)
            raise
        except gateway.Failed as e:
            _over(key, asked)
            return {"state": "failed", "code": "call_failed", "why": e.error}
        with _open_try(key, asked) as con:
            if con is not None:
                frames.write_down(key, asked)
                least = round(gateway.least_billed(task) * asked["second"], 6)
                more = con.execute("UPDATE draws SET amount = ? WHERE key = ? AND amount < ?", (least, key, least)).rowcount
        if con is not None and more:                            # it costs more than was set aside: does a grant still pay for it
            unpaid = _uncovered(key, item["request"], provider.currency if provider else held["currency"])
    return {"asked": asked, **({"unpaid": unpaid} if unpaid else {})}


def _collect(row: dict, key: str, asked: dict, route: frames.Route, unpaid: dict | None = None) -> dict:
    """The picture of a try that was sent, as `_generate` gives one. One not done when the run's time is up makes the order wait whole
    (gateway.Later), and the next run collects it. One no grant pays for any more (`unpaid`) is called off: canceled, it is not
    billed; one already being made may still be made, and is then paid for and used."""
    try:
        if unpaid:
            route.gateway.cancel(asked["task"])
        task = route.wait(asked["task"])
    except gateway.Failed as e:
        return {"state": "failed", "code": "call_unsettled", "why": f"the video gateway does not answer for this picture's task any more and "
                f"may have billed it ({e.error}); it is not asked again (order another take)"}
    way = asked["body"]["capability"]
    amount = gateway.amount_billed(task)
    if amount is None:                                          # the gateway names no amount: its seconds at the price when it was asked
        amount = round(gateway.seconds_billed(task, gateway.billed(frames.SECONDS[way])) * asked["second"], 6)
    if task["status"] != "succeeded":
        why = gateway.why_failed(task)
        if amount:                                              # billed all the same: counted, and this take is not asked again
            with _open_try(key, asked) as con:
                if con is not None:
                    con.execute("UPDATE draws SET state = 'failed', amount = ? WHERE key = ?", (amount, key))
            why += "; the gateway billed it, so this take is not asked again (order another take)"
        else:
            _over(key, asked)
            if unpaid:                                          # `refused` says nothing was paid: only here
                return {"state": "refused", **unpaid}
        return {"state": "failed", "code": "call_failed", "why": why}
    with _open_try(key, asked) as con:
        if con is not None:
            con.execute("UPDATE draws SET amount = ? WHERE key = ?", (amount, key))
    try:
        sha = keep(frames.frame(route.gateway.fetch(task, route.left), row["size"], frames.FRAME_AT[way]))
    except (gateway.Failed, catalog.ProviderError) as e:        # made and paid for: the next run tries the same clip again
        return {"state": "failed", "code": "clip_unusable", "why": f"the clip is paid for and gave no picture: {e} (export again to try the "
                "same clip, or order another take)"}
    with _open_try(key, asked) as con:
        if con is not None:
            con.execute("UPDATE draws SET state = 'made', sha256 = ? WHERE key = ?", (sha, key))
    return {"sha": sha}


def plan_of(doc: dict, catalogue: dict) -> list[dict]:
    """The core's plan of one order. It words a picture for a clip when the item names a `lease`, as orders did while clips were made on
    rented machines; which route an item takes is its provider's now, so an order's own `lease` is not read. The core
    refuses pictures to draw from; they are left out of what it reads where the provider takes them (a real person is never drawn)."""
    def unread(item: dict) -> tuple:
        takes = item.get("provider") == frames.ID or getattr(catalogue.get(item.get("provider")), "references", 0)
        return ("lease", "references") if takes and item.get("person") != "real" else ("lease",)

    items = [{**{k: v for k, v in item.items() if k not in unread(item)},
              **({"lease": frames.ID, "from_picture": bool(item.get("references"))} if item.get("provider") == frames.ID else {})}
             for item in doc["items"]]
    return core.call("draw_plan", {"items": items, "now": now()})["items"]


def _route(doc: dict, plan: list[dict]) -> frames.Route | None:
    """The gateway when a picture of this order still needs it, asked before anything is paid or drawn: one that cannot be used now
    refuses the whole order (gateway.GatewayError). None when none does."""
    def needs(con, item: dict, row: dict) -> bool:
        held = paid(con, key_of(doc["producer"], doc["order"], row["item"], row["take"]))
        return row["action"] == "generate" and (item["provider"] == frames.ID if held is None else held["state"] == "asked")

    with db.session() as con:
        if not any(needs(con, item, row) for item, row in zip(doc["items"], plan)):
            return None
    if reader.missing(frames.NEED):                             # said before a clip is paid for that nothing here could open
        raise Refused("frame_reader_missing", f"nothing here can take a frame from a clip: {', '.join(frames.NEED)} is not installed",
                      ["python3 scripts/image.py doctor"], missing=list(frames.NEED))
    return frames.Route()


def spend_of(producer: str, order: str) -> list[dict]:
    """What this pack's own record says was paid for one order, by grant. Pictures drawn on a rented machine (v0.3.0) have none: not paid here."""
    with db.session() as con:
        rows = con.execute("SELECT grant_id, currency, SUM(amount) AS amount, COUNT(*) AS calls FROM draws "
                           "WHERE order_producer = ? AND order_id = ? AND grant_id != '' GROUP BY grant_id, currency ORDER BY grant_id",
                           (producer, order)).fetchall()
    return [{"grant": r["grant_id"], "amount": round(r["amount"], 6), "currency": r["currency"], "calls": r["calls"]} for r in rows]


def draw(doc: dict, *, providers: dict | None = None, look=measure) -> list[dict]:
    """The results[] of one image.edit_order/1 body, one per item. A real person's picture is their own photo, held here."""
    catalogue = catalog.CATALOG if providers is None else providers
    order = (doc["producer"], doc["order"])
    plan = plan_of(doc, catalogue)
    route = _route(doc, plan)
    sent: dict[int, dict] = {}
    if route is not None:
        catalogue = {**catalogue, frames.ID: route.provider()}
        for n, (item, row) in enumerate(zip(doc["items"], plan)):       # all before any is waited for: the gateway makes several at once
            if row["action"] == "generate":
                got = _send(item, row, order, catalogue.get(item["provider"]), route)
                if got is not None:
                    sent[n] = got
    results = []
    for n, (item, row) in enumerate(zip(doc["items"], plan)):
        base = {"item": row["item"]}
        if row["action"] == "refuse":
            results.append({**base, "state": "refused", "code": row["code"], "why": row["why"]})
            continue
        changed: dict = {}
        if row["action"] == "own_photo":
            made = ({"sha": row["source"]} if kept(row["source"]) else
                    {"state": "refused", "code": "source_missing", "why": "the person's photo is not held here"})
        else:
            grants, changed = known_grants(item["request"]["producer"])
            made = sent.get(n) or _generate(item, row, order, catalogue.get(item["provider"]), grants)
            if "asked" in made:
                made = _collect(row, key_of(*order, row["item"], row["take"]), made["asked"], route, made.get("unpaid"))
        if "sha" not in made:
            if made["code"] == "grant_missing" and changed:
                made["why"] += "; " + "; ".join(f"grant {g}: {w}" for g, w in sorted(changed.items()))
            results.append({**base, **made})
            continue
        path = kept(made["sha"])
        seen = core.call("still_check", {"measures": look(path), "person": item["person"] != "none", "want": item["size"],
                                         **({"text_zone": item["text_zone"]} if item.get("text_zone") else {})})
        if row["action"] == "generate" and item.get("references"):      # nothing here sees whether the product came out as it is
            seen["not_run"].append({"check": "references", "detail": "not compared with the pictures it was drawn from"})
            seen["verdict"] = "unchecked" if seen["verdict"] == "passed" else seen["verdict"]
        out = {**base, "state": "done" if seen["verdict"] == "passed" else "check_failed", "file": made["sha"],
               "take": row["take"], "check": {"verdict": seen["verdict"], "failed": [r["check"] for r in seen["failed"]],
                                              "not_run": [r["check"] for r in seen["not_run"]]}}
        if row["action"] == "generate":
            out["provider"] = item["provider"]
        try:
            w, h = pictures.size(path)
            out["px"] = {"width": w, "height": h}
        except Refused:
            pass
        results.append(out)
    return results
