#!/usr/bin/env python3
"""`phase archive <P> --force --words "<words>"`: a phase the operator ends as it stands. In scratch repos made with
`sikstack init`, each with a local bare origin, a stub `gh` that logs every call, and the local fake sikstack for the
linked ones (nothing leaves this machine):

- local: each refusal writes nothing; the words are stored byte for byte beside what was not done; `status`, `review`
  and the gate stay as they were; `check` holds, `next` drops the phase, `find` finds it by the words; `phase restore`
  gives the phase.json back byte for byte and keeps the words in its event; a plain `--force` stores no block;
- what the record cannot say is named: a slice, a gate, a pr block that cannot be read, product files on no recorded
  branch;
- a worktree phase, typed in the set and in the main checkout: the same record, the set removed, each branch with
  commits kept; a refusal leaves the set, and the rerun line it prints gives the shell the same words back;
- linked, on the default stream and in a worktree phase: sikstack holds the same record;
- the agenda: only a phase archived after a pass reads done, and an archived one never makes it In progress;
- the guard (hooks/guard_hold.py), asked for a push, a draft, a Ready and a merge in each state: refused while the phase is
  active, let go once it is ended, from a plain checkout, the main checkout of a former worktree phase and a host with
  several repos, linked too; refused again after `phase restore`; another active phase's branch stays refused throughout.
  The archive's output says that nothing of the phase holds the work, a phase that had passed included.

Every case compares the origins' refs, the local branches and the stub `gh`'s log before and after.

    python3 plugins/sikstack/tests/close_as_it_stands_test.py [<plugin folder>]
"""
from __future__ import annotations

import base64
import json
import os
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
KEY = "closed_as_it_stands"
# a leading dash, both quotes, a newline, Korean, what a shell would expand, and spaces at the end
WORDS = "- it's \"done enough\", $HOME `id` \\ stop\n여기서 그만 zanzibar  "
PR1 = "https://github.com/acme/toy/pull/1"


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {detail}"))
    if not cond:
        FAILS.append(name)


def git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} in {cwd}: {proc.stderr or proc.stdout}")
    return proc.stdout.strip()


def sik(cwd: Path, *args: str, stdin=None, **env: str) -> tuple:
    proc = subprocess.run([sys.executable, str(ENG), *args], cwd=str(cwd), capture_output=True, encoding="utf-8",
                          env={**ENV, **env}, input=stdin)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def must(cwd: Path, *args: str, stdin=None) -> str:
    rc, out = sik(cwd, *args, stdin=stdin)
    if rc != 0:
        raise RuntimeError(f"sikstack {' '.join(args)} in {cwd} (rc={rc}): {out}")
    return out


def commit(cwd: Path, msg: str) -> None:
    if git(cwd, "status", "--porcelain"):
        git(cwd, "add", "-A")
        git(cwd, "commit", "-qm", msg)


def active(host: Path, pid: str) -> Path:
    return host / ".sikstack/works/phases/active" / pid


def edit(path: Path, fn) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def archived(host: Path, pid: str) -> dict:
    """The newest archived phase.json of `pid` on this disk, or {}."""
    found = sorted((host / ".sikstack/works/phases/archived").glob(f"*_{pid}_*/phase.json"))
    return json.loads(found[-1].read_text(encoding="utf-8")) if found else {}


def last_event(host: Path, kind: str, log=None) -> dict:
    """The newest event of `kind`, in the log on this disk or in `log`'s text (sikstack's, linked)."""
    text = (host / ".sikstack/works/events.jsonl").read_text(encoding="utf-8") if log is None else log
    rows = [json.loads(line) for line in text.splitlines()]
    return next((row for row in reversed(rows) if row["type"] == kind), {})


def tree(top: Path, but=()) -> dict:
    """Every file under `top` but git's own folders, the lock a command takes and the names in `but`, by its bytes."""
    return {str(p.relative_to(top)): p.read_bytes() for p in sorted(top.rglob("*"))
            if p.is_file() and ".git" not in p.relative_to(top).parts and p.suffix != ".lock" and p.name not in but}


