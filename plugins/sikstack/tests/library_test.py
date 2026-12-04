#!/usr/bin/env python3
"""`sikstack library`'s sign-in and credential (0.18.0), and its eight Library verbs (tests/library_verbs_test.py, run
from here), against a stub of the server's routes in this process:
the sign-in start and poll (the `library` kind), and `GET /api/projects` (the Library read that checks a key: a full
key reads it, a workspace key is a 403, an unknown one a 401, one key answers a redirect). Each check prints PASS or
FAIL; the exit is 1 when any failed. Run by tests/smoke.sh (one line), or alone:

    python3 plugins/sikstack/tests/library_test.py [<plugin folder>]

Every run is a scratch folder: its own XDG_CONFIG_HOME, plugin data folder and working folder; no request leaves
loopback."""
from __future__ import annotations

import ast
import json
import os
import platform
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
FULL, WORKSPACE, OTHER, MOVED = "vk_full" + "a" * 36, "vk_work" + "b" * 36, "vk_other" + "c" * 35, "vk_moved" + "d" * 35
FAILS = []


def check(ok: bool, what: str, why: str = "") -> None:
    print(("PASS: " if ok else "FAIL: ") + what + ("" if ok else f" -- {why}"))
    if not ok:
        FAILS.append(what)


# ---------------------------------------------------------------------------
# The stub server.

class Stub:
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
# Running the engine.

ROOT = Path(tempfile.mkdtemp(prefix="sikstack-library-"))
CWD = ROOT / "nowhere"  # no .sikstack/ here or above (a temp folder)
CWD.mkdir()


