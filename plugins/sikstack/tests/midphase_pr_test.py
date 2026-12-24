#!/usr/bin/env python3
"""A phase's work leaves this machine only when a review lets it go (scripts/wf_record.py's R2, hooks/guard_hold.py), on
scratch repos with a local bare origin (nothing leaves this machine):

- mid-phase: with S1 done and S2 open, the push, the draft and `pr record` are refused with no record, with a bare read's
  (kind read, which `check` still reads), and with a review's that holds while the operator has not accepted; an outcome
  with no words, empty words, no tip or another tip lets nothing go; `accepted <repo>@<sha>: operator: "<words>"` lets that
  tip go, a clean base-in on it too, and not the next commit, which waits for its own review and words;
- as-written: the slice commands of do-whole-phase's reference/review.md, *A PR before the last review*, run as it writes
  them: `next` offers the review before S2, then its fix slice, then the review again, and the push passes at the end;
- one-accept: those words clear no gate and make nothing Ready; the last review's changes_requested leaves the earlier
  review slice and its words alone, and the last review's own draft needs no word;
- side-doors: from the phase's worktree with no `pr branch` run, its branch, `HEAD:other`, `HEAD:main` and `gh pr create`
  are refused, a branch without its work passes; its branch is refused from the main checkout and from a temporary
  worktree too, each judged by the phase's own live records; in a plain checkout an unrecorded branch gets one line of
  advice;
- what-it-sends: from the phase's checkout, the commit judged is the one the push really sends: a branch written as a
  substitution or an unknown name is the one checked out; after a call in the same command that makes a commit or a branch
  the push is refused and says to run it in a call of its own, where a reviewed tip passes; a file put back makes neither,
  so a push after it passes; onto the base branch it waits for the pass; from a checkout that is not the phase's all of it
  passes;
- temp-target: a push to a full path in a temp folder, written in the call, passes with no review; a remote by its name, a
  URL, a relative path, a path elsewhere or one the guard cannot read is held, and a force push refused;
- one-repo: on a host with two repos, one accept names both; a commit in one, and a read of it, holds nothing of the
  other: its push, its draft, `pr record`, and a base-in then its push, the guard and `pr record` alike; its own next
  commit, a finding of its own unruled or not fixed, and the pass, which judges every repo, are still refused;
- unread-folder: on that host, from a folder the guard cannot read, a push or a draft that names the phase's branch is
  held while either repo's tip waits, after a commit in the same command and onto the base; any other name passes, and a
  push that names none;
- right-pushes: every state in which the skills push or open a phase's branch passes: the would-pass draft, an open
  refused once and resumed, a fix round's update, a base-in after the review, a team repo after the accept, a repo with
  no drafts after the pass, a stack bottom-up, a reopened phase's fix round, the landing's push, the `pr-assets`
  screenshots from a temporary worktree.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 54b, or alone:

    python3 plugins/sikstack/tests/midphase_pr_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from base_in_check import check, ENV, git, PLUGIN, run_cases, sik  # noqa: E402

PR = "https://example.invalid/acme/toy/pull/7"
SENDS = ("git push -u origin feat/x", "gh pr create --draft --base main --head feat/x")


def guard(cwd, command):
    """(deny | advice | pass, the guard's text) for a Bash call of the main session in `cwd`."""
    hook = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(cwd), "tool_input": {"command": command}}
    out = subprocess.run([sys.executable, str(PLUGIN / "hooks/guard.py")], input=json.dumps(hook), capture_output=True,
                         text=True, env=ENV, cwd=str(cwd)).stdout.strip()
    if not out:
        return "pass", ""
    said = json.loads(out)["hookSpecificOutput"]
    if "permissionDecision" in said:
        return said["permissionDecision"], said["permissionDecisionReason"]
    return "advice", said["additionalContext"]


def expect(name, cwd, want, commands, says=""):
    got = {c: guard(cwd, c) for c in commands}
    check(name, all(v[0] == want and says in v[1] for v in got.values()), json.dumps(got, indent=1))


def must(cwd, *args):
    rc, out = sik(cwd, *args)
    assert rc == 0, (args, out)
    return out


def pdir_of(ws, pid="P1"):
    return Path(ws) / ".sikstack/works/phases/active" / pid


def slice_of(ws, sid):
    return json.loads((pdir_of(ws) / "slices" / sid / "slice.json").read_text(encoding="utf-8"))


def execution_of(ws, pid="P1"):
    return json.loads((pdir_of(ws, pid) / "phase.json").read_text(encoding="utf-8")).get("execution") or {}


