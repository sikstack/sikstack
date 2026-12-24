#!/usr/bin/env python3
"""`sikstack pr base-in` runs the repo's fast check after a real merge (P155), and `repo check` records it. Each case is a
scratch repo with a local bare origin (tests/base_in_check.py's `make`; nothing leaves this machine):

- pass: a recorded check that passes only on the merged tree prints `checks=pass command=<it>` and where it ran, in the
  checkout holding the branch and in a temporary worktree (the branch checked out nowhere), before it is removed;
- fail: a failing check prints `checks=failed command=<it> exit=<n>` and its output's tail (the last 30 lines of a
  longer one), exits 1, and the merge stays committed with the tree clean;
- none: no record prints one `checks=due` line naming the repo's rules files, exit 0;
- up-to-date, fast-forward, renumbered: no check runs (a sentinel the check would write stays absent), no `checks=`;
- land-settle: the close's land step settles a branch by a real merge and runs no check (tests/land_test.py's stub gh);
- lock: in a checkout linked to the local fake sikstack, the check itself runs a second engine command, a write, which
  is not held by base-in's lock; called through workflow.run, as the adapter does, a failing check still exits 1; a
  conflict and a batch that does not land run no check;
- gone: a failing check in a temporary worktree (the branch checked out nowhere) leaves no worktree or folder behind;
- record: `repo check` bare, `--fast` written, replaced (one entry), `--repo` refused on a single-repo install; on a
  multi-repo host `--fast` needs `--repo`, an unknown one refused, the bare read lists each repo with its rules files;
  `check` exits 0 with a record and 1 naming a malformed one, while `next` still runs;
- older-engine: the engine at the branch's merge-base with origin/main (`git archive`) reads a marker carrying the key
  (`check`, `next`, the guard hook on a push) with at most a warning, in a scratch workspace it made itself.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test mm2, or alone:

    python3 plugins/sikstack/tests/base_in_checks_test.py [<plugin folder>] [<case>...]
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tarfile
import time
import io
from pathlib import Path
from urllib.request import Request, urlopen

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from base_in_check import (  # noqa: E402
    add_entry, CHANGELOG, check, clean, commit, ENG, ENV, git, make, merged_from_base, PLUGIN, PLUGIN_JSON, push_base,
    set_version, sik, write,
)
from base_in_test import run_cases  # noqa: E402

MARKER = ".sikstack/.agentic-nested.json"


def moved(base, start="0.1.0"):
    """A branch with a commit of its own and main moved by a commit adding base.txt: base-in merges."""
    repo, other = make(base, start=start)
    write(repo, "app.txt", "line1\nline2 branch\nline3\n")
    commit(repo, "feat: branch")
    write(other, "base.txt", "from the base\n")
    push_base(other, "feat: base")
    return repo, other


def lines(out, prefix="checks="):
    return [ln for ln in out.splitlines() if ln.startswith(prefix)]


def record(repo, command, *extra):
    rc, out = sik(repo, "repo", "check", "--fast", command, *extra)
    assert rc == 0, out


def case_pass(base):
    repo, _other = moved(base / "here")
    record(repo, "test -f base.txt && test -f app.txt")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check("pass: a recorded check passing only on the merged tree prints checks=pass command=<it> and says it ran in "
          "the checkout holding the branch, exit 0",
          rc == 0 and "result=merged" in out and lines(out) == [f"checks=pass command=test -f base.txt && test -f app.txt "
                                                                 f"-- ran in {repo.resolve()} (the checkout holding feat/x)"]
          and merged_from_base(repo) and clean(repo), f"rc={rc} out={out}")
    repo2, _other2 = moved(base / "tmp")
    where = base / "where.txt"
    record(repo2, f"test -f base.txt && pwd -P > {where}")
    git(repo2, "switch", "-q", "main")
    rc, out = sik(repo2, "pr", "base-in", "P1")
    ran = where.read_text().strip() if where.exists() else ""
    check("pass: with the branch checked out nowhere the check runs in the temporary worktree before it is removed, and "
          "the line says so",
          rc == 0 and "sikstack-checkout-" in ran and not Path(ran).exists() and len(lines(out)) == 1
          and lines(out)[0].startswith("checks=pass command=") and "a temporary worktree, removed after" in lines(out)[0]
          and git(repo2, "rev-parse", "feat/x^2") == git(repo2, "rev-parse", "origin/main"), f"rc={rc} ran={ran} out={out}")


def case_fail(base):
    repo, _other = moved(base / "short")
    record(repo, "echo first; echo boom >&2; exit 3")
    head0 = git(repo, "rev-parse", "HEAD")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check("fail: checks=failed command=<it> exit=3 and its output (stdout and stderr), exit 1; the merge stays "
          "committed and the tree clean",
          rc == 1 and "result=merged" in out and len(lines(out)) == 1
          and lines(out)[0].startswith("checks=failed command=echo first; echo boom >&2; exit 3 exit=3 -- ran in ")
          and "  first\n  boom" in out and merged_from_base(repo) and git(repo, "rev-parse", "HEAD^1") == head0
          and clean(repo), f"rc={rc} out={out}")
    repo2, _other2 = moved(base / "long")
    record(repo2, "seq 1 50; exit 1")
    rc, out = sik(repo2, "pr", "base-in", "P1")
    shown = [ln.strip() for ln in out.splitlines() if ln.startswith("  ")]
    check("fail: a long output shows its last 30 lines, said on the checks= line",
          rc == 1 and "its output's last 30 of 50 lines:" in lines(out)[0] and shown == [str(i) for i in range(21, 51)],
          f"rc={rc} out={out}")


def case_none(base):
    repo, other = make(base)
    write(repo, "CLAUDE.md", "# rules\n\nFast check: `true`.\n")
    write(repo, "docs/AGENTS.md", "# more rules\n")
    commit(repo, "docs: rules")
    write(other, "base.txt", "from the base\n")
    push_base(other, "feat: base")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check("none: no record prints one checks=due line naming the repo's rules files and the record command, exit 0",
          rc == 0 and "result=merged" in out and len(lines(out)) == 1 and lines(out)[0].startswith("checks=due -- ")
          and "(CLAUDE.md, docs/AGENTS.md)" in lines(out)[0] and 'repo check --fast "<command>"' in lines(out)[0]
          and "--repo" not in lines(out)[0], f"rc={rc} out={out}")


def _no_run(base, name, repo, want):
    flag = base / "ran.txt"
    record(repo, f"touch {flag}")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check(f"{name}: result={want} runs no check (no checks= line, its sentinel absent)",
          rc == 0 and f"result={want}" in out and not lines(out) and not flag.exists(), f"rc={rc} out={out}")


def case_up_to_date(base):
    repo, _other = make(base)
    _no_run(base, "up-to-date", repo, "up-to-date")


def case_fast_forward(base):
    repo, other = make(base)
    write(other, "base.txt", "from the base\n")
    push_base(other, "feat: base")
    _no_run(base, "fast-forward", repo, "fast-forward")


def case_renumbered(base):
    repo, _other = make(base, start="0.43.0")
    set_version(repo, PLUGIN_JSON, "0.49.0")
    add_entry(repo, CHANGELOG, "0.49.0 — 2026-12-10", "Reserved.")
    commit(repo, "feat: reserve")
    _no_run(base, "renumbered", repo, "renumbered")


def case_land_settle(base):
    from land_test import bump, closable, land_line, run, solo, stub
    repo, other = make(base, start="0.43.0")
    green = [dict(databaseId=i, headSha=sha, headBranch="main", event=ev, workflowName=wf, status="completed",
                  conclusion="success") for i, (sha, ev, wf) in enumerate((("refs/heads/main", "push", "ci"),
                  ("refs/heads/main", "workflow_run", "publish"), ("e" * 40, "push", "ci"), ("e" * 40, "workflow_run", "publish")))]
    env = stub(base, base / "origin.git", {1: ("feat/x", "feat: one")}, runs=green)
    solo(repo, env)
    bump(repo, "0.44.0", "Branch one.")
    write(other, "base.txt", "from the base\n")
    push_base(other, "feat: base")
    flag = base / "ran.txt"
    record(repo, f"touch {flag}")
    closable(repo, env, "P1", 1)
    rc, out = run(repo, env, "close", "P1")
    check("land-settle: the close's land settles the branch by a real merge and runs no check (no checks= line, its "
          "sentinel absent)",
          land_line(out).startswith("step=land state=done") and "result=merged" in out and not lines(out)
          and not flag.exists(), f"rc={rc} out={out}")


def linked(base):
    """`moved`'s checkout linked to the local fake sikstack; returns (repo, other, the fake's process, its URL)."""
    repo, other = moved(base)
    key = "base-in-test-" + os.urandom(8).hex()
    (base / "key").write_text(key + "\n")
    os.chmod(base / "key", 0o600)
    fake = subprocess.Popen([sys.executable, str(PLUGIN / "tests" / "fake_sikstack.py"), "--dir", str(base / "fake"),
                             "--port-file", str(base / "port"), "--key-file", str(base / "key"), "--project", "proj-1",
                             "--org", "org-1", "--lifetime", "300"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV)
    try:
        for _ in range(100):
            if (base / "port").is_file() and (base / "port").read_text().strip():
                break
            time.sleep(0.1)
        url = f"http://127.0.0.1:{(base / 'port').read_text().strip()}"
        if git(repo / ".sikstack", "status", "--porcelain"):  # link takes a committed workspace
            commit(repo / ".sikstack", "chore: the phase")
        proc = subprocess.run([sys.executable, str(ENG), "link", f"{url}/projects/proj-1", "--paste-key"], cwd=str(repo),
                              input=key + "\n", capture_output=True, text=True, env=ENV)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    except BaseException:
        fake.kill()
        fake.wait()
        raise
    return repo, other, fake, url


def case_lock(base):
    repo, other, fake, url = linked(base / "a")
    try:
        second = base / "second.txt"
        # the second command's own clock: held by the lock, it is refused after 12 s, not 120
        engine = f"SIKSTACK_TEST_TIME_SCALE=0.1 {shlex.quote(sys.executable)} {shlex.quote(str(ENG))}"
        record(repo, f"{engine} phase new --phase P2 --name Second --objective toy > {second} 2>&1")
        rc, out = sik(repo, "pr", "base-in", "P1")
        said = second.read_text() if second.exists() else ""
        rcn, outn = sik(repo, "next")
        check("lock: in a linked checkout a second engine command run by the check itself is not held by base-in's lock: "
              "checks=pass, exit 0, its write made and the next command clean",
              rc == 0 and "result=merged" in out and len(lines(out)) == 1 and lines(out)[0].startswith("checks=pass ")
              and said.startswith("created phase P2") and "store=cloud" in outn and rcn == 0, f"rc={rc} out={out} / second: {said} / next: {outn}")
        write(other, "more.txt", "more\n")
        push_base(other, "feat: more")
        record(repo, f"{engine} next > {second} 2>&1 && echo free; exit 3")
        prog = ("import sys; sys.path.insert(0, sys.argv[1]); sys.argv[1:] = sys.argv[2:]; import workflow; "
                "a = workflow.build_parser().parse_args(sys.argv[1:]); a.cmd = 'pr base-in'; "
                "raise SystemExit(workflow.run(a, sys.argv[1:]))")
        proc = subprocess.run([sys.executable, "-c", prog, str(PLUGIN / "scripts"), "pr", "base-in", "P1"], cwd=str(repo),
                              capture_output=True, text=True, env=ENV)
        out = (proc.stdout + proc.stderr).strip()
        check("lock: through workflow.run, as the adapter calls it, a failing check prints checks=failed with its output "
              "and exits 1, the lock free meanwhile",
              proc.returncode == 1 and len(lines(out)) == 1 and " exit=3 -- ran in " in lines(out)[0] and "  free" in out,
              f"rc={proc.returncode} out={out}")
        flag = base / "ran.txt"
        write(other, "app.txt", "line1\nline2 base\nline3\n")
        push_base(other, "feat: conflict")
        record(repo, f"touch {flag}")
        rc, out = sik(repo, "pr", "base-in", "P1")
        check("lock: a conflict runs no check", rc == 1 and "result=aborted" in out and not lines(out) and not flag.exists(),
              f"rc={rc} out={out}")
        write(other, "app.txt", "line1\nline2\nline3\n")
        push_base(other, "revert: conflict")
        # an older engine's stamp: base-in's merge raises it, the one thing it writes in the workspace, so it has a batch
        post(url, "/_fake/write", {"path": "works/engine.json", "content": '{\n  "version": "0.82.0"\n}\n'})
        post(url, "/_fake/control", {"commit": "drop-before"})
        rc, out = sik(repo, "pr", "base-in", "P1")
        check("lock: a batch that does not land runs no check, exit 1, the merge made",
              rc == 1 and "result=merged" in out and "not in sikstack" in out and not lines(out) and not flag.exists(),
              f"rc={rc} out={out}")
    finally:
        fake.kill()
        fake.wait()


def post(url, path, body):
    request = Request(url + path, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as answer:
        answer.read()


def case_gone(base):
    repo, _other = moved(base)
    where = base / "where.txt"
    record(repo, f"pwd -P > {where}; exit 4")
    git(repo, "switch", "-q", "main")
    rc, out = sik(repo, "pr", "base-in", "P1")
    ran = Path(where.read_text().strip()) if where.exists() else None
    check("gone: a failing check in a temporary worktree exits 1 and leaves no worktree and no folder",
          rc == 1 and len(lines(out)) == 1 and " exit=4 -- ran in " in lines(out)[0] and ran is not None
          and not ran.parent.exists() and git(repo, "worktree", "list").count("\n") == 0, f"rc={rc} ran={ran} out={out}")


def case_record(base):
    repo, _other = make(base)
    rc, out = sik(repo, "repo", "check")
    check("record: bare repo check with none recorded prints fast_check=host none and how to record it",
          rc == 0 and out.startswith("fast_check=host none -- ") and 'repo check --fast "<command>"' in out, out)
    rc1, out1 = sik(repo, "repo", "check", "--fast", "make test")
    rc2, out2 = sik(repo, "repo", "check", "--fast", "make fast")
    entries = json.loads((repo / MARKER).read_text())["fast_checks"]
    check("record: --fast writes it, a second replaces it (said, one entry, repo null), the read prints it",
          rc1 == rc2 == 0 and "recorded -- written to" in out1 and "(replacing: make test)" in out2
          and out2.endswith("fast_check=host command=make fast") and len(entries) == 1
          and entries[0]["repo"] is None and entries[0]["command"] == "make fast", f"{out1} / {out2} / {entries}")
    rc, out = sik(repo, "repo", "check", "--repo", "x", "--fast", "y")
    rc3, out3 = sik(repo, "repo", "check", "--fast", "  ")
    check("record: --repo refused on a single-repo install, an empty command refused, nothing written",
          rc != 0 and "drop --repo" in out and rc3 != 0 and "needs the command" in out3
          and json.loads((repo / MARKER).read_text())["fast_checks"] == entries, f"{out} / {out3}")
    rc, out = sik(repo, "check", "--no-rebuild")
    check("record: check exits 0 with a well-formed record and no warning about it", rc == 0 and "fast_checks" not in out, out)
    data = json.loads((repo / MARKER).read_text())
    data["fast_checks"] = [{"repo": None, "command": ""}]
    (repo / MARKER).write_text(json.dumps(data, indent=2) + "\n")
    rc, out = sik(repo, "check", "--no-rebuild")
    rcn, outn = sik(repo, "next")
    rcb, outb = sik(repo, "repo", "check", "--fast", "z")
    check("record: a malformed record fails check naming it, next still runs, and repo check --fast refuses to write",
          rc == 1 and "fast_checks[0] must be an object with exactly repo, command, at" in out and rcn == 0
          and rcb != 0 and "malformed" in outb, f"check={out} / next rc={rcn} / {outb}")
    # a multi-repo host: init, repo add alpha and beta, init again (tests/smoke/08's Test 17)
    host = base / "host"
    for name in ("alpha", "beta"):
        (host / name).mkdir(parents=True)
        git(host / name, "init", "-q", "-b", "main")
        write(host / name, "CLAUDE.md" if name == "alpha" else "x.txt", "x\n")
        commit(host / name, "feat: start")
    git(host, "init", "-q", "-b", "main")
    git(host, "commit", "-q", "--allow-empty", "-m", "chore: start")
    for args in (("init",), ("repo", "add", "alpha"), ("repo", "add", "beta"), ("init",)):
        rc, out = sik(host, *args)
        assert rc == 0, out
    rc1, out1 = sik(host, "repo", "check", "--fast", "make")
    rc2, out2 = sik(host, "repo", "check", "--repo", "gamma", "--fast", "make")
    rc3, out3 = sik(host, "repo", "check", "--repo", "alpha", "--fast", "make test")
    rc4, out4 = sik(host, "repo", "check")
    rc5, out5 = sik(host, "check", "--no-rebuild")
    check("record: a multi-repo host -- --fast needs --repo, an unknown one refused, --repo alpha recorded; the bare "
          "read lists alpha's command and beta none with its rules files; check exits 0",
          rc1 != 0 and "needs --repo" in out1 and rc2 != 0 and "no registered repo" in out2 and rc3 == 0
          and "fast_check=alpha command=make test" in out4 and "fast_check=beta none -- " in out4
          and "(none found)" in out4 and "--repo beta" in out4 and rc5 == 0,
          f"{out1} / {out2} / {out3} / {out4} / {out5}")


def case_older_engine(base):
    top = git(PLUGIN, "rev-parse", "--show-toplevel", ok=False)
    rel = os.path.relpath(PLUGIN, top) if top else ""
    old = git(top, "merge-base", "HEAD", "origin/main", ok=False) if top else ""
    if not old:
        print("SKIP: older-engine -- no origin/main to read the older engine from")
        return
    tar = subprocess.run(["git", "archive", "--format=tar", old, rel], cwd=top, capture_output=True, env=ENV)
    if tar.returncode != 0:
        print(f"SKIP: older-engine -- git archive {old[:7]} {rel} failed")
        return
    dest = base / "old"
    dest.mkdir()
    with tarfile.open(fileobj=io.BytesIO(tar.stdout)) as tf:
        tf.extractall(dest)
    eng = dest / rel / "scripts" / "workflow.py"
    if "fast_checks" in eng.with_name("wf_store.py").read_text():
        print(f"SKIP: older-engine -- the engine at {old[:7]} already knows fast_checks")
        return

    def oldsik(cwd, *args):
        proc = subprocess.run([sys.executable, str(eng), *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
        return proc.returncode, (proc.stdout + proc.stderr).strip()

    repo = base / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    write(repo, "app.txt", "x\n")
    commit(repo, "chore: start")
    rc, out = oldsik(repo, "init")
    assert rc == 0, out
    stamp = next(repo.glob("**/works/engine.json"))
    stamped = stamp.read_bytes()
    rc, out = sik(repo, "repo", "check", "--fast", "true")
    assert rc == 0, out
    # The branch engine's write raised the engine stamp; once its version is above the older engine's (the phase's
    # bump), the stamp's own rule makes that engine read-only. Put the older stamp back: this case reads the key alone.
    stamp.write_bytes(stamped)
    rcc, outc = oldsik(repo, "check")
    rcn, outn = oldsik(repo, "next")
    rcp, outp = oldsik(repo, "phase", "new", "--phase", "P1", "--name", "Old", "--objective", "toy")
    hook = {"session_id": "t", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "git push origin feat/x"}, "cwd": str(repo)}
    guard = subprocess.run([sys.executable, str(dest / rel / "hooks" / "guard.py")], input=json.dumps(hook),
                           capture_output=True, text=True, env=ENV, cwd=str(repo))
    check(f"older-engine: the engine at {old[:7]} reads a marker carrying fast_checks with a warning, never a refusal "
          "(check, next and a write run; its guard allows a plain push)",
          rcc == 0 and "unknown field(s) fast_checks" in outc and rcn == 0 and rcp == 0
          and guard.returncode == 0 and '"deny"' not in guard.stdout,
          f"check rc={rcc} {outc} / next rc={rcn} {outn[-300:]} / phase rc={rcp} {outp} / guard {guard.stdout} {guard.stderr}")


CASES = (("pass", case_pass), ("fail", case_fail), ("none", case_none), ("up-to-date", case_up_to_date),
         ("fast-forward", case_fast_forward), ("renumbered", case_renumbered), ("land-settle", case_land_settle),
         ("lock", case_lock), ("gone", case_gone),
         ("record", case_record), ("older-engine", case_older_engine))

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES, prefix="base-in-checks-test-"))
