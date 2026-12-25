"""`apply kb.writes/1`: an order done step by step in the registered folder, each result kept as it happens.

Nothing is ever deleted. A file that is replaced is moved to archive/<day>/, and only after the new bytes were downloaded and match.
What broke half way is finished by running the order again: what already stands is looked at first, a create is never repeated blind,
and a step that was done once is not done again."""

from __future__ import annotations

import json
from contextlib import closing

from kblib import layout, openmax, orders, roots, scan, store, tree
from kblib.core import Refusal, alone, now

MAX_FILE = 100 * 1024 * 1024      # bigger needs a multipart upload, which the client program does not do
MAX_PAGE = 100_000                # bytes: the body travels as one argument of the client program
NOT_MADE = "not made"      # the intent of a page create that was answered with a refusal
ANSWERED = "answered"      # the intent of a call that came back, whatever it said
NEVER = ("too_large",)     # failures no later try mends
WRITTEN = ("done", "skipped")


def history(con, key: str) -> dict[str, dict]:
    """{op: what was last kept of it}: {step, result, made (the produced_at of the document that wrote), root, superseded}."""
    return {op: json.loads(value) for op, value in con.execute("SELECT op, value FROM result WHERE request = ? ORDER BY rowid", (key,))}


def _stands(held: dict | None, op: dict) -> bool:
    """This very step was carried out: it is not carried out again."""
    return bool(held) and held["step"] == op and held["result"]["status"] in WRITTEN and not held.get("superseded")


def _made_of(key: str, held: dict) -> str | None:
    """When the document that wrote this result was made; None when that cannot be known."""
    return held.get("made") or orders.first_made(key, held["step"])


def _settled(key: str, held: dict | None, op: dict, made: str) -> bool:
    """Nothing is left for the hourly task to do with this step of the document made at `made`."""
    if not held or held["step"] != op:
        return False
    if _stands(held, op):
        return True
    if held["result"]["status"] == "failed":
        return held["result"]["code"] in NEVER
    return _made_of(key, held) == made      # held, or passed over for a later order: a new document asks again


def _owed(key: str, held: dict | None, op: dict, made: str, retry: bool) -> bool:
    """What a run that was cut off left of this step is reported as it was. By hand, only what was carried out: a held or failed
    step is asked again."""
    return _settled(key, held, op, made) if retry else _stands(held, op)


def cut_off(con, key: str) -> bool:
    """The last run never came to its end (a kill, a stop file): it has no receipt until a run does."""
    run = con.execute("SELECT MAX(run) FROM run WHERE request = ?", (key,)).fetchone()[0]
    return bool(run) and not con.execute("SELECT 1 FROM finished WHERE request = ? AND run = ?", (key, run)).fetchone()


def unreported(con, key: str) -> dict[str, dict]:
    """{op: what was last kept of it} in the runs after the last finished one: what they did has no receipt yet."""
    last = con.execute("SELECT COALESCE(MAX(run), 0) FROM finished WHERE request = ?", (key,)).fetchone()[0]
    rows = con.execute("SELECT op, value FROM result WHERE request = ? AND run > ? ORDER BY rowid", (key, last))
    return {op: json.loads(value) for op, value in rows}


