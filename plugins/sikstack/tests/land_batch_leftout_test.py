#!/usr/bin/env python3
"""A PR left out of a batch never reaches its base's history through a combined tip the engine pushed (P155,
wf_land_batch step 2), and main moves only onto a tree a run read. The scratch repos, stub gh and helpers are
tests/land_batch_test.py's.

- leftout-<reason>: PRs 1 and 2 queued, the combined tip pushed to PR 2's branch (the carrier, holding PR 1's head);
  PR 1 then leaves for one reason (changes-requested, head-moved, settle-stop, closed, retargeted, held by a phase
  whose review has not passed): PR 2's landing stops naming its branch, the shape and PR 1 (never that it left, and
  no reset command), even with the carrier's run green; main unmoved, PR 1's head never on it, PR 1 not MERGED, its change on its branch;
- reset: once the operator resets PR 2's branch to its own head, PR 2 lands alone: main holds its change, never PR 1's
  head; PR 1 open with its change; the landed note is the one landing file left in this clone;
- rejoin: PR 1, its head moved by a fix on top, is queued again: both land in one batch, PR 1's change on main;
- left-carrier: a carrier that left (PR 3, its branch holding PR 1, which left too) stops at `pr land` after the rest
  landed, before the custom's stop, and its close stops the same way (never the custom's `gh pr merge`);
- unfetched-head: that carrier's GitHub head is a fix pushed on it from another clone, not fetched here: `pr land` and
  the close fetch it and stop the same way;
- other-clone: a second clone that never pushed the tip (no queue, batch or other file of the first) stops the same way;
- unreadable: a PR moving no release whose GitHub head no clone holds, or whose base fetch fails, stops naming what it
  could not read, never the custom's stop; readable again, an own head whose history holds main's `Merge pull request`
  commits (taken in by a merge of main) reads the custom's stop;
- lone-pushed (red, pending, no checks): a lone PR whose GitHub head is an earlier pushed tip is no lone landing: its
  tip goes through the carrier's run and main does not move while that run is not green.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test mm5, or alone:

    python3 plugins/sikstack/tests/land_batch_leftout_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from base_in_check import check, ENV, FAILS, git, sik  # noqa: E402
from land_batch_test import (  # noqa: E402
    ancestor, cfg, files, green, make, move_main, origin, phase, run, solo, stop_line, stub, URL, write, commit,
)
from land_test import closable, land_line, run_cases  # noqa: E402

REASONS = ("changes-requested", "head-moved", "settle-stop", "closed", "retargeted", "held")
SHAPE = "in the shape a batch landing builds"  # the hold claims the shape it read, never who made it
UNSAID = ("left the batch", "no longer in this batch", "git push --force", "git reset")  # nor a reset command


def state(env, n):
    got = subprocess.run(["gh", "pr", "view", f"{URL}{n}", "--json", "state"], capture_output=True, text=True, env=env)
    return json.loads(got.stdout or "{}").get("state")


def tree(base, rev):
    return git(base / "origin.git", "ls-tree", "-r", "--name-only", rev).splitlines()


def hand_push(base, other, branch, name):
    """Someone pushes a commit on top of `branch` from the clone `other`: its new head."""
    git(other, "fetch", "-q", "origin")
    git(other, "checkout", "-q", "-B", f"hand-{name}", f"origin/{branch}")
    write(other, name, "a fix\n")
    commit(other, f"fix: {name}")
    git(other, "push", "-q", "origin", f"HEAD:{branch}")
    git(other, "checkout", "-q", "main")
    return origin(base, branch)


def two(base):
    """PRs 1 and 2 queued onto a moved main: batch [1, 2], its combined tip pushed to feat/y, waiting on that run."""
    repo, other = make(base)
    h1 = phase(repo, "P1", "feat/x", "Branch one.")
    h2 = phase(repo, "P2", "feat/y", "Branch two.")
    move_main(other)
    env = stub(base, {1: ("feat/x", "feat: one"), 2: ("feat/y", "feat: two")}, green=[h1, h2])
    solo(repo, env)
    run(repo, env, "pr", "land", f"{URL}1")
    run(repo, env, "pr", "land", f"{URL}2")
    t2 = origin(base, "feat/y")
    assert ancestor(base, h1, t2) and t2 != h2, "setup: no combined tip holding PR 1 on feat/y"
    return repo, other, env, h1, h2, t2


def leave(base, repo, other, env, reason):
    if reason == "changes-requested":
        cfg(env, view=(1, {"reviewDecision": "CHANGES_REQUESTED"}))
    elif reason == "head-moved":
        hand_push(base, other, "feat/x", "x-fix.txt")
    elif reason == "settle-stop":
        move_main(other, "feat-x.txt")  # an add/add conflict with PR 1's own file: its settle stops
    elif reason == "closed":
        cfg(env, view=(1, {"state": "CLOSED"}))
    elif reason == "retargeted":
        cfg(env, view=(1, {"baseRefName": "dev"}))
    else:  # held: phase P1 reopened, its review not passed, recording PR 1
        pj = repo / ".sikstack/works/phases/active/P1/phase.json"
        data = json.loads(pj.read_text(encoding="utf-8"))
        pr = data.get("pr") if isinstance(data.get("pr"), dict) else {}
        pr["branches"] = [dict(e, url=f"{URL}1") for e in (pr.get("branches") or [{"branch": "feat/x"}])]
        data.update(pass_record=data.get("pass_record") or True, pr=pr,
                    review=dict(data.get("review") or {}, status="pending"))
        pj.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def held_stop(base, env, out, h1, main0, branch="feat/y", pr=1):
    do = stop_line(out)
    return (f"{branch}'s head" in do and SHAPE in do and f"{URL}{pr}" in do and "never force-pushes" in do
            and not any(w in do for w in UNSAID) and origin(base, "main") == main0 and not ancestor(base, h1, main0)
            and state(env, pr) != "MERGED")


def case_reason(reason):
    def case(base):
        repo, other, env, h1, h2, t2 = two(base)
        main0 = origin(base, "main")
        leave(base, repo, other, env, reason)
        main_now = origin(base, "main")
        rc, out = run(repo, env, "pr", "land", f"{URL}2")
        green(env, origin(base, "feat/y"))
        rc2, out2 = run(repo, env, "pr", "land", f"{URL}2")
        x = origin(base, "feat/x")
        check(f"leftout-{reason}: PR 1 left a batch whose combined tip on feat/y holds it: PR 2's landing stops (and "
              f"again with the carrier's run green) naming feat/y and PR 1, no reset command; main unmoved, PR 1's head "
              f"not on it, PR 1 not MERGED, its change on its branch",
              rc == 1 and rc2 == 1 and held_stop(base, env, out, h1, main_now) and held_stop(base, env, out2, h1, main_now)
              and "feat-x.txt" in tree(base, x) and ancestor(base, h1, x) and (reason == "settle-stop" or main_now == main0),
              out + "\n--\n" + out2)
    return case


def case_reset(base):
    repo, other, env, h1, h2, t2 = two(base)
    cfg(env, view=(1, {"reviewDecision": "CHANGES_REQUESTED"}))
    run(repo, env, "pr", "land", f"{URL}2")
    git(base / "origin.git", "update-ref", "refs/heads/feat/y", h2, t2)  # the operator's reset (a force push)
    git(repo, "reset", "-q", "--keep", h2)  # and of the checkout holding feat/y
    rc, out = run(repo, env, "pr", "land", f"{URL}2")
    green(env, origin(base, "feat/y"))
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}2")
    main = origin(base, "main")
    left = [p.name.split(".")[-1] for p in files(repo, "sikstack-land.*")]
    check("reset: once the operator resets feat/y to PR 2's own head, PR 2 lands alone (its tip pushed to feat/y, then "
          "main): main holds its change, never PR 1's head; PR 1 open, its change on its branch; the landed note is the "
          "one file of the landing left in this clone (no queue entry, batch record or pending record)",
          rc == 1 and "waits on its carrier" in out and rc2 == 0 and "landed=host:feat/y" in out2
          and not ancestor(base, h1, main) and "feat-y.txt" in tree(base, main) and "feat-x.txt" not in tree(base, main)
          and state(env, 1) == "OPEN" and state(env, 2) == "MERGED" and left == ["landed"],
          out + "\n--\n" + out2 + f"\n-- files left: {left}")


def case_rejoin(base):
    repo, other, env, h1, h2, t2 = two(base)
    h1b = hand_push(base, other, "feat/x", "x-fix.txt")
    rc, out = run(repo, env, "pr", "land", f"{URL}2")
    green(env, h1b)
    git(repo, "fetch", "-q", "origin")  # the fix pushed by someone else, read here as the precheck says
    rc1, out1 = run(repo, env, "pr", "land", f"{URL}1")  # PR 1 queued again at its new head: the batch [2, 1]
    green(env, origin(base, "feat/x"))
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
    main = origin(base, "main")
    check("rejoin: PR 1, its head moved by a fix on top, is queued again: PR 2's stop clears, both land in one batch "
          "(the earlier combined tip kept reachable, every PR it holds landing), PR 1's change and fix on main",
          rc == 1 and SHAPE in stop_line(out) and rc1 == 1 and rc2 == 0 and "landed=" in out2
          and ancestor(base, h1b, main) and ancestor(base, t2, main) and {"feat-x.txt", "x-fix.txt", "feat-y.txt"}
          <= set(tree(base, main)) and state(env, 1) == "MERGED" and state(env, 2) == "MERGED",
          out + "\n--\n" + out1 + "\n--\n" + out2)


def left_carrier(base):
    """PRs 1, 2, 3 queued, the combined tip t3 (holding PR 1's head) pushed to PR 3's branch feat/z; PRs 1 and 3 get change
    requests, PR 2 lands alone after the operator's reset, then PR 3's change request is answered (PR 1's stands)."""
    repo, other = make(base)
    h1 = phase(repo, "P1", "feat/x", "Branch one.")
    h2 = phase(repo, "P2", "feat/y", "Branch two.")
    h3 = phase(repo, "P3", "feat/z", "Branch three.")
    move_main(other)
    env = stub(base, {1: ("feat/x", "feat: one"), 2: ("feat/y", "feat: two"), 3: ("feat/z", "feat: three")},
               green=[h1, h2, h3])
    solo(repo, env)
    for n in (1, 2, 3):
        run(repo, env, "pr", "land", f"{URL}{n}")
    t3 = origin(base, "feat/z")
    cfg(env, view=(1, {"reviewDecision": "CHANGES_REQUESTED"}))
    cfg(env, view=(3, {"reviewDecision": "CHANGES_REQUESTED"}))
    t2 = origin(base, "feat/y")
    rc, out = run(repo, env, "pr", "land", f"{URL}2")
    git(base / "origin.git", "update-ref", "refs/heads/feat/y", h2, t2)  # the operator's reset of the named branch
    git(repo, "branch", "-f", "feat/y", h2)
    run(repo, env, "pr", "land", f"{URL}2")
    green(env, origin(base, "feat/y"))
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}2")
    cfg(env, view=(3, {}))  # PR 3's change request answered; PR 1's stands
    assert rc == 1 and rc2 == 0 and ancestor(base, h1, t3), "setup: PR 2 did not land after its reset\n" + out + out2
    return repo, other, env, h1, t3


def close_p3(base, repo, env):
    """PR 3's own run green, its phase closable, its branch checked out: `close P3`."""
    green(env, origin(base, "feat/z"))
    closable(repo, env, "P3", 3)
    git(repo, "switch", "-q", "feat/z")
    return run(repo, env, "close", "P3")


def held_land(base, env, out, h1, main, branch="feat/z"):
    return held_stop(base, env, out, h1, main, branch) and "custom" not in stop_line(out) and "gh pr merge" not in out


def case_left_carrier(base):
    repo, other, env, h1, t3 = left_carrier(base)
    main = origin(base, "main")
    rc3, out3 = run(repo, env, "pr", "land", f"{URL}3")
    rc4, out4 = close_p3(base, repo, env)
    check("left-carrier: PR 3 (a carrier that left, its branch holding PR 1, which left too) stops at pr land after PR 2 "
          "landed, naming feat/z and PR 1, before the custom's stop; its close's land step stops the same way, never "
          "the custom's gh pr merge; main unmoved, PR 1's head never on it",
          rc3 == 1 and held_land(base, env, out3, h1, main) and land_line(out4) == "step=land state=stop"
          and held_land(base, env, out4, h1, main) and not ancestor(base, h1, origin(base, "main")),
          out3 + "\n--\n" + out4)


def case_unfetched_head(base):
    repo, other, env, h1, t3 = left_carrier(base)
    main = origin(base, "main")
    fix = hand_push(base, other, "feat/z", "z-fix.txt")  # PR 3's answer, pushed from another clone, not fetched here
    has = subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{fix}^{{commit}}"], env=ENV,
                         capture_output=True).returncode == 0
    rc, out = run(repo, env, "pr", "land", f"{URL}3")
    rc2, out2 = close_p3(base, repo, env)
    check("unfetched-head: PR 3's GitHub head is a fix pushed on feat/z from another clone, not fetched here: pr land "
          "fetches it and stops naming feat/z and PR 1, and so does the close's land step; never the custom's stop",
          not has and ancestor(base, t3, fix) and rc == 1 and held_land(base, env, out, h1, main)
          and land_line(out2) == "step=land state=stop" and held_land(base, env, out2, h1, main), out + "\n--\n" + out2)


