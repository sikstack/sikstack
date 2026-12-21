#!/usr/bin/env python3
"""The head rule holds only merges in the shape a batch landing builds, its stop claims only that shape, it reads the
PR's head as GitHub serves it, and a dry close reads no head rule, stops at land as the real close does and advises no
hand merge (P155, wf_land_batch step 2). The scratch repos, stub gh and helpers are tests/land_batch_test.py's and
tests/land_batch_leftout_test.py's.

- stacked-custom: a branch moving no release that holds GitHub's merge of a stacked PR (#7, merged into it, MERGED on
  GitHub) reaches the custom's stop in `pr land` and in the close's land step, and no text names a combined tip;
- stacked-release: the same branch moving a release lands, the stacked PR's work on main;
- stacked-held: a left carrier whose branch also holds GitHub's merge of a stacked PR is held for the PR that left,
  and the stop names that PR and the shape, never the stacked PR;
- integration: GitHub's merges of stacked PRs with nothing of the branch's own under them have the shape: (a) on a
  base commit (#7, #8 into feat/x), (b) straight on a combined tip (#7 on #3 on #1); each `pr land` stops naming those
  PRs, never says they left the batch, and prints no reset command;
- shape: in one history, a run of `Merge pull request` merges on the base with a roll between them reads as one
  combined tip, every merge of it; GitHub's merge into the branch (its first parent the branch's own commit) is none;
- fork: a PR whose head only a fork holds (origin serves it as pull/<n>/head) reads the custom's stop in `pr land`;
- dry-close: `close --dry-run` of a PR whose head this clone lacks fetches nothing and writes no ref, and stops at
  land naming the head rule read on a fetched base, never `gh pr merge`; the real close fetches it and reaches the
  custom's stop;
- dry-stale: in a clone whose origin/main is behind the plain commit a combined tip was built on, `close --dry-run`
  of the carrier stops at land with no `gh pr merge`, origin/main unmoved; the real close holds naming PR 1;
- no-head: a hold names no head as the branch's own, lists its commits and says what a reset drops, with no reset
  command: at the PR's own top merge, the roll on it, its own commit above, and the queued form;
- unread-state: another PR whose state gh cannot read, or answers outside OPEN/MERGED/CLOSED, is named unread and both
  ways stay; one read MERGED leaves the reset alone.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test mm5, or alone:

    python3 plugins/sikstack/tests/land_head_rule_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from base_in_check import check, ENV, FAILS, git, PLUGIN, sik  # noqa: E402
from land_batch_test import (  # noqa: E402
    ancestor, cfg, commit, make, move_main, origin, phase, run, solo, stop_line, stub, URL, write,
)
from land_batch_leftout_test import left_carrier  # noqa: E402
from land_test import closable, land_line, run_cases  # noqa: E402

CUSTOM = "by its repo's custom"
HELD = "in the shape a batch landing builds"
UNSAID = ("left the batch", "no longer in this batch", "git push --force", "git reset", "took its", "its own head",
          "as queued is")


def stacked_merge(repo, branch="feat/x", upper="feat/a", n=7):
    """PR #n (`upper`, cut from `branch`) merged into `branch` as GitHub merges it, `branch` pushed: its new head."""
    git(repo, "switch", "-q", "-c", upper, branch)
    write(repo, f"{upper.replace('/', '-')}.txt", "stacked\n")
    commit(repo, "feat: stacked on the branch")
    git(repo, "push", "-q", "origin", upper)
    git(repo, "switch", "-q", branch)
    git(repo, "merge", "-q", "--no-ff", upper, "-m", f"Merge pull request #{n} from acme/{upper}")
    git(repo, "push", "-q", "origin", branch)
    return git(repo, "rev-parse", "HEAD")


def case_stacked_custom(base):
    repo, _other = make(base)
    git(repo, "switch", "-q", "-c", "feat/x", "origin/main")
    assert sik(repo, "pr", "branch", "P1", "--name", "feat/x")[0] == 0
    write(repo, "app.txt", "one\ntwo\n")
    commit(repo, "fix: app only")
    git(repo, "push", "-q", "-u", "origin", "feat/x")
    head = stacked_merge(repo)
    env = stub(base, {1: ("feat/x", "fix: app")}, green=[head])
    solo(repo, env)
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    closable(repo, env, "P1", 1)
    rc2, out2 = run(repo, env, "close", "P1")
    custom = lambda o: CUSTOM in stop_line(o) and "combined tip" not in o and "cannot read" not in o
    check("stacked-custom: a branch moving no release that holds GitHub's merge of stacked PR #7 reaches the custom's "
          "stop in pr land and at the close's land step; no text names a combined tip",
          rc == 1 and custom(out) and land_line(out2) == "step=land state=stop" and custom(out2), out + "\n--\n" + out2)


