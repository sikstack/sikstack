#!/usr/bin/env python3
"""PR lifecycle edges across `phase reopen`, `phase rotate`, and `phase archive` (A108-tt: mw5g, avfv, 1rat, e3eq).

Each case runs the engine in scratch repos made with `sikstack init` (and against the local `fake_sikstack.py`
for linked/cloud checkouts; nothing leaves this machine):

1. `A108-tt/mw5g`: `phase reopen` refuses a done phase whose unmerged PR reads `state=closed` (and `--branch`
   naming a closed PR alongside an open PR), writing nothing and naming `gh pr reopen` and `pr sync <P>`;
   `review --verdict changes_requested` on a done phase with closed-only PRs refuses consistently (naming
   `gh pr reopen` and `pr sync <P>` instead of pointing straight at a refused reopen); `_pr_open_entries` still
   surfaces `state=closed` in `next`; reopening a phase with one open + one closed PR picks only the open one.
2. `A108-tt/avfv`: multi-repo `phase reopen` after `worktree teardown` clears `execution` recovers `host_branch`
   from `wf_cold.logged_events()` without `--host-branch`, in both local and linked/cloud checkouts.
3. `A108-tt/1rat`: `phase reopen` runs in place inside a done-but-unlanded worktree phase's own live checkout
   (single-repo local, multi-repo local, and linked/cloud multi-repo), keeping `execution` and lease intact,
   resetting status/review/required gate, cutting no second worktree, refusing `--worktree`/`--slug`/`--host-branch`,
   wrong repo branch, missing repo worktree, and in-progress git op; from the default checkout (local) or another
   phase's worktree, the refusal points directly into the phase's live worktree.
4. `A108-tt/e3eq`: one shared "left to close" definition (`wf_review._left_to_close_holds`) holds a done phase
   with an unopened recorded PR branch (no URL), an unrecorded product-file scope, or an unmerged PR back from
   `phase rotate`, `phase rotate --include-open-prs` (except synced `draft`/`ready` PRs with URLs), and
   `phase archive --all`, while explicit `phase archive <P>` keeps its advice-and-archive contract.
5. No PR opened: on a passed phase whose branch is not opened (an earlier PR of it merged or not) or whose PR is waived,
   `phase reopen` refuses, naming the `review --verdict changes_requested` that takes the change, which then works; from
   the default checkout of a live worktree phase no refusal names it without the way into that worktree, and one whose
   own copy is behind answers by the worktree's: the command it names is then taken where it says.

Run by smoke.sh's Test 108, or alone:

    python3 plugins/sikstack/tests/reopen_archive_test.py [<plugin folder>]
"""
from __future__ import annotations

import base64
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
FAILS = []
ENV = {}


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {detail}"))
    if not cond:
        FAILS.append(name)


def git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} in {cwd}: {proc.stderr or proc.stdout}")
    return proc.stdout.strip()


def sik(cwd: Path, *args: str, stdin: str | None = None) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, str(ENG), *args], cwd=str(cwd), capture_output=True, text=True, env=ENV,
                          input=stdin)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def must(cwd: Path, *args: str, stdin: str | None = None) -> str:
    rc, out = sik(cwd, *args, stdin=stdin)
    if rc != 0:
        raise RuntimeError(f"sikstack {' '.join(args)} in {cwd} (rc={rc}): {out}")
    return out


def read_phase(host: Path, pid: str) -> dict:
    return json.loads((host / ".sikstack" / "works" / "phases" / "active" / pid / "phase.json").read_text())


def edit_phase(host: Path, pid: str, fn) -> None:
    p = host / ".sikstack" / "works" / "phases" / "active" / pid / "phase.json"
    d = json.loads(p.read_text())
    fn(d)
    p.write_text(json.dumps(d, indent=2) + "\n")


GENERATED_DASHBOARDS = {"backlog.md", "index.json", "state.json"}


def ws_sig(host: Path) -> dict[str, str]:
    ws = host / ".sikstack" / "works"
    return {str(p.relative_to(ws)): p.read_bytes().hex()
            for p in sorted(ws.rglob("*"))
            if p.is_file() and str(p.relative_to(ws)) not in GENERATED_DASHBOARDS}


def sig_diff(a: dict[str, str], b: dict[str, str]) -> str:
    keys = sorted(set(a) | set(b))
    changed = [k for k in keys if a.get(k) != b.get(k)]
    return f"changed={changed}"


def write_pass_record(host: Path, pid: str, heads: dict[str, str], files_entry: list[dict] | None = None) -> None:
    pdir = host / ".sikstack" / "works" / "phases" / "active" / pid
    topics = pdir / "topics"
    topics.mkdir(parents=True, exist_ok=True)
    (topics / "code-read.md").write_text("# Code Read\n\nNo findings.\n")
    cr_files = files_entry or [{"path": "topics/code-read.md", "repo": r, "head": h} for r, h in heads.items()]
    rec = {"heads": heads, "rulings": [], "code_reader": {"files": cr_files}}
    (topics / "review-record.json").write_text(json.dumps(rec, indent=2) + "\n")
    (pdir / "slices" / f"{pid}.REVIEW" / "result.md").write_text("- status: done\n")
    must(host, "slice", "status", f"{pid}.REVIEW", "in_progress")  # the phase's last review: its PR may be recorded


def commit_if_dirty(cwd: Path, msg: str) -> None:
    if git(cwd, "status", "--porcelain"):
        git(cwd, "add", "-A")
        git(cwd, "commit", "-qm", msg)


def merge_phase_branch(ws_git: Path, branch: str) -> None:
    commit_if_dirty(ws_git, "chore: rebuild")
    proc = subprocess.run(["git", "merge", "-q", "--no-ff", "-m", f"merge({branch})", branch],
                          cwd=str(ws_git), capture_output=True, text=True, env=ENV)
    if proc.returncode != 0:
        git(ws_git, "checkout", "-q", "--theirs", "works/backlog.md")
        git(ws_git, "add", "-A")
        git(ws_git, "commit", "-qm", f"merge({branch})")


def init_single_host(base: Path) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    bare = base / "origin.git"
    git(base, "init", "-q", "--bare", str(bare))
    host = base / "host"
    host.mkdir()
    git(host, "init", "-q", "-b", "main")
    (host / "app.txt").write_text("base\n")
    git(host, "add", "-A")
    git(host, "commit", "-qm", "chore: init")
    git(host, "remote", "add", "origin", str(bare))
    git(host, "push", "-q", "origin", "main")
    git(host, "remote", "set-head", "origin", "main")
    must(host, "init")
    commit_if_dirty(host / ".sikstack", "chore: install")
    return host


def init_multi_host(base: Path, repos=("alpha",)) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    host = base / "host"
    host.mkdir()
    git(host, "init", "-q", "-b", "main")
    git(host, "commit", "-q", "--allow-empty", "-m", "chore: host init")
    for name in repos:
        bare = base / f"{name}.git"
        git(base, "init", "-q", "--bare", str(bare))
        rdir = host / name
        rdir.mkdir()
        git(rdir, "init", "-q", "-b", "main")
        (rdir / f"{name}.txt").write_text(f"{name}\n")
        git(rdir, "add", "-A")
        git(rdir, "commit", "-qm", f"chore: {name} init")
        git(rdir, "remote", "add", "origin", str(bare))
        git(rdir, "push", "-q", "origin", "main")
        git(rdir, "remote", "set-head", "origin", "main")
    must(host, "init")
    for name in repos:
        must(host, "repo", "add", name)
    must(host, "init")
    commit_if_dirty(host / ".sikstack", "chore: multi install")
    return host


