"""The fake sikstack server's wire and dispatch (tests/fake_sikstack.py's request handler, part one).

fake_sikstack.py's make_handler builds its Handler from wire() and fake_routes_more.routes(): the answer on the wire
(the break switches, drip and rate), the edge gate, the request log, and the dispatch of every route, the workspace API
and the /_fake/ controls inline. The methods close over the store, the key, the log path and the clock."""
from __future__ import annotations

import base64
import hmac
import json
import os
import threading
import time
from urllib.parse import parse_qs, urlparse


def wire(store, key: str, log_path: str, TIME_SCALE: float):
    """The wire and dispatch methods, as a mixin class over this store."""
    paced_path, paced_lock = os.path.join(os.path.dirname(log_path), "paced.jsonl"), threading.Lock()

    class Wire:
        def _paced(self, way: str, nbytes: int) -> None:
            """Only while the rate is on: one line in <dir>/paced.jsonl as a paced read or send ends, its ms counted
            from the request's first paced byte on the fake's own clock. The pacing never runs ahead of the rate, so a
            busy machine can only lengthen the span; a test judges a slow link's floor by it, not by its wall clock."""
            entry = {"path": urlparse(self.path).path, "way": way, "bytes": nbytes,
                     "ms": round((time.monotonic() - self.paced_t0) * 1000)}
            with paced_lock:  # never store.lock: _send runs inside it
                with open(paced_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(entry) + "\n")

        def _send(self, status: int, payload: dict) -> None:
            data = json.dumps(payload).encode("utf-8")
            how = (self.broken or {}).get("how")
            if how == "status":
                self.wfile.write(b"HTTP/1.1 OK OK\r\nContent-Length: 0\r\n\r\n")
                self.close_connection = True
                return
            if how == "bad-gateway":
                status, data = 502, b"<html><body>502 Bad Gateway</body></html>"
            elif how == "garbage":
                data = b"<html>not json</html>"
            if how == "longline":
                self.wfile.write(b"HTTP/1.1 200 OK\r\nX-Long: " + b"a" * 70_000 + b"\r\n\r\n")
                self.close_connection = True
                return
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data) + (90 if how == "truncate" else 0)))
            self.end_headers()
            if how == "hold":
                try:
                    self.wfile.flush()
                    time.sleep(15 * TIME_SCALE)
                except OSError:
                    pass
            if self.rate:
                piece = max(1, int(self.rate) // 20)
                start = time.monotonic()  # paced against the clock, so a late wake-up is made up, never added
                self.paced_t0 = self.paced_t0 or start
                try:
                    for i in range(0, len(data), piece):
                        self.wfile.write(data[i:i + piece])
                        self.wfile.flush()
                        time.sleep(max(0.0, start + min(i + piece, len(data)) / float(self.rate) - time.monotonic()))
                except OSError:  # the client gave up
                    self.close_connection = True
                    return
                self._paced("send", len(data))
                return
            if how == "truncate":
                self.wfile.write(data[:max(1, len(data) // 2)])
                self.wfile.flush()
                self.close_connection = True
                return
            if not self.drip:
                self.wfile.write(data)
                return
            try:
                for i in range(len(data)):
                    self.wfile.write(data[i:i + 1])
                    self.wfile.flush()
                    time.sleep(float(self.drip) * TIME_SCALE)
            except OSError:  # the client gave up: nothing more to send
                self.close_connection = True

        def _send_text(self, status: int, text: str, content_type: str = "text/plain; charset=UTF-8") -> None:
            data = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _blocked(self, method: str, url, parts: list) -> bool:
            """The Cloudflare gate in front of the API: an /api/ request whose User-Agent does not start with
            sikstack/ (or the one the `block` control names) is answered 403 text/plain `error code: 1010`, logged as
            route "blocked"; /_fake/ is never gated."""
            if not url.path.startswith("/api/"):
                return False
            agent = self.headers.get("User-Agent") or ""
            with store.lock:
                block = store.control.get("block")
                forced = block is True or (isinstance(block, str) and parts and block == parts[-1])
                if forced:
                    store.control["block"] = None
            if agent.startswith("sikstack/") and not forced:
                return False
            length = int(self.headers.get("Content-Length") or 0)
            if 0 < length <= 8_388_608:
                self.rfile.read(length)  # read, so the client sees the answer and not a reset
            elif length:
                self.close_connection = True
            with store.lock:
                form = store.control.get("block_form") or "text"
            accept = (self.headers.get("Accept") or "").lower()
            if form == "json" and ("application/json" in accept or "application/problem+json" in accept):
                kind = "application/json" if "application/json" in accept else "application/problem+json"
                ray = "8e1f0c2b3a4d5e6f"
                problem = {
                    "type": "https://developers.cloudflare.com/support/troubleshooting/http-status-codes/"
                            "cloudflare-1xxx-errors/error-1010/",
                    "title": "Error 1010: Access denied", "status": 403,
                    "detail": "The site owner has blocked access based on your browser's signature.",
                    "instance": ray, "error_code": 1010, "error_name": "browser_signature_banned",
                    "error_category": "access_denied", "ray_id": ray, "timestamp": "2026-11-25T00:00:00Z",
                    "zone": self.headers.get("Host") or "127.0.0.1", "cloudflare_error": True, "retryable": False,
                    "owner_action_required": True, "what_you_should_do": "Contact the site owner.",
                    "footer": "Cloudflare"}
                answer = (json.dumps(problem), f"{kind}; charset=utf-8")
            elif form == "echo":
                answer = ("refused at the edge; it carried Authorization: " + (self.headers.get("Authorization") or "")
                          + " and nothing else", "text/html; charset=UTF-8")
            else:
                form, answer = "text", ("error code: 1010", "text/plain; charset=UTF-8")
            with store.lock:
                self._log({"method": method, "path": url.path, "route": "blocked", "agent": agent, "forced": bool(forced),
                           "form": form, "accept": accept, "status": 403})
            self._send_text(403, *answer)
            return True


        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.raw if self.raw is not None else (self.rfile.read(length) if length else b"")
            return json.loads(raw.decode("utf-8")) if raw else {}

        def _log(self, entry: dict) -> None:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")

        def _drop(self, entry: dict, why: str) -> None:
            entry["status"] = why
            self._log(entry)
            self.close_connection = True  # no answer at all: the client sees the connection closed

        def _handle(self, method: str) -> None:
            url = urlparse(self.path)
            parts = url.path.strip("/").split("/")
            self.broken, self.drip, self.rate, self.raw, self.paced_t0 = None, 0, 0, None, None
            if self._blocked(method, url, parts):
                return
            if url.path == "/api/usage" or parts[:2] == ["api", "documents"]:  # the Library routes (fake_routes_more)
                with store.lock:
                    self.reply = self._library(method, url)
                return
            if url.path == "/api/installs" and method == "POST":  # setup's registration: no key, logged whole
                try:
                    body = self._body()
                except ValueError:
                    body = None
                with store.lock:
                    self._log({"method": method, "path": url.path, "route": "installs", "body": body,
                               "content_type": self.headers.get("Content-Type"),
                               "authorization": self.headers.get("Authorization")})
                    if not isinstance(body, dict) or not body.get("install_id"):
                        self.reply = (422, {"error": "install_id, email and plugin_version are required"})
                        return
                    store.installs[str(body["install_id"])] = body
                self.reply = (200, {"status": "registered"})
                return
            if url.path in ("/api/installs/sign-in", "/api/installs/sign-in/poll", "/api/installs/feedback") \
                    and method == "POST":
                try:
                    body = self._body()
                except ValueError:
                    body = {}
                body = body if isinstance(body, dict) else {}
                with store.lock:
                    self.reply = self._install_route(url.path, body)
                    shown = {k: v for k, v in body.items() if k != "poll_token"}
                    self._log({"method": method, "path": url.path, "route": url.path.rsplit("/", 1)[-1],
                               "body": shown, "status": self.reply[0]})
                return
            if parts[:2] == ["app", "connect"] and len(parts) == 3 and method == "GET":  # the page's read, signed out
                with store.lock:
                    found = store.sign_ins.get(parts[2])
                    answer = {"state": "expired", "code": parts[2], "kind": (found or {}).get("kind") or "link"}
                    if found is not None and found["state"] == "pending":
                        row = store.installs.get(found["install_id"]) or {}
                        answer.update({"state": "out", "install": {
                            "id": f"{found['install_id'][:4]}…{found['install_id'][-4:]}",
                            "version": row.get("plugin_version"), "set_up": "2026-11-30T00:00:00Z",
                            "email": row.get("email"), "repo": found["repo"]}})
                    self._log({"method": method, "path": url.path, "route": "connect", "status": 200})
                self.reply = (200, answer)
                return
            if parts[:2] == ["api", "design"]:
                with store.lock:
                    self.reply = self._design(method, parts, url.query)
                return
            if parts[:2] == ["api", "feedback"] and len(parts) in (4, 5) and parts[3] == "triage":
                with store.lock:
                    self.reply = self._triage(method, parts, url)
                return
            if parts[:1] != ["_fake"]:
                with store.lock:
                    offline = store.control.get("offline")
                    broken, slow = store.control.get("break"), store.control.get("slow")
                    self.drip = store.control.get("drip") or 0
                    if store.control.get("drip_route") not in (None, parts[3] if len(parts) == 4 else ""):
                        self.drip = 0
                    rate = store.control.get("rate") or 0
                    self.rate = rate if TIME_SCALE == 1 else rate / TIME_SCALE  # the same bytes in a scaled time
                if isinstance(broken, dict) and broken.get("route") == (parts[3] if len(parts) == 4 else ""):
                    self.broken = broken
                if slow and not offline:
                    time.sleep(float(slow) * TIME_SCALE)
                if offline:
                    with store.lock:
                        return self._drop({"method": method, "path": url.path, "checkout": self.headers.get("X-Sikstack-Checkout"),
                                           "engine": self.headers.get("X-Sikstack-Engine"), "auth": "ok"}, "offline")
                store.pass_gate(parts[3] if len(parts) == 4 else "")
                if int(self.headers.get("Content-Length") or 0) > 8_388_608:
                    with store.lock:
                        entry = {"method": method, "path": url.path, "checkout": self.headers.get("X-Sikstack-Checkout"),
                                 "engine": self.headers.get("X-Sikstack-Engine"), "auth": "ok", "status": 413,
                                 "bytes": int(self.headers.get("Content-Length") or 0)}
                        self._log(entry)
                    self.rfile.read(entry["bytes"])  # read, so the client sees the answer and not a reset
                    return self._send(413, {"error": "the body is over 8,388,608 bytes"})
                length = int(self.headers.get("Content-Length") or 0)
                if self.rate and length:  # read ahead at the rate, outside the store's lock
                    got, piece, start, taken = [], max(1, int(self.rate) // 20), time.monotonic(), 0
                    self.paced_t0 = start
                    while length > 0:
                        chunk = self.rfile.read(min(piece, length))
                        if not chunk:
                            break
                        got.append(chunk)
                        length -= len(chunk)
                        taken += len(chunk)
                        time.sleep(max(0.0, start + taken / float(self.rate) - time.monotonic()))
                    self.raw = b"".join(got)
                    self._paced("read", taken)
            with store.lock:
                if parts[:1] == ["_fake"]:
                    if parts[1:] == ["state"] and method == "GET":
                        return self._send(200, store.dump())
                    if parts[1:] == ["write"] and method == "POST":
                        return self._send(200, store.fake_write(self._body()))
                    if parts[1:] == ["file"] and method == "GET":
                        rec = store.live((parse_qs(url.query).get("path") or [""])[0])
                        if rec is None:
                            return self._send(404, {"error": "no such record"})
                        return self._send(200, {"content": base64.b64encode(rec["content"]).decode("ascii")})
                    if parts[1:] == ["inbox"] and method == "POST":
                        return self._send(200, store.inbox_add(self._body()))
                    if parts[1:] == ["inbox"] and method == "GET":
                        return self._send(200, {"entries": store.inbox})
                    if parts[1:] == ["sign-in"] and method == "POST":
                        decided = self._body()
                        found = store.sign_ins.get(str(decided.get("code")))
                        if found is None:
                            return self._send(404, {"error": "no such code"})
                        found["state"] = decided.get("state") or "approved"
                        if found["state"] == "approved":
                            store.claimed.add(found["install_id"])
                        return self._send(200, {"state": found["state"]})
                    if parts[1:] == ["feedback"] and method == "POST":
                        return self._send(200, store.feedback_add(self._body()))
                    if parts[1:] == ["design_notes"] and method == "POST":
                        body = self._body()
                        store.design_notes[str(body.get("build"))] = list(body.get("notes") or [])
                        return self._send(200, {"build": body.get("build"), "notes": len(body.get("notes") or [])})
                    if parts[1:] == ["source"] and method == "POST":
                        return self._send(200, store.source_set(self._body()))
                    if parts[1:] == ["triage"] and method == "POST":
                        return self._send(200, store.triage_set(self._body()))
                    if parts[1:] == ["documents"] and method == "GET":
                        return self._send(200, self._library_saved())
                    if parts[1:] == ["reports"] and method == "GET":
                        return self._send(200, {"reports": store.reports})
                    if parts[1:] == ["control"] and method == "POST":
                        with store.gate:
                            store.control.update(self._body())
                            store.gate_seen = 0
                        return self._send(200, {k: v for k, v in store.control.items()})
                    return self._send(404, {"error": "not found"})
                auth = self.headers.get("Authorization") or ""
                bearer = auth[7:] if auth.startswith("Bearer ") else None
                entry = {"method": method, "path": url.path, "checkout": self.headers.get("X-Sikstack-Checkout"),
                         "engine": self.headers.get("X-Sikstack-Engine"),
                         "auth": "none" if bearer is None else ("ok" if hmac.compare_digest(bearer, key) else "bad")}
                if len(parts) != 4 or parts[:2] != ["api", "workspace"]:
                    entry["status"] = 404
                    self._log(entry)
                    return self._send(404, {"error": "not found"})
                if entry["auth"] != "ok":
                    entry["status"] = 401
                    self._log(entry)
                    return self._send(401, {"error": "a workspace key is required"})
                if parts[2] != store.project_id:
                    entry["status"] = 404
                    self._log(entry)
                    return self._send(404, {"error": "project not found"})
                if not entry["checkout"] or not entry["engine"]:
                    entry["status"] = 400
                    self._log(entry)
                    return self._send(400, {"error": "X-Sikstack-Checkout and X-Sikstack-Engine are required"})
                route = parts[3]
                canned = store.control.get("workspace_answer")
                if isinstance(canned, dict) and canned.get("route") in (None, route):
                    store.control["workspace_answer"] = None
                    entry["status"] = int(canned.get("status", 403))
                    self._log(entry)
                    self.reply = (entry["status"], {"detail": canned.get("detail")})
                    return
                if route == "head" and method == "GET":
                    entry["base"] = self.headers.get("X-Sikstack-Base")
                    payload = {"head": store.head, "org_id": store.org_id, "project_id": store.project_id,
                               "inbox_pending": len(store.pending()),
                               "feedback_untriaged": len(store.feedback_untriaged())}
                    caps = store.control["capabilities"] if "capabilities" in store.control else ["phase_previews"]
                    if caps is not None:
                        payload["capabilities"] = caps
                    status = 200
                elif route == "inbox" and method == "GET":
                    status, payload = 200, {"entries": store.pending()}
                    entry["entries"] = len(payload["entries"])
                elif route == "manifest" and method == "GET":
                    since = int((parse_qs(url.query).get("since") or ["0"])[0])
                    entry["since"] = since
                    status, payload = 200, store.manifest(since)
                elif route == "fetch" and method == "POST":
                    paths = self._body().get("paths") or []
                    entry["paths"] = paths
                    status, payload = 200, store.fetch(paths)
                    entry["rest"] = len(payload["rest"])
                    if (self.broken or {}).get("how") == "badbase64":
                        for item in payload["files"]:
                            item.update(encoding="base64", content="not*base64")
                elif route == "search" and method == "POST":
                    body = self._body()
                    entry["search"] = {k: body.get(k) for k in ("query", "prefix", "limit") if k in body}
                    status, payload = store.search(body)
                    if status == 200:
                        entry["hits"] = len(payload["hits"])
                elif route == "commit" and method == "POST":
                    entry["bytes"] = int(self.headers.get("Content-Length") or 0)
                    batch = self._body()
                    replay = batch.get("batch_id") in store.batches
                    fail, store.control["commit"] = store.control.get("commit"), None
                    race, store.control["race"] = store.control.get("race"), None
                    taken, store.control["inbox_race"] = store.control.get("inbox_race"), None
                    entry["batch"] = {"batch_id": batch.get("batch_id"), "replay": replay, "ops": []}
                    if fail == "drop-before":
                        return self._drop(entry, "drop-before")
                    if race:
                        store.fake_write(race)
                    if taken and store.inbox_entry(taken) is not None:
                        store.inbox_entry(taken).update(state="applied", exit=0, by="checkout other")
                    status, payload = store.commit(batch, f"checkout {entry['checkout']}")
                    entry["batch"] = {
                        "batch_id": batch.get("batch_id"), "command": batch.get("command"), "origin": batch.get("origin"),
                        "replay": replay, "derived": sorted(d.get("path") for d in batch.get("derived") or []),
                        "events": len(batch.get("events") or []),
                        "inbox": [{k: r.get(k) for k in ("id", "state", "exit", "reason")} for r in batch.get("inbox") or []
                                  if isinstance(r, dict)],
                        "ops": [dict({k: v for k, v in op.items() if k not in ("content", "lines")},
                                     **({"lines": len(op["lines"])} if "lines" in op else {}))
                                for op in batch.get("ops") or []]}
                else:
                    status, payload = 404, {"error": "not found"}
                if route == "commit" and method == "POST" and fail == "drop-after":
                    return self._drop(entry, f"drop-after {status}")
                entry["status"] = status
                if self.broken:
                    entry["break"] = self.broken.get("how")
                self._log(entry)
                self.reply = (status, payload)  # sent outside the store's lock: a slow or broken answer holds no one

        def _serve(self, method: str) -> None:
            self.reply, self.wait = None, 0
            self._handle(method)
            if self.wait:  # design_wait: the body read, nothing sent yet (a server busy with the upload)
                time.sleep(self.wait)
            if self.reply is not None:
                self._send(*self.reply)

        def do_GET(self):
            self._serve("GET")

        def do_POST(self):
            self._serve("POST")

        def do_DELETE(self):
            self._serve("DELETE")

    return Wire