def case_stacked_release(base):
    repo, _other = make(base)
    h = phase(repo, "P1", "feat/x", "Branch one.")
    head = stacked_merge(repo)
    env = stub(base, {1: ("feat/x", "feat: one")}, green=[h, head])
    solo(repo, env)
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    main = origin(base, "main")
    check("stacked-release: the same branch moving a release lands, the stacked PR's work (and GitHub's merge of it) "
          "on main",
          rc == 0 and "landed=host:feat/x" in out and ancestor(base, head, main) and "combined tip" not in out, out)


def case_stacked_held(base):
    repo, other, env, h1, t3 = left_carrier(base)
    main = origin(base, "main")
    git(other, "fetch", "-q", "origin")
    git(other, "switch", "-q", "-c", "feat/z", "origin/feat/z")
    write(other, "z-answer.txt", "answered\n")
    commit(other, "fix: answer the review")  # PR 3's own commit on its branch, then a stacked PR merged into it
    git(other, "push", "-q", "origin", "feat/z")
    head = stacked_merge(other, "feat/z", "feat/s", 7)
    git(repo, "fetch", "-q", "origin")
    git(repo, "switch", "-q", "feat/z")
    git(repo, "merge", "-q", "--ff-only", "origin/feat/z")
    rc, out = run(repo, env, "pr", "land", f"{URL}3")
    do = stop_line(out)
    check("stacked-held: a left carrier (feat/z, holding PR 1, which left) whose branch also holds GitHub's merge of "
          "stacked PR #7 stops naming the shape and PR 1, never PR 7; main unmoved",
          rc == 1 and "feat/z's head" in do and HELD in do and f"{URL}1" in do and f"{URL}7" not in do
          and origin(base, "main") == main and ancestor(base, t3, head)
          and not ancestor(base, h1, origin(base, "main")), out)