def commit_state(ws):
    git(Path(ws) / ".sikstack", "add", "-A")
    git(Path(ws) / ".sikstack", "commit", "-q", "--allow-empty", "-m", "chore: state")


def change(repo, text, name="app.txt"):
    with open(Path(repo) / name, "a", encoding="utf-8") as fh:
        fh.write(text + "\n")
    git(repo, "add", name)
    git(repo, "commit", "-qm", f"feat: {text}")
    return git(repo, "rev-parse", "HEAD")


def move_main(repo, branch="feat/x"):
    git(repo, "checkout", "-q", "main")
    change(repo, "from main", "other.txt")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-q", branch)


def record(ws, tip, pid="P1", **keys):
    """The review's record at `tip`, no finding (`kind="read"`: an older release's bare read)."""
    topics = pdir_of(ws, pid) / "topics"
    topics.mkdir(parents=True, exist_ok=True)
    (topics / "review-record.json").write_text(json.dumps(dict(keys, heads={"host": tip}, rulings=[])) + "\n", encoding="utf-8")


def phase(base, branch="feat/x", gate=("waive", "--note", "toy")):
    """A repo with a local bare origin whose started P1 has S1 done, S2 open and one commit on `branch`, recorded (None:
    no branch recorded and no commit yet)."""
    base.mkdir(parents=True)
    git(base, "init", "-q", "--bare", "-b", "main", "origin.git")
    git(base, "clone", "-q", "origin.git", "repo")
    repo = base / "repo"
    git(repo, "checkout", "-q", "-B", "main")
    change(repo, "base")
    change(repo, "other", "other.txt")
    git(repo, "push", "-q", "-u", "origin", "main")
    git(repo, "branch", "-q", "feat/unrelated")
    must(repo, "init")
    for args in (("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy"), ("gate", "P1", *gate),
                 ("slice", "start", "P1.DECOMP"), ("slice", "finish", "P1.DECOMP", "--outcome", "cut"),
                 ("slice", "new", "--phase", "P1", "--slice", "S1", "--name", "one", "--kind", "implementation", "--order", "10"),
                 ("slice", "new", "--phase", "P1", "--slice", "S2", "--name", "two", "--kind", "implementation", "--order", "20"),
                 ("slice", "start", "P1.S1"), ("slice", "finish", "P1.S1", "--outcome", "one")):
        must(repo, *args)
    if branch:
        must(repo, "pr", "branch", "P1", "--name", branch)
        change(repo, "one")
    return repo


def early_review(ws, sid, tip, outcome=None):
    """A review slice in front of a PR: begun, its record at `tip`; finished with `outcome` when given."""
    must(ws, "slice", "new", "--phase", "P1", "--slice", sid, "--name", "review of a PR", "--kind", "review", "--order", "15")
    must(ws, "slice", "start", f"P1.{sid}")
    record(ws, tip)
    if outcome is not None:
        must(ws, "slice", "finish", f"P1.{sid}", "--outcome", outcome)


def last_review(ws, tip):
    """The phase's last review at its would-pass: every other slice done, `P1.REVIEW` running, its record at `tip`."""
    must(ws, "slice", "finish", "P1.S2", "--outcome", "two")
    must(ws, "slice", "start", "P1.REVIEW")
    record(ws, tip)


