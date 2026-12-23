"""The channel contract test (agent-flow/engine#2, plan 5.2): a channel pack proves its adapter keeps `channel.Channel`.

The pack's own test runs it on the pack's synthetic world (never a live account: the check writes), with the world's clock
set to `now`. Results are [(label, problems)], an empty list meaning the rule holds, the same shape as the kit's channel
checks, so the pack's test reports them as it reports the others:

    from engines.flow import channel, channel_contract

    results = channel_contract.check(adapter, window=..., now=..., update=..., create=..., answered=...)
    assert not channel_contract.failures(results), "\\n".join(channel_contract.failures(results))

  adapter   the pack's `Channel` on its synthetic world, with at least one row in `window` and the object `update` writes
  window    the days to read; `now` the time of the run (ISO, with zone), after the window
  update    one update the world takes
  create    one create the world takes, when the channel declares `create`; left out, a create is made from `update` and
            must be refused
  answered  a relayed channel only: a time by which the world has answered the read

What is checked, by label:

  declaration  levels and shared names, the pull mode, maturity and the write kinds are well formed
  pull         a direct channel returns rows; a relayed one a request with a deadline after `now`, a known expiry action
               and someone to tell, nothing back before it is answered and rows once it is
  objects      every row's object is on a declared level, under a parent on the level just above (none at the top or
               for a shared object)
  rows         one row per object and day, every day inside the window
  reread       reading sends nothing; reading again gives the same objects and days, and the same values on mature days
  update       one operation, its own `Sent` with its op id, read back found and equal
  create       found again by its key or tag, exactly once, and read back; or refused when the channel takes no creates
  changes      the update shows in the recorded changes, with its op id when the channel records ids, and is classified
               as our own line
"""

from __future__ import annotations

import dataclasses
from datetime import date
from typing import Iterable

from . import channel as ch

Results = list


def failures(results: Results) -> list[str]:
    """One line per problem: `FAIL channel contract: <label>: <problem>`."""
    return [f"FAIL channel contract: {label}: {p}" for label, problems in results for p in problems]


def _declaration(d: ch.Declaration) -> list[str]:
    out = []
    if not d.levels:
        out.append("no levels: name the object tree top to bottom")
    names = list(d.levels) + list(d.shared)
    for n in names:
        if not isinstance(n, str) or not ch.NAME.match(n):
            out.append(f"level {n!r} is not a lower-case name")
    for n in sorted({n for n in names if names.count(n) > 1}):
        out.append(f"level {n!r} is declared twice")
    if d.pull not in ch.PULLS:
        out.append(f"pull {d.pull!r} is none of {', '.join(ch.PULLS)}")
    if type(d.mature_days) is not int or d.mature_days < 0:
        out.append(f"mature_days {d.mature_days!r} is not a whole number of days")
    if not d.writes:
        out.append("no write kinds: a channel takes at least updates")
    for k in d.writes:
        if k not in ch.WRITE_KINDS:
            out.append(f"write kind {k!r} is none of {', '.join(ch.WRITE_KINDS)}")
    if d.create_key and ch.CREATE not in d.writes:
        out.append("create_key without create in writes")
    return out


def _pull(adapter: ch.Channel, d: ch.Declaration, window: ch.Window, now: str, answered: str) -> tuple[list[str], tuple]:
    got = adapter.pull(window, now)
    if d.pull == ch.PULL_DIRECT:
        if not isinstance(got, ch.Pulled):
            return [f"a direct channel's pull returned {type(got).__name__}, not Pulled"], ()
        return [], got.rows
    if not isinstance(got, ch.Requested):
        return [f"a relayed channel's pull returned {type(got).__name__}, not Requested"], ()
    out = []
    if not got.ticket:
        out.append("the request has no ticket")
    try:
        if ch.when(got.deadline) <= ch.when(now):
            out.append(f"the deadline {got.deadline} is not after now {now}")
    except (TypeError, ValueError) as e:
        out.append(f"the deadline {got.deadline!r} is not an ISO time with zone ({e})")
    if got.on_expire not in ch.ON_EXPIRE:
        out.append(f"on_expire {got.on_expire!r} is none of {', '.join(ch.ON_EXPIRE)}")
    if not got.notify:
        out.append("the request names no one to tell at the deadline")
    if out:
        return out, ()
    early = adapter.collect(got.ticket, now)
    if early is not None:
        out.append(f"collect before the answer returned {type(early).__name__}, not None")
    if not answered:
        return out + ["a relayed channel's check needs `answered`, a time the world has answered by"], ()
    back = adapter.collect(got.ticket, answered)
    if not isinstance(back, ch.Pulled):
        return out + [f"collect after the answer returned {type(back).__name__}, not Pulled"], ()
    return out, back.rows