def outside(base: Path) -> tuple:
    """What a close may not touch: each bare origin's refs and the stub gh's log."""
    refs = {bare.name: git(bare, "for-each-ref", "--format=%(refname) %(objectname)") for bare in sorted(base.glob("*.git"))}
    log = Path(ENV["GH_LOG"])
    return refs, log.read_text() if log.exists() else ""


def shell_words(text: str, start: str) -> list:
    """What a shell gives `sikstack` for the command that begins `start` in `text` and ends the text or its line."""
    at = text.find(start)
    if at < 0:
        return []
    proc = subprocess.run(["sh", "-c", "sikstack() { printf '%s\\0' \"$@\"; exit; }\n" + text[at:]], capture_output=True,
                          encoding="utf-8", env=ENV)
    return proc.stdout.split("\0")[:-1]


def guard(cwd: Path, command: str) -> tuple:
    """(deny | advice | pass, the guard's text) for a Bash call of the main session in `cwd`."""
    hook = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(cwd), "tool_input": {"command": command}}
    out = subprocess.run([sys.executable, str(PLUGIN / "hooks/guard.py")], input=json.dumps(hook), capture_output=True,
                         encoding="utf-8", env=ENV, cwd=str(cwd)).stdout.strip()
    said = json.loads(out)["hookSpecificOutput"] if out else {}
    return said.get("permissionDecision") or ("advice" if said else "pass"), said.get("permissionDecisionReason") or ""


def asked(name: str, cwd: Path, want: str, commands, *says: str) -> None:
    """Each of `commands` gets the decision `want` in `cwd`, its text holding every one of `says`."""
    got = {command: guard(cwd, command) for command in commands}
    wrong = {c: g for c, g in got.items() if g[0] != want or not all(word in g[1] for word in says)}
    check(name, not wrong, str(wrong))


def sends(branch: str, pr: str = "") -> list:
    """A push, a draft, a Ready and a merge that name `branch` (or, the last two, its pull request `pr`)."""
    return [f"git push -u origin {branch}", f"gh pr create --draft --base main --head {branch}",
            f"gh pr ready {pr or branch}", f"gh pr merge {pr or branch} --squash"]


# the archive's one line on the guard, the same in every state
FREE = ("not held: with the phase archived, nothing of it refuses a push, a pull request, Ready or a merge of this work; each still "
        "needs the operator's word; sikstack phase restore <P> brings the phase back, with any hold of its own")


def make_host(base: Path, repos=()) -> Path:
    """A host with its bare origin (single repo), or with each of `repos` registered, each with its own."""
    host = base / "host"
    for name in repos or ("",):
        top, bare = host / name, base / f"{name or 'origin'}.git"
        top.mkdir(parents=True)
        git(base, "init", "-q", "--bare", str(bare))
        git(top, "init", "-q", "-b", "main")
        (top / "app.txt").write_text("base\n")
        git(top, "add", "-A")
        git(top, "commit", "-qm", "chore: init")
        git(top, "remote", "add", "origin", str(bare))
        git(top, "push", "-q", "origin", "main")
        git(top, "remote", "set-head", "origin", "main")
    if repos:
        git(host, "init", "-q", "-b", "main")
        git(host, "commit", "-q", "--allow-empty", "-m", "chore: host")
    must(host, "init")
    for name in repos:
        must(host, "repo", "add", name)
        with (host / ".git/info/exclude").open("a") as exclude:
            exclude.write(f"/{name}/\n")
    commit(host / ".sikstack", "chore: install")
    return host


def new_phase(host: Path, pid: str, *more: str) -> None:
    must(host, "phase", "new", "--phase", pid, "--name", f"Toy {pid}", "--objective", "toy", *more)
    commit(host / ".sikstack", f"chore: {pid}")


def half_done(host: Path, pid: str) -> None:
    """The gate required, DECOMP and S1 done, S2 open, no review."""
    must(host, "gate", pid, "require")
    for sid, status in (("S1", "done"), ("S2", None)):
        must(host, "slice", "new", "--phase", pid, "--slice", f"{pid}.{sid}", "--name", f"part {sid}")
        if status:
            must(host, "slice", "start", f"{pid}.{sid}")
            must(host, "slice", "status", f"{pid}.{sid}", status)
    must(host, "slice", "status", f"{pid}.DECOMP", "done")


def work(repo: Path, text: str) -> None:
    (repo / "app.txt").write_text(f"base\n{text}\n")
    git(repo, "commit", "-qam", f"feat: {text}")