def case_mid_phase(base):
    repo = phase(base / "mid")
    tip = git(repo, "rev-parse", "HEAD")
    expect("no record: the push and the draft are refused, naming what lets them go", repo, "deny", SENDS, "run a review slice on it")
    record(repo, tip, kind="read")
    expect("a bare read (kind read) at the tip lets nothing go, and the reason says to run a review slice", repo, "deny", SENDS,
           "a bare read's: run a review slice")
    rc, out = sik(repo, "check", "--no-rebuild")
    check("check still reads a record of kind read", rc == 0, out)
    rc, out = sik(repo, "pr", "record", "P1", "--url", PR)
    check("pr record is refused on it too, nothing written", rc == 1 and "nothing was written" in out, out)
    early_review(repo, "M1", tip)
    expect("a review that holds, its slice running: refused, naming the accept it waits for", repo, "deny", SENDS,
           f'accepted host@{tip[:12]}: operator: "<their literal words>"')
    must(repo, "slice", "status", "P1.M1", "pending", "--stop-kind", "decision", "--on-words", "accept: the draft opens")
    expect("the same while it waits for the operator", repo, "deny", SENDS, "R2:")
    old = git(repo, "rev-parse", "HEAD~1")
    loose = {"no words": "reviewed", "words with no tip": 'operator: "accept"', "a tip with no words": f"accepted host@{tip}",
             "empty words": f'accepted host@{tip}: operator: ""', "blank words": f'accepted host@{tip}: operator: " "',
             "another tip": f'accepted host@{old}: operator: "accept"', "another repo": f'accepted api@{tip}: operator: "accept"',
             "a second commit beside it": f'accepted host@{old}, host@{tip}: operator: "accept"',
             "a reading of the words": f"accepted host@{tip}: the operator accepted"}
    let = []
    for what, outcome in loose.items():
        must(repo, "slice", "finish", "P1.M1", "--outcome", outcome)
        let += [what for c in SENDS if guard(repo, c)[0] != "deny"]
    check(f"no looser outcome lets it go ({', '.join(loose)})", not let, str(let))
    must(repo, "slice", "finish", "P1.M1", "--outcome", f'accepted host@{tip[:7]}: operator: "ok, send it"')
    expect("the operator's words for that tip: the push and the draft pass", repo, "pass", SENDS)
    git(repo, "push", "-q", "-u", "origin", "feat/x")
    rc, out = sik(repo, "pr", "record", "P1", "--url", PR)
    check("and pr record takes the PR", rc == 0 and f"url={PR}" in out, out)
    move_main(repo)
    must(repo, "pr", "base-in", "P1")
    expect("a clean base-in on the accepted tip passes", repo, "pass", SENDS[:1])
    tip2 = change(repo, "one more")
    expect("one more commit is refused", repo, "deny", SENDS[:1], "R0: heads.host")
    early_review(repo, "M2", tip2)
    expect("its own review alone does not let it go: the first accept names another commit", repo, "deny", SENDS[:1], "R2:")
    must(repo, "slice", "finish", "P1.M2", "--outcome", f'accepted host@{tip2}: operator: "yes"')
    expect("its own review and words do", repo, "pass", SENDS[:1])


def case_as_written(base):
    page = (PLUGIN / "skills/do-whole-phase/reference/review.md").read_text(encoding="utf-8")
    part = page.split("## A PR before the last review", 1)[1].split("\n## ", 1)[0]
    new, again, stop, done = (next(c for c in re.findall(r"`(slice [^`]+)`", part) if c.startswith(head))
                              for head in ("slice new", "slice status <M> changes", "slice status <M> pending", "slice finish <M>"))
    repo = phase(base / "written")

    def run(command, **words):
        for name, value in words.items():
            command = command.replace(f"<{name}>", value)
        left = re.findall(r"<(?!their)[^>]*>", command)
        assert not left, (command, left)
        must(repo, *shlex.split(command))

    def current():
        return next((ln for ln in must(repo, "next").splitlines() if ln.startswith("current_slice=")), "")

    run(f"{new} --phase P1 --slice M1 --name early", n="15")
    seen = [current()]
    must(repo, "slice", "start", "P1.M1")
    must(repo, "slice", "new", "--phase", "P1", "--slice", "F1", "--name", "fix", "--kind", "fix", "--order", "14", "--cut-by", "P1.M1")
    run(again, M="P1.M1")
    seen.append(current())
    must(repo, "slice", "start", "P1.F1")
    tip = change(repo, "fix")
    must(repo, "slice", "finish", "P1.F1", "--outcome", "fixed")
    seen.append(current())
    check("next offers the review before S2, then its fix, then the review again",
          seen == [f"current_slice=P1.{s}" for s in ("M1", "F1", "M1")], str(seen))
    must(repo, "slice", "start", "P1.M1")
    record(repo, tip)
    run(stop, M="P1.M1")
    check("its stop halts the run", "WAITING ON OPERATOR" in must(repo, "next"), must(repo, "next"))
    run(done, M="P1.M1", repo="host", sha=tip)
    expect("finished as the page writes it, the push and the draft pass", repo, "pass", SENDS)
    check("and next goes on to S2", current() == "current_slice=P1.S2", current())