def take_over(con, key: str, run: int) -> None:
    """The calls of the runs that were cut off are this run's to report: its receipt is the only one they will have. So is the call
    a run was killed in the middle of: it was asked, and nobody saw the answer."""
    asked = con.execute("SELECT detail, at FROM intent WHERE request = 'call' AND op = ? ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
    with con:
        if asked and asked[0] != ANSWERED:
            call = json.loads(asked[0])
            con.execute("INSERT INTO audit VALUES (?, ?, ?, ?, ?, ?, ?)", (key, run, call["op"], call["command"], call["node_id"],
                                                                         "no answer: the run was stopped during this call", asked[1]))
            store.add(con, "intent", ("call", key, ANSWERED))
        con.execute("UPDATE audit SET run = ? WHERE request = ? AND run < ? AND run > "
                    "(SELECT COALESCE(MAX(run), 0) FROM finished WHERE request = ?)", (run, key, run, key))


def waiting(con, doc: dict) -> bool:
    """Whether the hourly task has anything to run of this document."""
    key = orders.key(doc["producer"], doc["request"])
    last = history(con, key)
    return cut_off(con, key) or not all(_settled(key, last.get(op["op"]), op, doc["produced_at"]) for op in doc["ops"])


def _targets(root: str, op: dict, page_id: str | None = None) -> set[tuple]:
    """What a step writes over: a page by its key and by its id (`page_id`, where it is known), a file by its place, a moved file by its
    node and the place it takes. A folder is never written over."""
    if op["kind"] == "page":
        return ({("page", root, op["key"])} if "key" in op else set()) | ({("page_id", page_id)} if page_id else set())
    if op["kind"] == "file":
        return {("file", root, op["path"], op["name"])}
    if op["kind"] == "refile":
        return {("node", op["node_id"]), ("file", root, op["to_path"], op["name"])}
    return set()


def superseded(con, doc: dict) -> dict[str, set]:
    """{op: the targets of it that a later step wrote}: of an order made after this one, or further down this one. A step that names its
    page by id is not among them: the revision it read says whether the page was written since."""
    key, mine = orders.key(doc["producer"], doc["request"]), orders.made(doc["produced_at"])
    position = {op["op"]: n for n, op in enumerate(_order(doc["ops"]))}
    written = []
    for other, value in con.execute("SELECT request, value FROM result ORDER BY rowid"):
        held = json.loads(value)
        if held["result"]["status"] in WRITTEN and not held.get("superseded") and (at := _made_of(other, held)):
            written.append((orders.made(at), other, held["step"]["op"], _targets(held["root"], held["step"], held["result"].get("page_id"))))
    pages = dict(con.execute("SELECT key, page_id FROM page WHERE root = ? ORDER BY rowid", (doc["root"],)))
    out: dict[str, set] = {}
    for op in doc["ops"]:
        if "page_id" in op:
            continue
        targets = _targets(doc["root"], op, pages.get(op.get("key")))
        for at, other, other_op, took in written:
            if targets & took and (at, other) >= (mine, key) and (at > mine or other != key or position.get(other_op, -1) > position[op["op"]]):
                out.setdefault(op["op"], set()).update(targets & took)
    return out


class Held(Exception):
    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code, self.reason = code, reason


class Failed(Held):
    pass


class Run:
    def __init__(self, doc: dict, folder, con, run: int):
        self.doc, self.folder, self.con, self.run = doc, folder, con, run
        self.alias, self.key = doc["root"], orders.key(doc["producer"], doc["request"])
        self.root = roots.get(self.alias)
        if self.root["source_only"]:
            raise Refusal("root_source_only", f"{self.alias} is an old folder files are only moved out of", root=self.alias)
        self.kb, self.top = self.root["kb"], self.root["node_id"]
        self.client = openmax.Client(self.root["org"])
        self.op = ""

    # ---- what every step uses ----------------------------------------------------------------------------------------------------

    def keep(self, table: str, *values) -> None:
        with self.con:
            store.add(self.con, table, values)

    def answered(self, command: str, node_id: str | None, outcome: str) -> None:
        with self.con:
            store.add(self.con, "audit", (self.key, self.run, self.op, command, node_id, outcome))
            store.add(self.con, "intent", ("call", self.key, ANSWERED))

    def write(self, command: str, node_id: str | None, **params):
        """One write, in the audit whatever becomes of it: asked is kept before it is sent, for a run that is killed meanwhile."""
        self.keep("intent", "call", self.key, json.dumps({"op": self.op, "command": command, "node_id": node_id}))
        try:
            out = self.client.write(command, **params)
        except Exception as e:
            self.answered(command, node_id, (str(e) or type(e).__name__)[:200])
            raise
        if command == "kb.upload":
            node_id = out.get("nodeId")
        elif command == "kb.folder_create":
            node_id = out.get("id")
        self.answered(command, node_id, "ok")
        return out

    def inside(self, node_id: str, top: str | None = None) -> None:
        if not tree.under(self.client, self.kb, self.top if top is None else top, node_id):
            raise Held("outside_root", f"{node_id} is not below a registered folder")

    def node(self, node_id: str) -> dict | None:
        return tree.node(self.client, self.kb, node_id)

    def children(self, folder: str) -> list[dict]:
        return tree.children(self.client, self.kb, folder)

    def folder_id(self, path: str, create: bool = True) -> tuple[str | None, bool]:
        """(the folder of `path`, whether any of it was made now). A folder met before is known by its id, whatever it is called.
        With create=False nothing is made: (None, False) when it is not there."""
        at, made, parts = self.top, False, path.split("/")
        for n in range(len(parts)):
            sub, name = "/".join(parts[:n + 1]), parts[n]
            row = self.con.execute("SELECT node_id FROM folder WHERE root = ? AND path = ? ORDER BY rowid DESC LIMIT 1", (self.alias, sub)).fetchone()
            if row:
                held = self.node(row[0])
                if held and held.get("node_type") == "folder" and (held.get("parent_id") or tree.WHOLE) == at:
                    at = row[0]
                    continue
            named = [k for k in self.children(at) if k.get("name") == name]
            folders = [k for k in named if k.get("node_type") == "folder"]
            if len(folders) > 1:
                raise Held("name_twice", f"two folders are called {sub}")
            if named and not folders:
                raise Held("not_a_folder", f"{sub} is not a folder")
            if folders:
                at = folders[0]["id"]
            elif not create:
                return None, False
            else:
                where = {}                             # the top of a whole knowledge base has no parent to name
                if at != tree.WHOLE:
                    self.inside(at)
                    where = {"parentId": at}
                at = self.write("kb.folder_create", None, kbId=self.kb, name=name, **where)["id"]
                made = True
            self.keep("folder", self.alias, sub, at)
        return at, made

    def move(self, node_id: str, to: str) -> None:
        self.inside(node_id)
        self.inside(to)
        self.write("kb.node_move", node_id, kbId=self.kb, nodeId=node_id, parentId=to)

    def rename(self, node_id: str, name: str) -> None:
        self.inside(node_id)
        self.write("kb.node_rename", node_id, kbId=self.kb, nodeId=node_id, name=name)

    def archive(self, node_id: str) -> None:
        folder, _ = self.folder_id(f"{layout.ARCHIVE}/{now().date().isoformat()}")
        self.move(node_id, folder)

    # ---- folder and file ---------------------------------------------------------------------------------------------------------

    def folder_step(self, op: dict) -> dict:
        node_id, made = self.folder_id(op["path"])
        return {"status": "done" if made else "skipped", "node_id": node_id}

    def file_step(self, op: dict) -> dict:
        path, name, sha, size = op["path"], op["name"], op["sha256"], op["size"]
        if size > MAX_FILE:
            raise Failed("too_large", f"{size} bytes is over the {MAX_FILE} limit")
        folder, _ = self.folder_id(path)
        kids = self.children(folder)
        if layout.creative_folder(path) and name.lower().endswith(layout.MEDIA) and not any(k.get("name") == layout.SOURCES_FILE for k in kids):
            raise Held("sources_missing", f"{path} has no {layout.SOURCES_FILE}: what this was made from would be unknown")
        same = [k for k in kids if k.get("name") == name]
        if any(k.get("node_type") != "file" for k in same):
            raise Held("name_taken", f"{path}/{name} is not a file")
        done = {"status": "skipped", "sha256": sha, "size": size}
        for k in same:
            row = self.con.execute("SELECT artifact_id, sha256 FROM placed WHERE node_id = ? ORDER BY rowid DESC LIMIT 1", (k["id"],)).fetchone()
            if row and row == (k.get("artifact_id"), sha):
                return {**done, "node_id": k["id"]}
        if len(same) == 1 and tree.sha256(tree.download(self.client, self.kb, same[0]["id"])) == sha:
            sent = self.con.execute("SELECT 1 FROM audit WHERE command = 'kb.upload' AND node_id = ? AND outcome = 'ok'", (same[0]["id"],))
            self.placed(same[0]["id"], name, sha, size, "checked" if sent.fetchone() else "found")
            return {**done, "node_id": same[0]["id"]}
        if op["on_same_name"] == "skip" and not all(self.ours(k) for k in same):
            raise Held("name_taken", f"{path}/{name} is another file")
        temp = f"{name}{layout.UPLOADING}{sha[:8]}"
        left = [k for k in kids if k.get("name") == temp and k.get("node_type") == "file"]
        if left:
            new = left[0]["id"]
        else:
            self.inside(folder)
            new = self.write("kb.upload", None, filePath=str(self.folder / orders.beside(op)[0]), parentId=folder, filename=temp)["nodeId"]
        data = tree.download(self.client, self.kb, new)
        if tree.sha256(data) != sha or len(data) != size:
            self.rename(new, f"{name}{layout.FAILED}")
            self.archive(new)
            raise Failed("check_failed", "what the knowledge base holds is not the file that was sent; nothing was replaced")
        for k in same:
            self.archive(k["id"])
        self.rename(new, name)
        self.placed(new, name, sha, size)
        return {"status": "done", "node_id": new, "sha256": sha, "size": size, **({"archived_node_ids": [k["id"] for k in same]} if same else {})}

    def placed(self, node_id: str, name: str, sha: str, size: int, state: str = "checked") -> None:
        """A file that is as the order says: "checked" one we uploaded, "found" one that was there with the same bytes."""
        found = self.node(node_id) or {}
        self.keep("placed", self.alias, node_id, found.get("artifact_id"), name, sha, size, state)

    def ours(self, node: dict) -> bool:
        """We uploaded this node and it still holds what we put there."""
        row = self.con.execute("SELECT artifact_id, state FROM placed WHERE node_id = ? ORDER BY rowid DESC LIMIT 1", (node["id"],)).fetchone()
        return row == (node.get("artifact_id"), "checked")

    # ---- refile ------------------------------------------------------------------------------------------------------------------

    def refile_step(self, op: dict) -> dict:
        try:
            source = roots.get(op.get("from_root", self.alias))
        except Refusal as r:
            raise Held("outside_root", r.error) from None
        if source["kb"] != self.kb:
            raise Held("outside_root", "a file is only moved within one knowledge base")
        node_id, name = op["node_id"], op["name"]
        held = self.node(node_id)
        if not held:
            raise Held("gone", f"{node_id} is not there")
        if held.get("node_type") != "file":
            raise Held("not_a_file", f"{node_id} is not a file")
        artifact = op["token"].rsplit("@", 1)[0]
        ours = self.con.execute("SELECT 1 FROM intent WHERE request = ? AND op = ? AND detail = ?",
                                (self.key, op["op"], node_id)).fetchone()
        there, _ = self.folder_id(op["to_path"], create=False)
        if held.get("artifact_id") == artifact and there and held.get("parent_id") == there and held.get("name") == name:
            return {"status": "skipped", "node_id": node_id}
        if tree.token(held) != op["token"] and not (ours and held.get("artifact_id") == artifact):
            raise Held("changed_since", f"{node_id} changed since the role saw it")
        if not (ours and tree.under(self.client, self.kb, self.top, node_id)):
            self.inside(node_id, source["node_id"])
        folder, _ = self.folder_id(op["to_path"])
        if any(k.get("name") == name and k["id"] != node_id for k in self.children(folder)):
            raise Held("name_taken", f"{op['to_path']}/{name} is taken")
        self.keep("intent", self.key, op["op"], node_id)
        # The source was checked against its own registered folder above; the target against the order's.
        self.inside(folder)
        if held.get("parent_id") != folder:
            self.write("kb.node_move", node_id, kbId=self.kb, nodeId=node_id, parentId=folder)
        if held.get("name") != name:
            self.rename(node_id, name)
        after = self.node(node_id) or {}
        if (after.get("parent_id"), after.get("name")) != (folder, name):
            raise Failed("kb_error", "the knowledge base does not show the file where it was moved")
        return {"status": "done", "node_id": node_id}

    # ---- page --------------------------------------------------------------------------------------------------------------------

    def revision(self, page_id: str):
        return tree.revision(self.client, page_id)

    def page_kept(self, key: str, page_id: str, node_id: str, revision, sha: str) -> None:
        self.keep("page", self.alias, key, page_id, node_id, json.dumps(revision), sha)

    def page_step(self, op: dict) -> dict:
        data = (self.folder / orders.beside(op)[0]).read_bytes()
        if len(data) > MAX_PAGE:
            raise Failed("too_large", f"{len(data)} bytes is over the {MAX_PAGE} a page body may be here")
        if "page_id" in op:
            return self.page_by_id(op, data.decode("utf-8"))
        body, sha, key = data.decode("utf-8"), op["body_sha256"], op["key"]
        row = self.con.execute("SELECT page_id, node_id, revision, sha256 FROM page WHERE root = ? AND key = ? ORDER BY rowid DESC LIMIT 1",
                               (self.alias, key)).fetchone()
        if row and self.node(row[1]):
            return self.page_update(op, key, body, row[0], row[1], json.loads(row[2]), row[3])
        read = op.get("base_revision_id")
        folder, _ = self.folder_id(op["path"], create=read is None)
        same = [k for k in self.children(folder) if k.get("name") == op["title"]] if folder else []
        if read is not None and len(same) == 1 and same[0].get("page_id"):      # the page that was read, whoever made it
            return self.page_update(op, key, body, same[0]["page_id"], same[0]["id"], None, None)
        if read is not None and not same:
            raise Held("page_edited", f"{op['path']}/{op['title']} was read at {read} and is not there any more")
        intent = ("page", f"{self.alias}/{key}")
        asked = [folder, op["title"], sha]                              # where a create goes and what it says, kept before it is sent
        if same:
            # Only a create that was sent for this folder and title and never answered is taken up: a key that has had a page is
            # done with that, and a page found anywhere else, or under another title, is somebody else's.
            tried = self.con.execute("SELECT detail FROM intent WHERE request = ? AND op = ? ORDER BY rowid DESC LIMIT 1", intent).fetchone()
            sent = json.loads(tried[0]) if tried and tried[0] != NOT_MADE else []
            if not (not row and sent[:2] == asked[:2] and len(same) == 1 and same[0].get("page_id")):
                raise Held("name_taken", f"{op['path']}/{op['title']} is there already and was not made for {key}")
            # the reply to an earlier create was lost: take the page it made and write the body into it
            page_id = same[0]["page_id"]
            revision, holds = self.says(page_id)
            # changed since (or unreadable): somebody's edit, held like any other unless the order says overwrite
            untouched = holds == (sent[2] if len(sent) > 2 else sha)
            return self.page_update(op, key, body, page_id, same[0]["id"], revision if untouched else None, None)
        self.inside(folder)
        self.keep("intent", *intent, json.dumps(asked, ensure_ascii=False))
        try:
            made = self.write("kb.page_create", None, kbId=self.kb, parentId=folder, title=op["title"], format=op["format"], body=body,
                              message=f"kb {self.doc['request']}")
        except (openmax.KbError, Refusal) as e:
            status = getattr(e, "status", None)
            if isinstance(e, Refusal) or (status is not None and status < 500):          # an answer that says nothing was made
                self.keep("intent", *intent, NOT_MADE)
            raise
        revision = made.get("current_revision_id", made.get("revision_id")) or self.revision(made["id"])
        self.page_kept(key, made["id"], made["node_id"], revision, sha)
        return {"status": "done", "page_id": made["id"], "node_id": made["node_id"], "revision_id": revision}

    def page_by_id(self, op: dict, body: str) -> dict:
        """A page that is there already, whatever its folder is called: updated at the revision that was read, or held."""
        page_id = op["page_id"]
        if not tree.page_there(self.client, page_id):
            raise Held("gone", f"the page {page_id} is not there")
        row = self.con.execute("SELECT key, node_id, revision, sha256 FROM page WHERE root = ? AND page_id = ? ORDER BY rowid DESC LIMIT 1",
                               (self.alias, page_id)).fetchone()
        # A page no role gave a key is kept under its id: a role's key has no ':'.
        key, node_id, ours, written = (row[0], row[1], json.loads(row[2]), row[3]) if row else (f"page:{page_id}", None, None, None)
        return self.page_update(op, key, body, page_id, self.page_node(page_id, node_id), ours, written)

    def page_node(self, page_id: str, known: str | None) -> str:
        """The node of a page, which the page itself does not name: the one it was last seen at, or else the one the folder lists."""
        seen = self.con.execute("SELECT node_id FROM seen WHERE root = ? AND json_extract(value, '$.page_id') = ? ORDER BY rowid DESC LIMIT 1",
                                (self.alias, page_id)).fetchone()
        for node_id in filter(None, (known, seen and seen[0])):
            if (self.node(node_id) or {}).get("page_id") == page_id:
                return node_id
        found = next((n["id"] for n, _ in scan.walk(self.client, self.kb, self.top) if n.get("page_id") == page_id), None)
        if not found:
            raise Held("outside_root", f"the page {page_id} is not below the registered folder")
        return found

    def says(self, page_id: str) -> tuple[object, str | None]:
        """(revision, digest of the body it holds) as one; (None, None) when the two cannot be had together. Such a page is never
        taken for ours."""
        revision, body = tree.page(self.client, page_id)
        return revision, None if body is None else tree.sha256(body)

    def wrote_it(self, key: str, page_id: str) -> str | None:
        """The digest of the body last sent to this page, when the page still says exactly that: the write went through and was never
        noted (a kill, a lost reply), so that revision is ours and not somebody's edit."""
        sent = self.con.execute("SELECT detail FROM intent WHERE request = ? AND op = ? ORDER BY rowid DESC LIMIT 1",
                                ("page-write", f"{self.alias}/{key}")).fetchone()
        if not sent:
            return None
        return sent[0] if self.says(page_id)[1] == sent[0] else None

    def page_update(self, op: dict, key: str, body: str, page_id: str, node_id: str, ours, written: str | None) -> dict:
        self.inside(node_id)
        current, read = self.revision(page_id), op.get("base_revision_id")
        if current != ours and (ours is not None or read is not None) and (sent := self.wrote_it(key, page_id)):
            ours, written = current, sent
            self.page_kept(key, page_id, node_id, current, sent)
        # The order says which revision its writer read: that one is updated, whoever wrote it. A page that already says what this
        # step says, by our own write, is done; without the revision, only what was last written here is updated.
        done = current == ours and written == op["body_sha256"]
        edited = not done and current != (ours if read is None else read)
        overwrite = op.get("on_conflict") == "overwrite"
        result = {"page_id": page_id, "node_id": node_id}
        if done:
            return {"status": "skipped", "revision_id": current, **result}
        if edited and not overwrite:
            raise Held("page_edited", "the page was changed in the knowledge base since it was last " + ("written here" if read is None else "read"))
        over = current if edited else None
        self.keep("intent", "page-write", f"{self.alias}/{key}", op["body_sha256"])
        for attempt in (0, 1):
            try:
                self.write("kb.page_content_write", node_id, pageId=page_id, body=body, baseRevisionId=current,
                           message=f"kb {self.doc['request']}")
                break
            except openmax.KbError as e:
                if e.status != 409:
                    raise
                if not overwrite or attempt:
                    raise Held("page_edited", "the page was changed while it was being written") from None
                current = over = self.revision(page_id)
        revision = self.revision(page_id)
        self.page_kept(key, page_id, node_id, revision, op["body_sha256"])
        return {"status": "done", "revision_id": revision, **result, **({"overwritten_revision_id": over} if over is not None else {})}

    # ---- the order ---------------------------------------------------------------------------------------------------------------

    def wrote(self) -> bool:
        """This step changed something, in this run or in one that was cut off before it."""
        return bool(self.con.execute("SELECT 1 FROM audit WHERE request = ? AND run = ? AND op = ? AND outcome = 'ok'",
                                     (self.key, self.run, self.op)).fetchone())

    def step(self, op: dict) -> dict:
        self.op = op["op"]
        held, made, passed = self.last.get(op["op"]), self.doc["produced_at"], False
        owed = self.owed.get(op["op"])
        try:
            if owed and _owed(self.key, owed, op, made, self.retry):      # carried out by a run that was cut off: reported as it was
                out, made, passed = owed["result"], _made_of(self.key, owed), owed.get("superseded", False)
            elif _stands(held, op):                       # done once: an old order run again changes nothing
                out, made = {**held["result"], "status": "skipped"}, _made_of(self.key, held)
            elif self.retry and _settled(self.key, held, op, made):
                out, passed = held["result"], held.get("superseded", False)
            elif op["op"] in self.superseded:
                passed = True
                if op["kind"] == "refile" and ("node", op["node_id"]) not in self.superseded[op["op"]]:
                    raise Held("name_taken", f"{op['to_path']}/{op['name']} was written by a later step; this step was not run again")
                out = {"status": "skipped"}
            else:
                out = getattr(self, f"{op['kind']}_step")(op)
        except Held as h:
            out = {"status": "failed" if isinstance(h, Failed) else "held", "code": h.code, "reason": h.reason}
        except openmax.KbError as e:
            out = {"status": "failed", "code": "kb_error", "reason": str(e)[:200]}
        except Refusal:                                     # a switch turned off under the order stops all of it
            raise
        except Exception as e:                              # anything unforeseen is this step's, and the receipt stays whole
            out = {"status": "failed", "code": "kb_error", "reason": f"unexpected {type(e).__name__}: {e}"[:200]}
        if out["status"] == "skipped" and not passed and self.wrote():       # cut off between the write and the note of it
            out = {**out, "status": "done"}
        result = {"op": op["op"], "kind": op["kind"], **{k: v for k, v in out.items() if v is not None and k not in ("op", "kind")}}
        kept = {"step": op, "result": result, "made": made, "root": self.alias, **({"superseded": True} if passed else {})}
        self.keep("result", self.key, self.run, op["op"], json.dumps(kept, ensure_ascii=False))
        return result


def _order(ops: list[dict]) -> list[dict]:
    """The order as written, except that a sources.json goes first: a picture is never in a creative's folder without its note."""
    return sorted(ops, key=lambda op: not (op["kind"] == "file" and op["name"] == layout.SOURCES_FILE))


def apply(request: str | None, file: str | None = None, dry_run: bool = False, producer: str | None = None, retry: bool = False) -> dict:
    """`retry` is the hourly task's: only what is still waiting runs, every other step keeps what was last said of it."""
    path = file or orders.find(request, producer)
    doc, folder = orders.read(path)
    if request and doc["request"] != request:
        raise Refusal("order_invalid", f"the file's request is {doc['request']}, not {request}", request=request)
    with closing(store.open_db()) as con:
        roots.get(doc["root"])
        code, words = openmax.switches()
        if code in openmax.STOPPED:
            raise Refusal(code, words, ["openmax-kb doctor"])
        if dry_run or code is not None:
            orders.check_beside(path, folder, doc["ops"])
            results = [{"op": op["op"], "kind": op["kind"], "status": "planned"} for op in doc["ops"]]
            return {"request": doc["request"], "mode": "plan", "why": "--dry-run" if dry_run else words, "results": results}
        with alone("apply.lock", "another order is being applied"):
            key = orders.key(doc["producer"], doc["request"])
            last, passed, owed = history(con, key), superseded(con, doc), unreported(con, key)
            orders.check_beside(path, folder, [op for op in doc["ops"] if op["op"] not in passed and not _stands(last.get(op["op"]), op)
                                               and not _owed(key, owed.get(op["op"]), op, doc["produced_at"], retry)
                                               and not (retry and _settled(key, last.get(op["op"]), op, doc["produced_at"]))])
            run = con.execute("SELECT COALESCE(MAX(run), 0) + 1 FROM run WHERE request = ?", (key,)).fetchone()[0]
            job = Run(doc, folder, con, run)
            job.last, job.superseded, job.retry, job.owed = last, passed, retry, owed
            job.keep("run", key, doc["producer"], doc["root"], run)
            take_over(con, key, run)
            done = {op["op"]: job.step(op) for op in _order(doc["ops"])}
            job.keep("finished", key, run)                 # only a run that came to its end has a receipt
    results = [done[op["op"]] for op in doc["ops"]]
    counts = {s: sum(r["status"] == s for r in results) for s in ("done", "skipped", "held", "failed")}
    return {"request": doc["request"], "producer": doc["producer"], "mode": "applied", "counts": counts, "results": results}