def slices_left(pid: str) -> list:
    return [f"slice {pid}.S2 (part S2): todo", f"slice {pid}.REVIEW (phase review): todo", "review: pending, not passed",
            "acceptance gate: required, not cleared"]


def case_local(base: Path) -> None:
    host = make_host(base)
    must(host, "agenda-add", "--id", "A1-aa", "--title", "Toy", "--author", "person:t")
    new_phase(host, "P1", "--agenda", "A1-aa")
    half_done(host, "P1")
    must(host, "pr", "branch", "P1", "--name", "feat/one")
    work(host, "one")
    must(host, "pr", "branch", "P1", "--name", "feat/two")
    work(host, "two")
    edit(active(host, "P1") / "phase.json", lambda d: d["pr"]["branches"][0].update(
        url=PR1, opened_at="2026-01-01T00:00:00+00:00", state="draft", synced_at="2026-01-02T00:00:00+00:00"))
    must(host, "check")
    commit(host / ".sikstack", "chore: P1 half done")
    was, branches, far = (active(host, "P1") / "phase.json").read_bytes(), git(host, "branch", "--list"), outside(base)

    for label, args, named in (
            ("no --force", ("P1", "--words", WORDS), "goes with --force"),
            ("empty words", ("P1", "--force", "--words", ""), "literal words"),
            ("only spaces", ("P1", "--force", "--words", " \n "), "literal words"),
            ("--all", ("--all", "--force", "--words", "stop"), "never --all"),
            ("--all, no --force", ("--all", "--words", "stop"), "never --all")):
        before = tree(host)
        rc, out = sik(host, "phase", "archive", *args)
        check(f"local: --words refused with {label}, nothing written",
              rc == 1 and named in out and "nothing was written" in out and tree(host) == before, f"rc={rc} {out}")
    before = tree(host)
    rc, out = sik(host, "phase", "rotate", "--words", "stop")
    check("local: phase rotate takes no --words", rc == 2 and tree(host) == before, f"rc={rc} {out}")

    rc, out = sik(host, "phase", "archive", "P1", "--force", f"--words={WORDS}")
    data = archived(host, "P1")
    block = data.pop(KEY, {})
    left = [*slices_left("P1"),
            f"PR host:feat/one ({PR1}): draft, not merged, when last read 2026-01-02T00:00:00+00:00",
            "branch host:feat/two: no PR opened"]
    check("local: the words are stored byte for byte, with the time", rc == 0 and block.get("words") == WORDS
          and str(block.get("at"))[:2] == "20", f"rc={rc} {out} {block}")
    check("local: what was not done, computed", block.get("not_done") == left, str(block.get("not_done")))
    check("local: each unmerged recorded branch is stored", block.get("branches") == [
        {"repo": None, "branch": "feat/one", "url": PR1}, {"repo": None, "branch": "feat/two", "url": None}], str(block))
    check("local: nothing else of the phase changed: no pass, no cleared gate", data == json.loads(was), str(data))
    check("local: the output holds the words, every line not done, and each branch and PR left as it is",
          all(line in out for line in [*WORDS.rstrip().splitlines(), *left]) and "no pass was recorded" in out
          and f"left as it is: host:feat/one ({PR1}), host:feat/two (no PR opened)\n{FREE}\n" in out, out)
    check("local: the origin, the stub gh's log and the local branches are as before",
          outside(base) == far and git(host, "branch", "--list") == branches, f"{outside(base)} {git(host, 'branch', '--list')}")
    rc_c, out_c = sik(host, "check", "--no-rebuild")
    out_n, out_f = must(host, "next"), must(host, "find", "zanzibar", "그만")
    check("local: check holds, next no longer lists it, find finds it by the words and shows them",
          rc_c == 0 and "P1" not in out_n and out_f.startswith("P1  phase") and "closed as it stands: - it's" in out_f, out_c + out_n + out_f)
    show, listed = must(host, "agenda-show", "A1-aa"), must(host, "agenda")
    check("local: its agenda calls it not finished, counts it as not done and is not In progress",
          "phases: P1 (archived, not finished)" in show and "0 of 1 phase done" in listed and "In progress" not in show + listed,
          show + listed)

    commit(host / ".sikstack", "chore: P1 closed")
    out = must(host, "phase", "restore", "P1")
    check("local: restore gives phase.json back byte for byte, its event keeps the block, and find has no words left",
          (active(host, "P1") / "phase.json").read_bytes() == was and last_event(host, "phase_restored").get(KEY) == block
          and "kept in the phase_restored event" in out and "no record holds" in must(host, "find", "zanzibar"), out)
    # an engine older than the block restores the phase with it still on: a later archive never claims those words
    edit(active(host, "P1") / "phase.json", lambda d: d.update({KEY: block}))
    rc, out = sik(host, "phase", "archive", "P1", "--force")
    check("local: a plain --force prints its one line and stores no block, an old one moved to its event",
          rc == 0 and len(out.splitlines()) == 1 and out.startswith("archived phase P1: ") and KEY not in archived(host, "P1")
          and last_event(host, "phase_archived").get(f"earlier_{KEY}") == block, out)


