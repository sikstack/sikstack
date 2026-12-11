"""The shared helpers of the library tests (tests/library_test.py and tests/library_verbs_test.py, each with its _b
half): the PASS/FAIL line, the stubs of the server's routes each test runs in its own process, the keys and documents
those stubs answer with, and run_part, which runs a test's second half in the entry's own namespace so the two halves
are one run (one stub, one scratch folder, one stream of PASS lines)."""
from __future__ import annotations

import json
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

FAILS = []


def check(ok: bool, what: str, why: str = "") -> None:
    print(("PASS: " if ok else "FAIL: ") + what + ("" if ok else f" -- {why}"))
    if not ok:
        FAILS.append(what)


def run_part(path: Path, namespace: dict) -> None:
    """Run a test's second half (a _b file) as if its lines stood where this is called: in the entry's globals."""
    exec(compile(Path(path).read_text(encoding="utf-8"), str(path), "exec"), namespace)


# ---------------------------------------------------------------------------
# tests/library_test.py's keys: a full key, a workspace key, a member's key, a key the server answers with a move.
FULL, WORKSPACE, OTHER, MOVED = "vk_full" + "a" * 36, "vk_work" + "b" * 36, "vk_other" + "c" * 35, "vk_moved" + "d" * 35


# ---------------------------------------------------------------------------
# The stub server.

