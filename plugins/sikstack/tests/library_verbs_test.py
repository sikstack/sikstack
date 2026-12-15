#!/usr/bin/env python3
"""`sikstack library`'s nine Library verbs (save, check, render, search, list, read, share, projects, usage), against a stub of
the Library API in this process: the knowledge CLI's tests (cli/tests/test_knowledge.py, test_native.py) ported onto
the engine. Each check prints PASS or FAIL; the exit is 1 when any failed. Run by tests/library_test.py (so smoke.sh's
one line covers it), or alone:

    python3 plugins/sikstack/tests/library_verbs_test.py [<plugin folder>]

Every run is a scratch folder: its own XDG_CONFIG_HOME, plugin data folder and working folders; no request leaves
loopback. Its second half is tests/library_verbs_test_b.py (run from here, in this namespace); the stub, its answers
and check() are in tests/library_check.py."""
from __future__ import annotations

import base64  # noqa: F401 - library_verbs_test_b.py's, run in this namespace
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
sys.dont_write_bytecode = True  # library_check leaves no tests/__pycache__ behind
from library_check import DOC, ENVKEY, FAILS, KEY, NATIVE, USAGE, check, run_part  # noqa: E402
from library_check import VerbsStub as Stub  # noqa: E402
# the engine's bytecode: cached under the suite's PYTHONPYCACHEPREFIX (about a third of a start), none written without one
NOBC = {} if os.environ.get("PYTHONPYCACHEPREFIX") else {"PYTHONDONTWRITEBYTECODE": "1"}

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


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
                **NOBC, "SIKSTACK_SERVER": SERVER})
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
    import wf_library_core  # the old config's path, as the engine names it
    saved_xdg = os.environ.get("XDG_CONFIG_HOME")
    os.environ["XDG_CONFIG_HOME"] = str(kx)
    old_cfg = wf_library_core.knowledge_file()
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

    # The second half: library_verbs_test_b.py, in this namespace.
    run_part(Path(__file__).resolve().parent / "library_verbs_test_b.py", globals())
except Exception as exc:  # noqa: BLE001 - a check that crashed is a failed check
    check(False, "the library verbs tests ran to the end", f"{exc.__class__.__name__}: {exc}")
finally:
    stub.stop()
    shutil.rmtree(ROOT, ignore_errors=True)

print(f"library verbs tests: {'all passed' if not FAILS else f'{len(FAILS)} failed'}")
sys.exit(1 if FAILS else 0)