def case_unreadable(base: Path) -> None:
    host = make_host(base)
    new_phase(host, "P1")
    must(host, "slice", "status", "P1.DECOMP", "done")
    work(host, "on no recorded branch")
    rc, out = sik(host, "phase", "archive", "P1", "--force", "--words", "stop", PYTHONIOENCODING="ascii")
    block = archived(host, "P1").get(KEY, {})
    check("unrecorded: product files on no recorded branch are named, the undeclared gate too, and the output says no branch is known",
          rc == 0 and block.get("not_done") == [
              "slice P1.REVIEW (phase review): todo", "review: pending, not passed", "acceptance gate: never declared",
              "product files, no branch recorded for them: 1 changed product file(s) in the host: app.txt"]
          and block.get("branches") == [] and f"no branch of its work is recorded, so none can be named\n{FREE}\n" in out,
          f"rc={rc} {out} {block}")
    new_phase(host, "P2")
    edit(active(host, "P2") / "phase.json", lambda d: d.update(pr={"branches": "?"}, acceptance="?", review="?"))
    (active(host, "P2") / "slices/P2.DECOMP/slice.json").write_text("{ not json")
    (active(host, "P2") / "slices/P2.S9").mkdir()
    (active(host, "P2") / "slices/P2.S9/plan.md").write_text("a plan\n")
    rc, out = sik(host, "phase", "archive", "P2", "--force", "--words", "그만", PYTHONIOENCODING="ascii")
    block = archived(host, "P2").get(KEY, {})
    check("unreadable: each slice, the review, the gate and the pr block that cannot be read is named; an ASCII terminal does not stop it",
          rc == 0 and block.get("words") == "그만" and block.get("not_done") == [
              "slice P2.REVIEW (phase review): todo", "slice P2.DECOMP: its slice.json could not be read",
              "slice P2.S9: its slice.json could not be read", "review: its record could not be read",
              "acceptance gate: its record could not be read",
              "pull requests: the record of its branches could not be read"], f"rc={rc} {out} {block}")