def _read(adapter: ch.Channel, d: ch.Declaration, window: ch.Window, now: str, answered: str) -> tuple:
    got = adapter.pull(window, now)
    if isinstance(got, ch.Requested):
        back = adapter.collect(got.ticket, answered or now)
        return back.rows if isinstance(back, ch.Pulled) else ()
    return got.rows if isinstance(got, ch.Pulled) else ()


def _objects(d: ch.Declaration, rows: Iterable[ch.Row]) -> list[str]:
    out, seen = [], set()
    for r in rows:
        o = r.obj
        while o is not None and o.key() not in seen:
            seen.add(o.key())
            name = f"{o.level} {o.id}"
            if o.level in d.shared:
                if o.parent is not None:
                    out.append(f"{name}: a shared object with a parent")
            elif o.level not in d.levels:
                out.append(f"{name}: level {o.level!r} is not declared")
            else:
                i = d.levels.index(o.level)
                if i == 0 and o.parent is not None:
                    out.append(f"{name}: a top-level object with a parent")
                elif i > 0 and o.parent is None:
                    out.append(f"{name}: no parent on level {d.levels[i - 1]!r}")
                elif i > 0 and o.parent.level != d.levels[i - 1]:
                    out.append(f"{name}: parent on level {o.parent.level!r}, not {d.levels[i - 1]!r}")
            if not o.id:
                out.append(f"{o.level}: an object without an id")
            o = o.parent
    return out


def _rows(rows: tuple, window: ch.Window) -> list[str]:
    out, keys = [], []
    lo, hi = date.fromisoformat(window.since), date.fromisoformat(window.until)
    if not rows:
        out.append(f"no rows for {window.since}..{window.until}: the world needs at least one")
    for r in rows:
        keys.append((r.obj.key(), r.day))
        try:
            if not lo <= date.fromisoformat(r.day) <= hi:
                out.append(f"{r.obj.level} {r.obj.id} {r.day}: outside the window {window.since}..{window.until}")
        except (TypeError, ValueError):
            out.append(f"{r.obj.level} {r.obj.id}: day {r.day!r} is not an ISO date")
    for (obj, day) in sorted({k for k in keys if keys.count(k) > 1}):
        out.append(f"{obj[0]} {obj[1]} {day}: more than one row")
    return out


def _reread(adapter: ch.Channel, d: ch.Declaration, first: tuple, window: ch.Window, now: str, answered: str,
            sent: list) -> list[str]:
    second = _read(adapter, d, window, now, answered)
    out = []
    if sent:
        out.append(f"reading sent {len(sent)} write(s)")
    a = {(r.obj.key(), r.day): r.values for r in first}
    b = {(r.obj.key(), r.day): r.values for r in second}
    if set(a) != set(b):
        out.append(f"reading again gave other objects or days: {len(set(a) ^ set(b))} differ")
    today = ch.when(now).date().isoformat()
    for k in sorted(set(a) & set(b)):
        if ch.mature(k[1], today, d.mature_days) and a[k] != b[k]:
            out.append(f"{k[0][0]} {k[0][1]} {k[1]}: a mature day's values changed on reading again")
    return out


def _update(adapter: ch.Channel, d: ch.Declaration, op: ch.WriteOp) -> tuple[list[str], "ch.Sent | None"]:
    if op.kind != ch.UPDATE or not op.op_id or not op.field or not op.obj.id:
        return [f"the update case is not one update with an op id, an object and a field: {op!r}"], None
    got = adapter.write(op)
    if not isinstance(got, ch.Sent):
        return [f"the update returned {type(got).__name__}, not Sent: {got!r}"], None
    out = []
    if got.op_id != op.op_id:
        out.append(f"Sent carries op id {got.op_id!r}, not {op.op_id!r}")
    if got.obj_id != op.obj.id:
        out.append(f"Sent names object {got.obj_id!r}, not {op.obj.id!r}")
    back = adapter.read_back(op, got)
    if not isinstance(back, ch.ReadBack) or back.op_id != op.op_id:
        out.append(f"read back is not this op's ReadBack: {back!r}")
    elif not back.found:
        out.append("read back did not find the written field")
    elif not ch.same_value(back.value, op.value):
        out.append(f"read back shows {back.value!r}, not {op.value!r}")
    return out, got


