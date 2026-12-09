#!/usr/bin/env python3
"""`sikstack library`'s nine Library verbs (save, check, render, search, list, read, share, projects, usage), against a stub of
the Library API in this process: the knowledge CLI's tests (cli/tests/test_knowledge.py, test_native.py) ported onto
the engine. Each check prints PASS or FAIL; the exit is 1 when any failed. Run by tests/library_test.py (so smoke.sh's
one line covers it), or alone:

    python3 plugins/sikstack/tests/library_verbs_test.py [<plugin folder>]

Every run is a scratch folder: its own XDG_CONFIG_HOME, plugin data folder and working folders; no request leaves
loopback."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
KEY = "vk_verb" + "k" * 36
ENVKEY = "master-token-not-mine-" + "m" * 20
FAILS = []
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
DOC = {"id": 42, "rel_path": "myrepo/2026-07-17-a-note.md", "title": "A note", "date": "2026-07-17",
       "project": "myrepo", "tags": ["python", "testing"], "markdown": "# A note\n\nbody\n"}
NATIVE = {**DOC, "id": 43, "rel_path": "demo-book/2026-12-03-a.md", "title": "A", "format": "native",
          "markdown": "Links to the next chapter.\nProse links\nSee the next chapter.\npart 1\n",
          "source": "---\ntitle: A\nformat: native\nsyntax: 1\n---\n## Prose {#prose}\n\nSee [the next chapter]"
                    "(chapter:demo-book/b#part-1).\n"}
USAGE = {"window": {"days": 7}, "totals": {"documents_created": 3, "documents_deleted": 1, "searches": 5, "total": 9},
         "daily_counts": [0] * 7, "projects": [{"project": "myrepo", "total": 9}]}


def check(ok: bool, what: str, why: str = "") -> None:
    print(("PASS: " if ok else "FAIL: ") + what + ("" if ok else f" -- {why}"))
    if not ok:
        FAILS.append(what)


# ---------------------------------------------------------------------------
# The stub: the Library routes the verbs call. `calls` records every request; `queue[(method, path)]` holds answers to
# give before the defaults: (status, payload[, headers]) or "drop" (read the request whole, then close without an
# answer: a lost reply).

class Stub:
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


# ---------------------------------------------------------------------------
# Running the engine.

ROOT = Path(tempfile.mkdtemp(prefix="sikstack-library-verbs-"))
XDG = ROOT / "xdg"
REPO = ROOT / "myrepo"
(REPO / "src").mkdir(parents=True)
(REPO / ".git").mkdir()  # a git working tree called myrepo (the cwd is inside a subfolder of it)
NOWHERE = ROOT / "nowhere"
NOWHERE.mkdir()


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def env_for(**extra) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("SIKSTACK_SERVER", "SIKSTACK_LIBRARY_KEY", "KB_API_TOKEN", "KB_API_BASE_URL", "CLAUDE_PLUGIN_DATA",
                        "SIKSTACK_ROOT", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy")}
    env.update({"XDG_CONFIG_HOME": str(XDG), "CLAUDE_CONFIG_DIR": str(ROOT / "claude-config"), "SIKSTACK_NO_OFFER": "1",
                "PYTHONDONTWRITEBYTECODE": "1", "SIKSTACK_SERVER": SERVER})
    env.update({k: v for k, v in extra.items() if v is not None})
    return {k: v for k, v in env.items() if v != ""}


OUTPUTS = []


def run(*args, cwd: Path = REPO / "src", stdin: str = "", **extra):
    p = subprocess.run([sys.executable, str(ENG), "library", *args], cwd=str(cwd), env=env_for(**extra), input=stdin,
                       capture_output=True, text=True, timeout=60)
    OUTPUTS.append(p.stdout + p.stderr)
    return p.returncode, p.stdout, p.stderr


def note_file(name: str, text: str) -> str:
    path = ROOT / name
    path.write_text(text)
    return str(path)


stub = Stub()
stub.start()
SERVER = f"http://127.0.0.1:{stub.port}"
(XDG / "sikstack").mkdir(parents=True, mode=0o700)
(XDG / "sikstack" / "library-keys.json").write_text(json.dumps({SERVER: {"key": KEY, "saved_at": "2026-12-02T00:00:00"}}))
os.chmod(XDG / "sikstack" / "library-keys.json", 0o600)
NOTE = note_file("note.md", "# A note\n\nbody\n")
CHAPTER = """---
title: "Why caches work"
date: 2026-10-01
format: native
syntax: 1
lang: ko
translated_from:
  lang: en
  version: 2
subject: "Systems"
summary: "A short lede"
tags:
  - caching
  - basics
source:
  project: demo
  repo: demo
---
## Background

