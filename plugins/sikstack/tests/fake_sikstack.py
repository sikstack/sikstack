#!/usr/bin/env python3
"""A stdlib fake of sikstack's workspace API (P1 to P9), for the smoke suite only.

It lives only for the test that starts it: it binds 127.0.0.1 on a free port, writes the port to
--port-file, serves until the test stops it by PID (or --lifetime seconds pass) and keeps every
record in memory. It is never shipped (tests/ is not a managed directory).

Routes, under /api/workspace/<project_id>/ (a Bearer key equal to --key-file's text; another
project is 404; X-Sikstack-Checkout and X-Sikstack-Engine are required):

- P1 GET head -> {head, org_id, project_id, inbox_pending}
- P2 GET manifest?since=<head> -> {head, changes: [{path, rev, sha256, size, deleted, kind}]}
- P3 POST fetch {paths} -> {files: [{path, rev, sha256, encoding, content}], rest}, one page at a time
  (the asked paths past the page's byte budget come back in `rest`, to be asked again)
- GET inbox -> {entries: [{id, created_at, kind, items, fields, minted_id}]}: the web's pending agenda
  changes, oldest first
- POST search {query, prefix?, limit?} -> {head, hits: [{path, line, snippet}], truncated}, as the server's: the
  query matched after strip and casefold, one hit per line (split on \n, 1-based), by path then line, over the live
  records under `prefix` (a plain startswith; one trailing / allowed, else path-checked: 400); the snippet is the
  stripped line, or a 240-character window around the first match; binary records (a NUL in the first 8 KB, or not
  UTF-8) skipped; limit default 50, over 200 cut to 200; a query of under 2 or over 200 characters, or a limit
  that is not a positive int, is 422
- P4 POST commit {batch_id, command, origin, ops, events, derived, inbox} -> 200 {head, revs} or
  409 {conflicts: [...]}; ops are put / delete / move / append, applied in order, all or nothing;
  an inbox result ({id, state: applied|refused, reason, exit}) for an entry that is not pending makes the
  whole batch a 409 (its conflict {path: null, inbox, state}), like the server; a landed one resolves it;
  a batch_id seen before returns its first answer and applies nothing (P4 idempotency); a put
  whose sha256 equals the record's is a no-op, never a conflict (P5); appends never conflict (P6);
  a move keeps the record's history (P7); derived records are kept as the latest projection (P9).

Like the server, a body over 8,388,608 B is refused with 413 before it is read.

Also POST /api/installs {install_id, email?, plugin_version} (no key; email optional since 0.13.0) -> 200 {status:
"registered"}, setup's registration, logged with its whole body (route "installs"), so a test can see exactly what was
sent. And the install routes link and feedback use (and the retired design-link of 0.12 and 0.13 engines), each logged whole (the poll token and key never), as
the P89 API contract's sections 3 to 6 say:
- POST /api/installs/sign-in {install_id, repo, plugin_version, kind?, project_id?, release?} -> {code, url,
  poll_token, expires_in, interval} (interval 1 here) (route "sign-in"). An install never registered is registered
  here (email none), never a 404: link needs no setup. `kind` is "link" (the default) or "design" (what an older
  engine's design-link sends; the server keeps it, so the fake does too: this engine sends only "link"), else 400 `kind is
  not valid`; `project_id`, when given, must be a well-formed uuid (else 400 `project_id is not valid`) and is kept
  unchecked as the code's target;
- POST /api/installs/sign-in/poll {poll_token} -> {status: pending|denied|expired|approved}; the first approved
  answer carries {org_id, project_id, project_name, web_url, key} (the key is --key-file's; the project is the code's
  target, else --project), later ones no key (route "poll"); each key handed over counts in /_fake/state's
  `keys_minted`, with its credential name (`sikstack link (<repo>)` or `sikstack design-link (<repo>)`) in `minted`;
- GET /app/connect/<code> -> the connect page's read, as a signed-out reader gets it: {state: out, code, kind,
  install: {id, version, set_up, email, repo}} for a pending code, else {state: expired, code, kind} (route
  "connect");
- POST /api/installs/feedback {install_id, message, plugin_version} -> 202 {request_id, accepted_at, status}, 404
  for an install never registered, 429 past `feedback_limit` reports per install (control, default 2) (route
  "feedback"); GET /_fake/reports lists what landed.
- Test-only POST /_fake/sign-in {code, state: approved|denied|expired} decides a code as the connect page would;
  an approval claims the install.
- A sign-in start with `release`: JSON true releases the install (its claim cleared, its other pending codes expired)
  and answers `released` (whether it was claimed); false is today's; any other value is 400 `release is not valid`,
  checked before the install. `released` is answered only when release: true was sent. control no_release: true
  ignores the field (a server from before release).

The Cloudflare gate: every /api/ request whose User-Agent does not start with `sikstack/` is answered 403 text/plain
`error code: 1010` and logged as route "blocked" (/_fake/ is never gated). control block: true | <route> answers the
next /api/ request (true) or the next one whose last path segment is <route> with that block; one-shot. control
block_form (kept until changed): "text" (the default) is that text body; "json" is Cloudflare's RFC 9457 problem for
a 1xxx error when the request accepts JSON (`application/json`, or `application/problem+json` when that is what it
accepts; text otherwise), as its error-responses reference documents (type, title, status, detail, instance,
error_code, ray_id, ...); "echo" is a page that echoes the request's Authorization header across its 80th character
(a workspace key's), the way a debugging proxy's refusal can.
control workspace_answer: {status, detail, route?} answers the next workspace request (of that route) with that status
and {detail} (the API's own JSON 403, ...); one-shot.

The design API (S1's, P77): POST /api/design/<project>/builds (the raw tar.gz of a build folder; a marked
manifest.json at its root, else 400; a recording under design/data/local/ is private) -> 201 {build, viewer, url, round}
(viewer: the build's viewer on this server, http://<Host>/projects/<project>/design/<id>; url: its own host);
GET .../builds -> {builds}, newest first (each build includes title, changes and chain version {n, total, latest_id});
DELETE .../builds/<id> -> {deleted} (re-parenting children to the deleted build's revises), an unknown id 404; POST
.../builds/<id>/sign -> {build, signed_at}, the build's signed_at from then on (null before); a wrong key 401,
another project 404. control design_older: true answers as a server from before that mark (no sign route, no signed_at). A POST's `?revises=<id>` (0.33.0) must name one of the builds, else 422 (the server's line),
nothing stored; the build keeps it as `revises` (null without one), inherits its parent's `title` when neither `?title=`
nor `manifest.round.title` is given, and keeps `manifest.round.changes` when revising. `round` is the entries the build's
round lists: with no `manifest.round.pages`, a revision's are its parent's, then its changed pages. GET
.../builds/<id>/notes -> {build, notes} (the server's read: each note {id, author, guest, at, text, pins: [{n, entry,
state, anchor: {css, text?}}]}), an unknown id 404; test-only POST /_fake/design_notes {build, notes} sets a build's
notes. Each request is logged (route "design": method, bytes, Content-Type, the tar's names, the
status, the uploaded manifest's round, "absent" without one, and the query's revises, null without one; never the
key). control design_answer: {status, detail, method?} answers the next design request (of that
method) with that one line (a 403, a 413, ...); one-shot. control design_wait: {seconds, method?} holds the next
design request (of that method) silent that long after its body is read, then answers it (on the test-only clock);
one-shot. control design_stall: {after, seconds, method?} reads only the first `after` bytes of the next design
request's body (of that method; an `after` past its length reads it whole), then stays silent that long (on the
test-only clock) and closes the connection unanswered; one-shot, logged with status "stalled", the bytes read and the
body's length. A refused key is answered before the body is read, and the
connection closed, as the server does (a big upload then sees its pipe broken).

The triage API (P82-1g.S5's, agenda-feedback): GET /api/feedback/<project>/triage[?limit=] -> {project, projects,
feedback, more}: the feedback of the project (named "app") and of its feedback sources (0.22.0: `projects` lists them,
{id, name, source}, the project first; each piece carries its project {id, name}, its integration and `plugin`) with no
mark and that no item among the live records names by its source (feedback:<id>), newest first; a piece of a project
that is neither is a 404 on get and mark, as another project's;
GET .../triage/<id> -> {feedback: {..., triage: {state, agenda, reason, by, at, agendas, project}}} (project: the
project whose workspace holds a filed or resolved piece's agenda, {id, name}; null for an untriaged or dismissed one);
POST .../triage/<id> {state, agenda?, reason?, by} -> {feedback, triage}, the latest mark wins, except on a piece another
project's workspace filed: a 409 naming its agenda (the server's sentence), nothing written; an unknown id 404 (feedback
not found), a wrong key 401, another project 404. Each request is logged (route "triage": method, path, body, status; never the key). control
triage_answer: {status, detail, method?} answers the next triage request (of that method) with that one line; one-shot.
Test-only POST /_fake/feedback {message, channel?, value?, comment?, project?, plugin?} -> {id} adds one piece, newest
first (project: a source's {id, name}, else the project's own; plugin: true for a sikstack install's report).
Test-only POST /_fake/source {id, name, remove?} adds (or removes) a feedback source, the org owner's act on the web.
Test-only POST /_fake/triage {id, state, agenda, project: {id, name}} stores a mark another project's workspace made
(a source's piece filed by the project that reads it, or the reverse).
P1 head also answers feedback_untriaged, the count of that list.

Test-only routes (no key, 127.0.0.1 only): GET /_fake/state (the records, no content),
POST /_fake/write {path, content, kind?, deleted?} or {path, lines} (a change made by another checkout: a revision,
or its lines appended to an append-only record), GET /_fake/file?path=
(one record's content), POST /_fake/inbox {kind, items, fields, minted_id} (a web change: a new pending
entry, answered {id}), GET /_fake/inbox (every entry with its state, reason, exit, batch_id and who resolved
it) and POST /_fake/control {...} (the failure switches, merged into the current ones):
- inbox_race: <entry id> -> another checkout resolves that entry (applied) just before the next commit is
  applied; one-shot (pair it with race to land that checkout's file too);
- offline: true -> every API request is dropped unanswered (the engine sees a network error);
- commit: "drop-before" | "drop-after" -> the next commit is dropped unanswered, before it is applied or
  after (a lost answer); one-shot;
- race: {path, content} or {path, lines} -> another checkout's write (or append) lands just before the next commit
  is applied; one-shot;
- fetch_page: <bytes> -> a fetch page's byte budget (default 6,000,000, the server's), so a test can make
  the engine follow `rest`;
- gate: {route, count, timeout} -> the next `count` requests to that route are held (outside the store's
  lock) until `count` have arrived or `timeout` seconds pass, then all go on together; one-shot. Two engine
  processes that both get through it began at the same head: without the checkout's lock they race.
- break: {route, how} -> every answer to that route is broken until the switch is set to null: "truncate"
  promises 90 bytes more than it sends, then closes (http.client.IncompleteRead); "status" sends a status
  line with no number (BadStatusLine); "longline" sends a header line over http.client's 65,536-byte limit
  (LineTooLong); "badbase64" (fetch only) answers each file as base64 that does not decode (binascii.Error);
  "bad-gateway" answers 502 with an HTML body (a proxy in front of a stopped API); "garbage" answers 200 with a
  body that is not JSON;
  "hold" sends the status line and headers, then nothing for 15 s before the body (an answer that stalls);
- slow: <seconds> -> every API request waits that long before it is answered (a slow but answering server),
  until set to 0; drip: <seconds> -> every API answer's body is sent one byte at a time, that long apart
  (drip_route: <route> -> only that route's answers; null: every route);
- rate: <bytes per second> -> a steady slow link, until set to 0: every API request's body is read, and every API
  answer's body sent, at that rate (in pieces, twenty a second), so a big transfer keeps moving but takes long. The
  listening socket's receive buffer is kept small (64 KiB), so an upload waits on the reader, not the kernel.
  While the rate is on, each paced read and send that ends adds a line to <dir>/paced.jsonl (path, way, bytes, and
  ms from the request's first paced byte): a span load can only lengthen, which a slow link's floor is judged by.
  hold's 15 s, slow, drip, rate and the gate's timeout run on the test-only clock (TIME_SCALE below).

Every request is logged as one JSON line in <dir>/requests.jsonl: the route, both headers, whether
the key matched, for a head its X-Sikstack-Base, for a fetch the paths asked and how many were left in
`rest`, and for a commit its ops without their content. The key itself is never logged.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.dont_write_bytecode = True  # its sibling modules leave no tests/__pycache__ behind
import fake_routes  # noqa: E402
import fake_routes_more  # noqa: E402


# The engine's test-only clock (wf_net.CLOUD_TIME_SCALE): with SIKSTACK_TEST_TIME_SCALE a number s, 0 < s < 1,
# every wait here (hold, slow, drip, the gate's timeout) lasts s times as long and rate is divided by s (its pieces
# still twenty a second), the bytes the same, so each scenario keeps its shape against the engine's scaled limits;
# anything else is the shipped clock. --lifetime (a stray fake's end) and the sign-in's interval are not scaled.
def _time_scale() -> float:
    try:
        scale = float(os.environ.get("SIKSTACK_TEST_TIME_SCALE", ""))
    except ValueError:
        return 1
    return scale if 0 < scale < 1 else 1


TIME_SCALE = _time_scale()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Store:
    def __init__(self, org_id: str, project_id: str) -> None:
        self.org_id, self.project_id = org_id, project_id
        self.head = 0
        self.records = {}   # path -> {rev, sha256, kind, content (bytes), deleted}
        self.batches = {}   # batch_id -> (status, answer)
        self.revisions = []  # one per changed op: who, when, which command (O4)
        self.events = []    # P6 lines with their sequence number
        self.derived = {}   # P9: path -> {head, content}
        self.lock = threading.Lock()
        self.installs = {}  # POST /api/installs: install_id -> the last body (setup's registration, S4's pre-user row)
        self.sign_ins = {}  # code -> {token, install_id, repo, kind, project_id, state, delivered}
        self.minted = []    # the credential names of the keys an approved poll handed over, in order
        self.claimed = set()  # install ids an approval claimed; a sign-in start with release: true clears its own
        self.reports = []   # POST /api/installs/feedback bodies that landed
        self.inbox = []     # the web's agenda changes: {id, created_at, kind, items, fields, minted_id, state, ...}
        self.builds = []    # the design API's builds, newest first: {id, url, commit, branch, private, size, files, ...}
        self.design_rounds = {}  # build id -> the entries its round lists, as the publish answered them
        self.design_notes = {}  # build id -> its notes, as the notes read answers them (POST /_fake/design_notes)
        self.feedback = []  # the project's feedback, newest first: {id, at, product, channel, value, message, ...}
        self.triage = {}    # feedback id -> its latest mark {state, agenda, reason, by, at}
        self.project_name = "app"  # the project's name, as the triage list names it
        self.sources = []   # the feedback sources: [{id, name}], the projects whose feedback this workspace also reads
        self.control = {"offline": False, "commit": None, "race": None, "gate": None, "fetch_page": None,
                        "inbox_race": None, "break": None, "slow": 0, "drip": 0, "drip_route": None,
                        "rate": 0, "feedback_limit": 2, "design_answer": None, "design_wait": None,
                        "design_stall": None, "design_older": False, "triage_answer": None, "block": None, "block_form": "text", "workspace_answer": None, "no_release": False}
        self.gate = threading.Condition()
        self.gate_seen = 0

    def pass_gate(self, route: str) -> None:
        with self.gate:
            gate = self.control.get("gate")
            if not gate or gate.get("route") != route:
                return
            self.gate_seen += 1
            if self.gate_seen >= int(gate.get("count", 2)):
                self.control["gate"], self.gate_seen = None, 0
                self.gate.notify_all()
                return
            self.gate.wait_for(lambda: self.control.get("gate") is not gate, timeout=float(gate.get("timeout", 5)) * TIME_SCALE)
            if self.control.get("gate") is gate:  # timed out: the gate opens for everyone after
                self.control["gate"], self.gate_seen = None, 0
                self.gate.notify_all()

    def live(self, path):
        rec = self.records.get(path)
        return rec if rec is not None and not rec["deleted"] else None

    def manifest(self, since: int) -> dict:
        changes = [{"path": p, "rev": r["rev"], "sha256": r["sha256"], "size": len(r["content"]),
                    "deleted": r["deleted"], "kind": r["kind"]}
                   for p, r in sorted(self.records.items()) if r["rev"] > since]
        return {"head": self.head, "changes": changes}

    def fetch(self, paths) -> dict:
        """One page, like the server: the live files among `paths` in their order until the page's byte budget
        (control `fetch_page`, default the server's 6,000,000) is spent, at least one file per page; `rest` are
        the asked paths left for the next request. A path with no live record is simply absent."""
        budget = int(self.control.get("fetch_page") or 6_000_000)
        files, used, rest = [], 0, []
        for i, path in enumerate(paths):
            rec = self.live(path)
            if rec is None:
                continue
            if files and used + len(rec["content"]) > budget:
                rest = list(paths[i:])
                break
            try:
                content, encoding = rec["content"].decode("utf-8"), "utf8"
            except UnicodeDecodeError:
                content, encoding = base64.b64encode(rec["content"]).decode("ascii"), "base64"
            files.append({"path": path, "rev": rec["rev"], "sha256": rec["sha256"], "encoding": encoding, "content": content})
            used += len(rec["content"])
        return {"files": files, "rest": rest}

    def search(self, body: dict) -> tuple:
        """(status, answer) of the search route, the server's rules (server/workspace_api.py, service.py)."""
        query = body.get("query")
        if not isinstance(query, str) or not 2 <= len(query.strip()) <= 200:
            return 422, {"detail": "query must be 2 to 200 characters"}
        prefix = body.get("prefix")
        if prefix is None or prefix == "":
            prefix = ""
        elif not isinstance(prefix, str):
            return 400, {"detail": "prefix must be a relative path prefix"}
        else:
            bare = prefix[:-1] if prefix.endswith("/") else prefix
            parts = bare.split("/")
            if not bare or len(bare) > 1024 or bare.startswith("/") or "\\" in bare or "\x00" in bare \
                    or any(part in ("", ".", "..") for part in parts):
                return 400, {"detail": f"prefix is not a clean relative path: {bare!r}"}
        limit = body.get("limit")
        if limit is None:
            limit = 50
        elif isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            return 422, {"detail": "limit must be a positive number"}
        limit = min(limit, 200)
        needle, hits, truncated = query.strip().casefold(), [], False
        for path in sorted(p for p in self.records if p.startswith(prefix)):
            rec = self.live(path)
            if rec is None or b"\x00" in rec["content"][:8192]:
                continue
            try:
                text = rec["content"].decode("utf-8")
            except UnicodeDecodeError:
                continue
            if needle not in text.casefold():
                continue
            for number, line in enumerate(text.split("\n"), start=1):
                if needle not in line.casefold():
                    continue
                snippet = line.strip()
                if len(snippet) > 240:
                    at = max(snippet.casefold().find(needle), 0)
                    start = max(0, min(at - (240 - len(needle)) // 2, len(snippet) - 240))
                    snippet = snippet[start:start + 240]
                hits.append({"path": path, "line": number, "snippet": snippet})
                if len(hits) > limit:
                    break
            if len(hits) > limit:
                truncated = True
                del hits[limit:]
                break
        return 200, {"head": self.head, "hits": hits, "truncated": truncated}

    def commit(self, batch: dict, who: str):
        """(status, answer): all or nothing, idempotent by batch_id."""
        bid = batch.get("batch_id")
        if not isinstance(bid, str) or not bid:
            return 400, {"error": "batch_id required"}
        if bid in self.batches:
            status, answer = self.batches[bid]
            return status, answer
        work = {p: dict(r) for p, r in self.records.items()}
        new_head = self.head + 1
        conflicts, changed, revs, lines_out = [], set(), {}, []

        def live(path):
            rec = work.get(path)
            return rec if rec is not None and not rec["deleted"] else None

        def conflict(path, base_rev):
            rec = work.get(path) or {}
            last = next((r for r in reversed(self.revisions) if r["path"] == path), {})
            conflicts.append({"path": path, "base_rev": base_rev, "rev": rec.get("rev"), "sha256": rec.get("sha256"),
                              "by": last.get("by"), "at": last.get("at"), "command": last.get("command")})

        for op in batch.get("ops") or []:
            kind = op.get("op")
            if kind == "put":
                path, base_rev = op["path"], op.get("base_rev")
                raw = op.get("content", "")
                data = base64.b64decode(raw) if op.get("encoding") == "base64" else raw.encode("utf-8")
                if sha(data) != op.get("sha256"):
                    return 400, {"error": f"sha256 does not match the content of {path}"}
                rec = live(path)
                if rec is not None and rec["sha256"] == op["sha256"]:
                    revs[path] = rec["rev"]  # P5: equal content is a no-op
                    continue
                if (rec is None and base_rev is not None) or (rec is not None and base_rev != rec["rev"]):
                    conflict(path, base_rev)
                    continue
                old_kind = rec["kind"] if rec is not None else ("append" if op.get("kind") == "append" else "file")
                work[path] = {"rev": new_head, "sha256": op["sha256"], "kind": old_kind, "content": data, "deleted": False}
                changed.add(path)
            elif kind == "delete":
                path, base_rev = op["path"], op.get("base_rev")
                rec = live(path)
                if rec is None:
                    continue  # already gone: equal, a no-op
                if base_rev != rec["rev"]:
                    conflict(path, base_rev)
                    continue
                work[path] = dict(rec, rev=new_head, deleted=True, content=b"")
                changed.add(path)
            elif kind == "move":
                src, dst, base_rev = op["from"], op["to"], op.get("base_rev")
                rec = live(src)
                if rec is None or base_rev != rec["rev"] or live(dst) is not None:
                    conflict(src, base_rev)
                    continue
                work[dst] = dict(rec, rev=new_head)
                work[src] = dict(rec, rev=new_head, deleted=True, content=b"")
                changed.update((src, dst))
            elif kind == "append":
                path = op["path"]
                rec = live(path)
                add = "".join(line + "\n" for line in op.get("lines") or []).encode("utf-8")
                content = (rec["content"] if rec is not None else b"") + add
                work[path] = {"rev": new_head, "sha256": sha(content), "kind": "append", "content": content, "deleted": False}
                lines_out.extend((path, line) for line in op.get("lines") or [])
                changed.add(path)
            else:
                return 400, {"error": f"unknown op {kind!r}"}
        results = batch.get("inbox") or []
        for result in results:
            if not isinstance(result, dict) or result.get("state") not in ("applied", "refused"):
                return 400, {"error": "an inbox result's state must be applied or refused"}
            if result["state"] == "refused" and not (result.get("reason") or "").strip():
                return 400, {"error": "a refusal carries the engine's line as its reason"}
            entry = self.inbox_entry(result.get("id"))
            if entry is None or entry["state"] != "pending":
                conflicts.append({"path": None, "inbox": result.get("id"), "state": entry and entry["state"]})
        if conflicts:
            answer = (409, {"conflicts": conflicts})
            self.batches[bid] = answer
            return answer
        if changed:
            self.head = new_head
            self.records = work
            for op in batch.get("ops") or []:
                path = op.get("to") or op.get("path")
                if path in changed:
                    self.revisions.append({"path": path, "rev": new_head, "op": op.get("op"), "from_path": op.get("from"),
                                           "batch_id": bid, "by": who, "at": "now", "command": batch.get("command"),
                                           "origin": op.get("origin")})
            for path, line in lines_out:
                self.events.append({"seq": len(self.events) + 1, "path": path, "line": line, "batch_id": bid})
        for item in batch.get("derived") or []:
            self.derived[item["path"]] = {"head": self.head, "content": item.get("content")}
        for result in results:
            self.inbox_entry(result["id"]).update(state=result["state"], reason=result.get("reason"),
                                                  exit=result.get("exit"), batch_id=bid, by=who)
        for op in batch.get("ops") or []:
            path = op.get("to") or op.get("path")
            rec = self.records.get(path)
            if rec is not None:
                revs[path] = rec["rev"]
        answer = (200, {"head": self.head, "revs": revs})
        self.batches[bid] = answer
        return answer

    def inbox_entry(self, eid):
        return next((e for e in self.inbox if e["id"] == eid), None)

    def inbox_add(self, body: dict) -> dict:
        """A web change: one pending entry, oldest first by its sequence."""
        import uuid
        eid = str(uuid.uuid4())
        self.inbox.append({"id": eid, "created_at": f"2026-11-18T10:{len(self.inbox) // 60:02d}:{len(self.inbox) % 60:02d}Z",
                           "kind": body.get("kind"), "items": body.get("items") or [], "fields": body.get("fields") or {},
                           "minted_id": body.get("minted_id"), "state": "pending", "reason": None, "exit": None,
                           "batch_id": None, "by": None})
        return {"id": eid}

    def pending(self) -> list:
        return [{k: e[k] for k in ("id", "created_at", "kind", "items", "fields", "minted_id")}
                for e in self.inbox if e["state"] == "pending"]

    def fake_write(self, body: dict) -> dict:
        """Another checkout's change, landed as one revision."""
        path = body["path"]
        self.head += 1
        if body.get("deleted"):
            rec = self.records.get(path)
            if rec is not None:
                self.records[path] = dict(rec, rev=self.head, deleted=True, content=b"")
        elif isinstance(body.get("lines"), list):  # another checkout's P6 append: its lines after the record's
            rec = self.live(path)
            data = (rec["content"] if rec is not None else b"") + "".join(l + "\n" for l in body["lines"]).encode("utf-8")
            self.records[path] = {"rev": self.head, "sha256": sha(data), "kind": "append", "content": data, "deleted": False}
        else:
            data = body.get("content", "").encode("utf-8")
            kind = body.get("kind") or (self.records.get(path) or {}).get("kind") or "file"
            self.records[path] = {"rev": self.head, "sha256": sha(data), "kind": kind, "content": data, "deleted": False}
        self.revisions.append({"path": path, "rev": self.head, "op": "put", "batch_id": None, "by": "checkout other",
                               "at": "now", "command": "fake-write", "origin": "command"})
        return {"head": self.head}

    def feedback_add(self, body: dict) -> dict:
        """Test-only: one piece of the project's feedback (newest first), as a user's capture would land."""
        import uuid
        fid = str(uuid.uuid4())
        project = body.get("project") if isinstance(body.get("project"), dict) else None
        project = project or {"id": self.project_id, "name": self.project_name}
        plugin = bool(body.get("plugin"))
        self.feedback.insert(0, {"id": fid, "at": f"2026-11-25T01:00:{len(self.feedback):02d}Z",
                                 "product": "sikstack" if plugin else "app-x",
                                 "integration": "plugin" if plugin else None, "plugin": plugin,
                                 "channel": body.get("channel"), "value": body.get("value"),
                                 "message": body.get("message") or "feedback", "comment": body.get("comment"),
                                 "target": None, "url": f"http://fake.localhost/feedback/{fid}",
                                 "project": {"id": project.get("id"), "name": project.get("name")}})
        return {"id": fid}

    def source_set(self, body: dict) -> dict:
        """Test-only: add (or, with remove, take out) a feedback source {id, name}, as the org's owner does on the web."""
        sid = str(body.get("id") or "")
        self.sources = [s for s in self.sources if s["id"] != sid]
        if not body.get("remove"):
            self.sources.append({"id": sid, "name": body.get("name") or sid})
            self.sources.sort(key=lambda s: (s["name"], s["id"]))
        return {"sources": self.sources}

    def triage_set(self, body: dict) -> dict:
        """Test-only: a mark another project's workspace made ({id, state, agenda, project: {id, name}})."""
        mark = {"state": body.get("state") or "filed", "agenda": body.get("agenda"), "reason": None,
                "by": "agent:sikstack", "at": "2026-11-25T00:30:00Z", "project": body.get("project")}
        self.triage[str(body.get("id") or "")] = mark
        return {"triage": mark}

    def feedback_readable(self) -> set:
        """The projects this workspace reads feedback from: its own and each source's."""
        return {self.project_id} | {s["id"] for s in self.sources}

    def feedback_untriaged(self) -> list:
        """The triage list, newest first: the readable projects' pieces with no mark that no live item names."""
        named, readable = self.feedback_named(), self.feedback_readable()
        return [f for f in self.feedback if f["project"]["id"] in readable
                and f["id"] not in self.triage and f["id"] not in named]

    def feedback_named(self) -> dict:
        """{feedback id: [agenda]}: the feedback an item among the live records names by its source, as the server
        derives it."""
        named = {}
        for path, rec in self.records.items():
            bits = path.split("/")
            if rec["deleted"] or len(bits) != 5 or bits[:2] != ["works", "agenda"] or bits[3] != "entries":
                continue
            try:
                source = json.loads(rec["content"].decode("utf-8")).get("source")
            except (UnicodeDecodeError, ValueError, AttributeError):
                continue
            if isinstance(source, str) and source.startswith("feedback:"):
                held = named.setdefault(source[len("feedback:"):], [])
                if bits[2] not in held:
                    held.append(bits[2])
        return named

    def dump(self) -> dict:
        return {"head": self.head,
                "files": {p: {"rev": r["rev"], "sha256": r["sha256"], "kind": r["kind"], "deleted": r["deleted"],
                              "size": len(r["content"])} for p, r in sorted(self.records.items())},
                "events": len(self.events), "derived": {p: d["head"] for p, d in sorted(self.derived.items())},
                "revisions": len(self.revisions), "keys_minted": len(self.minted), "minted": list(self.minted)}


def make_handler(store: Store, key: str, log_path: str):
    """The request handler over this store: the wire and dispatch (fake_routes.py) and the install, design and
    triage routes (fake_routes_more.py)."""
    class Handler(fake_routes.wire(store, key, log_path, TIME_SCALE),
                  fake_routes_more.routes(store, key, log_path, TIME_SCALE), BaseHTTPRequestHandler):
        server_version = "fake-sikstack"

        def log_message(self, *args):  # quiet: the request log (fake_routes.py's _log) is the record
            pass

        broken = None  # this request's break switch ({route, how}), read when it arrived
        drip = 0
        rate = 0
        raw = None  # the request's body, when it was read ahead at the rate
        paced_t0 = None  # when this request's first paced byte moved (fake_routes.py's _paced)

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", required=True, help="where requests.jsonl is written")
    parser.add_argument("--port-file", required=True, help="the chosen port is written here once listening")
    parser.add_argument("--key-file", required=True, help="the one workspace key this fake accepts (never on argv)")
    parser.add_argument("--project", required=True)
    parser.add_argument("--org", required=True)
    parser.add_argument("--port", type=int, default=0, help="the port to bind (default: a free one)")
    parser.add_argument("--lifetime", type=float, default=900.0, help="exit after this many seconds (a stray fake never outlives its test)")
    args = parser.parse_args()
    with open(args.key_file, encoding="utf-8") as f:
        key = f.read().strip()
    os.makedirs(args.dir, exist_ok=True)
    store = Store(args.org, args.project)
    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def server_bind(self):
            import socket
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)  # inherited by each connection
            super().server_bind()

    server = Server(("127.0.0.1", args.port), make_handler(store, key, os.path.join(args.dir, "requests.jsonl")))
    tmp = args.port_file + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(str(server.server_address[1]))
    os.replace(tmp, args.port_file)
    timer = threading.Timer(args.lifetime, lambda: os._exit(0))
    timer.daemon = True
    timer.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