def case_guard(base: Path) -> None:
    host = make_host(base)
    index = host / ".sikstack/works/index.json"
    new_phase(host, "P1")
    half_done(host, "P1")
    must(host, "pr", "branch", "P1", "--name", "feat/one")
    work(host, "one")
    must(host, "pr", "branch", "P1", "--name", "feat/two")
    work(host, "two")
    edit(active(host, "P1") / "phase.json", lambda d: d["pr"]["branches"][0].update(url=PR1, opened_at="2026-01-01T00:00:00+00:00"))
    git(host, "switch", "-q", "main")
    named = [*sends("feat/one", PR1), "gh pr merge 1", "gh pr ready feat/one", *sends("feat/two"), "git push origin feat/one:main",
             "git push --all origin", f"git -C {host} push origin feat/one", "git switch feat/one && gh pr merge --squash",
             "gh pr checkout 1 && gh pr ready"]
    here = ["git push", "git push origin HEAD", "git push origin $(git rev-parse --abbrev-ref HEAD)", "gh pr create --draft --title t",
            "gh pr ready", "gh pr merge --squash"]

    def every(state: str, want: str, *says: str) -> None:
        asked(f"guard: {state}: by name, {want}", host, want, named, *says)
        git(host, "switch", "-q", "feat/one")
        asked(f"guard: {state}: checked out, {want}", host, want, here, *says)
        git(host, "switch", "-q", "main")

    every("active and not reviewed", "deny", "P1", "review has not passed")
    must(host, "phase", "archive", "P1", "--force", "--words", "stop here")
    every("ended as it stood", "pass")

    # a branch build of this release kept a list there: dropped by the next rebuild, and never read
    old = [{"phase": "P1", "since": "2026-01-01T00:00:00+00:00", "repo": None, "branch": "feat/one", "url": PR1}]
    edit(index, lambda d: d.update(held_branches=old))
    every("a held_branches key left in the index", "pass")
    must(host, "check")
    check("guard: the next rebuild drops the key, and check holds", "held_branches" not in json.loads(index.read_text(encoding="utf-8")))

    must(host, "phase", "restore", "P1")
    every("restored", "deny", "P1", "review has not passed")
    must(host, "phase", "archive", "P1", "--force")
    every("archived by a plain --force", "pass")

    edit(index, lambda d: d.update(held_branches=old))
    (host / ".sikstack/works/phases/active").rmdir()  # as git leaves it in a checkout that took in the archive
    every("no active/ folder", "pass")
    (host / ".sikstack/works/phases/active").mkdir()

    must(host, "phase", "restore", "P1")
    new_phase(host, "P2")
    must(host, "slice", "start", "P2.DECOMP")
    must(host, "pr", "branch", "P2", "--name", "feat/other")
    work(host, "other")
    git(host, "switch", "-q", "main")
    must(host, "phase", "archive", "P1", "--force", "--words", "stop here")
    asked("guard: with another phase active, the ended one's branches pass", host, "pass", [*sends("feat/one", PR1), *sends("feat/two")])
    asked("guard: and the active one's is still refused", host, "deny", sends("feat/other"), "P2", "review has not passed")


def case_passed(base: Path) -> None:
    """A phase that had passed, and one the guard never held (no stamp): the line is true of each, ended and restored."""
    host = make_host(base)
    for pid, branch in (("P1", "feat/passed"), ("P2", "feat/legacy")):
        git(host, "switch", "-q", "main")
        new_phase(host, pid)
        must(host, "gate", pid, "waive", "--note", "toy")
        must(host, "slice", "status", f"{pid}.DECOMP", "done")
        must(host, "pr", "branch", pid, "--name", branch)
        if pid == "P1":
            must(host, "review", pid, "--verdict", "pass")
        else:
            edit(active(host, pid) / "phase.json", lambda d: d.pop("pass_record"))
        work(host, pid)
        asked(f"passed: {branch} passes before it is ended", host, "pass", sends(branch))
        out = must(host, "phase", "archive", pid, "--force", "--words", "stop here")
        check(f"passed: {branch}: the same line", f"left as it is: host:{branch} (no PR opened)\n{FREE}\n" in out, out)
        asked(f"passed: {branch} passes after it", host, "pass", sends(branch))
        commit(host / ".sikstack", f"chore: {pid} ended")
        must(host, "phase", "restore", pid)
        asked(f"passed: {branch} passes once restored", host, "pass", sends(branch))
        must(host, "phase", "archive", pid, "--force")


def case_agenda(base: Path) -> None:
    host = make_host(base)
    must(host, "agenda-add", "--id", "A1-aa", "--title", "Toy", "--author", "person:t")
    for pid in ("P1", "P2", "P3"):
        new_phase(host, pid, "--agenda", "A1-aa")
    must(host, "gate", "P1", "waive", "--note", "toy")
    must(host, "slice", "status", "P1.DECOMP", "done")
    must(host, "review", "P1", "--verdict", "pass")
    must(host, "phase", "archive", "P1")
    must(host, "slice", "start", "P2.DECOMP")
    must(host, "phase", "archive", "P2", "--force")
    check("agenda: an active phase still makes it In progress", "In progress" in must(host, "agenda"))
    must(host, "phase", "archive", "P3", "--force")
    show, listed = must(host, "agenda-show", "A1-aa"), must(host, "agenda")
    row = json.loads((host / ".sikstack/works/index.json").read_text(encoding="utf-8"))["agenda"][0]
    check("agenda: passed reads done; started and never started, archived with no words, each as what it was; one of three counted, Open",
          "phases: P1 (done), P2 (archived, not finished), P3 (archived while still planned)" in show
          and "1 of 3 phases done" in listed and "A1-aa  Open" in listed and row["phases_done"] == 1
          and row["shown_status"] == "Open", show + listed + str(row))