Text. ![fig](asset:arch)
"""

try:
    # 1. Every verb is present, with the knowledge CLI's help on the new names.
    helps = {}
    for v in ("save", "check", "render", "search", "list", "read", "share", "projects", "usage"):
        rc, out, err = run(v, "--help", cwd=NOWHERE)
        helps[v] = (rc, out)
    old = {v: re.findall(r"(?<![\w-])knowledge (?:init|login|save|check|search|list|read|projects|usage|share)\b", o)
           for v, (_, o) in helps.items()}
    check(all(rc == 0 for rc, _ in helps.values()) and not any(old.values())
          and "as `sikstack library list` prints it" in " ".join(helps["share"][1].split())
          and "the rel_path that `sikstack library list` prints" in " ".join(helps["read"][1].split())
          and all("--server" in o and "--base-url" not in o for _, o in helps.values()),
          "the nine verbs' --help exit 0 in a folder with no workspace, name sikstack library and never knowledge "
          "<verb>, and take --server", str({v: (h[0], old[v]) for v, h in helps.items()}))

    # 2. save: the repo's name, a frontmatter-free body, the key as the Bearer, the engine's User-Agent.
    stub.reset()
    fm = note_file("fm.md", '---\ntitle: "stale"\ntags:\n  - old\n---\n\n# A note\n\nbody\n')
    rc, out, err = run("save", fm, "--tag", "python,testing")
    c = (stub.calls or [{}])[0]
    body = c.get("body") or {}
    check(rc == 0 and c.get("path") == "/api/documents" and body.get("project") == "myrepo"
          and body.get("source_repo") == "myrepo" and body.get("markdown", "").startswith("# A note")
          and "stale" not in body.get("markdown", "") and body.get("title") == "A note"
          and body.get("tags") == ["python", "testing"] and c.get("auth") == f"Bearer {KEY}"
          and c.get("ua", "").startswith("sikstack/") and "stripped the YAML frontmatter" in err
          and set(body) == {"title", "markdown", "project", "tags", "source_repo", "overwrite", "commit"},
          "save files under the repo's name with the header stripped (a note), the H1 title, comma-split tags and the "
          "CLI's exact body keys", f"rc={rc} body={body} err={err!r}")
    check("saved: A note" in out and "  url:  http://site.test/x/" in out and "  read: sikstack library read 42" in out
          and "change it: sikstack library share myrepo/2026-07-17-a-note.md members|link|public" in out,
          "save prints the title, id, path, url, share hint and read hint on the new names", repr(out))
    stub.reset()
    rc, out, err = run("save", NOTE, "--tag", "a", "--tag", "b", cwd=NOWHERE)
    check(rc == 0 and (stub.calls[0]["body"] or {}).get("project") == "default",
          "outside a git repo save files under the default project", f"rc={rc} {stub.calls[:1]}")

    # 2b. The knowledge CLI's `init --project` (api.project), imported with its key, is the default project outside a
    # repo (its default_project: the repo's name, else api.project, else default); inside a repo the repo still wins.
    kx = ROOT / "xdg-import"
    sys.path.insert(0, str(PLUGIN / "scripts"))
    import wf_library  # the old config's path, as the engine names it
    saved_xdg = os.environ.get("XDG_CONFIG_HOME")
    os.environ["XDG_CONFIG_HOME"] = str(kx)
    old_cfg = wf_library.knowledge_file()
    if saved_xdg is None:
        os.environ.pop("XDG_CONFIG_HOME")
    else:
        os.environ["XDG_CONFIG_HOME"] = saved_xdg
    old_cfg.parent.mkdir(parents=True)
    old_cfg.write_text(json.dumps({"api": {"base_url": SERVER, "token": KEY, "project": "notes"}}))
    seen = {}
    for name, args, cwd in (("first save", ("save", NOTE, "--tag", "a,b"), NOWHERE),
                            ("second save", ("save", NOTE, "--tag", "a,b"), NOWHERE),
                            ("check", ("check", NOTE, "--tag", "a,b"), NOWHERE),
                            ("share book", ("share", "guide", "members"), NOWHERE),
                            ("in a repo", ("save", NOTE, "--tag", "a,b"), REPO / "src"),
                            ("--project", ("save", NOTE, "--tag", "a,b", "--project", "other"), NOWHERE)):
        stub.reset()
        rc, out, err = run(*args, cwd=cwd, XDG_CONFIG_HOME=str(kx))
        seen[name] = (rc, ((stub.calls or [{}])[0].get("body") or {}).get("project"), err)
    want = {"first save": "notes", "second save": "notes", "check": "notes", "share book": "notes",
            "in a repo": "myrepo", "--project": "other"}
    check(all(seen[n][0] == 0 and seen[n][1] == p for n, p in want.items())
          and "notes" in seen["first save"][2] and seen["first save"][2].count("note:") == 1
          and "note:" not in seen["second save"][2],
          "an imported api.project is the default project outside a repo (named in the import's one note); the repo's "
          "name still wins inside one, and --project wins over both",
          str({n: (v[0], v[1], v[2][:160]) for n, v in seen.items()}))

    # 2c. SIKSTACK_LIBRARY_KEY over the key saved for the server: the request rides it, with one note naming the saved
    # key's shape.
    stub.reset()
    rc, out, err = run("save", NOTE, "--tag", "a,b", SIKSTACK_LIBRARY_KEY=ENVKEY)
    check(rc == 0 and stub.calls[0]["auth"] == f"Bearer {ENVKEY}" and err.count("note:") == 1
          and "SIKSTACK_LIBRARY_KEY" in err and "vk_…" + KEY[-4:] in err,
          "SIKSTACK_LIBRARY_KEY over a different saved key is the Bearer, with one note naming the saved key's shape",
          f"rc={rc} {err!r}")

    # 3. The rules the server would 422 about never reach it.
    for tags, expected in ((["only-one"], "2-5 tags"), (["a", "b", "c", "d", "e", "f"], "2-5 tags"),
                           (["python", "Auth"], "invalid tag 'Auth'"), (["python", "web api"], "invalid tag 'web api'")):
        stub.reset()
        rc, out, err = run("save", NOTE, *[a for t in tags for a in ("--tag", t)])
        check(rc == 1 and expected in err and not stub.calls, f"bad tags {tags} are refused before sending",
              f"rc={rc} {err!r} calls={len(stub.calls)}")
    stub.reset()
    spaced = ROOT / "my repo"
    (spaced / ".git").mkdir(parents=True)
    rc, out, err = run("save", NOTE, "--tag", "a", "--tag", "b", cwd=spaced)
    check(rc == 1 and "this repo's directory name ('my repo')" in err and "--project my-repo" in err and not stub.calls,
          "an unusable repo name is a sentence naming its source, never a 422", repr(err))
    rc1, _, err1 = run("save", NOTE, "--tag", "a,b", "--project", "p" * 201)
    sent1 = len(stub.calls)
    rc2, _, _ = run("save", NOTE, "--tag", "a,b", "--project", "p" * 200)
    check(rc1 == 1 and "project name must be 1 to 200 characters" in err1 and sent1 == 0 and rc2 == 0
          and stub.calls[0]["body"]["project"] == "p" * 200, "a project name past 200 characters never reaches the server",
          f"{rc1} {rc2} {err1!r}")

    # 4. The 409 conflict: the path and the fix, never the JSON.
    stub.reset()
    stub.queue[("POST", "/api/documents")] = [(409, {"detail": {"message": f"document already exists at {DOC['rel_path']}",
                                                                 "rel_path": DOC["rel_path"], "id": 42,
                                                                 "existing_title": "A note"}})]
    rc, out, err = run("save", NOTE, "--tag", "a,b")
    rc2, _, _ = run("save", NOTE, "--tag", "a,b", "--overwrite")
    check(rc == 1 and DOC["rel_path"] in err and "--overwrite" in err and "{" not in err and rc2 == 0
          and stub.calls[1]["body"]["overwrite"] is True, "a 409 names the path and --overwrite, never a JSON blob",
          f"{rc} {rc2} {err!r}")

    # 5. read: digits by id, anything else by path; --source; a 404 is a sentence.
    stub.reset()
    rc1, out1, _ = run("read", "42")
    rc2, _, _ = run("read", "a/b.md")
    rc3, out3, err3 = run("read", "42", "--source")
    check(rc1 == rc2 == 0 and stub.paths()[:2] == [("GET", "/api/documents/42"), ("GET", "/api/documents/by-path/a/b.md")]
          and out1 == DOC["markdown"] and rc3 == 1 and "no source" in err3,
          "read routes digits to the id route and a path by-path, prints a markdown document's body verbatim, and "
          "--source on it is refused", f"{stub.paths()} {out1!r} {rc3} {err3!r}")
    rc4, out4, _ = run("read", str(NATIVE["id"]))
    rc5, out5, _ = run("read", str(NATIVE["id"]), "--source")
    check(rc4 == rc5 == 0 and out4 == NATIVE["source"] and out4 == out5 and out4.startswith("---\n")
          and "{#prose}" in out4 and "chapter:demo-book/b#part-1" in out4,
          "read of a native document prints its stored source by default, byte for byte as --source (kept as an alias)",
          f"{out4!r} {out5!r}")
    rc, rhelp, _ = run("read", "--help", cwd=NOWHERE)
    rhelp = " ".join(rhelp.split())
    check(rc == 0 and "A native document (a book chapter included) prints its stored source" in rhelp
          and "A markdown document prints the body" in rhelp, "read's help says what it prints for native and markdown",
          rhelp[:200])
    stub.absent = True
    rc, out, err = run("read", "myrepo/x.md")
    check(rc == 1 and "no document at myrepo/x.md" in err and "`sikstack library list` shows the ids" in err,
          "read of a missing document says how to find one", repr(err))
    stub.absent = False

    # 6. KB_API_TOKEN wins on the wire; the key saved here is never printed. Its note (the new name) is config's and
    # whoami's, which show the key's source: three other verbs in a row print it at most once (none).
    stub.reset()
    rc, out, err = run("save", NOTE, "--tag", "a,b", KB_API_TOKEN=ENVKEY)
    check(rc == 0 and stub.calls[0]["auth"] == f"Bearer {ENVKEY}" and KEY not in out + err,
          "KB_API_TOKEN is the Bearer when SIKSTACK_LIBRARY_KEY is absent, and the key it displaces is never printed",
          f"{stub.calls[0]['auth'][:12]} {err!r}")
    errs = [err] + [run(*verb, KB_API_TOKEN=ENVKEY)[2] for verb in (("list",), ("search", "a note"))]
    notes = sum(e.count("note: KB_API_TOKEN") for e in errs)
    rc, out, cerr = run("config", KB_API_TOKEN=ENVKEY)
    check(notes <= 1 and cerr.count("note: KB_API_TOKEN") == 1 and "SIKSTACK_LIBRARY_KEY" in cerr
          and "(from KB_API_TOKEN)" in out and ENVKEY not in out + cerr,
          "KB_API_TOKEN's note prints at most once over three library commands (save, list, search), and config says "
          "it once beside the key's source", f"{notes} {errs!r} {cerr!r}")
    rc, out, err = run("save", NOTE, "--tag", "a,b")
    check(rc == 0 and "KB_API_TOKEN" not in err, "no note when no old env name is set", repr(err))

    # 6b. The default slug keeps a-z, 0-9 and -: save and check warn once when it drops words of the title, naming them
    # and --slug ("untitled" when nothing is left); an ASCII title, or a --slug, warns nothing.
    slugs = {}
    for verb in ("save", "check"):
        for title, extra in (("Mail and 알림톡", ()), ("알림톡", ()), ("A plain title", ()), ("Mail and 알림톡", ("--slug", "mail-and-alimtalk"))):
            stub.reset()
            rc, out, err = run(verb, NOTE, "--tag", "a,b", "--title", title, *extra)
            slugs[(verb, title, bool(extra))] = (rc, [line for line in err.splitlines() if "default slug" in line])
    ok_slugs = all(
        slugs[(v, "Mail and 알림톡", False)][0] == 0 and len(slugs[(v, "Mail and 알림톡", False)][1]) == 1
        and '"mail-and"' in slugs[(v, "Mail and 알림톡", False)][1][0] and '"알림톡"' in slugs[(v, "Mail and 알림톡", False)][1][0]
        and "--slug" in slugs[(v, "Mail and 알림톡", False)][1][0]
        and len(slugs[(v, "알림톡", False)][1]) == 1 and '"untitled"' in slugs[(v, "알림톡", False)][1][0]
        and slugs[(v, "A plain title", False)] == (0, []) and slugs[(v, "Mail and 알림톡", True)] == (0, [])
        for v in ("save", "check"))
    check(ok_slugs, "save and check warn once when the default slug drops words of the title (naming them and --slug, "
          "and untitled when nothing is left), and stay silent for an ASCII title or a --slug", repr(slugs))
    # The warning speaks only when the default slug is the one in use. `--new-version --rel-path` names the document
    # outright, and `--book` with `--chapter` finds a chapter by its key, so neither uses the title's slug: silent.
    # `--new-version` alone finds the document by the slug, and `--rel-path` alone is ignored: both still warn.
    named = {}
    for verb in ("save", "check"):
        for label, extra in (("rel-path", ("--new-version", "--rel-path", "sikstack/2026-12-03-untitled.md")),
                             ("chapter", ("--book", "demo-book", "--chapter", "a", "--book-kind", "subject")),
                             ("new-version only", ("--new-version",)),
                             ("rel-path only", ("--rel-path", "sikstack/2026-12-03-untitled.md"))):
            stub.reset()
            rc, out, err = run(verb, NOTE, "--tag", "a,b", "--title", "알림톡 안내", *extra)
            named[(verb, label)] = (rc, [line for line in err.splitlines()
                                         if "default slug" in line or "re-publish" in line])
    check(all(named[(v, k)] == (0, []) for v in ("save", "check") for k in ("rel-path", "chapter")),
          "save and check say nothing of the default slug when --new-version --rel-path or --book and --chapter name "
          "the target", repr({k: v for k, v in named.items() if k[1] in ("rel-path", "chapter")}))
    check(all(named[(v, k)][0] == 0 and len(named[(v, k)][1]) == 1 and '"untitled"' in named[(v, k)][1][0]
              for v in ("save", "check") for k in ("new-version only", "rel-path only")),
          "save and check still warn when --new-version alone (found by the slug) or --rel-path alone (ignored) is "
          "given", repr({k: v for k, v in named.items() if k[1] not in ("rel-path", "chapter")}))

    # 6c. save prints the book's and the chapter's reader URLs when the server's answer carries them, and passes them
    # through --json verbatim; absent or null, nothing extra.
    book_urls = {"book_url": "http://site.test/@org/demo/books/demo-book",
                 "chapter_url": "http://site.test/@org/demo/books/demo-book/a"}
    stub.reset()
    stub.queue[("POST", "/api/documents")] = [(201, {**DOC, "url": "http://site.test/documents/42", **book_urls}),
                                              (201, {**DOC, "url": "http://site.test/documents/42", **book_urls}),
                                              (201, {**DOC, "url": "http://site.test/documents/42"}),
                                              (201, {**DOC, "url": "http://site.test/documents/42", "book_url": None,
                                                     "chapter_url": None})]
    rc1, out1, _ = run("save", NOTE, "--tag", "a,b")
    rc2, out2, _ = run("save", NOTE, "--tag", "a,b", "--json")
    rc3, out3, _ = run("save", NOTE, "--tag", "a,b")
    rc4, out4, _ = run("save", NOTE, "--tag", "a,b")
    j2 = json.loads(out2) if rc2 == 0 else {}
    check(rc1 == rc2 == rc3 == rc4 == 0 and f"  book: {book_urls['book_url']}" in out1
          and f"  chapter: {book_urls['chapter_url']}" in out1 and j2.get("book_url") == book_urls["book_url"]
          and j2.get("chapter_url") == book_urls["chapter_url"] and out3 == out4
          and "book:" not in out3 and "chapter:" not in out3,
          "save prints book_url and chapter_url when the answer carries them (and --json passes them through), and "
          "nothing extra when they are absent or null", f"{out1!r} {out3!r} {out4!r}")

    # 7. A lost reply is read back, never re-sent; nothing-sent says so.
    lost = ["save", NOTE, "--tag", "a", "--tag", "b", "--date", "2026-07-17"]
    stub.reset()
    stub.queue[("POST", "/api/documents")] = ["drop"]
    rc, out, err = run(*lost)
    check(rc == 0 and stub.paths() == [("POST", "/api/documents"), ("GET", f"/api/documents/by-path/{DOC['rel_path']}")]
          and "saved: A note" in out and "url:" not in out and "not reachable" not in err and "cannot reach" not in err
          and "never answered" in err, "a lost reply is verified by one read-back and reported as saved, never re-sent",
          f"rc={rc} {stub.paths()} {out!r} {err!r}")
    stub.reset()
    stub.queue[("POST", "/api/documents")] = ["drop"]
    stub.absent = True
    rc, out, err = run(*lost)
    check(rc == 1 and f"no document at {DOC['rel_path']}" in err and "sikstack library list --project myrepo" in err
          and "not reachable" not in err and stub.paths().count(("POST", "/api/documents")) == 1,
          "a lost reply with nothing saved is an honest uncertain error with the list command", repr(err))
    stub.reset()
    stub.queue[("POST", "/api/documents")] = ["drop"]
    rc, out, err = run("save", note_file("other.md", "# A note\n\na different body\n"), "--tag", "a,b", "--date", "2026-07-17")
    check(rc == 1 and "not the one you just saved" in err and "--overwrite" in err,
          "a lost reply over a document that is not ours is not a success", repr(err))
    stub.reset()
    stub.queue[("POST", "/api/documents")] = ["drop"]
    stub.queue[("GET", f"/api/documents/by-path/{DOC['rel_path']}")] = ["drop"]
    rc, out, err = run(*lost)
    check(rc == 1 and "could not reach the server either" in err and "Do not re-run blind" in err,
          "a lost reply whose read-back is lost too says it is unknown", repr(err))
    stub.reset()
    stub.queue[("POST", "/api/documents")] = ["drop"]
    rc, out, err = run("save", NOTE, "--format", "native", "--title", "T", "--tag", "a,b")
    check(rc == 1 and "cannot be read back" in err and [p for p in stub.paths() if p[1] != "/api/documents/layout"] == [("POST", "/api/documents")],
          "a lost native publish is not read back and not re-sent", f"{stub.paths()} {err!r}")
    dead = f"http://127.0.0.1:{free_port()}"
    rc, out, err = run(*lost, SIKSTACK_SERVER=dead, SIKSTACK_LIBRARY_KEY=KEY)
    check(rc == 1 and "nothing was sent" in err and "may already be saved" not in err,
          "a connection never set up is reported as not sent", repr(err))

    # 8. A redirect is never followed; a move to another origin is named.
    other = f"http://127.0.0.1:{stub.port2}"
    for verb_args, route, status in ((["save", NOTE, "--tag", "a,b"], ("POST", "/api/documents"), 302),
                                     (["projects"], ("GET", "/api/projects"), 307),
                                     (["usage"], ("GET", "/api/usage"), 301)):
        stub.reset()
        stub.queue[route] = [(status, {}, {"Location": f"{other}{route[1]}"})]
        hits = stub.hits_elsewhere
        rc, out, err = run(*verb_args)
        check(rc == 1 and f"HTTP {status}" in err and other in err and "never followed" in err and stub.hits_elsewhere == hits
              and len(stub.calls) == 1, f"{verb_args[0]}: a 3xx is never followed and the new origin is named", repr(err))

    # 9. search, list, projects: the CLI's lines; --json the payload as is.
    stub.reset()
    rc, out, _ = run("search", "note", "--project", "myrepo", "--tag", "python", "--limit", "3")
    q = stub.calls[0]["query"]
    check(rc == 0 and q == {"q": ["note"], "project": ["myrepo"], "tag": ["python"], "limit": ["3"]}
          and out == ("1 result(s) for 'note' (hybrid):\n   42  2026-07-17  myrepo/2026-07-17-a-note.md  A note\n"
                      "       a note body\n"), "search sends its filters and prints the CLI's lines", f"{q} {out!r}")
    stub.reset()
    rc, out, _ = run("list", "--project", "myrepo", "--limit", "1", "--offset", "0")
    check(rc == 0 and stub.calls[0]["query"] == {"project": ["myrepo"], "limit": ["1"], "offset": ["0"]}
          and out == "   42  2026-07-17  myrepo/2026-07-17-a-note.md  A note\n\n1 of 3 — pass --offset 1 for more\n",
          "list sends its filters and prints the CLI's lines with the next page", f"{stub.calls[0]['query']} {out!r}")
    rc, out, _ = run("projects")
    check(rc == 0 and out == "myrepo     2 document(s)  latest 2026-07-17\n", "projects prints the CLI's line", repr(out))
    stub.queue[("GET", "/api/projects")] = [(200, {"projects": []})]
    rc, out, _ = run("projects")
    check(rc == 0 and "projects appear here once you save one" in out, "an empty projects list says why", repr(out))
    stub.queue[("GET", "/api/search")] = [(200, {"total": 0, "results": []})]
    rc, out, _ = run("search", "zzz")
    check(rc == 0 and out == "no results for 'zzz'\n", "an empty search says so", repr(out))
    js = {}
    for v in (["search", "note"], ["list"], ["read", "42"], ["projects"], ["usage", "--days", "7"],
              ["share", "myrepo/2026-07-17-a-note.md", "link"]):
        rc, out, _ = run(*v, "--json")
        try:
            js[v[0]] = (rc, json.loads(out))
        except ValueError:
            js[v[0]] = (rc, None)
    check(all(rc == 0 for rc, _ in js.values()) and js["list"][1] == {"total": 3, "items": [DOC]}
          and js["usage"][1] == {**USAGE, "window": {"days": 7}} and js["projects"][1]["projects"][0]["count"] == 2
          and js["read"][1]["markdown"] == DOC["markdown"] and js["share"][1]["share"]["state"] == "link",
          "--json prints each verb's payload as it came", str({k: v[0] for k, v in js.items()}))

    # 10. usage: GET /api/usage?days= with the key and no session; a refused key and a bad window.
    stub.reset()
    rc, out, err = run("usage", "--days", "7")
    c = stub.calls[0]
    check(rc == 0 and (c["method"], c["path"], c["query"], c["auth"]) == ("GET", "/api/usage", {"days": ["7"]}, f"Bearer {KEY}")
          and out == ("usage, last 7 day(s):\n  documents saved:   3\n  documents deleted: 1\n  searches:          5\n"
                      "  total events:      9\n"), "usage calls GET /api/usage?days= with the key and prints the four "
          "totals lines", f"{c} {out!r}")
    rc, out, err = run("usage", SIKSTACK_LIBRARY_KEY="vk_gone" + "g" * 36)
    check(rc == 1 and "does not work" in err and "HTTP 401" in err and "sikstack library login" in err and "vk_gone" not in err,
          "usage with a refused key gets the refusal line naming login", repr(err))
    rc, out, err = run("usage", "--days", "0")
    check(rc == 1 and "HTTP 422" in err and "365" in err, "usage outside 1-365 shows the server's 422", repr(err))

    # 11. check: the verdict is the exit code, and nothing is written.
    stub.reset()
    rc0, out0, _ = run("check", NOTE, "--tag", "a,b")
    stub.queue[("POST", "/api/documents/check")] = [
        (422, {"detail": [{"line": 3, "col": 5, "code": "raw-html", "message": "raw HTML is not allowed"}]}),
        (409, {"detail": {"message": f"document already exists at {DOC['rel_path']}", "rel_path": DOC["rel_path"],
                          "hint": "pass --overwrite"}}),
        (404, {"detail": "not found"})]
    rc1, _, err1 = run("check", NOTE, "--tag", "a,b")
    rc2, _, err2 = run("check", NOTE, "--tag", "a,b")
    rc3, _, err3 = run("check", NOTE, "--tag", "a,b")
    rc4, _, err4 = run("check", NOTE, "--tag", "a,b", SIKSTACK_LIBRARY_KEY="vk_gone" + "g" * 36)
    rc5, _, err5 = run("check", NOTE, "--tag", "a,b", SIKSTACK_SERVER=dead, SIKSTACK_LIBRARY_KEY=KEY)
    rc6, _, err6 = run("check", NOTE, "--tag", "A")
    rc7, _, err7 = run("check", NOTE, "--tag", "a,b", XDG_CONFIG_HOME=str(ROOT / "no-key"))
    check(rc0 == 0 and out0.strip() == f"OK — would publish {DOC['rel_path']} (v2)"
          and rc1 == 1 and "would reject this publish (1 problem)" in err1 and "line 3:5: [raw-html]" in err1
          and rc2 == 1 and f"document already exists at {DOC['rel_path']}" in err2 and "pass --overwrite" in err2
          and rc3 == 2 and "predates check" in err3 and rc4 == 2 and "HTTP 401" in err4 and rc5 == 2
          and rc6 == 1 and "2-5 tags" in err6 and rc7 == 2 and "sikstack library login" in err7
          and ("POST", "/api/documents") not in stub.paths(),
          "check exits 0 ok, 1 refused (422 lines, 409, a local rule), 2 no verdict (no check route, a refused key, no "
          "server, no key), and never writes", f"{[rc0, rc1, rc2, rc3, rc4, rc5, rc6, rc7]} {err3!r} {err7!r}")
    stub.reset()
    run("check", NOTE, "--tag", "a,b")
    run("save", NOTE, "--tag", "a,b")
    check(len(stub.calls) == 2 and stub.calls[0]["body"] == stub.calls[1]["body"],
          "check sends exactly the body save sends", str(stub.calls))

    # 12. share: a document by rel_path, a book by slug in this repo's project or --project.
    stub.reset()
    rc, out, _ = run("share", "myrepo/2026-07-17-a-note.md", "link")
    c = stub.calls[0]
    rc2, out2, _ = run("share", "guide", "public")
    rc3, out3, _ = run("share", "guide", "members", "--project", "other")
    rc4, _, err4 = run("share", "myrepo/nope.md", "public")
    rc5, _, _ = run("save", NOTE, "--tag", "a,b", "--share", "everyone")
    check(rc == 0 and (c["method"], c["path"], c["auth"]) == ("POST", "/api/share", f"Bearer {KEY}")
          and c["body"] == {"state": "link", "document": "myrepo/2026-07-17-a-note.md"}
          and "document 2026-07-17-a-note (myrepo): link" in out and "  link: http://site.test/s/" in out
          and rc2 == 0 and stub.calls[1]["body"] == {"state": "public", "book": "guide", "project": "myrepo"}
          and rc3 == 0 and stub.calls[2]["body"]["project"] == "other" and "link:" not in out3
          and rc4 == 1 and "no document" in err4 and rc5 == 2,
          "share names a document by path and a book by slug (this repo's project by default), prints the link, and "
          "a missing document is a sentence", f"{[rc, rc2, rc3, rc4, rc5]} {stub.calls[:3]}")
    stub.reset()
    run("save", NOTE, "--tag", "a,b")
    run("save", NOTE, "--tag", "a,b", "--share", "members")
    check("share" not in stub.calls[0]["body"] and stub.calls[1]["body"].get("share") == "members",
          "save sends share only when asked", str([c["body"] for c in stub.calls]))

    # 13. Native chapters: the header read and stripped, a flag beating it, placement and base64 assets.
    stub.reset()
    ch = note_file("c.md", CHAPTER)
    rc, _, _ = run("save", ch, "--lang", "en")
    b = stub.calls[0]["body"] if stub.calls else {}
    check(rc == 0 and b.get("format") == "native" and b.get("markdown", "").startswith("## Background")
          and b.get("title") == "Why caches work" and b.get("tags") == ["caching", "basics"]
          and b.get("summary") == "A short lede" and b.get("subject") == "Systems"
          and b.get("translated_from") == {"lang": "en", "version": 2} and b.get("lang") == "en",
          "a native chapter's header is read then stripped, and a flag beats it", str(b))
    stub.reset()
    image = ROOT / "arch.png"
    image.write_bytes(PNG)
    rc, _, _ = run("save", note_file("c2.md", "## Intro\n\n![x](asset:arch)\n"), "--format", "native", "--title", "T",
                   "--tag", "a,b", "--book", "phases", "--book-kind", "codebase", "--book-title", "Demo", "--chapter", "p8",
                   "--position", "8", "--chapter-title", "P8: X", "--chapter-source", "phase=P8", "--asset",
                   f"arch={image}", "--new-version", "--translated-from", "en@3", "--lang", "ko")
    b = stub.calls[0]["body"] if stub.calls else {}
    asset = (b.get("assets") or [{}])[0]
    check(rc == 0 and b.get("book") == {"slug": "phases", "kind": "codebase", "title": "Demo"}
          and b.get("chapter") == {"key": "p8", "position": 8.0, "title": "P8: X", "source": {"phase": "P8"}}
          and b.get("translated_from") == {"lang": "en", "version": 3} and b.get("new_version") is True
          and asset.get("name") == "arch" and asset.get("media_type") == "image/png"
          and base64.b64decode(asset.get("content_base64", "")) == PNG,
          "placement, new_version and a base64 asset with its sniffed type are sent as the CLI sent them", str(b)[:300])
    plain = note_file("c3.md", "## Intro\n\ntext\n")
    for extra, message in ((["--book", "b"], "--book and --chapter go together"), (["--position", "2"], "need --book and --chapter"),
                           (["--translated-from", "english"], "LANG@VERSION"), (["--asset", "nope"], "NAME=PATH")):
        stub.reset()
        rc, _, err = run("save", plain, "--format", "native", "--title", "T", "--tag", "a,b", *extra)
        check(rc == 1 and message in err and not stub.calls, f"{extra[0]} misused never reaches the server", repr(err))
    for verb in ("save", "check"):
        stub.reset()
        rc, _, err = run(verb, note_file("p.html", "<!DOCTYPE html><html></html>"), "--format", "html", "--tag", "a,b")
        check(rc == 1 and 'format "html" is retired' in err and "--format native" in err and not stub.calls,
              f"{verb} --format html is retired before anything is sent", repr(err))
    stub.reset()
    rc, _, err = run("save", plain, "--format", "native", "--title", "T", "--tag", "a,b", "--asset",
                     f"a={note_file('a.png', '<html>not an image</html>')}")
    check(rc == 1 and "not a png, jpeg, webp or gif" in err and not stub.calls, "an asset that is not an image is refused",
          repr(err))
    stub.reset()
    stub.queue[("POST", "/api/documents")] = [(422, {"detail": [
        {"line": 4, "col": 1, "code": "ref-unknown-asset", "message": "no asset 'arch'"},
        {"line": 9, "col": 3, "code": "quiz-answer", "message": "bad answer", "block": "q1"},
        {"line": 0, "col": 0, "code": "asset-format", "message": "assets need native", "asset": "arch"}]})]
    rc, _, err = run("save", plain, "--format", "native", "--title", "T", "--tag", "a,b")
    check(rc == 1 and "3 problems" in err and "line 4: [ref-unknown-asset] no asset 'arch'" in err
          and "line 9:3: [quiz-answer] bad answer (in block q1)" in err and "document: [asset-format]" in err
          and "{" not in err, "a 422 list prints one line per violation", repr(err))
    stub.queue[("POST", "/api/documents")] = [(201, {"id": 7, "rel_path": "demo/x.md", "title": "T", "warnings": [
        {"line": 12, "code": "ref-unresolved", "message": "no chapter:x"}]})]
    rc, _, err = run("save", plain, "--format", "native", "--title", "T", "--tag", "a,b")
    check(rc == 0 and "note: warning: line 12: [ref-unresolved] no chapter:x" in err, "the 201's warnings are notes",
          repr(err))

    # 13b. The drawn layout: after the server's check passes, check posts the same body to the web app's
    # POST /api/documents/layout and prints one warning per drawing that still does not draw well, with its numbers;
    # exit 0, --strict 1. A missing route is one note and never fails. save asks before it posts. render needs node.
    def col(column, W, way="as-written", fits=None, crossings=0, **counts):
        floor = -(-W * 11 // 13)
        drawn = max(floor, min(column, W))
        return {"column": column, "W": W, "H": 132, "drawn": drawn, "floor": floor,
                "fits": drawn <= column if fits is None else fits, "way": way, "per": None, "crossings": crossings,
                "throughNodes": counts.get("throughNodes", 0), "labelOverlaps": counts.get("labelOverlaps", 0),
                "cutLabels": counts.get("cutLabels", 0)}

    def measure(*blocks):
        return {"columns": [612, 358], "blocks": list(blocks), "violations": []}
    f2_today = {"id": "f2", "line": 12, "kind": "flow", "title": "F2", "row": False,
                "columns": [col(612, 3691, crossings=2), col(358, 3691, crossings=2)]}
    f1 = {"id": "f1", "line": 3, "kind": "flow", "title": "F1", "row": False,
          "columns": [col(612, 406, way="turned-down"), col(358, 406, way="turned-down")]}
    grid = {"id": "grid", "line": 40, "kind": "flow", "title": "G", "row": False,
            "columns": [col(612, 1180, way="grid"), col(358, 1180, way="grid")]}
    busy = {"id": None, "line": 60, "kind": "flow", "title": "B", "row": False,
            "columns": [col(612, 500, crossings=5, labelOverlaps=1, cutLabels=2, throughNodes=1),
                        col(358, 300, way="turned-down")]}
    native = note_file("drawn.md", "---\nformat: native\nsyntax: 1\ntitle: Drawn\ntags: [a, b]\n---\n## X\n\ntext\n")
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f2_today))]
    rc, out, err = run("check", native)
    layout_calls = [c for c in stub.calls if c["path"] == "/api/documents/layout"]
    check(rc == 0 and "OK — would publish" in out
          and "note: warning: #f2 renders 3691 px wide in a 612 px column (min 3124 at 11 px): it scrolls sideways "
              "(laid out as written)" in err
          and "#f2 renders 3691 px wide in a 358 px column (min 3124 at 11 px)" in err
          and stub.paths().index(("POST", "/api/documents/check")) < stub.paths().index(("POST", "/api/documents/layout"))
          and len(layout_calls) == 1 and layout_calls[0]["auth"] == f"Bearer {KEY}"
          and layout_calls[0]["body"]["format"] == "native" and layout_calls[0]["body"]["markdown"].startswith("## X"),
          "check on today's F2 warns with its numbers after the server's check, and exits 0", repr(err))
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f2_today))]
    rc, _, err = run("check", native, "--strict")
    check(rc == 1 and "--strict: 2 drawn-layout warning(s)" in err, "check --strict exits 1 on a drawn warning",
          repr((rc, err)))
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f1))]
    rc, _, err = run("check", native, "--strict")
    check(rc == 0 and "warning" not in err and "turned down" not in err,
          "check on F1 (fitted, nothing crossing) prints nothing extra, even with --strict", repr(err))
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f1))]
    rc, _, err = run("check", native, "--verbose")
    check(rc == 0 and "note: #f1 turned down to fit 612: 406 px wide, 132 tall" in err and "warning" not in err,
          "--verbose notes a layout the fit changed, as information", repr(err))
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, measure(grid, busy))]
    rc, _, err = run("check", native)
    check(rc == 0 and "#grid is placed on a grid (`at`) 1180 px wide: it renders 999 px wide in a 612 px column "
                      "(min 999 at 11 px)" in err
          and "the diagram at line 60 has 5 edge crossings in the 612 px column (more than 3)" in err
          and "the diagram at line 60 has 1 overlapping labels in the 612 px column" in err
          and "the diagram at line 60 has 2 labels cut at the drawing's edge in the 612 px column" in err
          and "the diagram at line 60 has 1 edges drawn through a node in the 612 px column" in err
          and "358 px column (more than 3)" not in err,
          "an `at` grid wider than the column, crossings over 3, overlaps, cut labels and edges through nodes warn",
          repr(err))
    # A block the web app could not lay out comes back with `failed` and no columns: check warns (readers see the
    # couldn't-be-shown note), and --strict refuses; groups the layout drew without their box warn per column.
    broken = {"id": "map", "line": 8, "kind": "flow", "title": "M", "row": False, "columns": [],
              "failed": "Not possible to find intersection inside of the rectangle"}
    unboxed = {"id": "g3", "line": 30, "kind": "state", "title": "S", "row": False,
               "columns": [dict(col(612, 400), undrawnGroups=3), dict(col(358, 340), undrawnGroups=3)]}
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, measure(broken, unboxed))]
    rc, _, err = run("check", native, "--strict")
    check(rc == 1 and "note: warning: #map could not be laid out (Not possible to find intersection inside of the "
                      "rectangle): readers see \"This block couldn't be shown.\" in its place" in err
          and "#g3 draws 3 group(s) without their box in the 612 px column" in err
          and "#g3 draws 3 group(s) without their box in the 358 px column" in err
          and "--strict: 3 drawn-layout warning(s)" in err,
          "a block that could not be laid out, and groups drawn without their box, warn; --strict exits 1", repr(err))
    # The layout call asks for the broad box (1152) beside 612 and 358. A timeline comes back with its axis per column:
    # tick labels still on top of each other warn with their numbers; a bar label drawn outside its bar warns only
    # when it collides (named once, with what it hits and the columns), else it is a --verbose note; thinned ticks are
    # a --verbose note.
    def html(column, ticks=None, outside=()):
        return {"column": column, "W": None, "H": None, "drawn": column, "floor": None, "fits": True, "way": "html",
                "per": None, "crossings": None, "throughNodes": None, "labelOverlaps": None, "cutLabels": None,
                "undrawnGroups": None, "ticks": ticks, "outsideLabels": list(outside)}
    calm = {"axis": 1065, "total": 6, "shown": 6, "overlaps": 0, "overlapPx": 0, "pairs": []}
    thinned = {"axis": 358, "total": 6, "shown": 5, "overlaps": 0, "overlapPx": 0, "pairs": []}
    crowded = {"axis": 358, "total": 2, "shown": 2, "overlaps": 1, "overlapPx": 128,
               "pairs": [["The kickoff meeting with the whole team", "The release to every customer at once"]]}
    freeze = {"lane": "Build", "label": "Deploy freeze window", "place": "before", "collides": False, "hits": []}
    schema = {"lane": "Build", "label": "Schema", "place": "after", "collides": True, "hits": ['the bar "Migrate"']}
    t8 = {"id": "t8", "line": 70, "kind": "timeline", "title": "T", "failed": None,
          "columns": [html(1152, calm, [freeze]), html(612, calm, [freeze]), html(358, thinned, [freeze, schema])]}
    t7x = {"id": "t7x", "line": 90, "kind": "timeline", "title": "X", "failed": None,
           "columns": [html(1152, calm), html(612, calm), html(358, crowded)]}
    t9 = {"id": "t9", "line": 110, "kind": "timeline", "title": "Calm", "failed": None,
          "columns": [html(c, calm, [freeze]) for c in (1152, 612, 358)]}
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, {"columns": [1152, 612, 358], "blocks": [t8, t7x, t9],
                                                             "violations": []})]
    rc, _, err = run("check", native, "--verbose")
    asked = [c["query"] for c in stub.calls if c["path"] == "/api/documents/layout"]
    check(rc == 0 and asked == [{"widths": ["1152,612,358"]}]
          and "note: warning: #t8 draws 1 bar label(s) outside their bar that collide: "
              "'Schema' in 'Build' (beside it, past its end; runs into the bar \"Migrate\"; in the 358 px column)" in err
          and "note: #t8 sets 1 bar label(s) outside their bar (longer than it): 'Deploy freeze window'" in err
          and "note: #t9 sets 1 bar label(s) outside their bar (longer than it): 'Deploy freeze window'" in err
          and "note: warning: #t7x prints 1 pair(s) of tick labels on top of each other in the 358 px column (by up to "
              "128 px on a 358 px axis: 'The kickoff meeting with the whole team' and 'The release to every customer "
              "at once')" in err
          and "note: #t8 shows 5 of its 6 tick labels in the 358 px column, so none overlap" in err
          and "#t9" not in "".join(l for l in err.splitlines() if "warning:" in l)
          and err.count("warning:") == 2,
          "check asks for 1152, 612 and 358; a timeline's overlapping ticks and only its colliding outside labels warn "
          "with their numbers; labels beside their bar clear of everything and thinned ticks are --verbose notes",
          repr((asked, err)))
    # A server older than `collides` sends outside labels without it: no per-label warning, only the note.
    old_freeze = {k: v for k, v in freeze.items() if k not in ("collides", "hits")}
    old_schema = {k: v for k, v in schema.items() if k not in ("collides", "hits")}
    old = {"id": "t8", "line": 70, "kind": "timeline", "title": "T", "failed": None,
           "columns": [html(1152, calm, [old_freeze]), html(612, calm, [old_freeze]),
                       html(358, calm, [old_freeze, old_schema])]}
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, {"columns": [1152, 612, 358], "blocks": [old],
                                                             "violations": []})]
    rc, _, err = run("check", native, "--strict")
    check(rc == 0 and "warning:" not in err and "bar label" not in err,
          "an old layout route without `collides` gives no per-label warning, and --strict passes", repr(err))
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, {"columns": [1152, 612, 358], "blocks": [old],
                                                             "violations": []})]
    rc, _, err = run("check", native, "--verbose")
    check(rc == 0 and "warning:" not in err
          and "note: #t8 sets 2 bar label(s) outside their bar (longer than it): 'Deploy freeze window', 'Schema'" in err,
          "with --verbose, an old route's outside labels are one note per diagram", repr(err))
    stub.reset()
    rc, out, err = run("check", native, "--strict")
    check(rc == 0 and "OK — would publish" in out and err.count("drawn-layout check was skipped") == 1
          and "has no /api/documents/layout (HTTP 404)" in err and "SIKSTACK_LIBRARY_WEB" in err,
          "a server without the layout route is one note and never fails check, even --strict", repr(err))
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f2_today))]
    rc, _, err = run("check", native, SIKSTACK_LIBRARY_WEB=f"http://127.0.0.1:{stub.port2}")
    check(rc == 0 and stub.hits_elsewhere >= 1 and ("POST", "/api/documents/layout") not in stub.paths(),
          "SIKSTACK_LIBRARY_WEB sends the layout call to the web app's own address", repr(err))
    # The layout calls carry the Library key, so SIKSTACK_LIBRARY_WEB follows the server's own transport rule:
    # https://, or plain http:// only to a local host. A refused address is one line before any request, and check's
    # and save's own verdicts still print. The proxy points at the stub's second server, so a call that did go out
    # would be counted there instead of leaving loopback.
    fakebin = ROOT / "fakebin"  # render looks for node first; a refused address never reaches it
    fakebin.mkdir(exist_ok=True)
    (fakebin / "node").write_text("#!/bin/sh\nexit 2\n")
    os.chmod(fakebin / "node", 0o755)
    proxied = {"http_proxy": f"http://127.0.0.1:{stub.port2}", "HTTP_PROXY": f"http://127.0.0.1:{stub.port2}",
               "PATH": f"{fakebin}{os.pathsep}{os.environ.get('PATH', '')}"}
    refused = {}
    for web in ("http://203.0.113.9:3030", "http://library-web.example"):
        said = (f"the server {web} (SIKSTACK_LIBRARY_WEB) must be https:// (plain http:// only to localhost, 127.0.0.1, "
                "::1 or *.localhost): nothing was sent")
        for verb, extra in (("check", ()), ("save", ()), ("render", ("--out", str(ROOT / "refused")))):
            stub.reset()
            before = stub.hits_elsewhere
            rc, out, err = run(verb, native, *extra, SIKSTACK_LIBRARY_WEB=web, **proxied)
            lines = [line for line in err.splitlines() if said in line]
            verdict = {"check": rc == 0 and "OK — would publish" in out,
                       "save": rc == 0 and "saved:" in out and ("POST", "/api/documents") in stub.paths(),
                       "render": rc == 2 and err.strip() == f"sikstack library render: {said}"}[verb]
            refused[(web, verb)] = (len(lines) == 1 and verdict and stub.hits_elsewhere == before
                                    and ("POST", "/api/documents/layout") not in stub.paths()
                                    and ("POST", "/api/documents/layout/render") not in stub.paths(),
                                    rc, stub.hits_elsewhere - before, err)
    check(all(v[0] for v in refused.values()),
          "SIKSTACK_LIBRARY_WEB with plain http:// to a host that is not local is refused in one line, in the server "
          "rule's words, before any request, by check, save and render; check's and save's own verdicts still print",
          repr({k: v[1:] for k, v in refused.items() if not v[0]}))
    probe = ("import json, os, sys\nsys.path.insert(0, sys.argv[1])\nfrom wf_library import Credential\n"
             "from wf_library_native import LibraryError\nfrom wf_library_verbs import layout_credential\n"
             "cred = Credential('https://sikstack.com', 'default', 'k', 'test')\nout = []\n"
             "for web in sys.argv[2:]:\n    os.environ['SIKSTACK_LIBRARY_WEB'] = web\n"
             "    try:\n        out.append(layout_credential(cred).server)\n"
             "    except LibraryError as exc:\n        out.append('refused: ' + str(exc))\nprint(json.dumps(out))\n")
    webs = ["http://127.0.0.1:3030", "http://sikstack.localhost:3030", "http://[::1]:3030", "https://library-web.example",
            "http://203.0.113.9:3030", "http://library-web.example", "ftp://library-web.example"]
    p = subprocess.run([sys.executable, "-c", probe, str(PLUGIN / "scripts"), *webs], capture_output=True, text=True,
                       env=env_for(), timeout=60)
    got = json.loads(p.stdout) if p.returncode == 0 else p.stderr
    check(isinstance(got, list) and got[:4] == webs[:4] and all(g.startswith("refused: ") for g in got[4:])
          and "must be https://" in got[4] and "must be https://" in got[5],
          "SIKSTACK_LIBRARY_WEB takes https:// and plain http:// to 127.0.0.1, ::1 and *.localhost, and refuses plain "
          "http:// to any other host", repr(got))
    stub.reset()
    rc, _, err = run("check", note_file("plain.md", "# Plain\n\nbody\n"), "--tag", "a,b")
    check(rc == 0 and ("POST", "/api/documents/layout") not in stub.paths() and "drawn-layout" not in err,
          "a markdown document is not laid out", repr(err))
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f2_today))]
    rc, _, err = run("save", native)
    check(rc == 0 and "#f2 renders 3691 px wide" in err
          and stub.paths().index(("POST", "/api/documents/layout")) < stub.paths().index(("POST", "/api/documents")),
          "save warns the same, before it posts, and still saves", repr((rc, stub.paths())))
    stub.reset()
    rc, _, err = run("render", native, "--out", str(ROOT / "pngs"), PATH="/nonexistent")
    check(rc == 2 and "render needs Node.js" in err and len(err.strip().splitlines()) == 1 and not stub.calls,
          "render on a machine without Node says so in one line", repr(err))
    stub.reset()
    rc, _, err = run("render", note_file("plain2.md", "# Plain\n\nbody\n"), "--format", "md", "--tag", "a,b",
                     "--out", str(ROOT / "p"))
    check(rc == 1 and "render draws a native document's diagrams" in err and not stub.calls,
          "render refuses a document given as markdown before any request", repr(err))
    rc, _, err = run("render", note_file("plain3.md", "# A note\n\nSome text, and no drawing.\n"),
                     "--out", str(ROOT / "p3"))
    check(rc == 1 and "this file is markdown" in err and not stub.calls,
          "render refuses a headerless markdown note (no diagram fence) as markdown, before any request", repr(err))
    for name, text, why in (
        ("h1draft.md", "# A note\n\n```diagram #f\nkind: flow\nnodes:\n  - {id: a, label: A}\n```\n", "a level-1 heading"),
        ("setext.md", "A note\n======\n\n```diagram #f\nkind: flow\nnodes:\n  - {id: a, label: A}\n```\n",
         "an underlined level-1 heading"),
        ("quoted.md", "## How to draw\n\n````md\n```diagram #f\nkind: flow\n```\n````\n", "a diagram fence quoted in another"),
        ("other.md", "## Code\n\n```diagram-notes\nnot a drawing\n```\n", "a `diagram-notes` fence"),
    ):
        rc, _, err = run("render", note_file(name, text), "--out", str(ROOT / "p4"))
        check(rc == 1 and "this file is markdown" in err and not stub.calls,
              f"render reads a headerless file with {why} as markdown, before any request", repr(err))
    # A draft needs no flags: no header is native, and no title or tags is "Draft", tagged draft, render (render only
    # draws; nothing is written). fakebin's node exits 2, so the run stops at the driver, after both routes answered.
    stub.reset()
    stub.queue[("POST", "/api/documents/layout")] = [(200, measure(f1))]
    stub.queue[("POST", "/api/documents/layout/render")] = [(200, {"page": "<html></html>"})]
    draft = note_file("draft.md", "## Flow {#flow}\n\n```diagram #f1\nkind: flow\nnodes:\n  - {id: a, label: A}\n```\n")
    rc, _, err = run("render", draft, "--out", str(ROOT / "draft-pngs"),
                     PATH=f"{fakebin}{os.pathsep}{os.environ.get('PATH', '')}")
    posted = [c["body"] for c in stub.calls if c["path"] == "/api/documents/layout"]
    check(rc == 2 and "WebKit driver failed" in err and posted and posted[0]["title"] == "Draft"
          and posted[0]["tags"] == ["draft", "render"] and posted[0]["format"] == "native"
          and posted[0]["markdown"].startswith("## Flow"),
          "render draws a draft with no header, title or tags: native, \"Draft\", tagged draft, render",
          repr((rc, err, posted[:1])))
    # The page is asked at the columns the numbers came back at: the broad box too, or only 612 and 358 from a route
    # that predates it.
    for answered, want in (([1152, 612, 358], "1152,612,358"), ([612, 358], "612,358")):
        stub.reset()
        stub.queue[("POST", "/api/documents/layout")] = [(200, {"columns": answered, "blocks": [
            {**f1, "columns": [col(c, 406) for c in answered]}], "violations": []})]
        stub.queue[("POST", "/api/documents/layout/render")] = [(200, {"page": "<html></html>"})]
        run("render", draft, "--out", str(ROOT / "draft-pngs"), PATH=f"{fakebin}{os.pathsep}{os.environ.get('PATH', '')}")
        pages = [c["query"] for c in stub.calls if c["path"] == "/api/documents/layout/render"]
        check(pages == [{"widths": [want]}], f"render asks for the page at the columns measured ({want})", repr(pages))
    stub.reset()
    rc, _, err = run("check", draft)
    check(rc == 1 and "no title" in err, "check still needs a title for the same draft", repr((rc, err)))

    # 14. The guide names only flags the verbs register.
    rc, guide, _ = run("guide", cwd=NOWHERE)
    flags = set(re.findall(r"(?<![\w-])(--[a-z][a-z-]+)", guide))
    registered = set()
    for v in ("login", "init", "signup", "logout", "whoami", "config", "guide", "save", "check", "render", "search", "list",
              "read", "share", "projects", "usage"):
        registered |= set(re.findall(r"(?<![\w-])(--[a-z][a-z-]+)", run(v, "--help", cwd=NOWHERE)[1]))
    shares = re.findall(r"sikstack library share (\S+) (\S+)", guide)
    check(rc == 0 and flags <= registered and shares and all(s in ("members", "link", "public") for _, s in shares),
          "every flag the guide names is registered, and its share example is TARGET STATE",
          f"unregistered={sorted(flags - registered)} shares={shares}")
    check("/@<org>/<project>/books/<book>/<chapter>" in guide and "book_url" in guide and "chapter_url" in guide,
          "the guide names the book reader's URL pattern and that save returns book_url and chapter_url",
          str([line for line in guide.splitlines() if "books/" in line]))

    # 15. The key never appears in any output of this run.
    check(not any(KEY in o or ENVKEY in o for o in OUTPUTS), "no output line, error or --json payload holds the key",
          str([o[:80] for o in OUTPUTS if KEY in o or ENVKEY in o][:2]))
except Exception as exc:  # noqa: BLE001 - a check that crashed is a failed check
    check(False, "the library verbs tests ran to the end", f"{exc.__class__.__name__}: {exc}")
finally:
    stub.stop()
    shutil.rmtree(ROOT, ignore_errors=True)

print(f"library verbs tests: {'all passed' if not FAILS else f'{len(FAILS)} failed'}")
sys.exit(1 if FAILS else 0)