def case_one_accept(base):
    repo = phase(base / "one", gate=("require",))
    tip = git(repo, "rev-parse", "HEAD")
    outcome = f'accepted host@{tip}: operator: "accept"'
    early_review(repo, "M1", tip, outcome)
    git(repo, "push", "-q", "-u", "origin", "feat/x")
    must(repo, "pr", "record", "P1", "--url", PR)
    expect("the accept of one PR makes nothing Ready, merges nothing and opens no plain PR", repo, "deny",
           (f"gh pr ready {PR}", "gh pr merge 7 --squash", "gh pr create --base main --head feat/x"))
    last_review(repo, change(repo, "two"))
    rc, out = sik(repo, "review", "P1", "--verdict", "pass")
    check("nor does it clear the phase's gate: the pass is refused until that is cleared", rc == 1 and "gate is not cleared" in out, out)
    expect("the last review's record lets its draft go with no word", repo, "pass", SENDS)
    must(repo, "review", "P1", "--verdict", "changes_requested", "--note", "operator-reported: x")
    early, last = slice_of(repo, "P1.M1"), slice_of(repo, "P1.REVIEW")
    check("the last review's changes_requested leaves the earlier review and its words alone",
          (early["status"], early["outcome"], last["status"]) == ("done", outcome, "changes_requested"), f"{early} {last}")
    must(repo, "slice", "new", "--phase", "P1", "--slice", "F1", "--name", "fix", "--kind", "fix")
    expect("a fix round under way holds the push", repo, "deny", SENDS[:1])
    rc, out = sik(repo, "check", "--no-rebuild")
    check("the workflow state stays valid", rc == 0, out)


def case_side_doors(base):
    repo = phase(base / "plain", branch=None)
    expect("a plain checkout, no commit of the phase yet: no advice", repo, "pass", ("git push origin main",))
    change(repo, "one")
    said = guard(repo, "git push origin main")
    check("a plain checkout, an unrecorded branch with the phase's work: one line of advice, and it passes",
          said[0] == "advice" and "\n" not in said[1] and "sikstack pr branch P1" in said[1], str(said))
    expect("a push without the phase's work there gets none", repo, "pass", ("git push origin feat/unrelated",))
    said = guard(repo, "git push origin main && gh pr create --head feat/unrelated && git push --force origin main")
    check("an advice never hides a refusal after it", said[0] == "deny", str(said))

    repo = phase(base / "tree", branch=None)
    must(repo, "phase", "new", "--phase", "P3", "--name", "tree", "--objective", "toy")
    commit_state(repo)
    must(repo, "worktree", "start", "P3", "--host-branch", "feat/w")
    tree = Path(execution_of(repo, "P3")["host_worktree"])
    doors = ("git push -u origin feat/w", "git push", "git push origin HEAD:other", "git push origin HEAD:main",
             "git push --all origin", "gh pr create --draft --base main", "gh pr create --draft --head feat/w")
    plain = ("gh pr create --base main", "gh pr create --head feat/w")
    expect("a worktree phase with no product file yet: every push passes", tree, "pass", doors + plain)
    tip = change(tree, "three")
    expect("from the phase's worktree, no pr branch run: its branch, HEAD:other, HEAD:main and gh pr create are refused",
           tree, "deny", doors, "P3's work")
    expect("so is a PR that is no draft", tree, "deny", plain, "only as a draft")
    expect("a branch without its work passes from there", tree, "pass", ("git push origin main", "git push origin feat/unrelated"))
    expect("its branch is refused from the main checkout too", repo, "deny", ("git push origin feat/w", "git push origin feat/w:other"))
    tmp = base / "tmp"
    git(tree, "worktree", "add", "-q", "--detach", str(tmp), "feat/w")
    named = (f"git -C {tmp} push origin HEAD:feat/w", f"git -C {tmp} push origin feat/w")
    expect("and from a temporary worktree, by its name", tree, "deny", named)
    must(tree, "slice", "status", "P3.DECOMP", "done")
    must(tree, "slice", "start", "P3.REVIEW")
    record(tree, tip, "P3")
    onto_main = "git push origin HEAD:main"
    expect("once its last review holds, they pass from its worktree", tree, "pass", [d for d in doors if d != onto_main])
    expect("but for the push onto its base: that is the merge, and waits for the pass", tree, "deny", (onto_main,), "that is the merge")
    expect("from the main checkout, which reads the phase's own live records", repo, "pass", ("git push origin feat/w",))
    expect("and from the temporary worktree", tree, "pass", named)


# a branch the guard cannot read, in every spelling of the skills' own push and draft
UNREAD = ('git push -u origin "$(git branch --show-current)"', "git push -u origin $(git rev-parse --abbrev-ref HEAD)",
          "git push -u origin `git branch --show-current`", 'B=$(git branch --show-current); git push -u origin "$B"',
          'git push -u origin "${UNSET_HERE:-x}"', 'git push origin "HEAD:$(git branch --show-current)"',
          'git push origin "HEAD:refs/heads/$UNSET_HERE"', 'gh pr create --draft --head "$(git branch --show-current)"',
          'B=$(git branch --show-current); gh pr create --draft --base main -H "$B"')