def case_worktree(base: Path) -> None:
    host = make_host(base)
    new_phase(host, "P1")
    must(host, "worktree", "start", "P1", "--host-branch", "feat/one")
    wt = Path(json.loads((active(host, "P1") / "phase.json").read_text())["execution"]["host_worktree"])
    half_done(wt, "P1")
    must(wt, "pr", "branch", "P1", "--name", "feat/one")
    work(wt, "one")
    # the state is not committed: refused, nothing removed, the rerun line carrying the words
    # the default checkout's dashboards follow the worktree from a detached process, at any moment
    dashboards = ("backlog.md", "agenda.md", "index.json", "state.json")
    before, far, branches = tree(host, dashboards), outside(base), git(host, "branch", "--format=%(refname) %(objectname)")
    for label, cwd in (("the main checkout", host), ("the worktree", wt)):
        rc, out = sik(cwd, "phase", "archive", "P1", "--force", f"--words={WORDS}")
        got = shell_words(out.split("\n    If this looks")[0].split("\nIf this looks")[0], "sikstack phase archive P1 --force")
        check(f"worktree: uncommitted state typed in {label}: refused, the set and the record as they were",
              rc != 0 and "nothing was removed" in out and tree(host, dashboards) == before and wt.is_dir(), f"rc={rc} {out}")
        check(f"worktree: its rerun line, from {label}, gives the shell the same words",
              got == ["phase", "archive", "P1", "--force", f"--words={WORDS}"], f"{got} {out}")
    commit(wt / ".sikstack", "chore: P1 half done")
    asked("worktree: active: its branch is refused from the main checkout", host, "deny", sends("feat/one"), "P1", "review has not passed")
    was = json.loads((active(wt, "P1") / "phase.json").read_text(encoding="utf-8"))
    git(host, "worktree", "lock", str(wt))  # the retire fails half way: the line that resumes it carries them too
    rc, out = sik(host, "phase", "archive", "P1", "--force", f"--words={WORDS}")
    check("worktree: a retire that fails after a removal names the words in the line that resumes it",
          rc != 0 and f"phase archive P1 --force --words='" in out and "(it resumes)" in out and active(host, "P1").is_dir(), out)
    git(host, "worktree", "unlock", str(wt))
    rc, out = sik(wt, "phase", "archive", "P1", "--force", f"--words={WORDS}")
    data = archived(host, "P1")
    block = data.pop(KEY, {})
    was.pop("execution")
    check("worktree: typed in the set: the words, what was not done by the phase's own record, its branch",
          rc == 0 and block.get("words") == WORDS and block.get("not_done") == [*slices_left("P1"), "branch host:feat/one: no PR opened"]
          and block.get("branches") == [{"repo": None, "branch": "feat/one", "url": None}] and data == was, f"rc={rc} {out} {block}")
    kept = git(host, "branch", "--format=%(refname) %(objectname)")
    check("worktree: the set is gone, its branches and the origin as they were, no gh call",
          not wt.exists() and kept == branches and outside(base) == far and "phase/P1-" in git(host / ".sikstack", "branch", "--list"), kept)
    check("worktree: the output says that nothing holds the work", FREE in out, out)
    asked("worktree: ended: its branch passes from the main checkout", host, "pass", sends("feat/one"))
    commit(host / ".sikstack", "chore: P1 closed")
    must(host, "phase", "restore", "P1")
    check("worktree: restore brings the phase back without the block",
          json.loads((active(host, "P1") / "phase.json").read_text(encoding="utf-8")) == was
          and last_event(host, "phase_restored").get(KEY) == block)
    asked("worktree: restored: refused by name again", host, "deny", sends("feat/one"), "P1", "review has not passed")
    git(host, "switch", "-q", "feat/one")
    asked("worktree: restored: and with the branch checked out", host, "deny", ["git push", "gh pr merge --squash"], "review has not passed")