def _create(adapter: ch.Channel, d: ch.Declaration, op: "ch.WriteOp | None", update: ch.WriteOp) -> list[str]:
    if ch.CREATE not in d.writes:
        probe = op or dataclasses.replace(update, op_id=update.op_id + ".create", kind=ch.CREATE,
                                          obj=ch.Obj(update.obj.level, "", update.obj.parent), field="", value={},
                                          tag=update.op_id[-8:])
        got = adapter.write(probe)
        return [] if isinstance(got, ch.Refused) else [f"a create on a channel that takes none returned {got!r}, not Refused"]
    if op is None:
        return ["the channel takes creates: the check needs a `create` case"]
    mark = op.key if d.create_key else op.tag
    if op.kind != ch.CREATE or not op.op_id or op.obj.id or not isinstance(op.value, dict):
        return [f"the create case is not one create with an op id, no object id and a mapping of fields: {op!r}"]
    if not mark:
        return ["the create case has no " + ("idempotency key" if d.create_key else "name tag") + " to find it again by"]
    got = adapter.write(op)
    if not isinstance(got, ch.Sent):
        return [f"the create returned {type(got).__name__}, not Sent: {got!r}"]
    out = []
    if got.op_id != op.op_id:
        out.append(f"Sent carries op id {got.op_id!r}, not {op.op_id!r}")
    if not got.obj_id:
        out.append("Sent of a create carries no new object id")
    found = adapter.find(op.obj.level, op.obj.parent, mark)
    if [o.id for o in found] != [got.obj_id]:
        out.append(f"find by {'key' if d.create_key else 'tag'} {mark!r} gave {[o.id for o in found]}, not [{got.obj_id!r}]")
    back = adapter.read_back(op, got)
    if not isinstance(back, ch.ReadBack) or not back.found:
        out.append("read back did not find the new object")
    elif not isinstance(back.value, dict) or any(not ch.same_value(back.value.get(k), v) for k, v in op.value.items()):
        out.append(f"read back shows {back.value!r}, not the fields sent {op.value!r}")
    return out


def _changes(adapter: ch.Channel, d: ch.Declaration, op: ch.WriteOp, now: str, before: str) -> list[str]:
    seen = [c for c in adapter.changes(before, now) if c.obj.key() == op.obj.key() and c.field == op.field]
    if not seen:
        return [f"the update to {op.obj.level} {op.obj.id} {op.field} is not among the recorded changes"]
    c = seen[-1]
    out = []
    if c.actor not in ch.ACTORS:
        out.append(f"actor {c.actor!r} is none of person, tool or empty")
    if d.change_ids and c.op_id != op.op_id:
        out.append(f"the channel records op ids, but the change carries {c.op_id!r}, not {op.op_id!r}")
    if not d.change_ids and c.op_id:
        out.append(f"the channel records no op ids, but the change carries {c.op_id!r}")
    source = ch.classify(c, [ch.Written(op.op_id, op.obj, op.field, op.value, now)], [])
    if source != ch.OWN:
        out.append(f"our own update is classified {source!r}, not {ch.OWN!r}")
    return out


def check(adapter: ch.Channel, *, window: ch.Window, now: str, update: ch.WriteOp,
          create: "ch.WriteOp | None" = None, answered: str = "") -> Results:
    """Run every rule on `adapter`; a rule that cannot run because an earlier one failed reports why."""
    d = adapter.declare()
    results: Results = [("declaration", _declaration(d))]
    if results[0][1]:
        return results + [("pull", ["not run: the declaration does not check"])]
    sent: list = []
    original, own = adapter.write, "write" in vars(adapter)
    adapter.write = lambda op: sent.append(op) or original(op)  # a spy on the instance while reading; the class is untouched
    try:
        problems, rows = _pull(adapter, d, window, now, answered)
        results.append(("pull", problems))
        if not rows:
            return results + [("rows", [f"no rows for {window.since}..{window.until}: the world needs at least one"])]
        results += [("objects", _objects(d, rows)), ("rows", _rows(rows, window)),
                    ("reread", _reread(adapter, d, rows, window, now, answered, sent))]
    finally:
        if own:
            adapter.write = original
        else:
            del adapter.write
    problems, done = _update(adapter, d, update)
    results.append(("update", problems))
    results.append(("create", _create(adapter, d, create, update)))
    if done is None:
        return results + [("changes", ["not run: the update was not sent"])]
    since = (ch.when(now) - ch.MATCH_SLACK).isoformat()
    results.append(("changes", _changes(adapter, d, update, now, since)))
    return results