def env_for(xdg: Path, **extra) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("SIKSTACK_SERVER", "SIKSTACK_LIBRARY_KEY", "KB_API_TOKEN", "KB_API_BASE_URL", "CLAUDE_PLUGIN_DATA",
                        "SIKSTACK_ROOT", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy")}
    env.update({"XDG_CONFIG_HOME": str(xdg), "CLAUDE_CONFIG_DIR": str(ROOT / "claude-config"), "SIKSTACK_NO_OFFER": "1",
                "PYTHONDONTWRITEBYTECODE": "1"})
    env.update({k: v for k, v in extra.items() if v is not None})
    return env


def run(args, xdg: Path, stdin: str = "", cwd: Path = CWD, python=(), **extra):
    p = subprocess.run([sys.executable, *python, str(ENG), *args], cwd=str(cwd), env=env_for(xdg, **extra), input=stdin,
                       capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout, p.stderr


def keys_of(xdg: Path) -> dict:
    try:
        return json.loads((xdg / "sikstack" / "library-keys.json").read_text())
    except (OSError, ValueError):
        return {}


def no_key_shown(*texts) -> bool:
    return not any(k in t for t in texts for k in (FULL, WORKSPACE, OTHER, MOVED))


def machine() -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", platform.node().split(".")[0] or "machine")[:64] or "machine"


stub = Stub()
stub.start()
SERVER = f"http://127.0.0.1:{stub.port}"
try:
    # 1. Runs anywhere: no workspace here; every verb's help; `sikstack --help` in a workspace lists it; no workspace
    # module is imported (wf_store finds the state at import).
    x = ROOT / "x-help"
    codes = {v: run(["library", *([v] if v else []), "--help"], x)[0]
             for v in ("", "login", "init", "signup", "logout", "whoami", "config", "guide", "save", "check", "search",
                       "list", "read", "share", "projects", "usage")}
    check(set(codes.values()) == {0} and len(codes) == 16,
          "library --help and each of the 15 verbs' --help exit 0 in a folder with no workspace", str(codes))
    ws = ROOT / "ws"
    ws.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=ws, check=True)
    subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-q", "--allow-empty",
                    "-m", "start"], cwd=ws, check=True)
    rc_init = run(["init"], x, cwd=ws)[0]
    rc, out, _ = run(["--help"], x, cwd=ws)
    check(rc_init == 0 and rc == 0 and re.search(r"^\s+library\s", out, re.M) is not None,
          "in a scratch workspace, sikstack --help lists library", f"init={rc_init} rc={rc}")
    loaded = {}
    for name, where in (("no workspace", CWD), ("workspace", ws)):
        rc, _, err = run(["library", "config"], x, cwd=where, python=("-X", "importtime"))
        loaded[name] = sorted(set(re.findall(r"\|\s+(wf_[a-z_]+)\s*$", err, re.M)))
    check(all("wf_store" not in v and "wf_cloud" not in v and "wf_net" in v for v in loaded.values()),
          "library imports no workspace module (only wf_setup, wf_net and its own), in a workspace or not", str(loaded))

    # 3. One sign-in: start (kind library, the machine as repo), the code and page printed, pending exit 3, resumed.
    x, data = ROOT / "x-login", ROOT / "data-login"
    stub.decide = "pending"
    n0 = len(stub.starts)
    rc1, out1, err1 = run(["library", "login", "--no-browser", "--wait", "2", "--data-dir", str(data)], x,
                          SIKSTACK_SERVER=SERVER)
    start = (stub.starts or [{}])[-1] if len(stub.starts) > n0 else {}
    pend = list((data / "sign-in").glob("library-*.json"))
    code = (re.search(r"code: (\S+)", out1) or [None, None])[1]
    check(rc1 == 3 and start.get("kind") == "library" and start.get("repo") == machine() and "project_id" not in start
          and "release" not in start and code and f"connect page: {SERVER}/connect?code={code}" in out1 and len(pend) == 1,
          "login --no-browser starts a library code naming the machine, prints the code and the page, and exits 3 "
          "while it is pending, kept per machine and server under <data-dir>/sign-in/",
          f"rc={rc1} start={start} pend={pend} out={out1!r} err={err1!r}")
    rc2, out2, _ = run(["library", "login", "--no-browser", "--wait", "2", "--data-dir", str(data)], x, SIKSTACK_SERVER=SERVER)
    check(rc2 == 3 and len(stub.starts) == n0 + 1 and f"waiting for the connect page again (code {code})" in out2,
          "a second login resumes the same pending code (no new start)", f"rc={rc2} starts={len(stub.starts) - n0} {out2!r}")
    with stub.lock:
        for c in stub.codes.values():
            if c["state"] == "pending":
                c["state"] = "approved"
    rc3, out3, err3 = run(["library", "login", "--no-browser", "--wait", "5", "--data-dir", str(data)], x,
                          SIKSTACK_SERVER=SERVER)
    entry = keys_of(x).get(SERVER) or {}
    kf = x / "sikstack" / "library-keys.json"
    modes = (stat.S_IMODE(os.stat(kf.parent).st_mode), stat.S_IMODE(os.stat(kf).st_mode)) if kf.exists() else None
    check(rc3 == 0 and entry.get("key") == FULL and entry.get("org_id") == "org-1" and entry.get("org_name") == "Acme"
          and entry.get("email") == "owner@example.com" and entry.get("saved_at") and modes == (0o700, 0o600)
          and "owner@example.com" in out3 and "Acme" in out3 and not list((data / "sign-in").glob("library-*.json"))
          and no_key_shown(out1, err1, out2, out3, err3) and not list(kf.parent.glob(".tmp_*")),
          "after approval the key is kept under the server with org_id, org_name, email and saved_at (folder 0700, "
          "file 0600, no temp file left), the email and org are printed, the pending code is gone, and no output "
          "line holds the key", f"rc={rc3} entry_keys={sorted(entry)} modes={modes} out={out3!r} err={err3!r}")
    check(not any("vk_" in t for t in (out1, err1, out2, out3, err3)), "no line of login's output holds vk_")

    # --release starts with release: true; declined and expired end in one line, nothing written.
    stub.decide = "approved"
    rc, out, err = run(["library", "login", "--release", "--no-browser", "--wait", "5", "--data-dir", str(data)], x,
                       SIKSTACK_SERVER=SERVER)
    check(rc == 0 and (stub.starts or [{}])[-1].get("release") is True and (stub.starts or [{}])[-1].get("kind") == "library"
          and "released" in out, "--release starts the library code with release: true", f"rc={rc} {(stub.starts or [{}])[-1]} {out!r}")
    for state, word in (("denied", "declined"), ("expired", "no longer works")):
        stub.decide = state
        xd = ROOT / f"x-{state}"
        rc, out, err = run(["library", "login", "--no-browser", "--wait", "5", "--data-dir", str(ROOT / f"d-{state}")], xd,
                           SIKSTACK_SERVER=SERVER)
        check(rc == 1 and len(err.strip().splitlines()) == 1 and word in err and not (xd / "sikstack" / "library-keys.json").exists(),
              f"a {state} code ends login with one line and nothing saved", f"rc={rc} err={err!r}")

    # 5. init is login; signup prints the web's sign-up page (going on to the connect page), then signs in.
    stub.decide = "pending"
    xi = ROOT / "x-init"
    rc, out, err = run(["library", "init", "--no-browser", "--wait", "1", "--data-dir", str(ROOT / "d-init")], xi,
                       SIKSTACK_SERVER=SERVER)
    check(rc == 3 and (stub.starts or [{}])[-1].get("kind") == "library" and "connect page: " in out,
          "init is login: the same flags start the same library sign-in", f"rc={rc} {out!r} {err!r}")
    stub.decide = "approved"
    xs = ROOT / "x-signup"
    rc, out, err = run(["library", "signup", "--no-browser", "--wait", "5", "--data-dir", str(ROOT / "d-signup")], xs,
                       SIKSTACK_SERVER=SERVER)
    code = (re.search(r"code: (\S+)", out) or [None, None])[1]
    check(rc == 0 and f"sign-up page: {SERVER}/signup?next=%2Fconnect%3Fcode%3D{code} (open it in your browser)" in out
          and (keys_of(xs).get(SERVER) or {}).get("key") == FULL,
          "signup prints the web's sign-up page whose next is the connect page, then signs in as login",
          f"rc={rc} {out!r} {err!r}")

    # 4. Paste: from one stdin line, checked by one Library read; a workspace key is refused with the server's 403.
    xp = ROOT / "x-paste"
    nreads = len(stub.reads)
    rc, out, err = run(["library", "login", "--paste-key"], xp, stdin=FULL + "\n", SIKSTACK_SERVER=SERVER)
    probes = [r for r in stub.reads[nreads:] if r["path"] == "/api/projects"]
    check(rc == 0 and (keys_of(xp).get(SERVER) or {}).get("key") == FULL and len(probes) == 1
          and probes[0]["ua"].startswith("sikstack/") and no_key_shown(out, err),
          "login --paste-key reads one stdin line, checks it with one Library read and keeps it",
          f"rc={rc} probes={len(probes)} {out!r} {err!r}")
    pasted = xp / "sikstack" / "library-keys.json"
    before = pasted.read_bytes() if pasted.exists() else None
    rc, out, err = run(["library", "login", "--paste-key"], xp, stdin=WORKSPACE + "\n", SIKSTACK_SERVER=SERVER)
    check(rc == 1 and "this key's scope is workspace: Library routes need a full key" in err and "HTTP 403" in err
          and before is not None and pasted.read_bytes() == before and no_key_shown(out, err),
          "a workspace key is refused with the server's 403 line and nothing is saved", f"rc={rc} {err!r}")
    rc, _, err = run(["library", "login", "--paste-key", FULL], xp, SIKSTACK_SERVER=SERVER)
    check(rc == 2 and FULL not in err, "a key is never taken from argv (a usage error)", f"rc={rc}")

    # 7. whoami: the stored identity and a live check; a refused key and no key exit non-zero naming login.
    rc, out, err = run(["library", "whoami"], x, SIKSTACK_SERVER=SERVER)
    check(rc == 0 and f"server: {SERVER}" in out and "email: owner@example.com" in out and "org: Acme" in out
          and "the key works" in out and no_key_shown(out, err), "whoami prints the server, email and org, and a live check",
          f"rc={rc} {out!r} {err!r}")
    xr = ROOT / "x-revoked"
    (xr / "sikstack").mkdir(parents=True, mode=0o700)
    (xr / "sikstack" / "library-keys.json").write_text(json.dumps({SERVER: {"key": "vk_gone" + "e" * 36, "email": "a@b.c"}}))
    os.chmod(xr / "sikstack" / "library-keys.json", 0o600)
    rc, out, err = run(["library", "whoami"], xr, SIKSTACK_SERVER=SERVER)
    check(rc == 1 and "HTTP 401" in err and "does not work" in err and "sikstack library login" in err
          and "vk_gone" not in out + err, "whoami with a revoked key says it no longer works and how to sign in, exit 1",
          f"rc={rc} {err!r}")
    rc, out, err = run(["library", "whoami"], ROOT / "x-none", SIKSTACK_SERVER=SERVER)
    check(rc == 1 and "sikstack library login" in err, "whoami with no key names sikstack library login, exit 1",
          f"rc={rc} {err!r}")

    # 6. logout forgets only this server's entry and names the Keys page.
    xl = ROOT / "x-logout"
    (xl / "sikstack").mkdir(parents=True, mode=0o700)
    (xl / "sikstack" / "library-keys.json").write_text(json.dumps({
        SERVER: {"key": FULL, "saved_at": "2026-12-02T00:00:00+00:00", "web": "http://sikstack.localhost:3030"},
        "https://elsewhere.example": {"key": OTHER, "saved_at": "2026-12-01T00:00:00+00:00"}}))
    os.chmod(xl / "sikstack" / "library-keys.json", 0o600)
    rc, out, err = run(["library", "logout"], xl, SIKSTACK_SERVER=SERVER)
    left = keys_of(xl)
    check(rc == 0 and SERVER not in left and (left.get("https://elsewhere.example") or {}).get("key") == OTHER
          and "Keys page" in out and "http://sikstack.localhost:3030/dashboard" in out and no_key_shown(out, err),
          "logout forgets only this server's entry, keeps another server's and names the web's Keys page",
          f"rc={rc} {sorted(left)} {out!r}")

    # 8 and 10. config: the server's and the key's sources; the env names, the old ones only when the new are absent.
    def cfg(xdg, *flags, **env):
        rc, out, err = run(["library", "config", *flags], xdg, **env)
        server = (re.search(r"^server: (\S+) \(from (.+)\)$", out, re.M) or [None, None, None])
        key = (re.search(r"^key: (\S+) \(from (.+)\)$", out, re.M) or [None, None, None])
        return rc, (server[1], server[2]), (key[1], key[2]), out, err
    rc, s, k, out, err = cfg(x, SIKSTACK_SERVER=SERVER)
    rows = [rc == 0 and s == (SERVER, "SIKSTACK_SERVER") and k[0] == "vk_…" + FULL[-4:] and k[1].startswith("file")]
    rc, s, k, out, err = cfg(x)
    rows.append(s[0] == SERVER and s[1].startswith("saved in "))
    rc, s, k, out, err = cfg(x, "--server", SERVER + "/", SIKSTACK_SERVER="https://elsewhere.example")
    rows.append(s == (SERVER, "--server"))
    rc, s, k, out, err = cfg(x, KB_API_BASE_URL=SERVER)
    rows.append(s == (SERVER, "KB_API_BASE_URL") and err.count("note:") == 1 and "SIKSTACK_SERVER" in err)
    rc, s, k, out, err = cfg(x, SIKSTACK_SERVER=SERVER, KB_API_BASE_URL="https://elsewhere.example")
    rows.append(s == (SERVER, "SIKSTACK_SERVER") and "note:" not in err)
    rc, s, k, out, err = cfg(ROOT / "x-empty")
    rows.append(rc == 1 and s == ("https://sikstack.com", "default") and "key: none" in out)
    rc, s, k, out, err = cfg(x, SIKSTACK_SERVER=SERVER, SIKSTACK_LIBRARY_KEY=OTHER, KB_API_TOKEN=WORKSPACE)
    rows.append(k == ("vk_…" + OTHER[-4:], "SIKSTACK_LIBRARY_KEY") and err.count("note:") == 1
                and "KB_API_TOKEN" not in err)
    rc, s, k, out, err = cfg(x, SIKSTACK_SERVER=SERVER, KB_API_TOKEN=OTHER)
    rows.append(k == ("vk_…" + OTHER[-4:], "KB_API_TOKEN") and err.count("note:") == 1 and "SIKSTACK_LIBRARY_KEY" in err)
    check(all(rows) and no_key_shown(out, err),
          "config names the server's source (--server, SIKSTACK_SERVER, KB_API_BASE_URL, saved, default) and the key's "
          "shape and source (file, SIKSTACK_LIBRARY_KEY over the saved key, KB_API_TOKEN only when the new name is "
          "absent, each old name with one note), never the key", str(rows))
    rc, out, err = run(["library", "whoami"], x, SIKSTACK_SERVER=SERVER, SIKSTACK_LIBRARY_KEY=WORKSPACE)
    check(rc == 1 and "HTTP 403" in err and "from SIKSTACK_LIBRARY_KEY" in err,
          "SIKSTACK_LIBRARY_KEY wins over the saved key in a request too", f"rc={rc} {err!r}")

    # 10b. SIKSTACK_LIBRARY_KEY over a different saved key says so once, naming the saved key's shape (as KB_API_TOKEN
    # does); no note when the two match or nothing is saved for the server.
    saved_shape = "vk_…" + FULL[-4:]
    rc1, _, k1, out1, err1 = cfg(x, SIKSTACK_SERVER=SERVER, SIKSTACK_LIBRARY_KEY=OTHER)
    rc2, _, k2, out2, err2 = cfg(x, SIKSTACK_SERVER=SERVER, SIKSTACK_LIBRARY_KEY=FULL)
    rc3, _, k3, out3, err3 = cfg(ROOT / "x-envonly", SIKSTACK_SERVER=SERVER, SIKSTACK_LIBRARY_KEY=OTHER)
    rc4, out4, err4 = run(["library", "whoami"], x, SIKSTACK_SERVER=SERVER, SIKSTACK_LIBRARY_KEY=OTHER)
    check(rc1 == 0 and k1[1] == "SIKSTACK_LIBRARY_KEY" and err1.count("note:") == 1 and "SIKSTACK_LIBRARY_KEY" in err1
          and saved_shape in err1 and rc2 == 0 and k2[1] == "SIKSTACK_LIBRARY_KEY" and "note:" not in err2
          and rc3 == 0 and k3[1] == "SIKSTACK_LIBRARY_KEY" and "note:" not in err3
          and rc4 == 0 and err4.count("note:") == 1 and saved_shape in err4
          and no_key_shown(out1, err1, out2, err2, out3, err3, out4, err4),
          "SIKSTACK_LIBRARY_KEY over a different saved key prints one note naming the saved key's shape (config and a "
          "request); none when they match or nothing is saved", f"{err1!r} {err2!r} {err3!r} {err4!r}")

    # 8c. setup's registered server (registration.json in the plugin's data folder, as link reads it) comes before the
    # default; --server, SIKSTACK_SERVER, KB_API_BASE_URL and a key saved here keep winning; config names the source.
    reg = ROOT / "data-reg"
    reg.mkdir()
    (reg / "registration.json").write_text(json.dumps({"state": "registered", "email": "a@b.c", "server": SERVER + "/",
                                                       "plugin_version": "0.18.0"}))
    away = ROOT / "data-reg-away"
    away.mkdir()
    (away / "registration.json").write_text(json.dumps({"state": "registered", "server": "https://elsewhere.example"}))
    bad = ROOT / "data-reg-bad"
    bad.mkdir()
    (bad / "registration.json").write_text(json.dumps({"state": "registered", "server": "http://example.com"}))
    xg = ROOT / "x-reg"
    regfile = str(reg / "registration.json")
    rows = []
    rc, s, k, out, err = cfg(xg, CLAUDE_PLUGIN_DATA=str(reg))
    rows.append(("data var", rc == 1 and s[0] == SERVER and "registered" in (s[1] or "") and regfile in (s[1] or "")))
    rc, s, k, out, err = cfg(xg, "--data-dir", str(reg))
    rows.append(("--data-dir", s[0] == SERVER and regfile in (s[1] or "")))
    rc, s, k, out, err = cfg(xg, CLAUDE_PLUGIN_DATA=str(reg), SIKSTACK_SERVER="https://elsewhere.example")
    rows.append(("env wins", s == ("https://elsewhere.example", "SIKSTACK_SERVER")))
    rc, s, k, out, err = cfg(xg, CLAUDE_PLUGIN_DATA=str(reg), KB_API_BASE_URL="https://elsewhere.example")
    rows.append(("old env wins", s == ("https://elsewhere.example", "KB_API_BASE_URL")))
    rc, s, k, out, err = cfg(xg, "--server", "https://elsewhere.example", CLAUDE_PLUGIN_DATA=str(reg))
    rows.append(("flag wins", s == ("https://elsewhere.example", "--server")))
    rc, s, k, out, err = cfg(x, CLAUDE_PLUGIN_DATA=str(away))
    rows.append(("saved wins", s[0] == SERVER and (s[1] or "").startswith("saved in ")))
    rc, s, k, out, err = cfg(xg)
    rows.append(("no registration: default", s == ("https://sikstack.com", "default")))
    rc, out, err = run(["library", "config"], xg, CLAUDE_PLUGIN_DATA=str(bad))
    rows.append(("bad registration refused", rc == 1 and "must be https://" in err and "registration.json" in err))
    xg2 = ROOT / "x-reg-login"
    nreads = len(stub.reads)
    if rows[0][1]:  # only once config resolves to the stub: a login that ignored the registration would leave loopback
        rc, out, err = run(["library", "login", "--paste-key"], xg2, stdin=FULL + "\n", CLAUDE_PLUGIN_DATA=str(reg))
        rows.append(("login goes there", rc == 0 and (keys_of(xg2).get(SERVER) or {}).get("key") == FULL
                     and len(stub.reads) == nreads + 1))
    else:
        rows.append(("login goes there (not run: the registration is not read)", False))
    check(all(ok for _, ok in rows),
          "the server setup registered with is used before the default (config names registration.json), after "
          "--server, SIKSTACK_SERVER, KB_API_BASE_URL and a saved key's server; a login with no address goes there",
          str([name for name, ok in rows if not ok]))

    # 9. The one-time import of the knowledge CLI's key: the old host read as the apex, the old file byte-identical.
    xk = ROOT / "x-import"
    (xk / "knowledge-kb").mkdir(parents=True)
    old = xk / "knowledge-kb" / "config.json"
    old.write_text(json.dumps({"api": {"base_url": "https://knowledge.hi2vi.com", "token": FULL},
                               "auth": {"session_token": "s", "email": "me@example.com"}}, indent=2) + "\n")
    os.chmod(old, 0o600)
    old_bytes, old_stat = old.read_bytes(), os.stat(old)
    rc1, s1, k1, out1, err1 = cfg(xk)
    rc2, s2, k2, out2, err2 = cfg(xk)
    entry = keys_of(xk).get("https://sikstack.com") or {}
    check(rc1 == 0 and s1 == ("https://sikstack.com", "default") and k1[1].startswith("the knowledge CLI's config")
          and err1.count("note:") == 1 and "imported" in err1 and "note:" not in err2 and rc2 == 0
          and entry.get("key") == FULL and entry.get("email") == "me@example.com" and old.read_bytes() == old_bytes
          and os.stat(old).st_mtime_ns == old_stat.st_mtime_ns and no_key_shown(out1, err1, out2, err2),
          "the first library command imports the knowledge CLI's key once (its old host read as the apex) with one "
          "line, the old file unchanged; a second run says nothing about it", f"{rc1} {s1} {k1} {err1!r} {err2!r}")
    rc, out, err = run(["library", "logout"], xk)
    rc2, s2, k2, out2, err2 = cfg(xk)
    check(rc == 0 and rc2 == 1 and "note:" not in err2 and k2 == (None, None) and old.read_bytes() == old_bytes,
          "after logout the old file's key is never imported again", f"rc={rc}/{rc2} {out2!r} {err2!r}")
    xk3 = ROOT / "x-import-after-login"  # signed in by login, never imported: logout settles the import too
    (xk3 / "knowledge-kb").mkdir(parents=True)
    (xk3 / "knowledge-kb" / "config.json").write_text(json.dumps({"api": {"token": FULL}}))
    (xk3 / "sikstack").mkdir(mode=0o700)
    (xk3 / "sikstack" / "library-keys.json").write_text(json.dumps({"https://sikstack.com": {"key": OTHER}}))
    os.chmod(xk3 / "sikstack" / "library-keys.json", 0o600)
    rc, out, err = run(["library", "logout"], xk3)
    rc2, s2, k2, out2, err2 = cfg(xk3)
    check(rc == 0 and rc2 == 1 and "note:" not in err2 and not keys_of(xk3),
          "a key forgotten by logout never comes back from the knowledge CLI's file", f"rc={rc}/{rc2} {err2!r}")
    xk2 = ROOT / "x-import-other"
    (xk2 / "knowledge-kb").mkdir(parents=True)
    (xk2 / "knowledge-kb" / "config.json").write_text(json.dumps({"api": {"base_url": "https://knowledge.hi2vi.com",
                                                                          "token": FULL}}))
    rc, s, k, out, err = cfg(xk2, SIKSTACK_SERVER=SERVER)
    check(rc == 1 and "note:" not in err and not keys_of(xk2), "the old key is imported only for the server it was for",
          f"rc={rc} {err!r}")

    # 11. Server safety: plain http:// to another host is refused; a redirect is never followed.
    rc, out, err = run(["library", "whoami"], x, SIKSTACK_SERVER="http://example.com")
    rc_b, _, err_b = run(["library", "login", "--no-browser", "--wait", "1", "--data-dir", str(data)], x,
                         SIKSTACK_SERVER="http://example.com")
    check(rc == 1 and rc_b == 1 and "must be https://" in err and "must be https://" in err_b,
          "plain http:// to a non-local host is refused", f"{rc}/{rc_b} {err!r}")
    hits = stub.hits_elsewhere
    rc, out, err = run(["library", "whoami"], x, SIKSTACK_SERVER=SERVER, SIKSTACK_LIBRARY_KEY=MOVED)
    check(rc == 1 and "HTTP 307" in err and f"http://127.0.0.1:{stub.port2}" in err and stub.hits_elsewhere == hits
          and no_key_shown(out, err), "a redirect is never followed: the line names where it pointed",
          f"rc={rc} hits={stub.hits_elsewhere - hits} {err!r}")

    # 13. One Library key per server and org. An old `{<server>: entry}` file reads, unchanged, until the next save.
    def keyfile(xdg: Path, data: dict) -> Path:
        (xdg / "sikstack").mkdir(parents=True, mode=0o700, exist_ok=True)
        path = xdg / "sikstack" / "library-keys.json"
        path.write_text(json.dumps(data))
        os.chmod(path, 0o600)
        return path

    def used_key(n0: int):
        got = [r["key"] for r in stub.reads[n0:] if r["path"].startswith("/api/projects")]
        return got[-1] if got else None

    xo1 = ROOT / "x-old-shape"
    old_path = keyfile(xo1, {SERVER: {"key": FULL, "org_id": "org-a", "org_name": "Alpha", "email": "a@b.c",
                                      "saved_at": "2026-12-01T00:00:00+00:00"}})
    old_bytes = old_path.read_bytes()
    n0 = len(stub.reads)
    rc1, out1, err1 = run(["library", "projects"], xo1, SIKSTACK_SERVER=SERVER)
    rc2, out2, _ = run(["library", "config"], xo1, SIKSTACK_SERVER=SERVER)
    rc3, out3, _ = run(["library", "whoami"], xo1, SIKSTACK_SERVER=SERVER)
    check(rc1 == 0 and used_key(n0) == FULL and rc2 == 0 and rc3 == 0 and "org: Alpha (org-a)" in out3
          and "note:" not in err1 and old_path.read_bytes() == old_bytes,
          "an old single-entry library-keys.json reads unchanged: its key works, no note, and the file is not rewritten",
          f"rc={rc1}/{rc2}/{rc3} used={used_key(n0)} {err1!r} {out3!r}")
    rc, out, err = run(["library", "login", "--paste-key"], xo1, stdin=OTHER + "\n", SIKSTACK_SERVER=SERVER)
    data = keys_of(xo1).get(SERVER) or {}
    orgs = data.get("orgs") or {}
    check(rc == 0 and sorted(orgs) == ["", "org-a"] and orgs["org-a"].get("key") == FULL
          and orgs["org-a"].get("org_name") == "Alpha" and orgs[""].get("key") == OTHER and data.get("key") == OTHER
          and "stay" in out and no_key_shown(out, err),
          "the next save rewrites the file in the per-org shape: the old entry kept under its org, the new key beside it, "
          "the newest mirrored at the top for an older engine", f"rc={rc} {sorted(orgs)} {out!r}")

    # Two orgs saved: an explicit --org first, else this checkout's org, else the newest, named when more than one is
    # saved; a verb never writes to an org the user did not name.
    xt = ROOT / "x-two-orgs"
    keyfile(xt, {SERVER: {"key": OTHER, "org_id": "org-b", "org_name": "Beta", "saved_at": "2026-12-02T00:00:00+00:00",
                          "orgs": {"org-a": {"key": FULL, "org_id": "org-a", "org_name": "Alpha",
                                             "saved_at": "2026-12-01T00:00:00+00:00"},
                                   "org-b": {"key": OTHER, "org_id": "org-b", "org_name": "Beta",
                                             "saved_at": "2026-12-02T00:00:00+00:00"}}}})

    def linked_folder(name: str, org: str, server: str = SERVER) -> Path:
        folder = ROOT / name
        (folder / ".sikstack").mkdir(parents=True, exist_ok=True)
        (folder / ".sikstack" / "config.toml").write_text(
            f'[workflow]\nx = 1\n\n[cloud]\nschema = 1\nserver = "{server}"\norg_id = "{org}"\nproject_id = "p-1"\n')
        (folder / "sub").mkdir(exist_ok=True)
        return folder / "sub"

    rows = []
    for name, args, cwd, want, said in (
            ("newest", [], CWD, OTHER, "Beta (org-b)'s (the newest saved"),
            ("--org id", ["--org", "org-a"], CWD, FULL, "Alpha (org-a)'s (--org"),
            ("--org name", ["--org", "alpha"], CWD, FULL, "Alpha (org-a)'s (--org"),
            ("linked to A", [], linked_folder("linked-a", "org-a"), FULL, "Alpha (org-a)'s (this checkout's org"),
            ("--org B over linked A", ["--org", "org-b"], linked_folder("linked-a", "org-a"), OTHER, "Beta (org-b)'s (--org"),
            ("--org Beta by name over linked A", ["--org", "Beta"], linked_folder("linked-a", "org-a"), OTHER,
             "Beta (org-b)'s (--org"),
            ("--org A in linked A", ["--org", "Alpha"], linked_folder("linked-a", "org-a"), FULL, "Alpha (org-a)'s (--org"),
            ("linked to B", [], linked_folder("linked-b", "org-b"), OTHER, "Beta (org-b)'s (this checkout's org"),
            ("linked elsewhere", [], linked_folder("linked-x", "org-a", "https://elsewhere.example"), OTHER, "newest")):
        n0 = len(stub.reads)
        rc, out, err = run(["library", "projects", *args], xt, cwd=cwd, SIKSTACK_SERVER=SERVER)
        rows.append((name, rc == 0 and used_key(n0) == want and err.count("note:") == 1 and said in err
                     and "2 Library keys are saved" in err and no_key_shown(out, err), err))
    check(all(ok for _, ok, _ in rows),
          "with two orgs' keys saved, a verb uses --org's key (by id or name, over the linked checkout's org), else "
          "this checkout's org's, else the newest, and one note names the org and why",
          str([(n, e) for n, ok, e in rows if not ok]))
    n0 = len(stub.reads)
    rc, out, err = run(["library", "projects", "--org", "Nope"], xt, cwd=linked_folder("linked-a", "org-a"),
                       SIKSTACK_SERVER=SERVER)
    check(rc == 1 and used_key(n0) is None and "no Library key for the org Nope" in err,
          "in a checkout linked to a saved org, an --org matching no saved key is refused before any request (never "
          "the linked org's key in its place)", f"rc={rc} used={used_key(n0)} {err!r}")
    n0 = len(stub.reads)
    rc, out, err = run(["library", "projects"], xt, cwd=linked_folder("linked-c", "org-c"), SIKSTACK_SERVER=SERVER)
    rc2, out2, err2 = run(["library", "projects", "--org", "nope"], xt, SIKSTACK_SERVER=SERVER)
    check(rc == 0 and used_key(n0) == OTHER and "no Library key for this checkout's org (org-c)" in err
          and "sikstack library login" in err and rc2 == 1 and "no Library key for the org nope" in err2
          and "Alpha (org-a)" in err2 and "Beta (org-b)" in err2,
          "a linked org with no key saved here says so and names the org used; an --org matching none is refused, "
          "listing the saved orgs", f"rc={rc}/{rc2} {err!r} {err2!r}")
    rc, out, err = run(["library", "whoami"], xt, cwd=linked_folder("linked-a", "org-a"), SIKSTACK_SERVER=SERVER)
    rc2, out2, err2 = run(["library", "config"], xt, SIKSTACK_SERVER=SERVER)
    saved = [l for l in out.splitlines() if l.startswith("saved: ")]
    saved2 = [l for l in out2.splitlines() if l.startswith("saved: ")]
    check(rc == 0 and "org: Alpha (org-a)" in out and len(saved) == 2 and "(used: this checkout's org)" in saved[1]
          and rc2 == 0 and len(saved2) == 2 and "(used: the newest saved)" in saved2[0] and "note:" not in err
          and no_key_shown(out, err, out2, err2),
          "whoami and config list each saved org's key, marking the one used and why", f"{out!r} {out2!r}")
    rc, out, err = run(["library", "logout", "--org", "Beta"], xt, SIKSTACK_SERVER=SERVER)
    left = keys_of(xt).get(SERVER) or {}
    check(rc == 0 and sorted(left.get("orgs") or {}) == ["org-a"] and left.get("key") == FULL and "Beta" in out
          and "1 other org key(s) saved here stay" in out,
          "logout --org forgets only that org's key; the other stays (and is mirrored at the top)", f"{left} {out!r}")

    # A login for a second org keeps the first's key.
    stub.decide = "approved"
    xs2 = ROOT / "x-second-org"
    keyfile(xs2, {SERVER: {"key": OTHER, "org_id": "org-b", "org_name": "Beta", "saved_at": "2026-12-02T00:00:00+00:00"}})
    rc, out, err = run(["library", "login", "--no-browser", "--wait", "5", "--data-dir", str(ROOT / "d-second")], xs2,
                       SIKSTACK_SERVER=SERVER)
    orgs = (keys_of(xs2).get(SERVER) or {}).get("orgs") or {}
    check(rc == 0 and sorted(orgs) == ["org-1", "org-b"] and orgs["org-b"]["key"] == OTHER and orgs["org-1"]["key"] == FULL
          and "1 other org key(s) saved here stay" in out,
          "login for a second org adds its key beside the first's", f"rc={rc} {sorted(orgs)} {out!r} {err!r}")

    # A refused key in a linked checkout names the two ways on; a member's 403 on public names the owner rule.
    xr2 = ROOT / "x-refused-linked"
    keyfile(xr2, {SERVER: {"key": "vk_gone" + "e" * 36, "org_id": "org-a", "org_name": "Alpha"}})
    rc, out, err = run(["library", "projects"], xr2, cwd=linked_folder("linked-a", "org-a"), SIKSTACK_SERVER=SERVER)
    rc2, out2, err2 = run(["library", "projects"], xr2, SIKSTACK_SERVER=SERVER)
    check(rc == 1 and "HTTP 401" in err and "revoked or its account was removed from the org" in err
          and "sikstack library login" in err and "`sikstack link`" in err and "`sikstack unlink --from-disk`" in err
          and rc2 == 1 and "HTTP 401" in err2 and "unlink --from-disk" not in err2 and "vk_gone" not in err + err2,
          "a refused Library key reads as revoked or removed from the org; in a linked checkout it also names link and "
          "unlink --from-disk", f"{err!r} {err2!r}")
    # The same refused key saved for Alpha, in a checkout linked to Beta (no Beta key saved): it names Alpha, and
    # makes no claim about this checkout's workspace key (a Beta project's key did not go with an Alpha key).
    rc, out, err = run(["library", "projects"], xr2, cwd=linked_folder("linked-b", "org-b"), SIKSTACK_SERVER=SERVER)
    check(rc == 1 and "Alpha (org-a)'s" in err and "HTTP 401" in err and "sikstack library login" in err
          and "workspace key" not in err and "`sikstack link`" not in err,
          "a refused saved key of another org than the linked checkout's names its own org and makes no workspace-key "
          "claim", f"{err!r}")
    # A key from the environment: its refusal names that variable and the key's tail, never a saved entry's org, and
    # makes no workspace-key claim; signing in again would not change it (the variable wins over a saved key).
    env_dead = "vk_envgone" + "q" * 30 + "zq9w"
    env_rows = []
    for var in ("SIKSTACK_LIBRARY_KEY", "KB_API_TOKEN"):
        for name, cwd in (("linked to A", linked_folder("linked-a", "org-a")), ("unlinked", CWD)):
            rc, out, err = run(["library", "projects"], xt, cwd=cwd, SIKSTACK_SERVER=SERVER, **{var: env_dead})
            line = [ln for ln in err.splitlines() if "does not work" in ln]
            env_rows.append((f"{var} {name}", rc == 1 and len(line) == 1 and f"from {var}" in line[0]
                             and "vk_…zq9w" in line[0] and "HTTP 401" in line[0] and "Alpha" not in err
                             and "Beta" not in err and "org-a" not in err and "org-b" not in err
                             and "workspace key" not in err and "`sikstack link`" not in err
                             and f"unset {var}" in line[0] and env_dead not in out + err, err))
    check(all(ok for _, ok, _ in env_rows),
          "a refused key from SIKSTACK_LIBRARY_KEY or KB_API_TOKEN names that variable and the key's tail, names no "
          "saved org, makes no workspace-key claim, and says to unset or replace it",
          str([(n, e) for n, ok, e in env_rows if not ok]))
    xe = ROOT / "x-env-org"
    keyfile(xe, {SERVER: {"key": OTHER, "org_id": "org-b", "org_name": "Beta", "saved_at": "2026-12-02T00:00:00+00:00",
                          "orgs": {"org-a": {"key": FULL, "org_id": "org-a", "org_name": "Alpha",
                                             "saved_at": "2026-12-01T00:00:00+00:00"},
                                   "org-b": {"key": OTHER, "org_id": "org-b", "org_name": "Beta",
                                             "saved_at": "2026-12-02T00:00:00+00:00"}}}})
    n0 = len(stub.reads)
    rc, out, err = run(["library", "projects", "--org", "Beta"], xe, cwd=linked_folder("linked-a", "org-a"),
                       SIKSTACK_SERVER=SERVER, SIKSTACK_LIBRARY_KEY=FULL)
    n1 = len(stub.reads)
    rc2, out2, err2 = run(["library", "projects", "--org", "Beta"], xe, SIKSTACK_SERVER=SERVER,
                          SIKSTACK_LIBRARY_KEY=OTHER)
    check(rc == 1 and n1 == n0 and "SIKSTACK_LIBRARY_KEY" in err and "--org Beta" in err
          and rc2 == 0 and used_key(n1) == OTHER and no_key_shown(out, err, out2, err2),
          "--org beside an environment key that is not that org's saved key is refused before any request; the "
          "environment key that is the org's saved key is used", f"rc={rc}/{rc2} reads={n1 - n0} {err!r} {err2!r}")
    rc, out, err = run(["library", "share", "p/2026-12-03-a.md", "public"], xt, SIKSTACK_SERVER=SERVER,
                       SIKSTACK_LIBRARY_KEY=OTHER)
    rc2, out2, err2 = run(["library", "share", "p/2026-12-03-a.md", "link"], xt, SIKSTACK_SERVER=SERVER,
                          SIKSTACK_LIBRARY_KEY=OTHER)
    check(rc == 1 and "HTTP 403: only an owner of this org can make an item public" in err and "owner's act" in err
          and "sikstack library login" not in err and "does not work" not in err and rc2 == 0 and no_key_shown(out, err),
          "a member's 403 on share public names the owner rule, never a sign-in; link still works", f"{err!r} {out2!r}")

    # 12. guide: the contract on the new names.
    rc, out, err = run(["library", "guide"], ROOT / "x-guide")
    old_forms = re.findall(r"(?<![\w-])knowledge (?:init|login|signup|logout|whoami|config|guide|save|check|search|"
                           r"list|read|projects|usage|share)\b", out)
    check(rc == 0 and not old_forms and "--password" not in out and "knowledge-kb/config.json" in out
          and all(s in out for s in ("sikstack library login", "--paste-key", "sikstack library signup",
                                     "SIKSTACK_LIBRARY_KEY", "SIKSTACK_SERVER", "sikstack/library-keys.json")),
          "guide prints the contract on sikstack library's forms, env names and key file, with no email and password "
          "sign-in", f"rc={rc} old forms={old_forms[:5]}")

    # 14. The friction offer: never on a verdict or a status exit (check's 1 and 2, whoami and config with no or a
    # dead key, a declined or expired code, a refused pasted key); a crash in a library verb, a real failure and a usage
    # error keep it. Each run here unsets SIKSTACK_NO_OFFER, as a user's session runs the engine.
    offer = "/sikstack:feedback"
    xo = ROOT / "x-offer"
    note_md = ROOT / "offer-note.md"
    note_md.write_text("# A note\n\nbody\n")
    on = {"SIKSTACK_NO_OFFER": "", "SIKSTACK_SERVER": SERVER}
    rows = []

    def offered(name: str, want: bool, rc_want, args, xdg=xo, stdin: str = "", python=(), **extra) -> None:
        rc, out, err = run(args, xdg, stdin=stdin, python=python, **{**on, **extra})
        rows.append((name, (offer in err) == want and rc == rc_want, f"rc={rc} {err[-300:]!r}"))

    stub.check_answers[:] = [
        (409, {"detail": {"message": "document already exists at nowhere/a-note.md", "hint": "pass --overwrite"}}),
        (422, {"detail": [{"line": 3, "col": 5, "code": "raw-html", "message": "raw HTML is not allowed"}]})]
    chk = ["library", "check", str(note_md), "--tag", "a,b"]
    dead_key = "vk_gone" + "g" * 36
    offered("check 409 (exit 1)", False, 1, chk, SIKSTACK_LIBRARY_KEY=FULL)
    offered("check 422 (exit 1)", False, 1, chk, SIKSTACK_LIBRARY_KEY=FULL)
    offered("check with no check route (exit 2, no verdict)", False, 2, chk, SIKSTACK_LIBRARY_KEY=FULL)
    offered("check with no key (exit 2)", False, 2, chk)
    offered("check with a dead key (exit 2)", False, 2, chk, SIKSTACK_LIBRARY_KEY=dead_key)
    offered("check's local tag rule (exit 1)", False, 1, ["library", "check", str(note_md), "--tag", "A"],
            SIKSTACK_LIBRARY_KEY=FULL)
    offered("whoami with no key", False, 1, ["library", "whoami"])
    offered("whoami with a dead key", False, 1, ["library", "whoami"], SIKSTACK_LIBRARY_KEY=dead_key)
    offered("whoami with a workspace key (403)", False, 1, ["library", "whoami"], SIKSTACK_LIBRARY_KEY=WORKSPACE)
    offered("config with no key", False, 1, ["library", "config"])
    offered("login --paste-key with a refused key", False, 1, ["library", "login", "--paste-key"], stdin=dead_key + "\n")
    data_o = ROOT / "offer-data"
    data_o.mkdir()
    for state in ("denied", "expired"):
        stub.decide = state
        offered(f"login with a {state} code", False, 1,
                ["library", "login", "--no-browser", "--wait", "5", "--data-dir", str(data_o)], ROOT / f"x-offer-{state}")
    stub.decide = "pending"
    with socket.socket() as s:  # a loopback port nothing listens on
        s.bind(("127.0.0.1", 0))
        gone = f"http://127.0.0.1:{s.getsockname()[1]}"
    offered("whoami against a server that is not there (a real failure)", True, 1, ["library", "whoami"],
            SIKSTACK_SERVER=gone, SIKSTACK_LIBRARY_KEY=FULL)
    offered("whoami past a redirect (a real refusal)", True, 1, ["library", "whoami"], SIKSTACK_LIBRARY_KEY=MOVED)
    offered("a usage error in a library verb", True, 2, ["library", "check"])
    offered("a usage error in library itself", True, 2, ["library", "nope"])
    offered("a usage error elsewhere (setup)", True, 2, ["setup", "--nope"])
    crash = ("-c", "import runpy, sys; sys.path.insert(0, sys.argv[1]); import wf_library, wf_library_verbs; "
                   "wf_library.cmd_config = lambda a: 1 / 0; wf_library_verbs.document_body = lambda f: 1 / 0; "
                   "sys.argv = sys.argv[2:]; runpy.run_path(sys.argv[0], run_name='__main__')",
             str(PLUGIN / "scripts"))
    offered("a crash in config", True, 1, ["library", "config"], python=crash)
    offered("a crash in check", True, 1, chk, python=crash, SIKSTACK_LIBRARY_KEY=FULL)
    check(all(ok for _, ok, _ in rows),
          "the friction offer stays off library's verdicts and status exits (check 1/2, whoami/config with no or a dead "
          "key, a declined or expired code, a refused pasted key) and stays on a crash, a real failure and a usage error",
          "; ".join(f"{name}: {why}" for name, ok, why in rows if not ok))

    # 13. The release: 0.18.0 (plugin.json at it or later) with Migration notes the update parser reads.
    version = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())["version"]
    store = (PLUGIN / "scripts" / "wf_store.py").read_text()
    note_re = next(ast.literal_eval(n.value.args[0]) for n in ast.parse(store).body if isinstance(n, ast.Assign)
                   and getattr(n.targets[0], "id", "") == "ENGINE_NOTE_RE")
    log = (PLUGIN / "CHANGELOG.md").read_text()
    section = log.split("## 0.18.0", 1)[1].split("\n## ", 1)[0] if "## 0.18.0" in log else ""
    notes = [ln for ln in section.splitlines() if re.match(note_re, ln)]
    body = section[section.find("Migration notes"):]
    at_least = tuple(int(x) for x in version.split(".")) >= (0, 18, 0)  # a later release keeps 0.18.0's entry
    check(at_least and notes and all(s in body for s in ("sikstack library login", "knowledge init",
                                                                    "SIKSTACK_LIBRARY_KEY", "SIKSTACK_SERVER",
                                                                    "knowledge-kb")),
          "plugin.json is 0.18.0 or later and the 0.18.0 CHANGELOG entry's Migration notes name the login, the env names and the import",
          f"version={version} notes={len(notes)}")
    # The eight Library verbs: their own file, run from here so smoke.sh keeps one line for library.
    verbs = subprocess.run([sys.executable, str(PLUGIN / "tests" / "library_verbs_test.py"), str(PLUGIN)],
                           capture_output=True, text=True, timeout=600)
    print(verbs.stdout + verbs.stderr, end="")
    check(verbs.returncode == 0, "the Library verbs (tests/library_verbs_test.py, its lines above)",
          f"exit {verbs.returncode}")
except Exception as exc:  # noqa: BLE001 - a check that crashed is a failed check
    check(False, "the library tests ran to the end", f"{exc.__class__.__name__}: {exc}")
finally:
    stub.stop()
    shutil.rmtree(ROOT, ignore_errors=True)

print(f"library tests: {'all passed' if not FAILS else f'{len(FAILS)} failed'}")
sys.exit(1 if FAILS else 0)