ALONE = "in a call of its own"


def case_what_it_sends(base):
    repo = phase(base / "plain", gate=("require",))
    after = ["git commit -am x && git push", "git add -A; git commit -qm x; git push origin feat/x", "git merge origin/main && git push",
             "git commit -am x && git push origin HEAD:feat/x", "git pull --rebase; git push --all origin", "git commit -am x\ngit push 2>&1 | tail -2",
             "bash -c 'git commit -am x && git push'", "sikstack pr base-in P1 && git push origin feat/x",
             "git commit -am x && gh pr create --draft --head feat/x"]
    made = ("git switch -c other && git push -u origin other", "git branch other; git push origin other",
            "git checkout -b other && git push", "git branch other && git push origin other:else")
    expect("no record: an unreadable branch is the one checked out, refused", repo, "deny", UNREAD, "P1's work")
    git(repo, "checkout", "-q", "main")
    expect("the same from a checkout with none of the phase's work passes", repo, "pass", UNREAD)
    honest = ("git switch feat/unrelated && git push", "git commit -am x && git push", "git pull && git push origin main",
              "git switch -c mine && git push -u origin mine", "git commit -am x && git push origin feat/unrelated",
              "git switch feat/unrelated && gh pr create --draft", "git commit -am x && gh pr merge 8 --squash")
    expect("the operator's other branches pass beside it, chained too", repo, "pass", honest)
    git(repo, "checkout", "-q", "feat/x")
    last_review(repo, change(repo, "two"))
    expect("its record holds: an unreadable branch passes", repo, "pass", UNREAD)
    expect("a commit or a merge before the push in one call is refused, and says what to do", repo, "deny", after, ALONE)
    expect("so is a branch the same call makes", repo, "deny", made, ALONE)
    back = ("git checkout -- app.txt", "git checkout HEAD -- app.txt", "git checkout -q HEAD~1 -- app.txt other.txt", "git reset -q app.txt",
            "git reset HEAD app.txt", "git reset -- app.txt", "git reset", "git commit --dry-run -am x")
    expect("a file put back, or a dry run, makes no commit: a push or a draft after it passes", repo, "pass",
           [f"{c}{then}" for c in back for then in (" && git push origin feat/x", f"; {SENDS[1]}")])
    moves = ("git checkout main", "git checkout main --", "git checkout main -- $FILES", "git checkout app.txt", "git reset --hard HEAD~1",
             "git reset HEAD~1", "git reset HEAD~1 --", "git reset -q feat/unrelated", "git reset $TO", "git commit -m '--dry-run'")
    expect("a call that moves the branch, or may, still holds it", repo, "deny", [f"{c}; git push origin feat/x" for c in moves], ALONE)
    expect("the reading commands before it change nothing", repo, "pass",
           ("git add -A; git status; git log -1; git fetch origin; git branch --show-current; git merge-base main HEAD; git push",
            "git branch -d gone; git push origin feat/x", "git -C .sikstack commit -qam x && git push", "git push && gh pr create --draft --head feat/x"))
    expect("onto the base the record is not enough: that push is the merge", repo, "deny",
           ("git push origin HEAD:main", "git push origin feat/x:main", "git push origin feat/x:refs/heads/main"), "that is the merge")
    must(repo, "gate", "P1", "open", "--walkthrough", "walk")
    must(repo, "gate", "P1", "clear", "--words", "accept")
    expect("nor is a cleared gate", repo, "deny", ("git push origin HEAD:main",), "that is the merge")
    must(repo, "review", "P1", "--verdict", "pass")
    expect("after the pass all of it goes", repo, "pass", (*after, *made, "git push origin HEAD:main"))

    repo = phase(base / "tree", branch=None)
    must(repo, "phase", "new", "--phase", "P3", "--name", "tree", "--objective", "toy")
    commit_state(repo)
    must(repo, "worktree", "start", "P3", "--host-branch", "feat/w")
    tree = Path(execution_of(repo, "P3")["host_worktree"])
    expect("a worktree phase with none of its work yet: an unreadable branch passes", tree, "pass", UNREAD)
    tip = change(tree, "three")
    expect("with it, refused", tree, "deny", UNREAD, "P3's work")
    expect("a branch the same call makes is refused, and says what to do", tree, "deny", made, ALONE)
    expect("a branch without the phase's work passes", tree, "pass", ("git push origin feat/unrelated", "git push origin main"))
    must(tree, "slice", "status", "P3.DECOMP", "done")
    must(tree, "slice", "start", "P3.REVIEW")
    record(tree, tip, "P3")
    shots = 'git -C "$TMP_HERE" commit -m x; git -C "$TMP_HERE" push origin pr-assets'
    expect("its screenshots from there, their folder unread, in a repo the session's folder is not in", tree, "pass", (shots,))
    git(tree, "branch", "pr-assets", "main")
    expect("and in the session's own", tree, "pass", (shots,))
    expect("its record holds: the unreadable branch passes", tree, "pass", UNREAD)
    expect("and a branch made in the call still waits for a call of its own", tree, "deny", made, ALONE)