def case_set(base: Path) -> None:
    """A multi-repo set: a repo's branch with commits and no PR recorded, an empty one, and one recorded and opened."""
    host = make_host(base, repos=("alpha", "beta", "gamma"))
    new_phase(host, "P1")
    must(host, "worktree", "start", "P1", "--host-branch", "host/p1", *[
        arg for name in ("alpha", "beta", "gamma") for arg in ("--repo", f"{name}=feat/{name}", "--repo-base", f"{name}=main")])
    wt = Path(json.loads((active(host, "P1") / "phase.json").read_text())["execution"]["host_worktree"])
    half_done(wt, "P1")
    work(wt / "alpha", "alpha")
    must(wt, "pr", "branch", "P1", "--repo", "gamma", "--name", "feat/gamma")
    work(wt / "gamma", "gamma")
    url = "https://github.com/acme/gamma/pull/4"
    edit(active(wt, "P1") / "phase.json", lambda d: d["pr"]["branches"][0].update(url=url, opened_at="2026-01-01T00:00:00+00:00"))
    commit(wt / ".sikstack", "chore: P1 half done")
    far = outside(base)
    calls = ((host / "alpha", [*sends("feat/alpha"), f"git -C {host}/gamma push origin feat/gamma"]),
             (host / "gamma", [*sends("feat/gamma", "4"), *sends("feat/gamma", url)]),
             (host, ["cd alpha && git push origin feat/alpha", f"gh pr ready {url}", "git -C gamma push origin feat/gamma"]))
    for cwd, commands in calls:
        # Ready and merge read the recorded PR branches alone, and alpha's is not recorded
        asked(f"set: active: refused in {cwd.name}", cwd, "deny",
              [c for c in commands if not ("feat/alpha" in c and ("ready" in c or "merge" in c))], "P1", "review has not passed")
    rc, out = sik(host, "phase", "archive", "P1", "--force", "--words", "stop here")
    block = archived(host, "P1").get(KEY, {})
    check("set: typed in the main checkout: the opened PR and the branch with commits and no PR are named, the empty one is not",
          rc == 0 and block.get("not_done") == [
              *slices_left("P1"), f"PR gamma:feat/gamma ({url}): never read since it was recorded, so not known to be merged",
              "branch alpha:feat/alpha: 1 commit(s), no PR recorded"]
          and block.get("branches") == [{"repo": "gamma", "branch": "feat/gamma", "url": url},
                                        {"repo": "alpha", "branch": "feat/alpha", "url": None}], f"rc={rc} {out} {block}")
    check("set: both branches kept, the origins as they were, no gh call", not wt.exists() and outside(base) == far
          and "feat/alpha" in git(host / "alpha", "branch", "--list") and "feat/gamma" in git(host / "gamma", "branch", "--list"), out)
    check("set: the output names what is left by repo, then says that nothing holds it",
          f"left as it is: gamma:feat/gamma ({url}), alpha:feat/alpha (no PR opened)\n{FREE}\n" in out, out)
    for cwd, commands in calls:
        asked(f"set: ended: every one passes in {cwd.name}", cwd, "pass", commands)