def start_fake(tmp: Path):
    key = "reopen-test-" + os.urandom(8).hex()
    (tmp / "key").write_text(key + "\n")
    os.chmod(tmp / "key", 0o600)
    proc = subprocess.Popen(
        [sys.executable, str(PLUGIN / "tests" / "fake_sikstack.py"), "--dir", str(tmp / "fake"),
         "--port-file", str(tmp / "port"), "--key-file", str(tmp / "key"), "--project", "proj-1",
         "--org", "org-1", "--lifetime", "900"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV,
    )
    for _ in range(100):
        if (tmp / "port").is_file() and (tmp / "port").read_text().strip():
            break
        time.sleep(0.1)
    server = f"http://127.0.0.1:{(tmp / 'port').read_text().strip()}"
    return proc, server, key


def fake_file(server: str, rel: str) -> str:
    with urllib.request.urlopen(f"{server}/_fake/file?path={rel}", timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return base64.b64decode(data.get("content") or "").decode("utf-8")


def case_closed_pr_reopen(base: Path) -> None:
    """Item 1 (A108-tt/mw5g): phase reopen and review changes_requested on closed-unmerged PRs."""
    host = init_single_host(base / "mw5g")
    must(host, "phase", "new", "--phase", "P1", "--name", "Closed PR", "--objective", "toy")
    must(host, "gate", "P1", "waive", "--note", "toy")
    must(host, "slice", "status", "P1.DECOMP", "done")
    must(host, "pr", "branch", "P1", "--name", "feat/closed-one")
    (host / "app.txt").write_text("base\none\n")
    git(host, "commit", "-qam", "feat: one")
    head1 = git(host, "rev-parse", "HEAD")
    write_pass_record(host, "P1", {"host": head1})
    must(host, "pr", "record", "P1", "--url", "https://github.com/acme/toy/pull/10")
    must(host, "slice", "status", "P1.REVIEW", "in_progress")
    must(host, "review", "P1", "--verdict", "pass")
    git(host, "switch", "-q", "main")
    edit_phase(host, "P1", lambda d: d["pr"]["branches"][0].update({"state": "closed"}))
    git(host / ".sikstack", "add", "-A")
    git(host / ".sikstack", "commit", "-qm", "chore: P1 closed")

    # _pr_open_entries still surfaces state=closed in next
    rc_n, out_n = sik(host, "next")
    check("mw5g: next still surfaces state=closed via _pr_open_entries",
          rc_n == 0 and "pr_open=P1 host:feat/closed-one state=closed " in out_n, out_n)

    sig0 = ws_sig(host)
    rc_r, out_r = sik(host, "phase", "reopen", "P1", "--note", "operator-reported: fix")
    check("mw5g: phase reopen refuses state=closed PR naming gh pr reopen and pr sync without writing",
          rc_r != 0 and "state=closed" in out_r and "gh pr reopen https://github.com/acme/toy/pull/10" in out_r
          and "pr sync P1" in out_r and "nothing was written" in out_r and ws_sig(host) == sig0
          and read_phase(host, "P1")["status"] == "done", out_r)

    rc_v, out_v = sik(host, "review", "P1", "--verdict", "changes_requested", "--note", "fix")
    check("mw5g: review changes_requested on done phase with closed-only PR names gh pr reopen and pr sync",
          rc_v != 0 and "closed without merging" in out_v and "gh pr reopen https://github.com/acme/toy/pull/10" in out_v
          and "pr sync P1" in out_v and "nothing was written" in out_v and ws_sig(host) == sig0, out_v)

    # Multi-PR phase: one open (ready) + one closed -> --branch <closed> refused, bare reopen picks only open
    mhost = init_multi_host(base / "mw5g-multi", repos=("api", "web"))
    must(mhost, "phase", "new", "--phase", "P2", "--name", "Mixed PRs", "--objective", "toy")
    must(mhost, "gate", "P2", "waive", "--note", "toy")
    must(mhost, "slice", "status", "P2.DECOMP", "done")
    must(mhost, "pr", "branch", "P2", "--repo", "api", "--name", "feat/api-open")
    (mhost / "api" / "api.txt").write_text("api\nchanged\n")
    git(mhost / "api", "commit", "-qam", "feat: api")
    h_api = git(mhost / "api", "rev-parse", "HEAD")
    must(mhost, "pr", "branch", "P2", "--repo", "web", "--name", "feat/web-closed")
    (mhost / "web" / "web.txt").write_text("web\nchanged\n")
    git(mhost / "web", "commit", "-qam", "feat: web")
    h_web = git(mhost / "web", "rev-parse", "HEAD")
    write_pass_record(mhost, "P2", {"api": h_api, "web": h_web})
    must(mhost, "pr", "record", "P2", "--repo", "api", "--url", "https://github.com/acme/api/pull/21")
    must(mhost, "pr", "record", "P2", "--repo", "web", "--url", "https://github.com/acme/web/pull/22")
    must(mhost, "slice", "status", "P2.REVIEW", "in_progress")
    must(mhost, "review", "P2", "--verdict", "pass")
    git(mhost / "api", "switch", "-q", "main")
    git(mhost / "web", "switch", "-q", "main")
    edit_phase(mhost, "P2", lambda d: (
        d["pr"]["branches"][0].update({"state": "ready"}),
        d["pr"]["branches"][1].update({"state": "closed"}),
    ))
    git(mhost / ".sikstack", "add", "-A")
    git(mhost / ".sikstack", "commit", "-qm", "chore: P2 mixed")

    sig_m0 = ws_sig(mhost)
    rc_mb, out_mb = sik(mhost, "phase", "reopen", "P2", "--branch", "feat/web-closed", "--note", "operator-reported: web")
    check("mw5g: --branch naming a closed PR alongside an open PR is refused naming gh pr reopen and pr sync",
          rc_mb != 0 and "state=closed" in out_mb and "gh pr reopen https://github.com/acme/web/pull/22" in out_mb
          and "pr sync P2" in out_mb and ws_sig(mhost) == sig_m0, out_mb)

    rc_mo, out_mo = sik(mhost, "phase", "reopen", "P2", "--host-branch", "host/p2", "--note", "operator-reported: api")
    check("mw5g: reopening mixed phase without --branch picks only the open PR (excludes closed)",
          rc_mo == 0 and "reopened=P2 branch=api:feat/api-open " in out_mo and "web:feat/web-closed" not in out_mo, out_mo)


def named_command(out: str) -> list[str]:
    """The `review ... changes_requested` command a refusal names, as the words a shell gives the engine; [] for none."""
    hit = re.search(r"sikstack (review \S+ --verdict changes_requested --note \"[^\"]*\")", out)
    return shlex.split(hit.group(1).replace("<what>", "say C")) if hit else []


def reopened_by(cwd: Path, pid: str, label: str, out: str) -> None:
    """The command the refusal in `out` names, run in `cwd`: the phase takes a fix, a new pass, and `check` holds."""
    cmd = named_command(out)
    rc, got = sik(cwd, *cmd) if cmd else (1, "no command named")
    data = read_phase(cwd, pid)
    check(f"no-pr: {label}: the command it names reopens the phase, their words in review.note",
          rc == 0 and data["status"] == "in_progress" and data["review"]["status"] == "changes_requested"
          and data["review"]["note"] == "operator-reported: say C", got)


def case_change_before_a_pr(base: Path) -> None:
    """A change asked for after the pass, before a PR: phase reopen refuses, naming the command that takes it."""
    host = init_single_host(base / "no-pr")
    for pid, waived in (("P1", False), ("P2", True)):
        must(host, "phase", "new", "--phase", pid, "--name", f"No PR {pid}", "--objective", "toy")
        must(host, "gate", pid, "waive", "--note", "toy")
        must(host, "slice", "status", f"{pid}.DECOMP", "done")
        if waived:
            must(host, "pr", "record", pid, "--waive", "--note", "toy")
        else:
            must(host, "pr", "branch", pid, "--name", "feat/no-pr")
        (host / "app.txt").write_text(f"base\n{pid}\n")
        git(host, "commit", "-qam", f"feat: {pid}")
        write_pass_record(host, pid, {"host": git(host, "rev-parse", "HEAD")})
        must(host, "review", pid, "--verdict", "pass")
        sig = ws_sig(host)
        rc, out = sik(host, "phase", "reopen", pid, "--note", "operator-reported: say C")
        check(f"no-pr: phase reopen of a passed phase {'whose PR is waived' if waived else 'with no PR opened'} refuses, nothing written",
              rc != 0 and "nothing was written" in out and "own checkout" in out and ws_sig(host) == sig, out)
        reopened_by(host, pid, "waived" if waived else "not opened", out)
    # an earlier PR of the phase merged, the last branch not opened: still a change before that branch's PR
    edit_phase(host, "P1", lambda d: (d.update(status="done"), d["review"].update(status="pass"), d["pr"]["branches"].insert(0, {
        "repo": None, "branch": "feat/early", "base": "main", "url": "https://github.com/acme/toy/pull/9", "state": "merged"})))
    rc, out = sik(host, "phase", "reopen", "P1", "--note", "operator-reported: say C")
    check("no-pr: with an earlier PR merged and the last branch not opened, the same command is named",
          rc != 0 and bool(named_command(out)) and "is a new phase" not in out, out)

    # A worktree phase: the command is for its own checkout, and no refusal elsewhere sends anyone to run it there.
    whost = init_single_host(base / "no-pr-wt")
    must(whost, "phase", "new", "--phase", "P1", "--name", "Live", "--objective", "toy")
    commit_if_dirty(whost / ".sikstack", "chore: P1")
    must(whost, "worktree", "start", "P1", "--host-branch", "feat/live")
    wt = Path(read_phase(whost, "P1")["execution"]["host_worktree"])
    must(wt, "gate", "P1", "waive", "--note", "toy")
    must(wt, "slice", "status", "P1.DECOMP", "done")
    must(wt, "pr", "branch", "P1", "--name", "feat/live")
    (wt / "app.txt").write_text("base\nlive\n")
    git(wt, "commit", "-qam", "feat: live")
    write_pass_record(wt, "P1", {"host": git(wt, "rev-parse", "HEAD")})
    must(wt, "review", "P1", "--verdict", "pass")
    commit_if_dirty(wt / ".sikstack", "chore: P1 passed")
    rc_d, out_d = sik(whost, "phase", "reopen", "P1", "--note", "operator-reported: say C")
    check("no-pr: from the default checkout, its copy stale, the command it names starts in the worktree",
          rc_d != 0 and f"cd {wt} && sikstack review P1 --verdict changes_requested" in out_d, out_d)
    merge_phase_branch(whost / ".sikstack", read_phase(wt, "P1")["execution"]["branch"])
    must(whost, "worktree", "merge-finish")
    commit_if_dirty(whost / ".sikstack", "chore: integrated")
    sig_d = ws_sig(whost)
    rc_m, out_m = sik(whost, "phase", "reopen", "P1", "--note", "operator-reported: say C")
    check("no-pr: from the default checkout, its copy merged, the command it names starts in the worktree",
          rc_m != 0 and f"cd {wt} && sikstack review P1 --verdict changes_requested" in out_m and ws_sig(whost) == sig_d,
          f"{sig_diff(sig_d, ws_sig(whost))} {out_m}")
    rc_w, out_w = sik(wt, "phase", "reopen", "P1", "--note", "operator-reported: say C")
    check("no-pr: in the worktree the refusal names the command with no cd", rc_w != 0 and "cd " not in out_w, out_w)
    reopened_by(wt, "P1", "worktree", out_w)
    must(wt, "slice", "new", "--phase", "P1", "--slice", "P1.F1", "--name", "say C", "--kind", "fix")
    (wt / "app.txt").write_text("base\nC\n")
    git(wt, "commit", "-qam", "fix: say C")
    write_pass_record(wt, "P1", {"host": git(wt, "rev-parse", "HEAD")})
    rc_o, out_o = sik(wt, "review", "P1", "--verdict", "pass")
    must(wt, "slice", "status", "P1.F1", "done")
    rc_p, out_p = sik(wt, "review", "P1", "--verdict", "pass")
    rc_k, out_k = sik(wt, "check")
    check("no-pr: worktree: no pass while its fix is open, then the pass, and check holds",
          rc_o != 0 and "P1.F1 (todo)" in out_o and rc_p == rc_k == 0 and "review: pass" in out_p, out_o + out_p + out_k)


def as_named(cwd: Path, command: str) -> tuple[int, str]:
    """A command line a refusal printed, run by a shell in `cwd` exactly as printed, its placeholder filled."""
    line = command.replace("<what>", "say C").replace('"..."', '"operator-reported: say C"')
    proc = subprocess.run(["bash", "-c", f'sikstack() {{ {shlex.quote(sys.executable)} {shlex.quote(str(ENG))} "$@"; }}; {line}'],
                          cwd=str(cwd), capture_output=True, text=True, env=ENV)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def case_stale_copy_before_a_pr(base: Path) -> None:
    """From a checkout whose copy of a live worktree phase is behind, the refusal answers by the worktree's own copy."""
    host = init_single_host(base / "stale")
    trees = {}
    for pid in ("P1", "P2", "P3", "P4", "P5"):
        must(host, "phase", "new", "--phase", pid, "--name", f"Stale {pid}", "--objective", "toy")
        commit_if_dirty(host / ".sikstack", f"chore: {pid}")
        must(host, "worktree", "start", pid, "--host-branch", f"feat/{pid.lower()}")
        wt = trees[pid] = Path(read_phase(host, pid)["execution"]["host_worktree"])
        must(wt, "gate", pid, "waive", "--note", "toy")
        must(wt, "slice", "status", f"{pid}.DECOMP", "done")
        must(wt, *(("pr", "record", pid, "--waive", "--note", "toy") if pid == "P2" else ("pr", "branch", pid, "--name", f"feat/{pid.lower()}")))
        (wt / "app.txt").write_text(f"base\n{pid}\n")
        git(wt, "commit", "-qam", f"feat: {pid}")
        write_pass_record(wt, pid, {"host": git(wt, "rev-parse", "HEAD")})
        if pid == "P4":
            must(wt, "pr", "record", pid, "--url", "https://github.com/acme/toy/pull/44")
        if pid != "P5":
            must(wt, "review", pid, "--verdict", "pass")
    early = {"repo": None, "branch": "feat/early", "base": "main", "url": "https://github.com/acme/toy/pull/9", "state": "merged"}
    edit_phase(trees["P3"], "P3", lambda d: d["pr"]["branches"].insert(0, early))

    def refusal(pid: str, label: str, takes_review: bool, cwd: Path = host) -> str:
        """The command the refusal names after `cd`, checked to be the review's or phase reopen's."""
        sig, wt = ws_sig(cwd), trees[pid]
        rc, out = sik(cwd, "phase", "reopen", pid, "--note", "operator-reported: say C")
        review = f'cd {wt} && sikstack review {pid} --verdict changes_requested --note "operator-reported: <what>"'
        reopen = f'cd {wt} && sikstack phase reopen {pid} --note "..."'
        want, other = (review, reopen) if takes_review else (reopen, review)
        check(f"stale: {label}: names {'the review command' if takes_review else 'phase reopen'} in its worktree, nothing written",
              rc != 0 and want in out and other not in out and "nothing was written" in out and ws_sig(cwd) == sig, out)
        return want

    refusal("P1", "passed, no PR opened, from another phase's worktree", True, trees["P5"])
    own = trees["P1"] / ".sikstack/works/phases/active/P1/phase.json"
    kept = own.read_bytes()
    for label, content in (("cut short", kept[:40]), ("not UTF-8", b"\xff\xfe{"), ("no object", b"[]\n"), ("missing", None)):
        own.unlink()
        if content is not None:
            own.write_bytes(content)
        refusal("P1", f"the worktree's phase.json {label}", False)
        own.write_bytes(kept)
    edit_phase(trees["P1"], "P1", lambda d: d["pr"].update(branches=[early]))
    refusal("P1", "passed, every PR merged", False)
    own.write_bytes(kept)
    refusal("P5", "still in flight", False)
    for pid, label, takes_review in (("P1", "passed, no PR opened", True), ("P2", "passed, its PR waived", True),
                                     ("P3", "passed, an earlier PR merged and the last branch unopened", True),
                                     ("P4", "passed, a PR open", False)):
        rc, out = as_named(host, refusal(pid, label, takes_review))
        data = read_phase(trees[pid], pid)
        check(f"stale: {label}: the command it names is accepted as printed, and reopens the phase in its worktree",
              rc == 0 and data["status"] == "in_progress" and data["review"]["status"] == "changes_requested"
              and data["review"]["note"] == "operator-reported: say C" and read_phase(host, pid)["status"] == "planned", out)


def case_host_branch_after_teardown(base: Path) -> None:
    """Item 2 (A108-tt/avfv): multi-repo phase reopen recovers host_branch after teardown (local & linked)."""
    # (a) Local multi-repo host
    host = init_multi_host(base / "avfv-local", repos=("alpha",))
    must(host, "phase", "new", "--phase", "P1", "--name", "Teardown HB", "--objective", "toy")
    git(host / ".sikstack", "add", "-A")
    git(host / ".sikstack", "commit", "-qm", "chore: P1")
    must(host, "worktree", "start", "P1", "--host-branch", "host/p1", "--repo", "alpha=feat/p1", "--repo-base", "alpha=main")
    wt = Path(read_phase(host, "P1")["execution"]["host_worktree"])
    must(wt, "gate", "P1", "waive", "--note", "toy")
    must(wt, "slice", "status", "P1.DECOMP", "done")
    must(wt, "pr", "branch", "P1", "--repo", "alpha", "--name", "feat/p1")
    (wt / "alpha" / "alpha.txt").write_text("alpha\nv2\n")
    git(wt / "alpha", "commit", "-qam", "feat: v2")
    h1 = git(wt / "alpha", "rev-parse", "HEAD")
    write_pass_record(wt, "P1", {"alpha": h1})
    must(wt, "pr", "record", "P1", "--repo", "alpha", "--url", "https://github.com/acme/alpha/pull/1")
    must(wt, "slice", "status", "P1.REVIEW", "in_progress")
    must(wt, "review", "P1", "--verdict", "pass")
    git(wt / ".sikstack", "add", "-A")
    git(wt / ".sikstack", "commit", "-qm", "chore: P1 done")
    p_branch = read_phase(wt, "P1")["execution"]["branch"]
    merge_phase_branch(host / ".sikstack", p_branch)
    must(host, "worktree", "merge-finish")
    commit_if_dirty(host / ".sikstack", "chore: integrated")
    must(host, "worktree", "teardown", "P1")
    commit_if_dirty(host / ".sikstack", "chore: torn down")

    check("avfv-local: teardown cleared execution from phase.json",
          "execution" not in read_phase(host, "P1"), str(read_phase(host, "P1").get("execution")))
    rc, out = sik(host, "phase", "reopen", "P1", "--note", "operator-reported: fix after teardown")
    reopened = read_phase(host, "P1")
    rc_chk, out_chk = sik(host, "check")
    check("avfv-local: phase reopen without --host-branch recovers host/p1 from events and succeeds",
          rc == 0 and (reopened.get("execution") or {}).get("host_branch") == "host/p1"
          and reopened.get("status") == "in_progress" and rc_chk == 0, f"rc={rc} {out} chk={rc_chk} {out_chk}")

    # (b) Linked/cloud multi-repo host
    cbase = base / "avfv-cloud"
    cbase.mkdir()
    chost = init_multi_host(cbase, repos=("alpha",))
    fake, server, key = start_fake(cbase)
    try:
        must(chost, "link", f"{server}/projects/proj-1", "--paste-key", stdin=key + "\n")
        must(chost, "phase", "new", "--phase", "P1", "--name", "Cloud HB", "--objective", "toy")
        must(chost, "worktree", "start", "P1", "--host-branch", "host/cloud-p1", "--repo", "alpha=feat/cp1", "--repo-base", "alpha=main")
        cwt = Path(read_phase(chost, "P1")["execution"]["host_worktree"])
        must(cwt, "gate", "P1", "waive", "--note", "toy")
        must(cwt, "slice", "status", "P1.DECOMP", "done")
        must(cwt, "pr", "branch", "P1", "--repo", "alpha", "--name", "feat/cp1")
        (cwt / "alpha" / "alpha.txt").write_text("alpha\nc2\n")
        git(cwt / "alpha", "commit", "-qam", "feat: c2")
        ch1 = git(cwt / "alpha", "rev-parse", "HEAD")
        write_pass_record(cwt, "P1", {"alpha": ch1})
        must(cwt, "pr", "record", "P1", "--repo", "alpha", "--url", "https://github.com/acme/alpha/pull/2")
        must(cwt, "slice", "status", "P1.REVIEW", "in_progress")
        must(cwt, "review", "P1", "--verdict", "pass")
        must(chost, "worktree", "teardown", "P1")
        must(chost, "cold", "clear")  # force logged_events() to fetch sikstack's event log
        # Truncate local events.jsonl to prove recovery reads sikstack's event log, not just local disk
        (chost / ".sikstack" / "works" / "events.jsonl").write_text("")
        rc_c, out_c = sik(chost, "phase", "reopen", "P1", "--note", "operator-reported: cloud fix")
        p1_cloud = json.loads(fake_file(server, "works/phases/active/P1/phase.json"))
        rc_cchk, out_cchk = sik(chost, "check")
        check("avfv-cloud: linked phase reopen without --host-branch recovers host/cloud-p1 via wf_cold.logged_events",
              rc_c == 0 and (p1_cloud.get("execution") or {}).get("host_branch") == "host/cloud-p1"
              and p1_cloud.get("status") == "in_progress" and rc_cchk == 0,
              f"rc={rc_c} {out_c} chk={rc_cchk} {out_cchk}")
    finally:
        fake.terminate()
        fake.wait(timeout=10)


def case_in_place_worktree_reopen(base: Path) -> None:
    """Item 3 (A108-tt/1rat): in-place phase reopen inside a done-but-unlanded worktree (local & linked)."""
    # (a) Local multi-repo host with required gate + sibling worktree P2
    host = init_multi_host(base / "1rat-local", repos=("alpha", "beta"))
    must(host, "phase", "new", "--phase", "P1", "--name", "Live WT", "--objective", "toy")
    must(host, "phase", "new", "--phase", "P2", "--name", "Other WT", "--objective", "toy")
    git(host / ".sikstack", "add", "-A")
    git(host / ".sikstack", "commit", "-qm", "chore: P1 P2")
    must(host, "worktree", "start", "P1", "--host-branch", "host/p1", "--repo", "alpha=feat/p1", "--repo-base", "alpha=main")
    must(host, "worktree", "start", "P2", "--host-branch", "host/p2", "--repo", "beta=feat/p2", "--repo-base", "beta=main")
    wt1 = Path(read_phase(host, "P1")["execution"]["host_worktree"])
    wt2 = Path(read_phase(host, "P2")["execution"]["host_worktree"])
    must(wt1, "gate", "P1", "require")
    must(wt1, "slice", "status", "P1.DECOMP", "done")
    must(wt1, "pr", "branch", "P1", "--repo", "alpha", "--name", "feat/p1")
    (wt1 / "alpha" / "alpha.txt").write_text("alpha\nlive\n")
    git(wt1 / "alpha", "commit", "-qam", "feat: live")
    h1 = git(wt1 / "alpha", "rev-parse", "HEAD")
    write_pass_record(wt1, "P1", {"alpha": h1})
    must(wt1, "pr", "record", "P1", "--repo", "alpha", "--url", "https://github.com/acme/alpha/pull/31")
    must(wt1, "slice", "status", "P1.REVIEW", "in_progress")
    must(wt1, "gate", "P1", "open", "--walkthrough", "walk live")
    must(wt1, "gate", "P1", "clear", "--words", "looks good")
    must(wt1, "review", "P1", "--verdict", "pass")
    git(wt1 / ".sikstack", "add", "-A")
    git(wt1 / ".sikstack", "commit", "-qm", "chore: P1 done in wt")

    # C02: Pre-merge local worktree (phase.json is still 'planned' on default checkout & sibling wt2, 'done' in wt1)
    sig_pre = ws_sig(host)
    rc_pre_def, out_pre_def = sik(host, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
    check("1rat-local (C02): pre-merge default checkout refusal points into live worktree, not review changes_requested",
          rc_pre_def != 0 and str(wt1) in out_pre_def and "not merged yet" in out_pre_def
          and f"phase reopen P1" in out_pre_def
          and "review P1 --verdict changes_requested" not in out_pre_def
          and "not 'done'" not in out_pre_def
          and ws_sig(host) == sig_pre,
          f"rc={rc_pre_def} wt1={wt1} out={out_pre_def}")

    sig_pre_wt2 = ws_sig(wt2)
    rc_pre_wt2, out_pre_wt2 = sik(wt2, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
    check("1rat-local (C02): pre-merge sibling worktree refusal points into P1's live worktree, not review changes_requested",
          rc_pre_wt2 != 0 and str(wt1) in out_pre_wt2 and "not merged yet" in out_pre_wt2
          and "review P1 --verdict changes_requested" not in out_pre_wt2
          and "not 'done'" not in out_pre_wt2
          and ws_sig(wt2) == sig_pre_wt2,
          f"rc={rc_pre_wt2} wt1={wt1} out={out_pre_wt2}")

    # Non-worktree planned phase still gets the standard not-'done' refusal
    must(host, "phase", "new", "--phase", "P3", "--name", "Plain Planned", "--objective", "toy")
    commit_if_dirty(host / ".sikstack", "chore: P3")
    rc_plain, out_plain = sik(host, "phase", "reopen", "P3", "--note", "operator-reported: fix")
    check("1rat-local (C02): non-worktree planned phase keeps standard not-'done' refusal",
          rc_plain != 0 and "P3 is 'planned', not 'done'" in out_plain
          and "review P3 --verdict changes_requested" in out_plain, out_plain)

    # Now test local default checkout pointing at live wt when phase.json is done (merged onto default before teardown)
    p1_branch = read_phase(wt1, "P1")["execution"]["branch"]
    merge_phase_branch(host / ".sikstack", p1_branch)
    must(host, "worktree", "merge-finish")
    commit_if_dirty(host / ".sikstack", "chore: integrated pre-td")

    sig_def = ws_sig(host)
    rc_def, out_def = sik(host, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
    sig_def2 = ws_sig(host)
    check("1rat-local: default checkout refusal points directly into live worktree",
          rc_def != 0 and str(wt1) in out_def and "reopen it in place inside that checkout" in out_def
          and "worktree teardown P1 first" in out_def and sig_def2 == sig_def,
          f"rc={rc_def} wt1={wt1} {sig_diff(sig_def, sig_def2)} out={out_def}")

    # From another phase's worktree (wt2): merge main into P2's branch so wt2 sees P1 as done
    merge_phase_branch(wt2 / ".sikstack", "main")
    rc_other, out_other = sik(wt2, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
    check("1rat-local: another phase's worktree refuses and points to P1's live worktree",
          rc_other != 0 and str(wt1) in out_other and "not P1's worktree" in out_other, out_other)

    # Guards inside P1's own live worktree: flags refused, wrong repo branch refused, missing repo refused
    sig_wt1 = ws_sig(wt1)
    rc_fl, out_fl = sik(wt1, "phase", "reopen", "P1", "--note", "operator-reported: CI red", "--host-branch", "other")
    check("1rat-local: in-place reopen refuses --host-branch without writing",
          rc_fl != 0 and "--worktree, --slug and --host-branch" in out_fl and ws_sig(wt1) == sig_wt1, out_fl)

    git(wt1 / "alpha", "checkout", "-q", "--detach", "HEAD")
    rc_br, out_br = sik(wt1, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
    git(wt1 / "alpha", "switch", "-q", "feat/p1")
    check("1rat-local: in-place reopen refuses repo worktree off PR branch without writing",
          rc_br != 0 and "not the open PR branch feat/p1" in out_br and ws_sig(wt1) == sig_wt1, out_br)

    # Git operation in progress in repo worktree -> refused without writing
    rgit_dir = Path(git(wt1 / "alpha", "rev-parse", "--git-dir"))
    if not rgit_dir.is_absolute():
        rgit_dir = (wt1 / "alpha" / rgit_dir).resolve()
    (rgit_dir / "MERGE_HEAD").write_text(h1 + "\n")
    rc_mg, out_mg = sik(wt1, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
    (rgit_dir / "MERGE_HEAD").unlink()
    check("1rat-local: in-place reopen refuses when a merge is in progress in repo worktree",
          rc_mg != 0 and "a merge is in progress in repo alpha's worktree" in out_mg and ws_sig(wt1) == sig_wt1, out_mg)

    # Extra open PR in a repo not in this worktree set -> refused naming worktree add-repo
    p1_orig = (wt1 / ".sikstack" / "works" / "phases" / "active" / "P1" / "phase.json").read_text()
    edit_phase(wt1, "P1", lambda d: d["pr"]["branches"].append({
        "repo": "beta", "branch": "feat/p1-beta", "base": "main",
        "url": "https://github.com/acme/beta/pull/39",
        "recorded_at": "2026-12-01T00:00:00Z", "opened_at": "2026-12-01T00:00:00Z", "state": "ready",
    }))
    sig_miss = ws_sig(wt1)
    rc_ms, out_ms = sik(wt1, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
    check("1rat-local: in-place reopen refuses PR whose repo is not active in the worktree set naming worktree add-repo",
          rc_ms != 0 and "worktree add-repo P1 --repo beta=feat/p1-beta" in out_ms and ws_sig(wt1) == sig_miss, out_ms)
    (wt1 / ".sikstack" / "works" / "phases" / "active" / "P1" / "phase.json").write_text(p1_orig)

    # C06: Stamped repo with worktree=null refuses without recommending worktree add-repo
    edit_phase(wt1, "P1", lambda d: d["execution"]["repos"]["alpha"].update({"worktree": None}))
    sig_null = ws_sig(wt1)
    rc_nl, out_nl = sik(wt1, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
    check("1rat-local (C06): stamped repo with worktree=null refuses without worktree add-repo",
          rc_nl != 0 and "worktree add-repo" not in out_nl and "worktree=null" in out_nl
          and "worktree teardown P1" in out_nl and ws_sig(wt1) == sig_null, out_nl)
    (wt1 / ".sikstack" / "works" / "phases" / "active" / "P1" / "phase.json").write_text(p1_orig)

    # C06: Stamped repo whose worktree directory is missing on disk refuses without worktree add-repo,
    # names working prune+add recovery, and running that recovery restores in-place reopen
    alpha_wt = wt1 / "alpha"
    shutil.rmtree(alpha_wt)
    rc_rm, out_rm = sik(wt1, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
    check("1rat-local (C06): missing stamped repo worktree refuses without worktree add-repo and names prune+add recovery",
          rc_rm != 0 and "worktree add-repo" not in out_rm
          and str(alpha_wt) in out_rm and "missing on disk" in out_rm
          and f"git -C {host / 'alpha'} worktree prune" in out_rm
          and f"git -C {host / 'alpha'} worktree add {alpha_wt} feat/p1" in out_rm
          and "worktree teardown P1" in out_rm
          and ws_sig(wt1) == sig_wt1, out_rm)
    git(host / "alpha", "worktree", "prune")
    git(host / "alpha", "worktree", "add", str(alpha_wt), "feat/p1")

    # In-place reopen succeeds inside P1's own live worktree!
    exec_before = read_phase(wt1, "P1")["execution"]
    wt_count_before = len(git(host, "worktree", "list", "--porcelain").splitlines())
    rc_ip, out_ip = sik(wt1, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
    p1_after = read_phase(wt1, "P1")
    rev_slice = json.loads((wt1 / ".sikstack" / "works" / "phases" / "active" / "P1" / "slices" / "P1.REVIEW" / "slice.json").read_text())
    wt_count_after = len(git(host, "worktree", "list", "--porcelain").splitlines())
    rc_wchk, out_wchk = sik(wt1, "check")
    check("1rat-local: in-place reopen inside P1's live worktree succeeds, keeps execution, resets gate/review/status, cuts no second worktree",
          rc_ip == 0 and "reopen: in place" in out_ip and f"reopened=P1 branch=alpha:feat/p1 worktree={wt1}" in out_ip
          and p1_after["status"] == "in_progress"
          and p1_after["review"]["status"] == "changes_requested"
          and p1_after["review"]["fix_passes"] == 1
          and rev_slice["status"] == "changes_requested"
          and p1_after["acceptance"]["required"] is True
          and p1_after["acceptance"]["cleared_at"] is None
          and p1_after["acceptance"]["requested_at"] is None
          and p1_after["acceptance"]["walkthrough"] is None
          and "words" not in p1_after["acceptance"]
          and p1_after["execution"] == exec_before
          and wt_count_before == wt_count_after
          and rc_wchk == 0,
          f"rc={rc_ip} {out_ip}\nchk={rc_wchk} {out_wchk}\np1={json.dumps(p1_after)}")

    # C02: Inside P1's own live worktree while genuinely in_progress, keeps standard not-'done' refusal
    rc_ip_again, out_ip_again = sik(wt1, "phase", "reopen", "P1", "--note", "operator-reported: again")
    check("1rat-local (C02): inside live worktree when genuinely in_progress keeps standard not-'done' refusal",
          rc_ip_again != 0 and "P1 is 'in_progress', not 'done'" in out_ip_again
          and "review P1 --verdict changes_requested" in out_ip_again, out_ip_again)

    # (b) Single-repo local nested host in-place reopen
    shost = init_single_host(base / "1rat-single")
    must(shost, "phase", "new", "--phase", "P1", "--name", "Single WT", "--objective", "toy")
    git(shost / ".sikstack", "add", "-A")
    git(shost / ".sikstack", "commit", "-qm", "chore: P1")
    must(shost, "worktree", "start", "P1", "--host-branch", "feat/single")
    swt = Path(read_phase(shost, "P1")["execution"]["host_worktree"])
    must(swt, "gate", "P1", "waive", "--note", "toy")
    must(swt, "slice", "status", "P1.DECOMP", "done")
    must(swt, "pr", "branch", "P1", "--name", "feat/single")
    (swt / "app.txt").write_text("base\nsingle\n")
    git(swt, "commit", "-qam", "feat: single")
    sh1 = git(swt, "rev-parse", "HEAD")
    write_pass_record(swt, "P1", {"host": sh1})
    must(swt, "pr", "record", "P1", "--url", "https://github.com/acme/toy/pull/32")
    must(swt, "slice", "status", "P1.REVIEW", "in_progress")
    must(swt, "review", "P1", "--verdict", "pass")
    rc_spre, out_spre = sik(shost, "phase", "reopen", "P1", "--note", "operator-reported: fix single")
    check("1rat-single (C02): pre-merge default checkout refusal points into single-repo live worktree",
          rc_spre != 0 and str(swt) in out_spre and "not merged yet" in out_spre
          and "review P1 --verdict changes_requested" not in out_spre
          and "not 'done'" not in out_spre, out_spre)
    rc_sip, out_sip = sik(swt, "phase", "reopen", "P1", "--note", "operator-reported: fix single")
    check("1rat-single: single-repo nested worktree reopens in place cleanly",
          rc_sip == 0 and "reopen: in place" in out_sip and read_phase(swt, "P1")["status"] == "in_progress", out_sip)

    # (c) Linked/cloud multi-repo host in-place reopen (lease preserved!)
    cbase = base / "1rat-cloud"
    cbase.mkdir()
    chost = init_multi_host(cbase, repos=("alpha",))
    fake, server, key = start_fake(cbase)
    try:
        must(chost, "link", f"{server}/projects/proj-1", "--paste-key", stdin=key + "\n")
        must(chost, "phase", "new", "--phase", "P1", "--name", "Cloud Live", "--objective", "toy")
        must(chost, "worktree", "start", "P1", "--host-branch", "host/cl1", "--repo", "alpha=feat/cl1", "--repo-base", "alpha=main")
        cwt = Path(read_phase(chost, "P1")["execution"]["host_worktree"])
        must(cwt, "gate", "P1", "require")
        must(cwt, "slice", "status", "P1.DECOMP", "done")
        must(cwt, "pr", "branch", "P1", "--repo", "alpha", "--name", "feat/cl1")
        (cwt / "alpha" / "alpha.txt").write_text("alpha\ncl1\n")
        git(cwt / "alpha", "commit", "-qam", "feat: cl1")
        ch1 = git(cwt / "alpha", "rev-parse", "HEAD")
        write_pass_record(cwt, "P1", {"alpha": ch1})
        must(cwt, "pr", "record", "P1", "--repo", "alpha", "--url", "https://github.com/acme/alpha/pull/33")
        must(cwt, "slice", "status", "P1.REVIEW", "in_progress")
        must(cwt, "gate", "P1", "open", "--walkthrough", "walk cloud")
        must(cwt, "gate", "P1", "clear", "--words", "ok")
        must(cwt, "review", "P1", "--verdict", "pass")

        lease_before = json.loads(fake_file(server, "works/phases/active/P1/phase.json"))["execution"]["lease"]
        rc_cd, out_cd = sik(chost, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
        check("1rat-cloud: default checkout still refuses leased phase reopen pointing into holder checkout",
              rc_cd != 0 and f"leased to checkout {lease_before['checkout']}" in out_cd, out_cd)

        rc_cip, out_cip = sik(cwt, "phase", "reopen", "P1", "--note", "operator-reported: CI red")
        p1_server = json.loads(fake_file(server, "works/phases/active/P1/phase.json"))
        rc_cchk, out_cchk = sik(cwt, "check")
        check("1rat-cloud: in-place reopen inside leased worktree succeeds, preserves execution & lease in sikstack, resets gate",
              rc_cip == 0 and "reopen: in place" in out_cip
              and p1_server["status"] == "in_progress"
              and p1_server["review"]["status"] == "changes_requested"
              and p1_server["execution"]["lease"] == lease_before
              and p1_server["acceptance"]["cleared_at"] is None
              and rc_cchk == 0,
              f"rc={rc_cip} {out_cip}\nchk={rc_cchk} {out_cchk}\nserver={json.dumps(p1_server)}")
    finally:
        fake.terminate()
        fake.wait(timeout=10)


def case_shared_left_to_close(base: Path) -> None:
    """Item 4 (A108-tt/e3eq): one shared 'left to close' across review pass, rotate, and archive --all."""
    host = init_single_host(base / "e3eq")

    # P1: done, recorded PR branch with NO URL yet (unopened)
    must(host, "phase", "new", "--phase", "P1", "--name", "Unopened PR", "--objective", "toy")
    must(host, "gate", "P1", "waive", "--note", "toy")
    must(host, "slice", "status", "P1.DECOMP", "done")
    must(host, "pr", "branch", "P1", "--name", "feat/unopened")
    (host / "app.txt").write_text("base\np1\n")
    git(host, "commit", "-qam", "feat: p1")
    h1 = git(host, "rev-parse", "HEAD")
    write_pass_record(host, "P1", {"host": h1})
    must(host, "slice", "status", "P1.REVIEW", "in_progress")
    out_p1 = must(host, "review", "P1", "--verdict", "pass")
    check("e3eq: review pass on unopened PR branch names close P1 and no archive",
          "close P1`" in out_p1 and "phase archive" not in out_p1, out_p1)
    git(host, "switch", "-q", "main")

    # P2: done, product files in scope, NO PR branch recorded yet (unwaived)
    must(host, "phase", "new", "--phase", "P2", "--name", "No Branch", "--objective", "toy")
    must(host, "gate", "P2", "waive", "--note", "toy")
    must(host, "slice", "status", "P2.DECOMP", "done")
    (host / "p2.txt").write_text("p2\n")
    git(host, "add", "p2.txt")
    git(host, "commit", "-qm", "feat: p2")
    h2 = git(host, "rev-parse", "HEAD")
    write_pass_record(host, "P2", {"host": h2})
    must(host, "slice", "status", "P2.REVIEW", "in_progress")
    out_p2 = must(host, "review", "P2", "--verdict", "pass")
    check("e3eq: review pass on unrecorded product files names close P2 and no archive",
          "close P2`" in out_p2 and "phase archive" not in out_p2, out_p2)

    # P3: done, opened PR synced as ready
    must(host, "phase", "new", "--phase", "P3", "--name", "Ready PR", "--objective", "toy")
    must(host, "gate", "P3", "waive", "--note", "toy")
    must(host, "slice", "status", "P3.DECOMP", "done")
    must(host, "slice", "status", "P3.REVIEW", "in_progress")
    (host / ".sikstack" / "works" / "phases" / "active" / "P3" / "slices" / "P3.REVIEW" / "result.md").write_text("- status: done\n")
    must(host, "review", "P3", "--verdict", "pass")
    edit_phase(host, "P3", lambda d: d.update({
        "pr": {"branches": [{"repo": None, "branch": "feat/p3", "base": "main",
                             "url": "https://github.com/acme/toy/pull/3",
                             "recorded_at": "2026-12-01T00:00:00Z", "opened_at": "2026-12-01T00:00:00Z",
                             "state": "ready"}], "waived": None}
    }))

    # P4: done, PR waived (cleanly archivable)
    must(host, "phase", "new", "--phase", "P4", "--name", "Clean Waived", "--objective", "toy")
    must(host, "gate", "P4", "waive", "--note", "toy")
    must(host, "pr", "record", "P4", "--waive", "--note", "no PR needed")
    must(host, "slice", "status", "P4.DECOMP", "done")
    must(host, "slice", "status", "P4.REVIEW", "in_progress")
    (host / ".sikstack" / "works" / "phases" / "active" / "P4" / "slices" / "P4.REVIEW" / "result.md").write_text("- status: done\n")
    must(host, "review", "P4", "--verdict", "pass")

    active_dir = host / ".sikstack" / "works" / "phases" / "active"
    active_ids = lambda: sorted(p.name for p in active_dir.iterdir() if p.is_dir())

    # 1. Plain phase rotate archives ONLY P4
    rc_r1, out_r1 = sik(host, "phase", "rotate")
    check("e3eq: plain phase rotate archives only P4, holding P1 (unopened), P2 (unrecorded product), and P3 (ready)",
          rc_r1 == 0 and active_ids() == ["P1", "P2", "P3"], f"rc={rc_r1} active={active_ids()} {out_r1}")

    # 2. phase archive --all refuses while P1, P2, P3 have unclosed work
    rc_aa1, out_aa1 = sik(host, "phase", "archive", "--all")
    check("e3eq: phase archive --all refuses when phases have unopened/unrecorded/open PRs",
          rc_aa1 != 0 and active_ids() == ["P1", "P2", "P3"]
          and "- P1:" in out_aa1 and "- P2:" in out_aa1 and "- P3:" in out_aa1, out_aa1)

    # 3. phase rotate --include-open-prs archives ONLY P3 (synced ready), NEVER P1 (no URL) or P2 (no branch)
    rc_r2, out_r2 = sik(host, "phase", "rotate", "--include-open-prs")
    check("e3eq: phase rotate --include-open-prs archives P3 with advice and keeps P1 (unopened) and P2 (unrecorded)",
          rc_r2 == 0 and active_ids() == ["P1", "P2"]
          and "advice: P3:" in out_r2 and "advice: P1:" not in out_r2 and "advice: P2:" not in out_r2,
          f"rc={rc_r2} active={active_ids()} {out_r2}")

    # 4. phase archive --all still refuses on P1 and P2
    rc_aa2, out_aa2 = sik(host, "phase", "archive", "--all")
    check("e3eq: phase archive --all still refuses unopened P1 and unrecorded P2",
          rc_aa2 != 0 and active_ids() == ["P1", "P2"] and "not opened yet" in out_aa2, out_aa2)

    # 5. Explicit phase archive P1 keeps its advice-and-archive contract
    rc_a1, out_a1 = sik(host, "phase", "archive", "P1")
    check("e3eq: explicit phase archive P1 keeps advice-and-archive contract",
          rc_a1 == 0 and "advice: P1:" in out_a1 and "archived phase P1" in out_a1 and active_ids() == ["P2"], out_a1)

    # 6. Once P2 waives its PR, phase archive --all archives P2 cleanly
    must(host, "pr", "record", "P2", "--waive", "--note", "waived now")
    rc_aa3, out_aa3 = sik(host, "phase", "archive", "--all")
    check("e3eq: once remaining phase waives its PR, phase archive --all archives it cleanly",
          rc_aa3 == 0 and active_ids() == [] and "archived 1 phase(s):" in out_aa3, out_aa3)


def case_partial_reopen_anchors_and_pr(base: Path) -> None:
    """Partial multi-repo reopen preserves already-frozen repo_anchors across a second pass, and default-checkout
    PR commands (`pr check`, `close`'s `wf_land.verify_merged`) still resolve a recorded out-of-set PR repo."""
    rbase = base / "partial-reopen"
    rbase.mkdir(parents=True)
    host = init_multi_host(rbase, repos=("app", "other"))
    for name in ("app", "other"):
        must(host, "pr", "team", "--repo", name, "--record", "solo" if name == "app" else "team", "--evidence", "test")
    commit_if_dirty(host / ".sikstack", "chore: team modes")

    gh_bin = rbase / "gh-bin"
    gh_bin.mkdir()
    gh_cfg = rbase / "prs.json"
    (gh_bin / "gh").write_text(
        f"""#!/usr/bin/env python3
import json, sys
cfg = json.load(open({str(gh_cfg)!r}))
args = sys.argv[1:]
opt = lambda k: args[args.index(k) + 1] if k in args else None
if args[:2] == ["pr", "view"]:
    pr = cfg["prs"][args[2]]
    fields = opt("--json").split(",") if "--json" in args else list(pr)
    print(json.dumps({{k: pr.get(k) for k in fields}}))
elif args[:2] in (["pr", "checks"], ["run", "list"]):
    print("[]")
elif args[:2] == ["api", "graphql"]:
    print(json.dumps({{"data": {{"repository": {{"pullRequest": {{"timelineItems": {{"nodes": []}}}}}}}}}}))
else:
    sys.exit(9)
""",
        encoding="utf-8",
    )
    (gh_bin / "gh").chmod(0o755)
    gh_env = {**ENV, "PATH": f"{gh_bin}{os.pathsep}{ENV.get('PATH', '')}"}

    def sik_gh(cwd: Path, *args: str) -> tuple[int, str]:
        p = subprocess.run([sys.executable, str(ENG), *args], cwd=str(cwd), capture_output=True, text=True, env=gh_env)
        return p.returncode, (p.stdout + p.stderr).strip()

    must(host, "phase", "new", "--phase", "P1", "--name", "Two Repos", "--objective", "toy")
    commit_if_dirty(host / ".sikstack", "chore: P1")
    must(host, "worktree", "start", "P1", "--host-branch", "feat/p1",
         "--repo", "app=feat/app", "--repo", "other=feat/other")
    wt = Path(read_phase(host, "P1")["execution"]["host_worktree"])
    (wt / "app/a.txt").write_text("a\n")
    commit_if_dirty(wt / "app", "feat: app")
    git(wt / "app", "push", "-q", "-u", "origin", "feat/app")
    (wt / "other/o.txt").write_text("o\n")
    commit_if_dirty(wt / "other", "feat: other")
    git(wt / "other", "push", "-q", "-u", "origin", "feat/other")
    app_sha1 = git(wt / "app", "rev-parse", "HEAD")
    other_sha1 = git(wt / "other", "rev-parse", "HEAD")

    app_url = "https://github.com/acme/app/pull/1"
    other_url = "https://github.com/acme/other/pull/2"
    gh_cfg.write_text(json.dumps({"prs": {
        app_url: {"state": "OPEN", "isDraft": False, "number": 1, "url": app_url, "headRefName": "feat/app",
                  "headRefOid": app_sha1, "baseRefName": "main", "updatedAt": "2026-12-11T09:00:00Z",
                  "comments": [], "reviewDecision": None, "mergeable": "MERGEABLE", "mergedAt": None, "mergeCommit": None},
        other_url: {"state": "OPEN", "isDraft": False, "number": 2, "url": other_url, "headRefName": "feat/other",
                    "headRefOid": other_sha1, "baseRefName": "main", "updatedAt": "2026-12-11T09:00:00Z",
                    "comments": [], "reviewDecision": None, "mergeable": "MERGEABLE", "mergedAt": None, "mergeCommit": None},
    }}))
    write_pass_record(wt, "P1", {"app": app_sha1, "other": other_sha1})
    must(wt, "gate", "P1", "waive", "--note", "toy")
    must(wt, "slice", "status", "P1.DECOMP", "done")
    must(wt, "pr", "branch", "P1", "--repo", "app", "--name", "feat/app")
    must(wt, "pr", "branch", "P1", "--repo", "other", "--name", "feat/other")
    assert sik_gh(wt, "pr", "record", "P1", "--repo", "app", "--branch", "feat/app", "--url", app_url)[0] == 0
    assert sik_gh(wt, "pr", "record", "P1", "--repo", "other", "--branch", "feat/other", "--url", other_url)[0] == 0
    must(wt, "slice", "status", "P1.REVIEW", "in_progress")
    must(wt, "review", "P1", "--verdict", "pass")

    cfg = json.loads(gh_cfg.read_text())
    cfg["prs"][app_url]["state"] = "MERGED"
    cfg["prs"][app_url]["mergedAt"] = "2026-12-11T10:00:00Z"
    gh_cfg.write_text(json.dumps(cfg))
    assert sik_gh(wt, "close", "P1")[0] == 0
    rc_c1, out_c1 = sik_gh(host, "close", "P1")
    assert rc_c1 == 0 and "step=teardown state=done" in out_c1.splitlines(), out_c1
    commit_if_dirty(host / ".sikstack", "chore: close round 1")

    # Partial reopen cuts worktree set for `other` only (`app` is recorded in pr.branches with frozen anchor).
    # Unrelated commits and uncommitted edits on `app`'s main checkout must stay isolated from scope and pr branch,
    # while read-only shared-store `pr check` resolves `app` from both default checkout and inside `wt2`.
    (host / "app/unrelated_main.txt").write_text("other stream\n")
    commit_if_dirty(host / "app", "feat: unrelated main commit")
    (host / "app/dirty_main.txt").write_text("wip on main\n")
    must(host, "phase", "reopen", "P1", "--note", "team-reported: fix other")
    wt2 = Path(read_phase(host, "P1")["execution"]["host_worktree"])
    rc_sc, out_sc = sik(host, "phase", "scope", "P1", "--json")
    sc = json.loads(out_sc) if rc_sc == 0 else {}
    sc_files = {f["path"] for f in sc.get("files", [])}
    sc_unc = {f["path"] for f in sc.get("uncommitted", [])}
    check("partial-reopen: default-checkout phase scope does not leak out-of-set main checkout commits or dirty files",
          rc_sc == 0 and "app/unrelated_main.txt" not in sc_files and "app/dirty_main.txt" not in sc_unc, out_sc)
    rc_br, out_br = sik(host, "pr", "branch", "P1", "--repo", "app", "--name", "feat/hijack-partial")
    check("partial-reopen: default-checkout pr branch refuses owned out-of-set repo and leaves main checkout on main",
          rc_br != 0 and git(host / "app", "branch", "--show-current") == "main", out_br)
    rc_chk, out_chk = sik(host, "pr", "check", "P1", "--repo", "app")
    rc_chk_wt, out_chk_wt = sik(wt2, "pr", "check", "P1", "--repo", "app")
    check("partial-reopen: pr check resolves recorded out-of-set PR repo from both default checkout and worktree",
          rc_chk == 0 and "not in this worktree set" not in out_chk and "size=unknown" not in out_chk
          and rc_chk_wt == 0 and "not in this worktree set" not in out_chk_wt and "size=unknown" not in out_chk_wt,
          out_chk + "\n--\n" + out_chk_wt)

    (wt2 / "other/o2.txt").write_text("fix\n")
    commit_if_dirty(wt2 / "other", "fix: other")
    other_sha2 = git(wt2 / "other", "rev-parse", "HEAD")
    cfg = json.loads(gh_cfg.read_text())
    cfg["prs"][other_url]["headRefOid"] = other_sha2
    gh_cfg.write_text(json.dumps(cfg))
    write_pass_record(wt2, "P1", {"other": other_sha2})
    assert sik_gh(wt2, "pr", "record", "P1", "--repo", "other", "--branch", "feat/other", "--url", other_url)[0] == 0
    must(wt2, "slice", "status", "P1.REVIEW", "in_progress")
    must(wt2, "review", "P1", "--verdict", "pass")

    app_anchor = (read_phase(wt2, "P1").get("repo_anchors") or {}).get("app")
    check("partial-reopen: second review pass preserves already-frozen repo_anchors.app",
          isinstance(app_anchor, dict) and app_anchor.get("review_pass") == app_sha1, repr(app_anchor))

    # Pending landing record on merged solo `app` must stop `wt2` before commit-pass AND stop `host` before merge.
    gdir = Path(git(host / "app", "rev-parse", "--git-common-dir"))
    if not gdir.is_absolute():
        gdir = (host / "app" / gdir).resolve()
    (gdir / "sikstack-land.1.pending").write_text(json.dumps({
        "number": 1, "url": app_url, "base": "main", "merge": "0" * 40,
        "pid": 1, "host": "test", "at": "2026-12-11T10:00:00Z",
        "pairs": [{"version_file": "v.json", "changelog": "CHANGELOG.md", "new": "1.0.0"}],
    }))
    rc_wt_c, out_wt_c = sik_gh(wt2, "close", "P1")
    check("partial-reopen: worktree close catches pending landing record on out-of-set PR repo before commit-pass",
          rc_wt_c == 0 and "step=land state=stop" in out_wt_c.splitlines()
          and not any(ln.startswith("step=commit-pass state=done") for ln in out_wt_c.splitlines()), out_wt_c)
    ws_before = git(host / ".sikstack", "rev-parse", "HEAD")
    rc_c2, out_c2 = sik_gh(host, "close", "P1")
    ws_after = git(host / ".sikstack", "rev-parse", "HEAD")
    check("partial-reopen: default-checkout close does not merge before worktree commits pass",
          ws_after == ws_before and not any(ln.startswith("step=merge state=done") for ln in out_c2.splitlines()),
          f"rc={rc_c2}\n{out_c2}")
    # Even if the pass is committed on the phase branch, default-checkout close still catches the pending
    # landing record BEFORE merging the phase branch into main.
    commit_if_dirty(wt2 / ".sikstack", "chore: pass on branch")
    rc_c3, out_c3 = sik_gh(host, "close", "P1")
    ws_after3 = git(host / ".sikstack", "rev-parse", "HEAD")
    check("partial-reopen: default-checkout close catches pending landing record on out-of-set PR repo before merging",
          rc_c3 == 0 and "step=land state=stop" in out_c3.splitlines() and ws_after3 == ws_before
          and not any(ln.startswith("step=merge state=done") for ln in out_c3.splitlines()), out_c3)


def main() -> int:
    global ENV
    tmp = Path(tempfile.mkdtemp(prefix="sikstack-reopen-archive-")).resolve()
    try:
        home = tmp / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV = {k: v for k, v in os.environ.items()
               if not k.startswith(("CLAUDE", "ANTHROPIC_", "SIKSTACK_")) and k not in ("WORKFLOW_CMD", "GIT_DIR", "GIT_WORK_TREE")}
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   XDG_CONFIG_HOME=str(tmp / "xdg"), CLAUDE_CONFIG_DIR=str(home / "claude"),
                   PYTHONDONTWRITEBYTECODE="1",
                   # the default checkout's refresh in the foreground: detached, it rewrites the dashboards between
                   # merge_phase_branch's commit and its merge, which git then refuses to start
                   SIKSTACK_REFRESH_SYNC="1")
        case_closed_pr_reopen(tmp)
        case_change_before_a_pr(tmp)
        case_stale_copy_before_a_pr(tmp)
        case_host_branch_after_teardown(tmp)
        case_in_place_worktree_reopen(tmp)
        case_shared_left_to_close(tmp)
        case_partial_reopen_anchors_and_pr(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