class SignInStub:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.starts, self.polls, self.reads = [], [], []
        self.codes = {}  # code -> {token, state, delivered, kind}
        self.decide = "pending"  # what a new code becomes on its first poll: pending | approved | denied | expired
        self.hits_elsewhere = 0
        self.check_answers = []  # (status, payload) for each next POST /api/documents/check

    def handler(stub):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status, payload, headers=None):
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(n) or b"{}")

            def do_POST(self):
                body = self._body()
                if not (self.headers.get("User-Agent") or "").startswith("sikstack/"):
                    return self._send(403, {"error": "no sikstack user agent"})
                with stub.lock:
                    if self.path == "/api/installs/sign-in":
                        stub.starts.append(body)
                        if body.get("kind") not in ("link", "library"):
                            return self._send(400, {"detail": "kind is not valid"})
                        code = f"{secrets.randbelow(9000) + 1000}-{secrets.randbelow(9000) + 1000}"
                        token = secrets.token_hex(8)
                        stub.codes[code] = {"token": token, "state": None, "delivered": False}
                        answer = {"code": code, "url": f"http://127.0.0.1:{stub.port}/connect?code={code}",
                                  "poll_token": token, "expires_in": 900, "interval": 1}
                        if body.get("release") is True:
                            answer["released"] = True
                        return self._send(200, answer)
                    if self.path == "/api/share":  # OTHER stands for a member's org key: Public is the owner's act
                        key = (self.headers.get("Authorization") or "")[len("Bearer "):]
                        if key == OTHER and body.get("state") == "public":
                            return self._send(403, {"detail": "only an owner of this org can make an item public"})
                        if key in (FULL, OTHER):
                            return self._send(200, {"key": body.get("document"), "project": "p",
                                                    "share": {"kind": "document", "state": body.get("state")}})
                        return self._send(401, {"detail": "missing or invalid bearer token"})
                    if self.path == "/api/documents/check":  # the next queued verdict, else a 404 (no check route)
                        if (self.headers.get("Authorization") or "") != f"Bearer {FULL}":
                            return self._send(401, {"detail": "missing or invalid bearer token"})
                        status, payload = stub.check_answers.pop(0) if stub.check_answers else (404, {"detail": "not found"})
                        return self._send(status, payload)
                    if self.path == "/api/installs/sign-in/poll":
                        stub.polls.append(body)
                        found = next((c for c in stub.codes.values() if c["token"] == body.get("poll_token")), None)
                        if found is None:
                            return self._send(404, {"detail": "unknown"})
                        if found["state"] is None:
                            found["state"] = stub.decide
                        if found["state"] != "approved":
                            return self._send(200, {"status": found["state"]})
                        answer = {"status": "approved", "org_id": "org-1", "org_name": "Acme", "email": "owner@example.com",
                                  "web_url": f"http://127.0.0.1:{stub.port}/library"}
                        if not found["delivered"]:
                            found["delivered"] = True
                            answer["key"] = FULL
                        return self._send(200, answer)
                return self._send(404, {"detail": "not found"})

            def do_GET(self):
                key = (self.headers.get("Authorization") or "")[len("Bearer "):]
                with stub.lock:
                    stub.reads.append({"path": self.path, "ua": self.headers.get("User-Agent") or "", "key": key})
                if urlparse(self.path).path == "/api/projects":
                    if key == MOVED:
                        return self._send(307, {}, {"Location": f"http://127.0.0.1:{stub.port2}/api/projects"})
                    if key in (FULL, OTHER):
                        return self._send(200, {"projects": []})
                    if key == WORKSPACE:
                        return self._send(403, {"detail": "this key's scope is workspace: Library routes need a full key"})
                    return self._send(401, {"detail": "missing or invalid bearer token"}, {"WWW-Authenticate": "Bearer"})
                return self._send(404, {"detail": "not found"})
        return H

    def start(self) -> None:
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.port = self.http.server_address[1]
        stub = self

        class Elsewhere(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                stub.hits_elsewhere += 1
                self.send_response(200)
                self.end_headers()
        self.http2 = ThreadingHTTPServer(("127.0.0.1", 0), Elsewhere)
        self.port2 = self.http2.server_address[1]
        for server in (self.http, self.http2):
            threading.Thread(target=server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        for server in (self.http, self.http2):
            server.shutdown()
            server.server_close()


# ---------------------------------------------------------------------------
# tests/library_verbs_test.py's key, an environment key, and the documents its stub answers with.
KEY = "vk_verb" + "k" * 36
ENVKEY = "master-token-not-mine-" + "m" * 20
DOC = {"id": 42, "rel_path": "myrepo/2026-07-17-a-note.md", "title": "A note", "date": "2026-07-17",
       "project": "myrepo", "tags": ["python", "testing"], "markdown": "# A note\n\nbody\n"}
NATIVE = {**DOC, "id": 43, "rel_path": "demo-book/2026-12-03-a.md", "title": "A", "format": "native",
          "markdown": "Links to the next chapter.\nProse links\nSee the next chapter.\npart 1\n",
          "source": "---\ntitle: A\nformat: native\nsyntax: 1\n---\n## Prose {#prose}\n\nSee [the next chapter]"
                    "(chapter:demo-book/b#part-1).\n"}
USAGE = {"window": {"days": 7}, "totals": {"documents_created": 3, "documents_deleted": 1, "searches": 5, "total": 9},
         "daily_counts": [0] * 7, "projects": [{"project": "myrepo", "total": 9}]}


# ---------------------------------------------------------------------------
# The stub: the Library routes the verbs call. `calls` records every request; `queue[(method, path)]` holds answers to
# give before the defaults: (status, payload[, headers]) or "drop" (read the request whole, then close without an
# answer: a lost reply).

class VerbsStub:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.calls, self.queue, self.absent, self.hits_elsewhere = [], {}, False, 0

    def reset(self) -> None:
        with self.lock:
            self.calls, self.queue, self.absent = [], {}, False

    def answer(self, method: str, path: str, query: dict, body):
        if (method, path) in self.queue and self.queue[(method, path)]:
            return self.queue[(method, path)].pop(0)
        if (method, path) == ("POST", "/api/documents"):
            return 201, {**DOC, "url": "http://site.test/x/", "share": "members", "committed": False}
        if (method, path) == ("POST", "/api/documents/check"):
            return 200, {"ok": True, "rel_path": DOC["rel_path"], "version": 2, "format": "md"}
        if (method, path) == ("POST", "/api/share"):
            if body.get("document") == "myrepo/nope.md":
                return 404, {"detail": "no document at rel_path 'myrepo/nope.md'"}
            kind = "doc" if "document" in body else "book"
            url = "http://site.test/s/" + "t" * 32 if body.get("state") == "link" else None
            key = (body.get("document") or "").rsplit("/", 1)[-1][:-3] or body.get("book")
            return 200, {"project": body.get("project") or "myrepo", "key": key,
                         "share": {"state": body.get("state"), "kind": kind, "url": url}}
        if method == "GET" and path.startswith("/api/documents/"):
            if self.absent:
                return 404, {"detail": f"no document at {path.split('/api/documents/', 1)[1].replace('by-path/', '')}"}
            if path == f"/api/documents/{NATIVE['id']}":  # a native chapter: the server's markdown is its search text
                return 200, NATIVE
            return 200, DOC
        if (method, path) == ("GET", "/api/documents"):
            return 200, {"total": 3, "items": [DOC]}
        if (method, path) == ("GET", "/api/search"):
            return 200, {"total": 1, "mode": "hybrid", "results": [{**DOC, "snippet": "a <mark>note</mark>\n body"}]}
        if (method, path) == ("GET", "/api/projects"):
            return 200, {"projects": [{"project": "myrepo", "count": 2, "latest_date": "2026-07-17"}]}
        if (method, path) == ("GET", "/api/usage"):
            days = int((query.get("days") or ["30"])[0])
            if not 1 <= days <= 365:
                return 422, {"detail": [{"loc": ["query", "days"], "msg": "Input should be less than or equal to 365"}]}
            return 200, {**USAGE, "window": {"days": days}}
        return 404, {"detail": "not found"}

    def handler(stub):
        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _serve(self, method):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                body = json.loads(raw) if raw else None
                url = urlparse(self.path)
                query = parse_qs(url.query)
                auth = self.headers.get("Authorization") or ""
                with stub.lock:
                    stub.calls.append({"method": method, "path": url.path, "query": query, "auth": auth, "body": body,
                                       "ua": self.headers.get("User-Agent") or ""})
                    if auth not in (f"Bearer {KEY}", f"Bearer {ENVKEY}"):
                        result = (401, {"detail": "missing or invalid bearer token"})
                    else:
                        result = stub.answer(method, url.path, query, body or {})
                if result == "drop":
                    self.close_connection = True
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                status, payload = result[0], result[1]
                headers = result[2] if len(result) > 2 else {}
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._serve("GET")

            def do_POST(self):
                self._serve("POST")
        return H

    def start(self) -> None:
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.port = self.http.server_address[1]
        stub = self

        class Elsewhere(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                stub.hits_elsewhere += 1
                self.send_response(200)
                self.end_headers()
            do_POST = do_GET
        self.http2 = ThreadingHTTPServer(("127.0.0.1", 0), Elsewhere)
        self.port2 = self.http2.server_address[1]
        for server in (self.http, self.http2):
            threading.Thread(target=server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        for server in (self.http, self.http2):
            server.shutdown()
            server.server_close()

    def paths(self) -> list:
        return [(c["method"], c["path"]) for c in self.calls]
