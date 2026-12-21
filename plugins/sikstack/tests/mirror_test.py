#!/usr/bin/env python3
"""`sikstack mirror <folder>` (P131): a local, unlinked copy of every record, in a scratch repo made with
`sikstack init`, then the same workspace linked to the local fake sikstack (tests/fake_sikstack.py; nothing leaves
this machine).

- local: the copy's files equal the source's, plus the mirror.json marker naming the source; its own git
  repo with one commit; `find` prints the same cards on source and copy;
- refusals: a non-empty target, one inside the workspace, one inside its host, and a symlink into the host, each in
  one line with nothing written;
- linked, with the archived phase and the doc version evicted and the cache emptied: every path base.json holds is in
  the copy at the base's sha256, the event log is sikstack's, config.toml has no [cloud]; the source tree, base.json
  and the fake's head are unchanged and no commit was sent; the output names the target, the counts and the head;
- in the copy: `next` prints no store=cloud; phase new, slice status, section and check there leave the source byte
  for byte; `link` there is refused in one line with no request; `find` prints the same cards as the source;
- a current engine sends nothing and writes nothing in the source: with unsent hand edits (left out and counted), with
  sikstack ahead of the source (the copy is taken at sikstack's head; nothing is pulled), with a cold file on disk
  (nothing is thinned); the source (cache included), base.json and the fake's head stay as they were;
- under the stamp's guard (an engine older than the stamp on the linked source): mirror still
  writes the copy, ends with the one warning line, sends nothing and leaves the stamp and the unsent edits;
- the copy's marker file `.sikstack/mirror.json` alone marks it: a copy of a source whose path holds a tab reads back
  whole and is refused, and so is a copy whose marker is hand-broken; a checkout with no marker and a config.toml that
  does not decode is not called a mirror copy.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 69, or alone:

    python3 plugins/sikstack/tests/mirror_test.py [<plugin folder>]
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
FAILS = []
ENV = {}
FINDS = [["echo"], ["kilo"], ["golf", "--versions"], ["delta"]]


def check(name, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {str(detail)[:1500]}"))
    if not cond:
        FAILS.append(name)


def sik(cwd, *args, stdin=None, eng=ENG):
    proc = subprocess.run([sys.executable, str(eng), *args], cwd=str(cwd), capture_output=True, text=True, env=ENV,
                          input=stdin)
    return proc.returncode, proc.stdout, proc.stderr


def must(cwd, *args):
    rc, out, err = sik(cwd, *args)
    if rc != 0:
        raise RuntimeError(f"sikstack {' '.join(args)}: rc={rc} {out}{err}")
    return out


def git(cwd, *args) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=ENV, check=True).stdout


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tree(root: Path, skip=()) -> dict:
    """{rel: sha256} of every file under root, bar .git and the named top folders or files."""
    out = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_file() and not rel.startswith((".git/", *skip)) and rel != ".git":
            out[rel] = sha(path.read_bytes())
    return out


def marker(copy: Path) -> dict:
    """The copy's mirror.json marker, read ({} when absent or not JSON)."""
    try:
        return json.loads((copy / "mirror.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def finds(repo: Path) -> list:
    return [sik(repo, "find", *q)[1:] for q in FINDS]


def fake_get(server: str, path: str):
    with urlopen(server + path, timeout=10) as answer:
        return json.loads(answer.read())


def fake_post(server: str, path: str, body: dict):
    request = Request(server + path, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as answer:
        return json.loads(answer.read())


def changes_sent(log: Path, mark: int) -> list:
    """The API requests since `mark` that may change sikstack: anything but head, manifest, fetch and the inbox's list."""
    rows = [json.loads(line) for line in log.read_text().splitlines()[mark:] if line.strip()]
    return [r["path"] for r in rows if not r["path"].endswith(("/head", "/fetch", "/inbox")) and "/manifest" not in r["path"]]


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="mirror_test_")).resolve()
    fake = None
    try:
        home = tmp / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("CLAUDE_PLUGIN_DATA", "SIKSTACK_ROOT", "WORKFLOW_CMD",
                                                                     "SIKSTACK_HARNESS", "SIKSTACK_HARNESS_ROOT")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", CLAUDE_CONFIG_DIR=str(home / "claude"),
                   XDG_CONFIG_HOME=str(home / "xdg"), SIKSTACK_NO_OFFER="1", SIKSTACK_LOCAL=str(home / "local"))
        repo = tmp / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        git(repo, "commit", "-q", "--allow-empty", "-m", "chore: start")
        must(repo, "init")
        ws = repo / ".sikstack"
        must(repo, "agenda-add", "--id", "A1-aa", "--title", "echo item", "--author", "person:smoke")
        must(repo, "phase", "new", "--phase", "P1-aa", "--name", "Echo archived", "--objective", "old echo", "--agenda", "A1-aa")
        must(repo, "phase", "archive", "P1-aa", "--force")
        must(repo, "phase", "new", "--phase", "P2-aa", "--name", "Echo active kilo", "--objective", "kilo delta")
        must(repo, "slice", "new", "--phase", "P2-aa", "--slice", "P2-aa.S1", "--name", "probe", "--kind", "implementation",
             "--risk", "low")
        (ws / "docs" / "versions" / "guide").mkdir(parents=True)
        (ws / "docs" / "versions" / "guide" / "v0001_first.md").write_text("# The guide\n\ngolf lives here\n")
        (ws / "docs" / "index.json").write_text(json.dumps({"docs": {"guide": {"latest": "v0001_first", "versions": [
            {"id": "v0001_first", "path": "docs/versions/guide/v0001_first.md"}]}}}) + "\n")
        (ws / "docs" / "reference").mkdir(parents=True, exist_ok=True)
        (ws / "docs" / "reference" / "one.md").write_text("reference one\n")
        (ws / "works" / "tasks").mkdir(parents=True, exist_ok=True)
        (ws / "works" / "tasks" / "T1-aa.json").write_text(json.dumps({
            "id": "T1-aa", "title": "delta task", "words": "w", "status": "done", "created_at": "2024-01-01T00:00:00+00:00",
            "closed_at": "2024-01-02T00:00:00+00:00", "prs": [], "note": "done", "phase": None}, indent=2) + "\n")
        (repo / "toy").mkdir()  # a product repo the marker registers, on a branch that is not main
        git(repo / "toy", "init", "-q", "-b", "trunk")
        git(repo / "toy", "commit", "-q", "--allow-empty", "-m", "chore: start")
        must(repo, "repo", "add", "toy", "--default-branch", "trunk")
        must(repo, "init")
        must(repo, "check")
        git(ws, "add", "-A")
        git(ws, "commit", "-qm", "fixture")

        # local
        before = tree(ws)
        rc, out, err = sik(repo, "mirror", str(tmp / "mlocal"))
        copy = tmp / "mlocal" / ".sikstack"
        got = tree(copy) if copy.is_dir() else {}
        want = {r: s for r, s in before.items() if r != "config.toml"}
        cfg = (copy / "config.toml").read_text() if (copy / "config.toml").is_file() else ""
        commits = git(copy, "rev-list", "--count", "HEAD").strip() if copy.is_dir() else "0"
        check("local: mirror copies the workflow repo's files whole (every file equal, config.toml aside), as its own git "
              "repo with one commit, and prints the target and store=local",
              rc == 0 and {r: s for r, s in got.items() if r not in ("config.toml", "mirror.json")} == want and commits == "1"
              and git(copy, "status", "--porcelain") == "" and f"mirror: {copy}" in out and "(store=local)" in out
              and tree(ws) == before, f"rc={rc} {out}{err} missing={sorted(set(want) - set(got))[:5]} extra={sorted(set(got) - set(want))[:5]}")
        src_cfg = (ws / "config.toml").read_text()
        check("local: the copy's config.toml is the source's, and its mirror.json marker names the source and its commit",
              cfg.rstrip("\n") == src_cfg.rstrip("\n") and "[cloud]" not in cfg
              and marker(copy).get("source") == str(ws) and marker(copy).get("store") == "local", cfg[-400:])
        check("local: find prints the same cards on the source and the copy", finds(repo) == finds(tmp / "mlocal"),
              finds(tmp / "mlocal"))
        rc, out, err = sik(tmp / "mlocal", "check", "--no-rebuild")
        toy = tmp / "mlocal" / "toy"
        check("a nested copy gets a host: the target is a git repo excluding .sikstack/ and toy/, toy/ an empty repo on its "
              "default branch (trunk) with no product file, and check passes in the copy",
              rc == 0 and git(tmp / "mlocal", "rev-parse", "--abbrev-ref", "HEAD").strip() == "main"
              and git(toy, "rev-parse", "--abbrev-ref", "HEAD").strip() == "trunk" and [p.name for p in toy.iterdir()] == [".git"]
              and git(tmp / "mlocal", "status", "--porcelain") == "", f"rc={rc} {out}{err}")

        # refusals: nothing written
        (tmp / "full").mkdir()
        (tmp / "full" / "x").write_text("x")
        os.symlink(str(repo / "inside"), str(tmp / "link"))
        cases = [(tmp / "full", "is not empty"), (ws / "copy", "is inside this workspace"),
                 (repo / "copy", "is inside this workspace's host"), (tmp / "link", "is inside this workspace's host")]
        bad = []
        for target, why in cases:
            rc, out, err = sik(repo, "mirror", str(target))
            lines = err.strip().splitlines()
            if rc != 1 or out or len(lines) != 1 or why not in lines[0] or "nothing was written" not in lines[0]:
                bad.append(f"{target}: rc={rc} out={out!r} err={err!r}")
        check("a non-empty target, one inside the workspace, one inside its host and a symlink into the host are each "
              "refused in one line, with nothing written",
              not bad and tree(tmp / "full") == {"x": sha(b"x")} and not (ws / "copy").exists() and not (repo / "copy").exists()
              and not (repo / "inside").exists() and tree(ws) == before, "; ".join(bad))

        # linked: the archived phase and the doc version leave the disk; the cache is emptied
        key = "mirror-test-" + os.urandom(8).hex()
        (tmp / "key").write_text(key + "\n")
        os.chmod(tmp / "key", 0o600)
        fake = subprocess.Popen([sys.executable, str(PLUGIN / "tests" / "fake_sikstack.py"), "--dir", str(tmp / "fake"),
                                 "--port-file", str(tmp / "port"), "--key-file", str(tmp / "key"), "--project", "proj-1",
                                 "--org", "org-1", "--lifetime", "900"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV)
        for _ in range(100):
            if (tmp / "port").is_file() and (tmp / "port").read_text().strip():
                break
            time.sleep(0.1)
        server = f"http://127.0.0.1:{(tmp / 'port').read_text().strip()}"
        rc, out, err = sik(repo, "link", f"{server}/projects/proj-1", "--paste-key", stdin=key + "\n")
        check("marker (f): a clean non-mirror checkout links; the link evicts the archived phase and the doc version",
              rc == 0 and not list((ws / "works" / "phases" / "archived").glob("*/phase.json"))
              and not (ws / "docs" / "versions" / "guide" / "v0001_first.md").exists(), f"rc={rc} {out[-300:]}{err[-300:]}")
        must(repo, "phase", "new", "--phase", "P3-aa", "--name", "After link", "--objective", "a later event line")
        must(repo, "cold", "clear")
        log = tmp / "fake" / "requests.jsonl"
        mark = len(log.read_text().splitlines())
        head0 = fake_get(server, "/_fake/state")["head"]
        base0 = (ws / ".hi2vi" / "base.json").read_bytes()
        src0 = tree(ws, skip=("cache/", ".hi2vi/"))
        rc, out, err = sik(repo, "mirror", str(tmp / "mlinked"))
        copy = tmp / "mlinked" / ".sikstack"
        base = json.loads(base0)
        rows = [json.loads(line) for line in log.read_text().splitlines()[mark:]]
        commits_sent = [r for r in rows if r["path"].endswith("/commit")]
        check("linked: mirror leaves the source tree and base.json byte for byte, the fake's head unchanged, and sends "
              "no commit", rc == 0 and tree(ws, skip=("cache/", ".hi2vi/")) == src0
              and (ws / ".hi2vi" / "base.json").read_bytes() == base0 and fake_get(server, "/_fake/state")["head"] == head0
              and not commits_sent, f"rc={rc} {out}{err} commits={commits_sent[:2]}")
        files = {r: e for r, e in base["files"].items() if e.get("kind") == "file"}
        wrong = [r for r, e in files.items() if not (copy / r).is_file() or sha((copy / r).read_bytes()) != e["sha256"]]
        cloud_log = base64.b64decode(fake_get(server, "/_fake/file?path=" + quote("works/events.jsonl"))["content"])
        cfg = (copy / "config.toml").read_text() if (copy / "config.toml").is_file() else ""
        check("linked: every path base.json holds is in the copy at the base's sha256 (the evicted archived phase and doc "
              "version among them), the event log is sikstack's, config.toml has no [cloud], the marker names store cloud "
              "and the head, no .hi2vi/ or cache/, one commit",
              not wrong and len(files) > 10 and (copy / "works/events.jsonl").read_bytes() == cloud_log and cloud_log
              and "[cloud]" not in cfg and marker(copy).get("store") == "cloud" and marker(copy).get("head") == f"r{base['head']}"
              and not (copy / ".hi2vi").exists() and not (copy / "cache").exists()
              and git(copy, "rev-list", "--count", "HEAD").strip() == "1"
              and any(p.name == "phase.json" for p in (copy / "works/phases/archived").rglob("phase.json")),
              f"wrong={wrong[:5]} log={len(cloud_log)}/{(copy / 'works/events.jsonl').stat().st_size if (copy / 'works/events.jsonl').exists() else None}")
        check("linked: it prints the target, the head it was taken at and the counts by kind",
              f"mirror: {copy}" in out and f"taken at: r{base['head']} of project proj-1 on {server} (store=cloud)" in out
              and "2 active phase(s), 1 archived phase(s), 1 agenda item(s), 1 task(s)" in out
              and "docs/versions/ 1 file(s)" in out and "fetched from sikstack" in out, out)
        # in the copy: local mode, writes stay there, link is refused
        rc, out, err = sik(tmp / "mlinked", "next")
        steps = [sik(tmp / "mlinked", "phase", "new", "--phase", "P9-aa", "--name", "Copy only", "--objective", "o"),
                 sik(tmp / "mlinked", "slice", "status", "P2-aa.S1", "in_progress"),
                 sik(tmp / "mlinked", "section", "P2-aa", "Now", "--append", stdin="- a copy note\n"),
                 sik(tmp / "mlinked", "check")]
        mark = len(log.read_text().splitlines())
        lrc, lout, lerr = sik(tmp / "mlinked", "link", f"{server}/projects/proj-1", "--paste-key", stdin=key + "\n")
        sent = len(log.read_text().splitlines()) - mark
        check("in the copy: next prints no store=cloud; phase new, slice status, section and check run there and leave the "
              "source byte for byte and the fake's head unchanged",
              rc == 0 and "store=cloud" not in out and all(s[0] == 0 for s in steps)
              and (copy / "works/phases/active/P9-aa").is_dir() and not (ws / "works/phases/active/P9-aa").exists()
              and tree(ws, skip=("cache/", ".hi2vi/")) == src0 and fake_get(server, "/_fake/state")["head"] == head0,
              f"next rc={rc} {out[-300:]}{err[-300:]} steps={[(s[0], s[1][-300:], s[2][-300:]) for s in steps]}")
        check("marker (e): in the copy, link is refused in one line naming the mirror, with no request and no [cloud] table",
              lrc == 1 and len(lerr.strip().splitlines()) == 1 and "copy `sikstack mirror` wrote" in lerr and sent == 0
              and "[cloud]" not in (copy / "config.toml").read_text() and not (copy / ".hi2vi").exists(), f"rc={lrc} {lout}{lerr} sent={sent}")
        must(tmp / "mlinked", "cold", "clear")
        check("linked: find prints the same cards on the source and the copy", finds(repo) == finds(tmp / "mlinked"),
              f"{finds(repo)} != {finds(tmp / 'mlinked')}")

        # a current engine sends nothing and writes nothing in the source: unsent hand edits, sikstack ahead, a cold file
        def state():
            return (tree(ws, skip=(".hi2vi/",)), (ws / ".hi2vi" / "base.json").read_bytes(),
                    fake_get(server, "/_fake/state")["head"])
        note = ws / "works/phases/active/P2-aa/topics/handnote.md"
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text("an unsent hand edit\n")
        changed = ws / "works/phases/active/P2-aa/phase.md"
        held = changed.read_bytes()
        changed.write_bytes(held + b"\nan unsent line\n")
        before, mark = state(), len(log.read_text().splitlines())
        rc, out, err = sik(repo, "mirror", str(tmp / "mhand"))
        copy = tmp / "mhand" / ".sikstack"
        check("(a) a current engine with two unsent hand edits (a new file, a changed one): mirror sends nothing, the "
              "fake's head stays, the source (cache included) and base.json stay byte for byte, the edits are still unsent, "
              "and the copy holds sikstack's bytes and counts the two as left out",
              rc == 0 and not changes_sent(log, mark) and state() == before and note.is_file()
              and not (copy / "works/phases/active/P2-aa/topics/handnote.md").exists()
              and (copy / "works/phases/active/P2-aa/phase.md").read_bytes() == held and "left out: 2 " in out,
              f"rc={rc} sent={changes_sent(log, mark)} {out}{err}")
        remote = "works/phases/active/P2-aa/topics/remote.md"
        fake_post(server, "/_fake/write", {"path": remote, "content": "from another checkout\n"})
        before, mark = state(), len(log.read_text().splitlines())
        rc, out, err = sik(repo, "mirror", str(tmp / "mahead"))
        copy = tmp / "mahead" / ".sikstack"
        check("(d) sikstack ahead of the source (another checkout's write): mirror pulls nothing into the source (its files "
              "and base.json byte for byte), sends nothing, and takes the copy at sikstack's head, that write included",
              rc == 0 and not changes_sent(log, mark) and state() == before and not (ws / remote).exists()
              and (copy / remote).is_file() and (copy / remote).read_text() == "from another checkout\n"
              and f"taken at: r{before[2]} of project proj-1" in out and marker(copy).get("head") == f"r{before[2]}"
              and not (copy / "works/phases/active/P2-aa/topics/handnote.md").exists(),
              f"rc={rc} sent={changes_sent(log, mark)} head={before[2]} {out}{err}")
        # an edit on disk sikstack already holds at the same bytes (base.json does not yet) is in the copy: not left out
        (ws / remote).write_text("from another checkout\n")
        rc, out, err = sik(repo, "mirror", str(tmp / "msame"))
        check("an edit on disk that sikstack already holds at the same bytes is in the copy and not counted as left out "
              "(the two other hand edits are)",
              rc == 0 and (tmp / "msame" / ".sikstack" / remote).is_file() and "left out: 2 " in out, f"rc={rc} {out}{err}")
        (ws / remote).unlink()
        cold = sorted(r for r in json.loads(before[1])["files"] if r.startswith("works/phases/archived/") and r.endswith("/phase.json"))[0]
        (ws / cold).parent.mkdir(parents=True, exist_ok=True)
        (ws / cold).write_bytes(base64.b64decode(fake_get(server, "/_fake/file?path=" + quote(cold))["content"]))
        before, mark = state(), len(log.read_text().splitlines())
        rc, out, err = sik(repo, "mirror", str(tmp / "mcold"))
        check("(e) a cold file back on disk at sikstack's bytes stays there: mirror thins nothing in the source",
              rc == 0 and (ws / cold).is_file() and state() == before and not changes_sent(log, mark),
              f"rc={rc} on_disk={(ws / cold).is_file()} {out}{err}")

        # under the stamp's guard: an engine older than the stamp still mirrors, read-only (a copy of this plugin whose
        # plugin.json names the release before this one, its changelog unchanged, so this release is the later one)
        older = tmp / "older"
        shutil.copytree(str(PLUGIN), str(older), ignore=shutil.ignore_patterns(".git", "__pycache__"))
        pj = older / ".claude-plugin" / "plugin.json"
        meta = json.loads(pj.read_text())
        old = meta["version"]
        heads = re.findall(r"^## (\S+) — ", (older / "CHANGELOG.md").read_text(), re.M)
        prev = heads[heads.index(old) + 1]
        meta["version"] = prev
        pj.write_text(json.dumps(meta, indent=2) + "\n")
        stamp0 = (ws / "works/engine.json").read_bytes()
        before, mark = state(), len(log.read_text().splitlines())
        rc, out, err = sik(repo, "mirror", str(tmp / "mguard"), eng=older / "scripts" / "workflow.py")
        guarded = (state() == before, changes_sent(log, mark), note.is_file())
        rows = [json.loads(line) for line in log.read_text().splitlines()[mark:]]
        changed = [r["path"] for r in rows if not r["path"].endswith(("/head", "/fetch")) and "/manifest" not in r["path"]
                   and not r["path"].endswith("/inbox")]
        check(f"an engine older than the stamp ({prev} under {old}) on the linked source (the guard's stale verdict): "
              "mirror writes the copy, exits 0 with one warning line, sends nothing and leaves the stamp on disk and in "
              "sikstack",
              rc == 0 and (tmp / "mguard" / ".sikstack" / "works/phases/archived").is_dir()
              and len(err.strip().splitlines()) == 1 and err.startswith(f"warning: sikstack {prev} is older than sikstack {old}")
              and not changed and (ws / "works/engine.json").read_bytes() == stamp0
              and json.loads(base64.b64decode(fake_get(server, "/_fake/file?path=works/engine.json")["content"]))["version"] == old,
              f"rc={rc} {out[-300:]} err={err!r} changed={changed}")
        check("(c) that stale engine, with the unsent hand edits pending: nothing sent, the source and base.json byte for "
              "byte, the edits still on disk", rc == 0 and guarded == (True, [], True), f"rc={rc} {guarded}")

        # a config.toml that does not decode, in a checkout with no marker, is not called a mirror copy
        other = tmp / "other"
        other.mkdir()
        git(other, "init", "-q")
        git(other, "commit", "-q", "--allow-empty", "-m", "chore: start")
        must(other, "init")
        conf = other / ".sikstack" / "config.toml"
        conf.write_bytes(conf.read_bytes() + b"\n# caf\xe9 (latin-1)\n")
        rc, out, err = sik(other, "link", "http://127.0.0.1:9/projects/proj-1", "--paste-key", stdin="x\n")
        check("marker (d): a latin-1 config.toml in a checkout with no marker: link is not refused as a mirror copy (and does not "
              "crash)", rc != 0 and "mirror" not in out + err and "Traceback" not in err, f"rc={rc} {out}{err}")

        # the marker file alone marks a copy: a source path with a tab, then a hand-broken marker
        tabbed = tmp / "src\tdir"
        tabbed.mkdir()
        git(tabbed, "init", "-q")
        git(tabbed, "commit", "-q", "--allow-empty", "-m", "chore: start")
        must(tabbed, "init")
        rc, out, err = sik(tabbed, "mirror", str(tmp / "mtab"))
        copy = tmp / "mtab" / ".sikstack"
        check("marker (b): a copy of a source whose path holds a tab: its marker reads back (JSON) with the source path whole",
              rc == 0 and marker(copy).get("source") == str(tabbed / ".sikstack"), f"rc={rc} {out}{err} {marker(copy)}")

        def refused(where: Path) -> tuple:
            mark = len(log.read_text().splitlines())
            rc, out, err = sik(where, "link", f"{server}/projects/proj-1", "--paste-key", stdin=key + "\n")
            ok = (rc == 1 and len(err.strip().splitlines()) == 1 and "copy `sikstack mirror` wrote" in err
                  and len(log.read_text().splitlines()) == mark and "[cloud]" not in (where / ".sikstack" / "config.toml").read_text()
                  and not (where / ".sikstack" / ".hi2vi").exists())
            return ok, f"rc={rc} {out}{err} sent={len(log.read_text().splitlines()) - mark}"
        ok, why = refused(tmp / "mtab")
        check("marker (a): link in that copy is refused in one line, with no request and no [cloud] table", ok, why)
        (copy / "mirror.json").write_text("source = not json {\n")
        ok, why = refused(tmp / "mtab")
        check("marker (c): a hand-broken marker (not JSON) is still refused: its existence decides", ok, why)
    finally:
        if fake is not None:
            fake.terminate()
            fake.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
