"""`CloudSession`: one command's boundary in a linked checkout (init, the journal, begin, the pull, the put-back of
leased paths, the settled appends); its push side is wf_cloud_push's mixin."""
from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
import time

from wf_store import ROOT, shown
from wf_model import now_iso, read_json
from wf_stamp import project_facts_fold, write_json, write_text

from wf_cloud import (
    cloud_cold, CLOUD_DIR, CLOUD_EMPTY_SHA, CLOUD_FETCH_PATHS, cloud_kind, cloud_note_refused, CLOUD_RACY_NS,
    cloud_refused_line, _cloud_remove, cloud_scan, CLOUD_SCHEMA, cloud_truth_rel, _cloud_write_bytes, CloudError,
    CloudLink, CloudUnreachable, _sha,
)
from wf_cloud_lease import (
    CLOUD_ACTIVE_PHASE_FILE, _cloud_count, cloud_lease, cloud_leases, CLOUD_PUT_BACK, cloud_rebuild, cloud_settle_pull,
)
from wf_cloud_inbox import cloud_inbox_step
from wf_cloud_push import CloudPush


class CloudSession(CloudPush):
    """One command's boundary in a linked checkout: begin (pull, pre-command scan), then commit (its batches, in order).
    The newest session is `active`: the cold reads (wf_cold) fetch through it, so a read inside a command uses the
    session (and the lock) that command already holds."""

    active = None
    near = None  # the default checkout's workspace root, on this disk: a join copies from it what sikstack holds (_near_copies)
    read_only = False  # mirror's reads: a refused key is not noted either (CLOUD_REFUSED_FILE), so nothing is written here

    def __init__(self, tokens: list, deadline=None) -> None:
        self.tokens = list(tokens)
        self.dir = ROOT / CLOUD_DIR
        self.link = CloudLink()
        self.link.deadline = deadline
        self.base = self._load("base.json") or {}
        if not isinstance(self.base.get("files"), dict) or not isinstance(self.base.get("head"), int):
            self.base = {"schema": CLOUD_SCHEMA, "head": 0, "files": {}}
        cloud_settle_pull(self.base)  # in memory only: the next save_base records it, with the lock held
        self.cache = self._load("stat.json") or {}
        self.pre = {}
        self.inbox_pending = None  # P1's count, read at the begin step; None: unknown, so the inbox is asked
        self.feedback_untriaged = None  # P1's untriaged feedback count (0.22.0), for next's line; None: not named
        self.cloud_head = None  # the newest head sikstack named (P1, a manifest, a landed batch): eviction needs base = it
        self.evicted = 0  # files the last eviction took off the disk
        self.copied = self.downloaded = 0  # the last pull's files, taken from `near` and from sikstack
        self.leased = {}  # {phase id: holder}: the phases leased to another checkout, read after the begin step's pull
        self.put_back = {}  # {phase id: (holder, [paths])}: local divergences in a phase leased elsewhere, put back
        self.lease_exempt = set()  # phases whose lease this command releases (worktree teardown)
        self.cold_removed = set()  # cold paths this command removed on purpose (phase restore): a delete, not an eviction
        CloudSession.active = self

    def _load(self, name: str):
        try:
            data = read_json(self.dir / name)
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _unreachable(self, why: str) -> CloudError:
        return CloudError(f"sikstack is not reachable at {self.link.server} ({why}): in cloud mode nothing runs offline, "
                          "and nothing was changed.")

    def _ask(self, method: str, route: str, body=None) -> dict:
        """A begin-step request: anything but a 200 stops the command before it runs. P1 head names the head
        this checkout last synced (X-Sikstack-Base), so a read-only day still counts as synced in sikstack."""
        extra = {"X-Sikstack-Base": str(self.base["head"])} if route == "head" else None
        try:
            status, payload = self.link.call(method, route, body, extra)
        except CloudUnreachable as exc:
            raise self._unreachable(str(exc))
        if status != 200 and self.link.blocked:
            raise CloudError(f"sikstack is not reachable at {self.link.server}: the request was {self.link.blocked}, by "
                             "something in front of it; in cloud mode nothing runs offline, and nothing was changed.")
        if status in (401, 403):
            if not self.read_only:
                cloud_note_refused(self.link._key, status)
            raise CloudError(cloud_refused_line(self.link.server, status, "nothing was changed"))
        if status != 200:
            raise self._unreachable(f"HTTP {status} on {route.split('?')[0]}")
        return payload

    def fetch(self, paths) -> dict:
        """P3 for any number of paths: {rel: (item, bytes)} of the live ones. sikstack answers one page at a time
        (`rest` names the asked paths left for the next request) and a path with no live record is simply
        absent; each request asks for at most CLOUD_FETCH_PATHS paths. An answer that does not decode (not a
        list of files, content that is not text, base64 that is not base64) stops it before anything is written."""
        import base64
        got, queue = {}, list(dict.fromkeys(paths))
        while queue:
            ask, queue = queue[:CLOUD_FETCH_PATHS], queue[CLOUD_FETCH_PATHS:]
            while ask:
                answer = self._ask("POST", "fetch", {"paths": ask})
                files = answer.get("files") or []
                if not isinstance(files, list):
                    raise self._unreachable("a malformed fetch answer")
                for item in files:
                    rel = item.get("path") if isinstance(item, dict) else None
                    if not isinstance(rel, str) or rel not in ask:
                        continue
                    raw = item.get("content") or ""
                    try:
                        if not isinstance(raw, str):
                            raise TypeError(type(raw).__name__)
                        data = base64.b64decode(raw) if item.get("encoding") == "base64" else raw.encode("utf-8")
                    except (TypeError, ValueError):  # binascii.Error and UnicodeEncodeError are ValueErrors
                        how = "base64" if item.get("encoding") == "base64" else "utf-8 text"
                        raise self._unreachable(f"a fetched file did not decode as {how}: {rel}")
                    if _sha(data) != item.get("sha256"):
                        raise self._unreachable(f"a fetched file did not match its sha256: {rel}")
                    got[rel] = (item, data)
                rest = [r for r in (answer.get("rest") or []) if isinstance(r, str) and r in ask and r not in got]
                if len(rest) >= len(ask):
                    raise self._unreachable("a fetch page returned nothing")
                ask = rest
        return got

    def _near_copies(self, changes: dict) -> dict:
        """{rel: (item, bytes)}, as fetch answers, of the paths in `changes` (a manifest's) that `near` holds at exactly
        the manifest's sha256. The sha decides alone: a file that is absent, unreadable or at other bytes there is left
        out, and sikstack is asked for it."""
        got = {}
        for rel, change in changes.items() if self.near is not None else ():
            try:
                data = (self.near / rel).read_bytes()
            except OSError:
                continue
            if _sha(data) == change.get("sha256"):
                got[rel] = (change, data)
        return got

    def save_base(self) -> None:
        write_json(self.dir / "base.json", self.base)

    def save_cache(self) -> None:
        now = time.time_ns()
        keep = {rel: entry for rel, entry in self.cache.items() if entry[0] < now - CLOUD_RACY_NS}
        write_text(self.dir / "stat.json", json.dumps(keep, separators=(",", ":"), sort_keys=True) + "\n")

    # The journal ---------------------------------------------------------------------------------
    def journal(self):
        return self._load("journal.json")

    def set_journal(self, state: str, **fields) -> None:
        write_json(self.dir / "journal.json", dict({"schema": CLOUD_SCHEMA, "state": state,
                                                   "command": shlex.join(self.tokens), "at": now_iso()}, **fields))

    def clear_journal(self) -> None:
        try:
            (self.dir / "journal.json").unlink()
        except FileNotFoundError:
            pass
        shutil.rmtree(str(self.dir / "outbox"), ignore_errors=True)

    def mark_crashed(self, exc: BaseException) -> None:
        """The command raised (not a refusal): the journal stays `running` and names the crash for the next
        command's line. Best effort: the original exception is what propagates."""
        try:
            entry = self.journal() or {}
            if entry.get("state") == "running":
                write_json(self.dir / "journal.json", dict(entry, crashed=exc.__class__.__name__))
        except Exception:  # noqa: BLE001 - never mask the command's own crash
            pass

    def _recover(self) -> None:
        """Journal, step 3 of the begin step: resend a batch whose answer was lost (`pushing`), or refuse after
        a command that died midway (`running`). Nothing runs past an interrupted state."""
        entry = self.journal()
        if entry is None:
            return
        if entry.get("state") == "pushing" and isinstance(entry.get("batches"), list):
            self._push([str(b) for b in entry["batches"]], begin=True)
            entry = self.journal()  # a sync --keep's push resumes the interrupted state it was made in
            if entry is None:
                return
        crashed = f", {entry['crashed']}" if isinstance(entry.get("crashed"), str) else ""
        changed = self._count_changed()
        raise CloudError(f"the last command here ({entry.get('command') or 'unknown'}) stopped before it finished"
                         f"{crashed}: {changed} file(s) changed by it are on disk but not in sikstack (interrupted): "
                         "run sync to see them (nothing was changed)")

    def _count_changed(self) -> int:
        files, disk = self.base["files"], cloud_scan(dict(self.cache))
        return sum(1 for rel in set(files) | set(disk)
                   if disk.get(rel) != (files.get(rel) or {}).get("sha256") and not (rel not in disk and cloud_cold(rel)))

    # The begin step ------------------------------------------------------------------------------
    def begin(self, inbox: bool = False) -> None:
        """Steps 3 to 6: the journal, P1 head, a fast-forward pull, the pre-command scan, journal `running`.
        Called with the checkout's lock held (`cloud_run`, or a step inside the boundary). `inbox` (next):
        the web's agenda inbox is applied after the pull, before the command reads the disk."""
        self._recover()
        info = self._ask("GET", "head")
        if str(info.get("project_id")) != self.link.project:
            raise CloudError(f"sikstack answered for project {info.get('project_id')}, not {self.link.project}: "
                             "this checkout's link is broken, and nothing was changed")
        self.inbox_pending = info.get("inbox_pending")
        self.feedback_untriaged = _cloud_count(info.get("feedback_untriaged"))
        disk = cloud_scan(self.cache)
        head = info.get("head")
        self.cloud_head = head if isinstance(head, int) else None
        if isinstance(head, int) and head != self.base["head"] and self._pull(disk):
            disk = cloud_scan(self.cache)
        if self.settle_appends():
            disk = cloud_scan(self.cache)
        if project_facts_fold():  # works/project.json, sikstack's copy of the marker's project facts (written when absent)
            disk = cloud_scan(self.cache)
        if inbox and cloud_inbox_step(self):
            disk = cloud_scan(self.cache)
        self.read_leases(disk)
        if self.put_back_leased(disk):
            disk = cloud_scan(self.cache)
        self.say_put_back()
        self.pre = disk
        self.set_journal("running", pid=os.getpid())

    def read_leases(self, disk=None) -> None:
        """`leased`: the phases sikstack holds leased to another checkout, after the pull (cloud_leases)."""
        me = self.link.checkout
        self.leased = {pid: lease["checkout"] for pid, lease in cloud_leases(self, disk).items() if lease["checkout"] != me}

    def _phase_divergence(self, disk: dict, pids) -> dict:
        """{phase id: [paths]}: each path under the folder of a phase in `pids` whose disk copy differs from the base
        (changed, added or deleted here; a cold path absent here is never one, nor the event log)."""
        files, out = self.base["files"], {}
        for rel in sorted(set(files) | set(disk)):
            m = CLOUD_ACTIVE_PHASE_FILE.fullmatch(rel)
            if not m or m.group(1) not in pids or cloud_kind(rel) == "append":
                continue
            here, b = disk.get(rel), files.get(rel)
            if here is None and (b is None or cloud_cold(rel)):
                continue
            if here != (b or {}).get("sha256"):
                out.setdefault(m.group(1), []).append(rel)
        return out

    def put_back_leased(self, disk: dict) -> bool:
        """The begin step's, after read_leases: every local divergence in the folder of a phase leased to another
        checkout (a stale copy, a hand edit, a racing write) is put back from sikstack's copy -- written, or removed when
        sikstack holds no live record of it -- with its base entry, since this checkout may never send it. Recorded in
        `put_back` for one line each (say_put_back). Returns True when a file was written or removed (the generated
        files are then rebuilt)."""
        divergent = self._phase_divergence(disk, set(self.leased)) if self.leased else {}
        if not divergent:
            return False
        rels = [rel for paths in divergent.values() for rel in paths]
        got, files = self.fetch(rels), self.base["files"]
        for rel in rels:
            self._keep_local(rel)
            if rel in got:
                item, data = got[rel]
                _cloud_write_bytes(ROOT / rel, data)
                files[rel] = {"rev": item.get("rev"), "sha256": item.get("sha256"), "kind": cloud_kind(rel)}
            else:
                _cloud_remove(rel)
                files.pop(rel, None)
            self.cache.pop(rel, None)
        self.save_base()
        for pid, paths in divergent.items():
            self.put_back.setdefault(pid, (self.leased[pid], []))[1].extend(paths)
        cloud_rebuild(rels)
        return True

    def _keep_local(self, rel: str) -> None:
        """Before a put-back overwrites or removes a file: this disk's copy, kept under .hi2vi/put-back/ (never synced,
        never read back), so a hand edit there is not lost. Best effort: the put-back goes on without it."""
        path = ROOT / rel
        try:
            if path.is_file() and not path.is_symlink():
                _cloud_write_bytes(self.dir / CLOUD_PUT_BACK / rel, path.read_bytes())
        except OSError:
            pass

    def say_put_back(self) -> None:
        """One line per phase leased elsewhere whose local divergence was put back (stderr: a --json stdout stays
        valid); then the record is cleared."""
        for pid, (holder, paths) in sorted(self.put_back.items()):
            paths = list(dict.fromkeys(paths))
            more = f" and {len(paths) - 1} more" if len(paths) > 1 else ""
            print(f"put back {len(paths)} file(s) of phase {pid} from sikstack's copy ({paths[0]}{more}): it is leased to "
                  f"checkout {holder}, so only that checkout changes it; this checkout's copy never reaches sikstack and "
                  f"is kept in {shown(self.dir / CLOUD_PUT_BACK)}/", file=sys.stderr)
        self.put_back = {}

    def _pull(self, disk: dict, strict: bool = True):
        """Fast-forward the disk to sikstack's head. A path changed on both sides is a mismatch: refused before
        anything is written. Returns True when a file was written or deleted (the generated files are then
        rebuilt). Not `strict` (sync): the clean paths are pulled, the mismatched ones left as they are, the
        base's head kept (so the next manifest names them again), and the list of mismatched paths returned.
        The cold set is never written from sikstack: a cold path absent here is only recorded in the base (rev,
        sha, kind; a deletion drops it), so a fresh join takes the working set alone; a cold path present here
        keeps the rules of any other path. The event log's lines from other checkouts are never appended here:
        the pull records the record's rev, and this checkout's own synced offset stays as it was."""
        manifest = self._ask("GET", f"manifest?since={self.base['head']}")
        new_head, changes = manifest.get("head"), manifest.get("changes")
        if not isinstance(new_head, int) or not isinstance(changes, list):
            raise self._unreachable("a malformed manifest")
        files = self.base["files"]
        fetch, delete, same, mismatch, appends, by_path = {}, [], {}, [], {}, {}
        for change in changes:
            rel = change.get("path") if isinstance(change, dict) else None
            if not cloud_truth_rel(rel):
                continue  # nothing outside the truth set is ever written from the cloud
            by_path[rel] = change
            b, here = files.get(rel), disk.get(rel)
            if cloud_kind(rel) == "append" or change.get("kind") == "append":
                appends[rel] = change  # appends never conflict, and sikstack's lines stay in sikstack
            elif change.get("deleted"):
                if here is None:
                    same[rel] = None
                elif b is not None and here == b.get("sha256"):
                    delete.append(rel)
                else:
                    mismatch.append(rel)
            elif here is None and cloud_cold(rel):
                same[rel] = change  # cold: recorded, never fetched (an evicted path, or a fresh join's)
            elif here is not None and here == change.get("sha256"):
                same[rel] = change
            elif b is not None and not change.get("deleted") and change.get("sha256") == b.get("sha256"):
                same[rel] = change  # sikstack holds the base's bytes (this checkout's own upload): only here changed
            elif (b is None and here is None) or (b is not None and here == b.get("sha256")):
                fetch[rel] = change
            else:
                mismatch.append(rel)
        if mismatch:  # a path both sides changed in a phase leased elsewhere: only its holder writes it, so sikstack's wins
            theirs = self._leased_elsewhere_now({m.group(1) for m in map(CLOUD_ACTIVE_PHASE_FILE.fullmatch, mismatch) if m})
            for rel in list(mismatch):
                m = CLOUD_ACTIVE_PHASE_FILE.fullmatch(rel)
                if not m or m.group(1) not in theirs:
                    continue
                mismatch.remove(rel)
                self._keep_local(rel)
                if by_path[rel].get("deleted"):
                    delete.append(rel)
                else:
                    fetch[rel] = by_path[rel]
                self.put_back.setdefault(m.group(1), (theirs[m.group(1)], []))[1].append(rel)
        if mismatch and strict:
            raise CloudError(f"{len(mismatch)} files differ between this checkout and sikstack: run sync to see them "
                             "(nothing was changed)")
        got = {}
        if fetch:
            got = self._near_copies(fetch)
            need = sorted(set(fetch) - set(got))
            self.copied, self.downloaded = len(got), len(need)
            got.update(self.fetch(need))
            missing = sorted(set(fetch) - set(got))
            if missing:
                raise self._unreachable(f"{len(missing)} file(s) missing from the fetch, first {missing[0]}")
        written, at = [], None  # the paths written or deleted so far, and the path in hand
        try:
            for rel, (item, data) in sorted(got.items()):
                path, at = ROOT / rel, rel
                _cloud_write_bytes(path, data)
                files[rel] = {"rev": item.get("rev"), "sha256": item.get("sha256"), "kind": "file"}
                written.append(rel)
            for rel in delete:
                at = rel
                _cloud_remove(rel)
                files.pop(rel, None)
                written.append(rel)
        except OSError as exc:  # record what landed (the head stays), so the next command's pull resumes from it
            try:
                self.save_base()
                if written:
                    cloud_rebuild(written)
            except Exception:  # noqa: BLE001 - the write error is the line to show
                pass
            raise CloudError(f"{at} could not be written here from sikstack ({exc.__class__.__name__}: "
                             f"{exc.strerror or exc}): {len(written)} pulled path(s) landed before it and are recorded "
                             "in .hi2vi/base.json; fix it, then run the command again (the pull resumes from there)")
        for rel, change in same.items():
            if change is None:
                files.pop(rel, None)
            else:
                files[rel] = {"rev": change.get("rev"), "sha256": change.get("sha256"), "kind": "file"}
        for rel, change in appends.items():
            self._pull_append(rel, change)
        if not mismatch:
            self.base["head"] = new_head
            self.cloud_head = new_head
        self.save_base()
        wrote = bool(got or delete)
        if wrote:
            cloud_rebuild(list(got) + delete)
        return wrote if strict else sorted(mismatch)

    def _leased_elsewhere_now(self, pids) -> dict:
        """{phase id: holder} of those of `pids` whose phase.json, as sikstack holds it now, leases them to another
        checkout (the pull's mismatches are read against it, never against this disk's copy)."""
        rels = {f"works/phases/active/{pid}/phase.json": pid for pid in pids}
        out = {}
        for rel, (_item, data) in (self.fetch(sorted(rels)) if rels else {}).items():
            try:
                record = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                continue
            lease = cloud_lease(record) if isinstance(record, dict) else None
            if lease is not None and lease["checkout"] != self.link.checkout:
                out[rels[rel]] = lease["checkout"]
        return out

    def _pull_append(self, rel: str, change: dict) -> None:
        """The pull's record of an append file (the event log): its rev only. A base with no entry yet gets one that
        says what of the local file sikstack holds: nothing (no file, or an empty one), all of it (equal bytes), or
        unknown (sha256 None), which the next settle_appends answers against sikstack's copy."""
        files = self.base["files"]
        if change.get("deleted"):
            files.pop(rel, None)
            return
        b = files.get(rel)
        if isinstance(b, dict) and b.get("kind") == "append":
            files[rel] = dict(b, rev=change.get("rev"))
            return
        try:
            data = (ROOT / rel).read_bytes()
        except OSError:
            data = b""
        if not data:
            files[rel] = {"rev": change.get("rev"), "sha256": CLOUD_EMPTY_SHA, "kind": "append", "offset": 0}
        elif _sha(data) == change.get("sha256"):
            files[rel] = {"rev": change.get("rev"), "sha256": _sha(data), "kind": "append", "offset": len(data)}
        else:
            files[rel] = {"rev": change.get("rev"), "sha256": None, "kind": "append", "offset": 0}

    def settle_appends(self) -> bool:
        """Make every append file's base entry true of the disk again: its first `offset` bytes are what sikstack
        holds of it. When they are not (an eviction stopped between the file's rewrite and base.json, a hand
        edit, a joined checkout's own copy, unlink's restored log), sikstack's copy is fetched and every local
        line it already holds is dropped from the disk (it lives in sikstack), the rest kept as not yet sent, with
        the offset at 0. Never a revisioned put of the log: its lines reach sikstack once, as appends. Returns True
        when a file was rewritten."""
        files, wrote = self.base["files"], False
        for rel, b in sorted(files.items()):
            if cloud_kind(rel) != "append" or not isinstance(b, dict):
                continue
            path = ROOT / rel
            try:
                data = path.read_bytes()
            except OSError:
                continue  # no file: nothing here is unsent
            offset = b.get("offset")
            if b.get("kind") == "append" and isinstance(offset, int) and 0 <= offset <= len(data) \
                    and _sha(data[:offset]) == b.get("sha256"):
                continue
            item, cloud = self.fetch([rel]).get(rel, (None, b""))
            held, lines = {}, cloud.split(b"\n")
            if lines[-1] == b"":
                lines.pop()  # the newline closing the last line (or an empty record)
            for line in lines:
                held[line] = held.get(line, 0) + 1
            cut = data.rfind(b"\n") + 1
            keep = []
            for line in data[:cut].split(b"\n")[:-1]:
                if held.get(line, 0):
                    held[line] -= 1
                else:
                    keep.append(line + b"\n")
            pending = b"".join(keep) + data[cut:]
            if pending != data:
                _cloud_write_bytes(path, pending)
                self.cache.pop(rel, None)
                wrote = True
            files[rel] = {"rev": (item or {}).get("rev", b.get("rev")), "sha256": CLOUD_EMPTY_SHA, "kind": "append",
                          "offset": 0}
            self.save_base()
        return wrote
