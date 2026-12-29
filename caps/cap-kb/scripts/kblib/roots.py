"""The folders a person confirmed this pack may work in. Registered by node id (or a whole knowledge base by its id), never looked for by
name. One is the layout root (writes, the hourly look and the local copy); others are old folders files may only be moved out of."""

from __future__ import annotations

import re

from kblib import layout, openmax, store, tree
from kblib.core import Refusal

ALIAS = re.compile(r"[a-z][a-z0-9_]{0,31}")


def all_roots() -> dict[str, dict]:
    """{alias: {kb, node_id, org, source_only, confirmed_by}}: the last registration of each alias."""
    con = store.open_db()
    try:
        rows = con.execute("SELECT alias, kb_id, node_id, org, source_only, confirmed_by FROM root ORDER BY rowid").fetchall()
    finally:
        con.close()
    return {r[0]: {"kb": r[1], "node_id": r[2], "org": r[3], "source_only": bool(r[4]), "confirmed_by": r[5]} for r in rows}


def get(alias: str) -> dict:
    found = all_roots().get(alias)
    if not found:
        raise Refusal("root_unknown", f"no folder is registered as {alias}", ["openmax-kb setup root <alias> <kbId> <nodeId> --confirmed-by <person>"],
                      root=alias)
    return found


def bases(client: openmax.Client) -> list[dict]:
    found = client.read("kb.list")
    return found if isinstance(found, list) else found.get("data") or []


def is_default_kb(client: openmax.Client, kb: str) -> bool:
    return any(k.get("id") == kb and k.get("is_default") is True for k in bases(client))


def register(alias: str, kb: str, node_id: str, confirmed_by: str, org: str | None = None, source_only: bool = False,
             replace: bool = False) -> dict:
    if not ALIAS.fullmatch(alias):
        raise Refusal("usage", "a root's name is lower-case letters, digits and underscores", ["openmax-kb --help"])
    whole = node_id == tree.WHOLE
    if whole and source_only:
        raise Refusal("usage", "--whole-kb is the client's library; an old folder to move files out of is named by its node", ["openmax-kb --help"])
    if not confirmed_by.strip():
        raise Refusal("usage", "--confirmed-by names the person who said this folder is the client's", ["openmax-kb --help"])
    held = all_roots()
    old = held.get(alias)
    if old and (old["kb"], old["node_id"], old["source_only"]) != (kb, node_id, source_only) and not replace:
        raise Refusal("root_exists", f"{alias} is already another folder; --replace moves it", root=alias)
    second = [a for a, r in held.items() if a != alias and not r["source_only"]]
    if second and not source_only:
        raise Refusal("root_second", f"{second[0]} is already the client's folder; an old folder is registered with --source-only", root=second[0])
    client = openmax.Client(org)
    try:
        if whole:                               # no node to look at: the knowledge base is listed, and its top can be read
            found = next((k for k in bases(client) if k.get("id") == kb), None)
            if found is None:
                raise Refusal("root_missing", f"this agent sees no knowledge base {kb}", node=kb)
            tree.children(client, kb, tree.WHOLE)
            found = {**found, "node_type": "folder"}
        else:
            found = tree.node(client, kb, node_id)
        if found is None:
            raise Refusal("root_missing", f"the knowledge base has no node {node_id}, or this agent cannot see it", node=node_id)
        if found.get("node_type") != "folder":
            raise Refusal("root_not_folder", f"{node_id} is a {found.get('node_type')}, not a folder", node=node_id)
        level = 0 if whole else len(tree.chain(client, kb, node_id))
        if level > layout.ROOT_MAX_LEVEL and not source_only:
            raise Refusal("root_too_deep", f"the folder is at level {level}; the layout needs it at level {layout.ROOT_MAX_LEVEL} or higher",
                          level=level)
        default = is_default_kb(client, kb)
    except openmax.KbError as e:
        raise Refusal("kb_error", str(e), ["openmax-kb doctor"], status=e.status) from None
    con = store.open_db()
    try:
        with con:
            store.add(con, "root", (alias, kb, node_id, org, int(source_only), confirmed_by.strip()))
    finally:
        con.close()
    return {"root": alias, "kb_id": kb, "node_id": node_id, "name": found.get("name"), "default_kb": default, "source_only": source_only,
            **({} if default else {"warning": "not the default knowledge base: the client's administrator has to give this agent write access"})}