def case_other_clone(base):
    repo, _other, env, h1, t3 = left_carrier(base)
    main = origin(base, "main")
    two_ = base / "two"
    git(base, "clone", "-q", str(base / "origin.git"), str(two_))
    assert sik(two_, "init")[0] == 0
    solo(two_, env)
    mine = sorted(p.name for p in (two_ / ".git").glob("sikstack-land.*"))
    rc, out = run(two_, env, "pr", "land", f"{URL}3")
    check("other-clone: a second clone that never pushed the combined tip (no queue, batch or tip file) stops PR 3's "
          "pr land the same way, naming feat/z and PR 1; never the custom's stop",
          mine == [] and rc == 1 and held_land(base, env, out, h1, main), out)


def case_unreadable(base):
    repo, other = make(base)
    git(repo, "switch", "-q", "-c", "feat/x", "origin/main")
    write(repo, "app.txt", "one\ntwo\n")
    commit(repo, "fix: app only")  # no release moved: the repo's custom lands it
    git(repo, "push", "-q", "-u", "origin", "feat/x")
    env = stub(base, {1: ("feat/x", "fix: app")}, green=[])
    solo(repo, env)
    cfg(env, view=(1, {"headRefOid": "f" * 40}))  # GitHub names a head no clone holds
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    cfg(env, view=(1, {}))
    url = git(repo, "remote", "get-url", "origin")
    git(repo, "remote", "set-url", "origin", str(base / "gone.git"))  # every fetch fails
    rc2, out2 = run(repo, env, "pr", "land", f"{URL}1")
    git(repo, "remote", "set-url", "origin", url)
    git(other, "pull", "-q", "--ff-only", "origin", "main")  # main gains a merge of another PR (GitHub's, by its custom)
    git(other, "switch", "-q", "-c", "feat/q")
    write(other, "q.txt", "q\n")
    commit(other, "feat: q")
    git(other, "switch", "-q", "main")
    git(other, "merge", "-q", "--no-ff", "feat/q", "-m", "Merge pull request #7 from acme/feat/q")
    git(other, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    git(repo, "merge", "-q", "--no-edit", "origin/main")  # the PR takes main in: its history holds that merge
    git(repo, "push", "-q", "origin", "feat/x")
    rc3, out3 = run(repo, env, "pr", "land", f"{URL}1")
    unread = lambda o: "cannot read whether feat/x's head holds another PR's merge" in stop_line(o) and "custom" not in stop_line(o)
    check("unreadable: a PR moving no release whose GitHub head no clone holds, or whose base fetch fails, stops naming "
          "what it could not read (never the custom's stop); readable, an own head holding main's merge of another PR "
          "(taken in from main) reads the custom's stop",
          rc == 1 and unread(out) and "ffffff" in stop_line(out) and rc2 == 1 and unread(out2)
          and "origin/main could not be read" in stop_line(out2) and rc3 == 1 and "by its repo's custom" in stop_line(out3)
          and "gh pr merge" in stop_line(out3), out + "\n--\n" + out2 + "\n--\n" + out3)


def lone_pushed(base, how):
    """PR 2 alone on an unmoved main, its GitHub head a tip pushed to it earlier (noted, holding only itself)."""
    repo, _other = make(base)
    h2 = phase(repo, "P2", "feat/y", "Branch two.")
    main0 = origin(base, "main")
    runs = [dict(databaseId=5, headSha=h2, headBranch="feat/y", event="pull_request", workflowName="ci",
                 status="completed", conclusion="success")] if how == "no-checks" else []
    env = stub(base, {2: ("feat/y", "feat: two")}, green=None if how == "no-checks" else [], runs=runs)
    solo(repo, env)
    t = git(repo, "commit-tree", f"{h2}^{{tree}}", "-p", h2, "-m", "Merge pull request #2 from acme/feat/y")
    git(repo, "push", "-q", "origin", f"{t}:refs/heads/feat/y")
    git(repo, "merge", "-q", "--ff-only", t)
    gd, key = repo / ".git", f"sikstack-land.main.{hashlib.sha1(b'main').hexdigest()[:8]}"  # wf_land_lock.base_key
    me = {"number": 2, "url": f"{URL}2", "branch": "feat/y", "head": h2}
    (gd / f"{key}.batch").write_text(json.dumps(
        {"base": "main", "main": "0" * 40, "tip": t, "members": [me], "pushed": {"2": [t]}}), encoding="utf-8")
    (gd / "sikstack-land.2.queued").write_text(json.dumps(dict(me, base="main", declared=[], ci=None,
                                                               at="2026-12-15T00:00:00+00:00")), encoding="utf-8")
    if how == "red":
        cfg(env, red=[t])
    elif how == "no-checks":
        at = Path(env["PATH"].split(":", 1)[0]) / "prs.json"
        data = json.loads(at.read_text(encoding="utf-8"))
        data["prs"][f"{URL}2"]["checks"] = "none"
        at.write_text(json.dumps(data), encoding="utf-8")
    rc, out = run(repo, env, "pr", "land", f"{URL}2")
    y = origin(base, "feat/y")
    check(f"lone-pushed ({how}): PR 2, its settle making no commit but its GitHub head a tip pushed to it earlier, is no "
          f"lone landing: its tip is pushed to feat/y (holding that head) and main does not move while the carrier's run "
          f"is not green",
          rc == 1 and origin(base, "main") == main0 and y != t and ancestor(base, t, y) and "waits on its carrier" in out
          and "landed=" not in out, out)


CASES = [*((f"leftout-{r}", case_reason(r)) for r in REASONS), ("reset", case_reset), ("rejoin", case_rejoin),
         ("left-carrier", case_left_carrier), ("unfetched-head", case_unfetched_head), ("other-clone", case_other_clone),
         ("unreadable", case_unreadable), *((f"lone-pushed-{h}", lambda b, h=h: lone_pushed(b, h))
                                                for h in ("red", "pending", "no-checks"))]


if __name__ == "__main__":
    code = run_cases(CASES)
    print(f"land batch left out: {len(FAILS)} failed")
    raise SystemExit(code)
