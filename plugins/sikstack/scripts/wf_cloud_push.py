"""CloudSession's push side, the mixin `CloudPush` it inherits: the commit step's diff, commit, the cold set's
eviction, send, the batches and the landed answer."""
from __future__ import annotations

import json
import re
import shlex

import wf_cold
from wf_store import ROOT, shown
from wf_stamp import engine_verdict, write_json, write_text

from wf_cloud import (
    CLOUD_BATCH_MAX, cloud_cold, _cloud_content, CLOUD_DERIVED, CLOUD_EMPTY_SHA, cloud_kind, cloud_note_refused,
    cloud_refused_line, _cloud_remove, cloud_scan, _cloud_write_bytes, CloudConflict, CloudError, CloudUnreachable,
    _sha,
)
from wf_cloud_lease import cloud_phase_checkout


class CloudPush:
    """CloudSession's push side, a mixin it inherits: the commit step's diff, its batches and their send, the
    eviction of the cold set, and the landed answer. Every method runs on a CloudSession (its state, its link and
    its pull side), and a test that sets a name on CloudSession shadows the one here."""

    # The commit step -----------------------------------------------------------------------------
    def _origin(self, rel: str, sha) -> str:
        """`command` when the command itself changed the path, `carried` when it changed before (an agent)."""
        return "carried" if self.pre.get(rel) == sha else "command"

    def _diff(self, post: dict, skip=()) -> list:
        """[(wire op, base entry after a 200 or None for a delete)] of every truth-set difference, bar the
        paths in `skip` (sync's mismatched paths, which only `sync --keep` resolves). A cold path in the base and
        absent here is unchanged (evicted: sikstack holds it), never a delete and never half of a move -- unless this
        command removed it on purpose (`cold_removed`: phase restore's move out of archived/); the event
        log sends only its lines past the synced offset, never a put."""
        files, out, adds, dels = self.base["files"], [], {}, {}
        removed = getattr(self, "cold_removed", set())
        for rel in sorted((set(files) | set(post)) - set(skip)):
            b, here = files.get(rel), post.get(rel)
            if b is None:
                adds[rel] = here
                continue
            if here is None:
                if not cloud_cold(rel) or rel in removed:
                    dels[rel] = b
                continue
            if here == b.get("sha256"):
                continue
            data = (ROOT / rel).read_bytes()
            if cloud_kind(rel) == "append":
                offset = b.get("offset") if b.get("kind") == "append" else None
                if not (isinstance(offset, int) and 0 <= offset <= len(data) and _sha(data[:offset]) == b.get("sha256")):
                    offset = 0  # settle_appends ran at the begin step: only a write since then gets here
                op = self._append_op(rel, data, offset, b.get("rev"), here)
                if op:
                    out.append(op)
                continue
            out.append(self._put_op(rel, data, b.get("rev"), here))
        # P7: a delete and an add of equal content are one move, so the record's history follows it.
        for rel, b in sorted(dels.items()):
            match = [a for a, sha in adds.items() if sha == b.get("sha256") and cloud_kind(a) == cloud_kind(rel)]
            ours = rel in self.pre or rel in removed
            if not match:
                out.append(({"op": "delete", "path": rel, "base_rev": b.get("rev"),
                             "origin": "command" if ours else "carried"}, None, rel))
                continue

            def tail(a, parts=rel.split("/")):
                other, n = a.split("/"), 0
                while n < min(len(parts), len(other)) and parts[-1 - n] == other[-1 - n]:
                    n += 1
                return (-n, a)
            to = min(match, key=tail)
            del adds[to]
            out.append(({"op": "move", "from": rel, "to": to, "base_rev": b.get("rev"),
                         "origin": "command" if ours else "carried"}, dict(b), to))
        for rel, here in sorted(adds.items()):
            data = (ROOT / rel).read_bytes()
            if cloud_kind(rel) == "append":
                op = self._append_op(rel, data, 0, None, here)
                if op:
                    out.append(op)
            else:
                out.append(self._put_op(rel, data, None, here))
        return out

    def _put_op(self, rel: str, data: bytes, base_rev, here: str) -> tuple:
        encoding, content = _cloud_content(data)
        op = {"op": "put", "path": rel, "base_rev": base_rev, "sha256": here, "encoding": encoding,
              "content": content, "origin": self._origin(rel, here)}
        entry = {"rev": None, "sha256": here, "kind": cloud_kind(rel)}
        if entry["kind"] == "append":
            op["kind"] = "append"
            entry["offset"] = len(data)
        return op, entry, rel

    def _append_op(self, rel: str, data: bytes, offset: int, rev, here: str):
        """P6: the complete lines past the synced offset, or None when there are none. A byte that is not utf-8
        goes as U+FFFD: a revisioned put would replace sikstack's whole log with this disk's unsent tail."""
        cut = data.rfind(b"\n", offset) + 1
        if cut <= offset:
            return None
        lines = data[offset:cut].decode("utf-8", errors="replace").split("\n")[:-1]
        entry = {"rev": rev, "sha256": _sha(data[:cut]), "kind": "append", "offset": cut}
        return {"op": "append", "path": rel, "lines": lines, "origin": self._origin(rel, here)}, entry, rel

    def commit(self, skip=(), evict: bool = True) -> int:
        """Steps 1 to 4: diff, the batches (each under CLOUD_BATCH_MAX as sent), journal `pushing`, P4, the base
        updated per landed batch, the journal cleared. A 409 or a network error keeps the disk as it is.
        Then (`evict`) the cold set is thinned, only once the push landed or there was nothing to push.
        Returns the number of ops sent. A stale process (an older engine than the stamp, judged after the begin step's
        pull) sends nothing and thins nothing: the journal its begin step opened is cleared, and a change on disk stays
        in the base's diff for a current engine's next command."""
        if engine_verdict()["stale"]:
            self.clear_journal()
            return 0
        if self.settle_appends():
            self.save_cache()
        post = cloud_scan(self.cache)
        planned = self._diff(post, skip)
        self.save_cache()
        held = {pid: who for pid, who in self.leased.items() if pid not in self.lease_exempt}
        for op, _entry, _rel in planned if held else ():
            for rel in (op.get("path"), op.get("from"), op.get("to")):
                bits = rel.split("/") if isinstance(rel, str) else []
                if len(bits) > 4 and bits[:3] == ["works", "phases", "active"] and bits[3] in held:
                    self.clear_journal()
                    raise CloudError(f"{rel} is in phase {bits[3]}, leased to checkout {held[bits[3]]}, its worktree "
                                     "phase's own checkout: nothing was sent to sikstack; make that change there, or put "
                                     f"sikstack's copy back here with sync --keep cloud {rel}")
        if not planned:
            self.clear_journal()
        else:
            self.send(planned)
        if evict:
            self.evict(post)  # the send writes only the session's own folder: the truth set on disk is still `post`
        return len(planned)

    def evict(self, disk=None) -> int:
        """Take off the disk what sikstack provably holds: each cold file whose bytes, hashed now, equal the base's
        sha256, and the event log's synced lines. Runs only with no journal (the push landed, the base updated)
        and the base at the newest head sikstack named. Never touches a path outside the truth set (a folder
        whose .gitignore is `*`), a cold file the base lacks (sikstack does not hold it) or one whose bytes
        differ from the base's (a change not yet sent). Each file goes on its own and the base is never changed
        for it (an evicted path stays in the base), so a stop midway leaves files the next eviction takes; the
        event log is rewritten to its unsent tail first, then its offset set to 0 (stopped between, the next
        settle_appends drops what sikstack holds). Returns the number of files taken off. `disk`: the caller's scan,
        when nothing has written the truth set since."""
        self.evicted = 0
        if self.journal() is not None or not isinstance(self.cloud_head, int) or self.base["head"] != self.cloud_head:
            return 0
        files, logs = self.base["files"], False
        for rel in sorted(disk if disk is not None else cloud_scan(self.cache)):
            b = files.get(rel)
            if not cloud_cold(rel) or not isinstance(b, dict):
                continue
            path = ROOT / rel
            try:
                data = path.read_bytes()
            except OSError:
                continue
            if cloud_kind(rel) == "append":
                offset = b.get("offset")
                if not (b.get("kind") == "append" and isinstance(offset, int) and 0 < offset <= len(data)
                        and _sha(data[:offset]) == b.get("sha256")):
                    continue
                _cloud_write_bytes(path, data[offset:])
                files[rel] = dict(b, sha256=CLOUD_EMPTY_SHA, offset=0)
                self.cache.pop(rel, None)
                logs = True
                continue
            if b.get("kind") != "file" or _sha(data) != b.get("sha256"):
                continue
            if re.fullmatch(r"works/phases/archived/[^/]+/phase\.json", rel):  # its reads (agenda links, the PR
                try:  # stack, ids) then never cost a fetch on this machine; best effort, the bytes just checked
                    wf_cold.keep(rel, data)
                except OSError:
                    pass
            _cloud_remove(rel)
            self.cache.pop(rel, None)
            self.evicted += 1
        if logs:
            self.save_base()
        self.save_cache()
        return self.evicted

    def send(self, planned: list, resume=None, inbox=(), command=None) -> None:
        """The batches of `planned` ops, journaled in the outbox, then pushed. `resume`: a journal entry to put
        back once the push ends (sync --keep inside an interrupted state keeps its `running` journal). `inbox`:
        the agenda inbox results that travel with these ops, all in one batch (`command`: the argv it names)."""
        derived, phase_checkout = [], cloud_phase_checkout()
        for rel in CLOUD_DERIVED:
            if phase_checkout and rel == "works/state.json":  # a worktree phase's pointer never moves the default stream's
                continue
            try:
                derived.append({"path": rel, "content": (ROOT / rel).read_text(encoding="utf-8")})
            except (OSError, UnicodeDecodeError):
                pass
        try:
            batches = self._batches(planned, derived, inbox, command)
        except CloudError:
            self._end_push(resume)  # nothing was sent: the base still names the change, so the next command retries it
            raise
        outbox = self.dir / "outbox"
        for batch, updates in batches:
            write_text(outbox / f"{batch['batch_id']}.json",
                       json.dumps({"batch": batch, "updates": updates}, ensure_ascii=False) + "\n")
        fields = {"resume": resume} if resume else {}
        self.set_journal("pushing", batches=[batch["batch_id"] for batch, _ in batches], **fields)
        self._push([batch["batch_id"] for batch, _ in batches])

    def _end_push(self, resume=None) -> None:
        """A push is over (landed, or refused for good): clear the journal, or put back the entry it resumes."""
        if resume is None:
            entry = self.journal() or {}
            resume = entry.get("resume") if entry.get("state") == "pushing" else None
        self.clear_journal()
        if isinstance(resume, dict):
            write_json(self.dir / "journal.json", resume)

    def _batches(self, planned: list, derived: list, inbox=(), command=None) -> list:
        """[(wire batch, base updates)]: the ops in order, cut so that each batch's JSON as sent stays under
        CLOUD_BATCH_MAX; each batch has its own batch_id and carries the P9 records. One op too big for any
        batch refuses before anything is sent. Inbox results go in one batch with all of their ops (an entry's
        files and its result land together or not at all), so ops that would need two batches are refused."""
        import uuid

        def size(obj) -> int:
            return len(json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        inbox = list(inbox or [])
        command = command or shlex.join(self.tokens)
        envelope = size({"batch_id": uuid.uuid4().hex, "command": command, "origin": "carried", "ops": [],
                         "events": [], "derived": derived, "inbox": inbox})
        groups, current, used = [], [], envelope
        for item in planned:
            n = size(item[0]) + 1  # the op and its comma
            if envelope + n > CLOUD_BATCH_MAX:
                raise CloudError(f"{item[2]} is {n:,} bytes as sent, over sikstack's {CLOUD_BATCH_MAX:,}-byte batch "
                                 "limit: it is on disk but not in sikstack; make it smaller, then run any command")
            if current and used + n > CLOUD_BATCH_MAX:
                groups.append(current)
                current, used = [], envelope
            current.append(item)
            used += n
        if current or (inbox and not groups):
            groups.append(current)
        if inbox and len(groups) > 1:
            raise CloudError(f"an agenda change's files are over sikstack's {CLOUD_BATCH_MAX:,}-byte batch limit, and they "
                             "must land in one batch with its result")
        out = []
        for group in groups:
            ops = [op for op, _, _ in group]
            batch = {"batch_id": uuid.uuid4().hex, "command": command,
                     "origin": "command" if inbox or any(op["origin"] == "command" for op in ops) else "carried",
                     "ops": ops, "events": [], "derived": derived, "inbox": inbox}
            updates = [{"op": op["op"], "from": op.get("from"), "path": rel, "entry": entry} for op, entry, rel in group]
            out.append((batch, updates))
        return out

    def _push(self, ids: list, begin: bool = False) -> None:
        """Send the journal's batches in order. Each 200 updates the base and leaves the journal; a resent
        batch_id gets sikstack's first answer, so a batch lands once. A 409 is final (the batch wrote nothing,
        the base still names the change, the journal is cleared); a lost answer or another status keeps the
        journal, so the next command resends the same batch."""
        def unsent(why: str) -> CloudError:
            if begin and why.startswith("sikstack unreachable"):
                return self._unreachable(why.split(": ", 1)[-1])
            return CloudError(f"this change is on disk but not in sikstack ({why}): run sync")

        remaining = list(ids)
        while remaining:
            bid = remaining[0]
            item = self._load(f"outbox/{bid}.json") if re.fullmatch(r"[0-9a-f]{32}", bid) else None
            if not isinstance(item, dict) or not isinstance(item.get("batch"), dict):
                raise CloudError(f"the unsent batch {bid} is missing from {shown(self.dir / 'outbox')}: this change "
                                 "is on disk but not in sikstack (interrupted): run sync")
            try:
                status, answer = self.link.call("POST", "commit", item["batch"])
            except CloudUnreachable as exc:
                raise unsent(f"sikstack unreachable: {exc}")
            if status == 409:
                self._end_push()
                raise CloudConflict(str(unsent(f"{len(answer.get('conflicts') or [])} conflict(s)")), answer.get("conflicts"))
            if status != 200 and self.link.blocked:
                raise unsent(f"the request was {self.link.blocked}")
            if status in (401, 403):  # the journal keeps the batch: a new key's next command sends it
                cloud_note_refused(self.link._key, status)
                raise CloudError(f"this change is on disk but not in sikstack: "
                                 f"{cloud_refused_line(self.link.server, status, 'the change is sent once the checkout has a key')}")
            if status != 200 or not isinstance(answer.get("head"), int):
                raise unsent(f"sikstack answered HTTP {status}")
            self._landed(answer, item.get("updates") or [])
            remaining.pop(0)
            if remaining:  # the journal keeps its command: a resend at the begin step is the earlier command's
                write_json(self.dir / "journal.json", dict(self.journal() or {}, batches=remaining))
            try:
                (self.dir / "outbox" / f"{bid}.json").unlink()
            except FileNotFoundError:
                pass
        self._end_push()

    def _landed(self, answer: dict, updates: list) -> None:
        revs = answer.get("revs") if isinstance(answer.get("revs"), dict) else {}
        files = self.base["files"]
        for u in updates:
            rel = u.get("path")
            if u.get("op") == "delete":
                files.pop(rel, None)
                continue
            if u.get("op") == "move":
                files.pop(u.get("from"), None)
            entry = dict(u.get("entry") or {})
            entry["rev"] = revs.get(rel, answer["head"])
            files[rel] = entry
        if answer["head"] == self.base["head"] + 1:
            self.base["head"] = answer["head"]  # else another writer landed between: the next pull reads from here
        self.cloud_head = max(answer["head"], self.cloud_head if isinstance(self.cloud_head, int) else 0)
        self.save_base()