def case_temp_target(base):
    repo = phase(base / "temp")
    there = base / "else.git"
    expect("no record: a push to a full path in a temp folder passes, chained after a commit too", repo, "pass",
           (f"git push {there} feat/x", f"git push -q --all {there}", f"git commit -qam x; git push {there} HEAD:main", f"T={base}; git push $T/else.git",
            'T=$(mktemp -d); git init -q --bare "$T/x.git"; git push "$T/x.git" feat/x', f"git push --repo={there}"))
    expect("any other target is held", repo, "deny",
           [f"git push {to} feat/x" for to in ("origin", "/srv/else.git", "../origin.git", f"{repo}/else.git", f"{base}/../../../../../../../../srv/x.git", f"file://{there}",
                                               "https://example.invalid/tmp/x.git", "host:/tmp/x.git", '"$NOWHERE_SET/x.git"', f"--repo={there} origin")], "P1's work")
    expect("a force push there is refused as anywhere", repo, "deny", (f"git push --force {there} feat/x", f"git push {there} +feat/x"), "force push")


def two_repos(base):
    """A host whose started P1 has a commit on feat/x in `api` and in `api-web` (one name begins the other), each with a
    local bare origin, both read at their tips and accepted; (the host, those tips)."""
    host, tips = base / "host", {}
    host.mkdir(parents=True)
    git(host, "init", "-q", "-b", "main")
    (host / ".git/info/exclude").write_text("/api/\n/api-web/\n", encoding="utf-8")
    git(host, "commit", "-q", "--allow-empty", "-m", "host")
    for name in ("api", "api-web"):
        git(base, "init", "-q", "--bare", "-b", "main", f"{name}.git")
        git(host, "clone", "-q", str(base / f"{name}.git"), name)
        git(host / name, "checkout", "-q", "-B", "main")
        change(host / name, "base")
        change(host / name, "other", "other.txt")
        git(host / name, "push", "-q", "-u", "origin", "main")
    must(host, "init")
    for args in (("repo", "add", "api"), ("repo", "add", "api-web"), ("phase", "new", "--phase", "P1", "--name", "toy", "--objective", "toy"),
                 ("gate", "P1", "waive", "--note", "toy"), ("slice", "start", "P1.DECOMP"), ("slice", "finish", "P1.DECOMP", "--outcome", "cut"),
                 ("slice", "new", "--phase", "P1", "--slice", "M1", "--name", "early", "--kind", "review", "--order", "15"),
                 ("slice", "new", "--phase", "P1", "--slice", "S2", "--name", "two", "--kind", "implementation", "--order", "20")):
        must(host, *args)
    for name in ("api", "api-web"):
        must(host, "pr", "branch", "P1", "--repo", name, "--name", "feat/x")
        tips[name] = change(host / name, f"{name} one")
    must(host, "slice", "start", "P1.M1")
    rule(host, tips)
    must(host, "slice", "finish", "P1.M1", "--outcome", "accepted " + ", ".join(f"{n}@{t}" for n, t in tips.items()) + ': operator: "yes"')
    return host, tips


def rule(ws, heads, *rulings):
    topics = pdir_of(ws) / "topics"
    topics.mkdir(parents=True, exist_ok=True)
    (topics / "review-record.json").write_text(json.dumps({"heads": heads, "rulings": list(rulings)}) + "\n", encoding="utf-8")


def sends(host, name, want, what, says=""):
    """The push and the draft of `name`'s branch from its checkout, and its `pr record`, all answer `want`."""
    commit_state(host)
    got = {c: guard(host / name, c) for c in SENDS}
    rc, out = sik(host, "pr", "record", "P1", "--repo", name, "--url", f"https://example.invalid/acme/{name}/pull/7")
    git(host / ".sikstack", "reset", "-q", "--hard")
    got["pr record"] = ("pass" if rc == 0 else "deny", out)
    check(what, all(v[0] == want and says in v[1] for v in got.values()), json.dumps(got, indent=1))