SHAPE = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
import workflow  # noqa: F401 -- binds the seams
import wf_land_batch
print(json.dumps([[n, sha] for n, sha, _p in wf_land_batch._merges(sys.argv[2], sys.argv[3], sys.argv[4], 9, False)]))
'''


def case_shape(base):
    repo, _other = make(base)
    main = git(repo, "rev-parse", "origin/main")

    def side(name):
        git(repo, "switch", "-q", "-c", name, main)
        write(repo, f"{name}.txt", f"{name}\n")
        commit(repo, f"feat: {name}")
        return git(repo, "rev-parse", "HEAD")

    def merge(first, second, n):
        return git(repo, "commit-tree", f"{second}^{{tree}}", "-p", first, "-p", second, "-m",
                   f"Merge pull request #{n} from acme/b{n}")

    m1 = merge(main, side("b1"), 1)
    roll = git(repo, "commit-tree", f"{m1}^{{tree}}", "-p", m1, "-m", "chore(release): move the oldest releases to x")
    m2 = merge(roll, side("b2"), 2)
    git(repo, "switch", "-q", "-c", "own", m2)
    write(repo, "own.txt", "own\n")
    commit(repo, "fix: the branch's own commit")
    m7 = merge(git(repo, "rev-parse", "HEAD"), side("b7"), 7)
    got = subprocess.run([sys.executable, "-c", SHAPE, str(PLUGIN / "scripts"), str(repo), main, m7], cwd=str(repo),
                         capture_output=True, text=True, env=ENV)
    read = json.loads(got.stdout or "null") if got.returncode == 0 else None
    check("shape: merges #1 and #2 on the base with a roll between them read as one combined tip (both, newest first); "
          "GitHub's #7 into the branch (its first parent the branch's own commit) reads as none",
          read == [[2, m2], [1, m1]], got.stdout + got.stderr)


def case_fork(base):
    repo, other = make(base)
    fork = base / "fork.git"
    git(base, "init", "-q", "--bare", "-b", "main", str(fork))
    git(other, "switch", "-q", "-c", "feat/x", "origin/main")
    write(other, "app.txt", "one\ntwo\n")
    commit(other, "fix: app only, from a fork")
    git(other, "push", "-q", str(fork), "feat/x")
    head = git(other, "rev-parse", "HEAD")
    env = stub(base, {1: ("feat/x", "fix: app")}, green=[])
    solo(repo, env)
    cfg(env, view=(1, {"headRefOid": head, "headRefName": "feat/x"}))
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    has = subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{head}^{{commit}}"], env=ENV,
                         capture_output=True).returncode == 0
    check("fork: a PR whose head only a fork holds (origin has no branch of it; GitHub serves pull/1/head) is read and "
          "reaches the custom's stop in pr land",
          rc == 1 and CUSTOM in stop_line(out) and "cannot read" not in out and has, out)


def dry_stop(out):
    """A dry close stops at land, as the real close does, its stop naming the head rule read on a fetched base."""
    last = (out.strip().splitlines() or [""])[-1]
    return land_line(out) == "step=land state=stop" and last.startswith("stop=land do=") and "fetched origin/main" in last


def case_dry_close(base):
    repo, other = make(base)
    git(repo, "switch", "-q", "-c", "feat/x", "origin/main")
    assert sik(repo, "pr", "branch", "P1", "--name", "feat/x")[0] == 0
    write(repo, "app.txt", "one\ntwo\n")
    commit(repo, "fix: app only")
    git(repo, "push", "-q", "origin", "feat/x")
    git(other, "fetch", "-q", "origin")
    git(other, "switch", "-q", "-c", "feat/x", "origin/feat/x")
    write(other, "app2.txt", "fix\n")
    commit(other, "fix: from another clone")
    git(other, "push", "-q", "origin", "feat/x")
    head = git(other, "rev-parse", "HEAD")
    git(repo, "update-ref", "-d", "refs/remotes/origin/feat/x")
    env = stub(base, {1: ("feat/x", "fix: app")}, green=[head])
    solo(repo, env)
    closable(repo, env, "P1", 1)
    refs = lambda: git(repo, "for-each-ref", "--format=%(refname) %(objectname)")
    fh = repo / ".git" / "FETCH_HEAD"
    before = (refs(), fh.read_text() if fh.exists() else None)
    _rc, out = run(repo, env, "close", "P1", "--dry-run")
    after = (refs(), fh.read_text() if fh.exists() else None)
    has = lambda: subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{head}^{{commit}}"], env=ENV,
                                 capture_output=True).returncode == 0
    dry_has = has()
    rc2, out2 = run(repo, env, "close", "P1")
    check("dry-close: close --dry-run of a PR whose head this clone lacks fetches nothing (no ref, no FETCH_HEAD, the "
          "head still absent) and stops at land naming the head rule read on a fetched origin/main, never gh pr merge; "
          "the real close fetches it and reaches the custom's stop",
          dry_stop(out)
          and "gh pr merge" not in out and before == after and not dry_has
          and land_line(out2) == "step=land state=stop" and CUSTOM in stop_line(out2) and has(),
          out + "\n--\n" + out2 + f"\n-- refs and FETCH_HEAD the same: {before == after}; head fetched: {dry_has}")


def chain(repo, start, *numbers):
    """`Merge pull request #<n>` commits by commit-tree, each on the one before, the lowest on `start`: the top."""
    top = start
    for n in numbers:
        git(repo, "switch", "-q", "-c", f"b{n}", start)
        write(repo, f"b{n}.txt", f"b{n}\n")
        commit(repo, f"fix: b{n}")
        top = git(repo, "commit-tree", f"b{n}^{{tree}}", "-p", top, "-p", f"b{n}", "-m",
                  f"Merge pull request #{n} from acme/b{n}")
    return top


def case_integration(base):
    said = {}
    for name, prs, n in (("a", (7, 8), 1), ("b", (1, 7), 3)):
        repo, _other = make(base / name)
        git(repo, "switch", "-q", "-c", "feat/x", "origin/main")
        assert sik(repo, "pr", "branch", "P1", "--name", "feat/x")[0] == 0
        if name == "a":  # (a) GitHub's merges of stacked PRs #7, #8 into a branch with nothing of its own
            git(repo, "push", "-q", "-u", "origin", "feat/x")
            stacked_merge(repo, "feat/x", "feat/a", 7)
            head = stacked_merge(repo, "feat/x", "feat/b", 8)
        else:  # (b) GitHub's merge of stacked PR #7 straight on a combined tip (#3 on #1 on main)
            head = chain(repo, git(repo, "rev-parse", "origin/main"), 1, 3, 7)
            git(repo, "push", "-q", "origin", f"{head}:refs/heads/feat/x")
        main = origin(base / name, "main")
        env = stub(base / name, {n: ("feat/x", "fix: integrate")}, green=[head])
        solo(repo, env)
        rc, out = run(repo, env, "pr", "land", f"{URL}{n}")
        do = stop_line(out)
        said[name] = (rc == 1 and HELD in do and all(f"{URL}{p}" in do for p in prs) and "never force-pushes" in do
                      and bare(out, head) and origin(base / name, "main") == main, out)
    check("integration: (a) GitHub's merges of stacked PRs #7, #8 into a branch with nothing of its own and (b) #7 merged "
          "straight on a combined tip stop pr land naming the shape and those PRs, never that they left the batch nor a "
          "head of its own, with no reset command; main unmoved",
          said["a"][0] and said["b"][0], said["a"][1] + "\n--\n" + said["b"][1])


def case_dry_stale(base):
    repo, other = make(base)
    stale = git(repo, "rev-parse", "origin/main")
    t0 = move_main(other, "squash.txt")  # main's tip when the batch was built: a plain commit (a squash merge, say)
    git(repo, "fetch", "-q", "origin")
    top = chain(repo, t0, 1, 3)  # the combined tip built on t0, PR 3 its carrier; PR 1 not landing with it
    git(repo, "switch", "-q", "-c", "feat/z", top)
    assert sik(repo, "pr", "branch", "P1", "--name", "feat/z")[0] == 0
    git(repo, "push", "-q", "origin", "feat/z")
    env = stub(base, {3: ("feat/z", "fix: three")}, green=[top])
    solo(repo, env)
    closable(repo, env, "P1", 3)
    git(repo, "update-ref", "refs/remotes/origin/main", stale)  # this clone last read main before t0
    _rc, out = run(repo, env, "close", "P1", "--dry-run")
    unmoved = git(repo, "rev-parse", "refs/remotes/origin/main") == stale
    _rc2, out2 = run(repo, env, "close", "P1")
    check("dry-stale: with origin/main behind the plain commit a combined tip was built on, close --dry-run of its "
          "carrier stops at land naming the head rule read on a fetched origin/main, never gh pr merge, origin/main "
          "unmoved; the real close fetches main and holds naming PR 1",
          dry_stop(out)
          and "gh pr merge" not in out and unmoved and land_line(out2) == "step=land state=stop"
          and HELD in stop_line(out2) and f"{URL}1" in stop_line(out2) and "gh pr merge" not in out2,
          out + "\n--\n" + out2)


HOLD = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
import workflow  # noqa: F401 -- binds the seams
import wf_land_batch
path, main, url = sys.argv[2], sys.argv[3], sys.argv[5]
said = []
for pair in sys.argv[4].split(","):
    h, _, q = pair.partition(":")  # the held head, and the queued one when it differs
    merges, bad = wf_land_batch._foreign(path, main, h, 3, {3: q or h})
    m = {"number": 3, "url": f"{url}3", "branch": "feat/z", "head": q or h}
    said.append(wf_land_batch._hold_text(path, m, h, merges, bad, "main", lambda n: f"{url}{n}"))
print(json.dumps(said))
'''


