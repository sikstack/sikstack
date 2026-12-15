#!/usr/bin/env python3
"""`sikstack library`'s sign-in and credential (0.18.0), and its eight Library verbs (tests/library_verbs_test.py, run
from here), against a stub of the server's routes in this process:
the sign-in start and poll (the `library` kind), and `GET /api/projects` (the Library read that checks a key: a full
key reads it, a workspace key is a 403, an unknown one a 401, one key answers a redirect). Each check prints PASS or
FAIL; the exit is 1 when any failed. Run by tests/smoke.sh (one line), or alone:

    python3 plugins/sikstack/tests/library_test.py [<plugin folder>]

Every run is a scratch folder: its own XDG_CONFIG_HOME, plugin data folder and working folder; no request leaves
loopback. Its second half is tests/library_test_b.py (run from here, in this namespace); the stub and check() are in
tests/library_check.py."""
from __future__ import annotations

import ast  # noqa: F401 - library_test_b.py's, run in this namespace
import json
import os
import platform
import re
import shutil
import socket  # noqa: F401 - library_test_b.py's
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
sys.dont_write_bytecode = True  # library_check leaves no tests/__pycache__ behind
from library_check import FAILS, FULL, MOVED, OTHER, WORKSPACE, check, run_part  # noqa: E402
from library_check import SignInStub as Stub  # noqa: E402
# the engine's bytecode: cached under the suite's PYTHONPYCACHEPREFIX (about a third of a start), none written without one
NOBC = {} if os.environ.get("PYTHONPYCACHEPREFIX") else {"PYTHONDONTWRITEBYTECODE": "1"}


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
                **NOBC})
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

    # The second half: library_test_b.py, in this namespace.
    run_part(Path(__file__).resolve().parent / "library_test_b.py", globals())
except Exception as exc:  # noqa: BLE001 - a check that crashed is a failed check
    check(False, "the library tests ran to the end", f"{exc.__class__.__name__}: {exc}")
finally:
    stub.stop()
    shutil.rmtree(ROOT, ignore_errors=True)

print(f"library tests: {'all passed' if not FAILS else f'{len(FAILS)} failed'}")
sys.exit(1 if FAILS else 0)