def case_one_repo(base):
    host, tips = two_repos(base)
    for name in tips:
        sends(host, name, "pass", f"both repos read and accepted: {name} goes")
    web = change(host / "api-web", "web two")
    sends(host, "api-web", "deny", "a commit in api-web waits for its own review", "R0: heads.api-web")
    sends(host, "api", "pass", "and api, unchanged, still goes")
    expect("named from the host's folder too", host, "pass", ("git -C api push origin feat/x", "cd api && gh pr create --draft --head feat/x"))
    expect("and chained after a commit in api-web", host / "api", "pass", ("git -C ../api-web commit -qam x && git push origin feat/x",))
    topics, found = pdir_of(host) / "topics", "### C01 · failure paths · major · confirmed\n\n**Evidence.** `{}`\n"

    def finding(name, at, want, what, says="", *rulings):
        (topics / name).write_text(found.format(at), encoding="utf-8")
        rule(host, tips, *(dict({"file": f"topics/{name}", "id": "C01", "ruling": "upheld"}, **r) for r in rulings))
        sends(host, "api", want, what, says)
        (topics / name).unlink()

    not_done = {"outcome": "fix", "by": "P1.S2"}
    finding(f"code-read-api-web-{web[:7]}.md", "app.txt:3", "pass", "a read of api-web not ruled yet holds nothing of api")
    finding(f"code-read-{web[:7]}.md", "app.txt:3", "pass", "nor one that names it by its commit alone")
    finding(f"code-read-api-web-{web[:7]}.md", "app.txt:3", "pass", "nor its fix not done", "", not_done)
    finding("code-read.md", "api-web/app.txt:3", "pass", "nor a finding of it in a file that names no repo")
    finding(f"code-read-api-{tips['api'][:7]}.md", "app.txt:2", "deny", "a read of api not ruled yet does", "C01 unruled")
    finding(f"code-read-api-{tips['api'][:7]}.md", "app.txt:2", "deny", "and its fix not done", "not done", not_done)
    finding(f"code-read-api-web-{web[:7]}-audit.md", "api/app.txt:2", "deny", "and a finding of api in an audit that names api-web", "C01 unruled")
    finding(f"code-read-{'0' * 7}.md", "app.txt:2", "deny", "and a file whose commit no repo holds", "cannot be placed")
    rule(host, tips)
    rc, out = sik(host, "check", "--no-rebuild", "--record", "P1")
    check("the pass's own read still judges every repo", rc == 1 and "R0: heads.api-web" in out and "heads.api " not in out, out)
    git(host / "api", "push", "-q", "-u", "origin", "feat/x")
    move_main(host / "api")
    must(host, "pr", "base-in", "P1", "--repo", "api")
    sends(host, "api", "pass", "a clean base-in on api goes too")
    change(host / "api", "api two")
    sends(host, "api", "deny", "api's own next commit waits for its own review", "R0: heads.api ")


def case_unread_folder(base):
    host, _tips = two_repos(base)
    commit_state(host)
    cd = 'cd "$NOWHERE_SET"; '
    named = tuple(cd + c for c in (*SENDS, "gh pr create --base main --head feat/x", "git push origin HEAD:feat/x", "git push origin feat/x:other"))
    expect("both tips accepted: a push and a draft go", host, "pass", (named[0], named[1], named[3]))
    expect("not after a commit in the same command", host, "deny", (cd + "git commit -qam x; git push origin feat/x",), "in a call of its own")
    expect("nor onto the base branch", host, "deny", (cd + "git push origin feat/x:main",), "that is the merge")
    change(host / "api-web", "web two")
    commit_state(host)
    loops = tuple(f"for r in api api-web; do {c}; done" for c in (
        "cd $r && git push origin feat/x; cd ..", '(cd "$r" && git push -u origin feat/x)', f"cd $r; {SENDS[1]}"))
    expect("a tip not reviewed in one of them: the name holds the push and the draft", host, "deny", named + loops)
    other = tuple(cd + c for c in ("git push origin other", "git push origin main", "git push origin HEAD:pr-assets", "gh pr create --head other", "git push",
                                   'git push origin "$NO_NAME"', "git commit -qam x; git push origin pr-assets"))
    expect("a name the phase does not hold passes, and so does a call that names none", host, "pass", other)
    git(host, "checkout", "-q", "-b", "feat/x")
    expect("and both do while the session's own folder has a branch of the held name", host, "pass", other)


def assets(repo, base):
    """close.md's pr-assets steps in a temporary worktree, up to the push."""
    tmp = base / "assets"
    git(repo, "worktree", "add", "-q", "--detach", str(tmp))
    git(tmp, "checkout", "-q", "--orphan", "pr-assets")
    git(tmp, "rm", "-rqf", ".")
    change(tmp, "png", "a.png")
    return tmp