def bare(text, h) -> bool:
    """The hold's promise: no head named as the branch's own, its commits listed, the reset's cost said, no command."""
    return (not any(w in text for w in UNSAID) and f"git log --oneline --graph origin/main..{h[:7]} lists them all" in text
            and "a reset drops every commit not under the one it keeps" in text)


def case_no_head(base):
    repo, other, env, _h1, _t3 = left_carrier(base / "a")
    git(other, "fetch", "-q", "origin")
    git(other, "switch", "-q", "-c", "feat/z", "origin/feat/z")
    write(other, "z-answer.txt", "answered\n")
    commit(other, "fix: answer the review")  # PR 3's own commit, above the combined tip
    git(other, "push", "-q", "origin", "feat/z")
    rc, out = run(repo, env, "pr", "land", f"{URL}3")
    repo2, _other2 = make(base / "b")
    main = git(repo2, "rev-parse", "origin/main")
    top = chain(repo2, main, 1, 3)
    b3 = git(repo2, "rev-parse", "b3")
    roll = git(repo2, "commit-tree", f"{top}^{{tree}}", "-p", top, "-m",
               "chore(release): move the oldest releases to plugins/sikstack/changelog/01.md")
    git(repo2, "switch", "-q", "-c", "feat/z", top)
    write(repo2, "z-answer.txt", "answered\n")
    commit(repo2, "fix: answer the review")
    above = git(repo2, "rev-parse", "HEAD")
    heads = [top, roll, above, f"{top}:{b3}", f"{above}:{b3}"]
    env2 = stub(base / "b", {1: ("b1", "fix: b1"), 3: ("feat/z", "fix: three")})
    got = subprocess.run([sys.executable, "-c", HOLD, str(PLUGIN / "scripts"), str(repo2), main, ",".join(heads),
                          URL], cwd=str(repo2), capture_output=True, text=True, env=env2)
    said = json.loads(got.stdout or "null") if got.returncode == 0 else None
    check("no-head: a hold names no head as the branch's own, lists its commits, says a reset drops every commit not "
          "kept and prints no reset command: at the PR's own top merge, the batch's roll on it, its own commit above "
          "(the queued head each, and pr land of a left carrier) and the queued form (queued head b3)",
          rc == 1 and HELD in stop_line(out) and bare(out, origin(base / "a", "feat/z")) and isinstance(said, list)
          and len(said) == len(heads) and all(bare(s, h.partition(":")[0]) for s, h in zip(said, heads)),
          out + "\n--\n" + got.stdout + got.stderr)