def start_fake(base: Path) -> tuple:
    key = "stands-test-" + os.urandom(8).hex()
    (base / "key").write_text(key + "\n")
    os.chmod(base / "key", 0o600)
    proc = subprocess.Popen(
        [sys.executable, str(PLUGIN / "tests/fake_sikstack.py"), "--dir", str(base / "fake"), "--port-file", str(base / "port"),
         "--key-file", str(base / "key"), "--project", "proj-1", "--org", "org-1", "--lifetime", "900"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV)
    for _ in range(100):
        if (base / "port").is_file() and (base / "port").read_text().strip():
            break
        time.sleep(0.1)
    return proc, f"http://127.0.0.1:{(base / 'port').read_text().strip()}", key


def held_text(server: str, rel: str) -> str:
    with urllib.request.urlopen(f"{server}/_fake/file?path={rel}", timeout=10) as resp:
        return base64.b64decode(json.loads(resp.read().decode("utf-8")).get("content") or "").decode("utf-8")


def held(server: str, rel: str) -> dict:
    return json.loads(held_text(server, rel) or "{}")


def case_linked(base: Path) -> None:
    host = make_host(base)
    fake, server, key = start_fake(base)
    try:
        must(host, "link", f"{server}/projects/proj-1", "--paste-key", stdin=key + "\n")
        for pid, branch in (("P1", "feat/one"), ("P2", "feat/two")):
            must(host, "phase", "new", "--phase", pid, "--name", f"Toy {pid}", "--objective", "toy")
            at = host
            if pid == "P2":
                git(host, "switch", "-q", "main")
                must(host, "worktree", "start", pid, "--host-branch", branch)
                at = Path(json.loads((active(host, pid) / "phase.json").read_text())["execution"]["host_worktree"])
            half_done(at, pid)
            must(at, "pr", "branch", pid, "--name", branch)
            work(at, branch)
            rc, out = sik(at, "phase", "archive", pid, "--force", "--words", "")
            check(f"linked {pid}: empty words refused, sikstack still holds it active",
                  rc != 0 and "literal words" in out and held(server, f"works/phases/active/{pid}/phase.json").get("id") == pid, out)
            was, far = held(server, f"works/phases/active/{pid}/phase.json"), outside(base)
            rc, out = sik(at, "phase", "archive", pid, "--force", f"--words={WORDS}")
            rel = next((word.rstrip("/,") for word in out.split() if word.startswith("works/phases/archived/")), "none")
            data = held(server, f"{rel}/phase.json")
            block = data.pop(KEY, {})
            was.pop("execution", None)
            check(f"linked {pid}: sikstack holds the words, what was not done and the branch; the rest as it was",
                  rc == 0 and block.get("words") == WORDS
                  and block.get("not_done") == [*slices_left(pid), f"branch host:{branch}: no PR opened"]
                  and block.get("branches") == [{"repo": None, "branch": branch, "url": None}] and data == was, f"rc={rc} {out} {block}")
            check(f"linked {pid}: the origin, gh and the branch as they were, check holds, find finds it by the words",
                  outside(base) == far and branch in git(host, "branch", "--list") and sik(host, "check")[0] == 0
                  and must(host, "find", "zanzibar", branch).startswith(f"{pid}  phase"), out)
            check(f"linked {pid}: the output says that nothing holds the work", FREE in out, out)
            asked(f"linked {pid}: ended: its branch passes", host, "pass", sends(branch))
            must(host, "phase", "restore", pid)
            asked(f"linked {pid}: restored: refused again", host, "deny", sends(branch), pid, "review has not passed")
            event = last_event(host, "phase_restored", held_text(server, "works/events.jsonl"))
            check(f"linked {pid}: restore puts the phase back in sikstack without the block",
                  held(server, f"works/phases/active/{pid}/phase.json") == was and event.get(KEY) == block, f"was={was} event={event}")
            must(host, "phase", "archive", pid, "--force")
    finally:
        fake.terminate()
        fake.wait(timeout=10)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="sikstack-as-it-stands-")).resolve()
    try:
        home, bin_ = tmp / "home", tmp / "bin"
        home.mkdir()
        bin_.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        (bin_ / "gh").write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$GH_LOG\"\nexit 1\n")
        (bin_ / "gh").chmod(0o755)
        ENV.update({k: v for k, v in os.environ.items()
                    if not k.startswith(("CLAUDE", "ANTHROPIC_", "SIKSTACK_")) and k not in ("WORKFLOW_CMD", "GIT_DIR", "GIT_WORK_TREE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   XDG_CONFIG_HOME=str(tmp / "xdg"), CLAUDE_CONFIG_DIR=str(home / "claude"), PYTHONDONTWRITEBYTECODE="1",
                   SIKSTACK_REFRESH_SYNC="1",  # the default checkout's refresh in the foreground: nothing writes between two steps
                   PATH=f"{bin_}{os.pathsep}{os.environ.get('PATH', '')}", GH_LOG=str(tmp / "gh.log"))
        for case in (case_local, case_unreadable, case_guard, case_passed, case_agenda, case_worktree, case_set, case_linked):
            base = tmp / case.__name__
            base.mkdir()
            try:
                case(base)
            except Exception as exc:  # noqa: BLE001 - one case's broken setup is its failure; the others still run
                check(f"{case.__name__} ran to its end", False, f"{exc.__class__.__name__}: {exc}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