def case_right_pushes(base):
    repo = phase(base / "right", gate=("require",))
    last_review(repo, change(repo, "two"))
    expect("the would-pass draft: push and draft", repo, "pass", SENDS)
    shots = f"git -C {assets(repo, base)} push origin pr-assets"
    expect("its screenshots, from a temporary worktree, chained after their commit and with its folder unread too", repo, "pass",
           (shots, f"git -C {base / 'assets'} commit -m x; {shots}", 'git -C "$TMP_HERE" commit -m x; git -C "$TMP_HERE" push origin pr-assets'))
    must(repo, "slice", "status", "P1.REVIEW", "pending", "--stop-kind", "operator-action", "--on-words", "signed in: the open goes on")
    expect("an open refused once, resumed while its stop still stands", repo, "pass", SENDS)
    must(repo, "slice", "status", "P1.REVIEW", "in_progress")
    git(repo, "push", "-q", "-u", "origin", "feat/x")
    must(repo, "pr", "record", "P1", "--url", PR)
    must(repo, "review", "P1", "--verdict", "changes_requested", "--note", "operator-reported: x")
    must(repo, "slice", "new", "--phase", "P1", "--slice", "F1", "--name", "fix", "--kind", "fix")
    must(repo, "slice", "start", "P1.F1")
    fixed = change(repo, "fix")
    must(repo, "slice", "finish", "P1.F1", "--outcome", "fixed")
    must(repo, "slice", "start", "P1.REVIEW")
    expect("a fix round's commit waits for the re-review's record", repo, "deny", SENDS[:1], "R0:")
    record(repo, fixed)
    expect("the update step after it", repo, "pass", SENDS[:1])
    rc, out = sik(repo, "pr", "record", "P1", "--url", PR)
    check("which re-records the PR", rc == 0, out)
    move_main(repo)
    must(repo, "pr", "base-in", "P1")
    expect("a base-in between the review and the push", repo, "pass", SENDS[:1])
    must(repo, "gate", "P1", "open", "--walkthrough", "walk")
    expect("with the gate open", repo, "pass", SENDS[:1])
    must(repo, "gate", "P1", "clear", "--words", "accept")
    expect("a team repo: its first push, once the gate is cleared", repo, "pass", SENDS)
    must(repo, "review", "P1", "--verdict", "pass")
    expect("a repo with no drafts, after the pass: the plain PR", repo, "pass", (SENDS[0], "gh pr create --base main --head feat/x"))
    change(repo, "landing")
    expect("the close's landing push, after the pass", repo, "pass", (SENDS[0], "git push origin HEAD:main"))
    git(repo, "push", "-q", "origin", "feat/x")
    commit_state(repo)
    git(repo, "checkout", "-q", "main")
    must(repo, "phase", "reopen", "P1", "--note", "team-reported: x")
    ws = Path(execution_of(repo)["host_worktree"])
    must(ws, "slice", "new", "--phase", "P1", "--slice", "F2", "--name", "fix", "--kind", "fix")
    must(ws, "slice", "start", "P1.F2")
    again = change(ws, "team fix")
    expect("a reopened phase's fix waits for its re-review", ws, "deny", ("git push origin feat/x",))
    must(ws, "slice", "finish", "P1.F2", "--outcome", "fixed")
    must(ws, "slice", "start", "P1.REVIEW")
    record(ws, again)
    expect("and its update step passes", ws, "pass", ("git push", "git push origin feat/x"))

    repo = phase(base / "stack", branch="feat/lo")
    must(repo, "pr", "branch", "P1", "--name", "feat/up", "--base", "feat/lo")
    last_review(repo, change(repo, "upper"))
    expect("a stack, bottom-up, on the record of its top", repo, "pass",
           ("git push -u origin feat/lo", "gh pr create --draft --base main --head feat/lo", "git push -u origin feat/up",
            "gh pr create --draft --base feat/lo --head feat/up"))
    expect("its upper branch onto main waits for the pass", repo, "deny", ("git push origin feat/up:main", "git push origin HEAD:main"),
           "that is the merge")


CASES = (("mid-phase", case_mid_phase), ("as-written", case_as_written), ("one-accept", case_one_accept), ("side-doors", case_side_doors),
         ("what-it-sends", case_what_it_sends), ("temp-target", case_temp_target), ("one-repo", case_one_repo), ("unread-folder", case_unread_folder),
         ("right-pushes", case_right_pushes))

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