def case_unread_state(base):
    repo, _other = make(base)
    git(repo, "switch", "-q", "-c", "feat/x", "origin/main")
    assert sik(repo, "pr", "branch", "P1", "--name", "feat/x")[0] == 0
    git(repo, "push", "-q", "-u", "origin", "feat/x")
    head = stacked_merge(repo, "feat/x", "feat/a", 7)
    env = stub(base, {1: ("feat/x", "fix: integrate")}, green=[head])  # the stub cannot read PR 7: gh fails
    solo(repo, env)
    _rc, out = run(repo, env, "pr", "land", f"{URL}1")
    prs = json.loads((Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json").read_text(encoding="utf-8"))["prs"]
    said = []
    for state in ("PENDING", "MERGED"):  # gh answers a state outside OPEN/MERGED/CLOSED, then merged into feat/x
        prs[f"{URL}7"] = {"number": 7, "url": f"{URL}7", "branch": "feat/a", "base": "feat/x", "title": "feat: a",
                          "view": {"state": state}}
        cfg(env, prs=prs)
        said.append(run(repo, env, "pr", "land", f"{URL}1")[1])
    do, odd, do2 = stop_line(out), stop_line(said[0]), stop_line(said[1])
    unread = lambda d: (HELD in d and f"{URL}7's state on GitHub could not be read" in d
                        and "land those PRs with it" in d and "only an open PR" not in d)
    check("unread-state: a PR whose state gh cannot read, or answers PENDING, is named unread, never not open, and both "
          "ways stay (land it with it, or the reset); one GitHub reads MERGED leaves the reset alone",
          unread(do) and unread(odd) and "PENDING" in odd and f"{URL}7 reads MERGED" in do2
          and "land those PRs with it" not in do2, "\n--\n".join([out, *said]))


CASES = [("stacked-custom", case_stacked_custom), ("stacked-release", case_stacked_release),
         ("stacked-held", case_stacked_held), ("shape", case_shape), ("integration", case_integration),
         ("fork", case_fork), ("dry-close", case_dry_close), ("dry-stale", case_dry_stale),
         ("no-head", case_no_head), ("unread-state", case_unread_state)]


if __name__ == "__main__":
    code = run_cases(CASES)
    print(f"land head rule: {len(FAILS)} failed")
    raise SystemExit(code)
