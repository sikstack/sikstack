# tests/library_test.py's second half: run by it (library_check.run_part) in its own namespace, after its first half, inside its
# try block, so every name here (stub, run, check, ROOT, SERVER, x, data and the rest) is the entry's. Not a script of its own.
# ruff: noqa: F821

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
store = (PLUGIN / "scripts" / "wf_stamp.py").read_text()
note_re = next(ast.literal_eval(n.value.args[0]) for n in ast.parse(store).body if isinstance(n, ast.Assign)
               and getattr(n.targets[0], "id", "") == "ENGINE_NOTE_RE")
reader = {}  # the engine's one changelog reader: CHANGELOG.md, then its archive changelog/NN.md
exec(compile(ast.Module(body=[n for n in ast.parse(store).body if isinstance(n, ast.FunctionDef) and n.name == "changelog_text"],
                        type_ignores=[]), "wf_stamp.py", "exec"), reader)
log = reader["changelog_text"](PLUGIN)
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
