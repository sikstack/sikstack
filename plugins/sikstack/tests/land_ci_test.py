#!/usr/bin/env python3
"""A fresh tip reads pending, never "no CI" (wf_ci), on land_test's scratch repos and stub `gh` (nothing leaves this
machine; `gh run list` answers the stub's `runs`, a headSha `refs/heads/<b>` reading that branch's tip on the origin):

- pr: the close's `ci` step on a PR tip gh reads "no checks reported" on: runs on the branch's earlier tips stop at
  `ci` naming the time the stop clears and the watch command (ci pending, nothing landed); no run on the branch but
  the repo's `pull_request` runs: the same; so do a commit dated long ago but pushed just now (a fresh `updated_at`,
  recorded), the Ready flip just read (CI on `ready_for_review`: `ready_at` stamped now) and a PR Ready long ago, read
  a draft again, then Ready (`ready_at` stamped afresh); `mergeable: CONFLICTING` (P139-d8's case) stops naming the
  conflict and `pr base-in`, never a wait; no run anywhere reads none and lands; the tip's committer date and the
  entry's `updated_at` and `ready_at` all past the 10 min bound read `none (no run started in 10 min)` and land, and so
  does one whose view's `updatedAt` moved just now with no push (a comment, a review: only what the engine recorded
  counts); the flip just read stops, and the rerun 10 min later lands; a gh error (`gh run list` on the no-checks
  path, or `gh pr checks` itself) stops at `ci` naming gh's why and `fix gh`, no watch command;
- hand: the repo has past `pull_request` runs but its workflow files start only by hand: the close reads none at once,
  saying so, and lands; with one that names `pull_request` it stops as above;
- again: right after the Ready flip, and right after the landing's push of the combined tip (GitHub still serving the
  old head, then listing no run), one close finds the run seconds later and stops naming its watch;
- main: the land's read of main's tip against the set main's earlier tip ran (`push`, `workflow_run`): one queued, in
  progress, not started yet or failed on the tip stops `pr land` and the close at `land` naming the run and `gh run
  watch <id> --exit-status` (`gh run list --commit <sha>` for one not started, with the `paths:` / `[skip ci]` note and
  the time the stop clears; `gh run view <id> --log-failed` for a failure), main's ref unchanged and no pending record
  after each stop; a failure behind 70 newer `schedule` and `workflow_dispatch` runs stops too (read per event); a gh
  error reading the runs stops too; a green set with a `workflow_dispatch` deploy still running on the tip lands; a
  workflow not started 10 min after the tip's committer date is not waited on (one `land:` line) and it lands;
- push: main moved and its tip in progress: the stop pushes nothing (origin's feat/x and main, the local branch and the
  entry's head unchanged), in the worktree holding the branch and through the temporary checkout; once main is green
  the rerun reads the head unchanged and the PR's CI as before, pushes the combined tip to the PR branch and stops on
  its run (P155), and once that run is green lands; main moved after try 1's fetch (`race`):
  try 2 stops on the moved tip saying what this landing pushed: nothing when try 1 was up to date; when try 1 made a
  real merge, the PR branch's new head (origin's feat/x; under the close the entry's recorded head too, and the rerun
  once main is green reads it unchanged and lands);
- window: a fetch in another worktree moves origin/main between the confirm and the settle (`between`), on try 1 (in
  the worktree holding the branch and through the temporary checkout) and on try 2: the moved tip is never merged
  unread; in progress, the next try confirms it and stops with main unchanged; green, the landing's merge has it as its
  first parent and main's first-parent history keeps every tip main had.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 66, or alone:

    python3 plugins/sikstack/tests/land_ci_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from land_test import bump, closable, land_line, pending, run, run_cases, solo, stub, URL  # noqa: E402
from base_in_check import check, commit, ENV, git, make, write  # noqa: E402

os.environ["SIKSTACK_TEST_TIME_SCALE"] = "0.01"  # the poll of a stop (wf_ci.Look): 0.6 s here; case_again sets its own
OLD = "2026-12-01T00:00:00+00:00"  # a committer date long past the 10 min bound
EARLIER = "e" * 40  # main's (or a branch's) earlier tip


def runs_of(*specs) -> list:
    """`(id, headSha, workflow, event, status, conclusion, branch)` tuples as the stub's `runs`."""
    return [dict(databaseId=i, headSha=sha, workflowName=wf, event=ev, status=st, conclusion=co, headBranch=br)
            for i, sha, wf, ev, st, co, br in specs]


def set_cfg(env, runs=None, **pr) -> None:
    """The stub's prs.json: `runs` (when given) and PR 1's keys (`checks`, `view`)."""
    path = Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if runs is not None:
        data["runs"] = runs
    data["prs"][f"{URL}1"].update(pr)
    path.write_text(json.dumps(data), encoding="utf-8")


def set_keys(env, **keys) -> None:
    """The stub's own prs.json keys (`api`, `late`)."""
    path = Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json"
    path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), **keys)), encoding="utf-8")


def origin_main(base) -> str:
    return git(base / "origin.git", "rev-parse", "main")


def ready(base, runs, view=None, old=False):
    """A repo whose P1 records PR 1 (feat/x, 0.44.0 over main 0.43.0) gh reads no checks on; `old`: its tip's committer
    date long past."""
    repo, _other = make(base, start="0.43.0")
    env = stub(base, base / "origin.git", {1: ("feat/x", "feat: one")}, runs=runs)
    set_cfg(env, checks="none", view=view or {})
    solo(repo, env)
    if old:
        ENV["GIT_COMMITTER_DATE"] = OLD
    try:
        bump(repo, "0.44.0", "Branch one.")
    finally:
        ENV.pop("GIT_COMMITTER_DATE", None)
    closable(repo, env, "P1", 1)
    return repo, env


def entry_set(repo, **keys) -> dict:
    """PR 1's entry in P1's phase.json, with `keys` written first (None drops a key)."""
    path = repo / ".sikstack/works/phases/active/P1/phase.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    e = data["pr"]["branches"][0]
    if keys:
        e.update(keys)
        for k in [k for k, v in keys.items() if v is None]:
            del e[k]
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return e


def ago(seconds) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - seconds))


def clears(repo, tip) -> str:
    """When the runless stop clears: CI_BOUND after the latest of the tip's committer date and the entry's recorded
    updated_at and ready_at, up to the minute, local."""
    e = entry_set(repo)
    at = max([float(git(repo, "log", "-1", "--format=%ct", tip))]
             + [datetime.fromisoformat(e[k].replace("Z", "+00:00")).timestamp() for k in ("updated_at", "ready_at") if e.get(k)])
    return datetime.fromtimestamp(math.ceil((at + 600) / 60) * 60).astimezone().isoformat(timespec="minutes")


def case_pr(base):
    hist = runs_of((1, EARLIER, "smoke", "pull_request", "completed", "success", "feat/x"))
    elsewhere = runs_of((2, "b" * 40, "smoke", "pull_request", "completed", "success", "feat/other"))
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    watch = f"gh pr checks {URL}1 --watch --fail-fast (pending or unread); then sikstack close P1"
    for name, runs, view, old, keys, why, says in (
            ("history", hist, None, False, {}, "its branch's earlier tips had runs", ""),
            ("repo", elsewhere, None, False, {}, "the repo has pull_request runs", ""),
            ("pushed-now", hist, {"updatedAt": now}, True, {"ready_at": ago(660)}, "its branch's earlier tips had runs",
             ": its commit dated long ago, its Ready flip recorded 11 min ago, pushed just now (a fresh updated_at, recorded)"),
            ("flip-now", elsewhere, {"updatedAt": now}, True, {"state": "draft"}, "the repo has pull_request runs",
             ": CI on ready_for_review, its commit and record long past, the Ready flip just read (ready_at stamped now)"),
            ("undo", elsewhere, None, True, {"state": "ready", "ready_at": ago(3600)}, "the repo has pull_request runs",
             ": Ready an hour ago, a draft again (the close reads it so, clearing ready_at), Ready again just now")):
        repo, env = ready(base / name, runs, view, old)
        entry_set(repo, **keys)
        if name == "undo":
            set_cfg(env, view={"isDraft": True})
            rc, out = run(repo, env, "close", "P1")
            undone = "stop=ready do=gh pr ready" in out and entry_set(repo).get("ready_at") is None
            set_cfg(env, view={"isDraft": False, "updatedAt": now})
        main0 = origin_main(base / name)
        rc, out = run(repo, env, "close", "P1")
        tip = git(repo, "rev-parse", "HEAD")
        pj = json.loads((repo / ".sikstack/works/phases/active/P1/phase.json").read_text(encoding="utf-8"))
        stop = (f"stop=ci do=host:feat/x: no run on its tip {tip[:7]} yet ({why}): this stop clears at {clears(repo, tip)} "
                f"(10 min after the latest of its committer date, updated_at as pr record read it and ready_at); a run GitHub "
                f"lists before then is waited on: {watch}")
        check(f"pr ({name}): a tip gh reads no checks on stops at ci naming when it clears and the watch command (ci "
              f"pending), nothing landed{says}", "step=ci state=stop" in out.splitlines() and stop in out.splitlines()
              and land_line(out) == "step=land state=due" and pj["pr"]["branches"][0]["ci"] == "pending"
              and origin_main(base / name) == main0 and (name != "undo" or undone), out)
    repo, env = ready(base / "conflict", hist, {"mergeable": "CONFLICTING"})
    main0 = origin_main(base / "conflict")
    rc, out = run(repo, env, "close", "P1")
    want = ("stop=ci do=host:feat/x conflicts with its base, so GitHub starts no pull_request run on its tip and no check "
            "confirms it: take the base in (sikstack pr base-in P1 --branch feat/x), push it, re-record it (sikstack pr "
            f"record P1 --branch feat/x --url {URL}1); then sikstack close P1")
    check("pr (conflict, P139-d8's case): a conflicting PR with no run on its tip stops at ci naming the conflict and pr "
          "base-in, never a wait; nothing landed", want in out.splitlines() and origin_main(base / "conflict") == main0
          and "--watch" not in out, out)
    for name, runs, old, says in (("none", [], False, "no run anywhere reads none, as before"),
                                  ("bound", hist, True, "runless 10 min past its committer date, the entry's updated_at "
                                                        "and its recorded Ready flip reads none"),
                                  ("flip", hist, True, "runless 10 min past its committer date, the entry's updated_at "
                                                       "and its recorded Ready flip, the view's updatedAt moved just now "
                                                       "with no push (a comment, a review), reads none"),
                                  ("later", elsewhere, True, "the Ready flip just read stops pending; the rerun 10 min "
                                                             "later (its stamp moved back), the stamp kept, reads none")):
        repo, env = ready(base / name, runs, None, old)
        entry_set(repo, ready_at=None if name in ("none", "later") else ago(660))
        if name == "flip":
            set_cfg(env, view={"updatedAt": now})
        first = "step=ci state=stop"
        if name == "later":
            rc, out = run(repo, env, "close", "P1")
            first = next((ln for ln in out.splitlines() if ln.startswith("step=ci ")), "")
            stamp = entry_set(repo)["ready_at"]
            entry_set(repo, ready_at=datetime.fromtimestamp(datetime.fromisoformat(stamp).timestamp() - 601).astimezone()
                      .isoformat(timespec="seconds"))
        note = "host:feat/x none" + ("" if name == "none" else " (no run started in 10 min)")
        rc, out = run(repo, env, "close", "P1")
        check(f"pr ({name}): {says} and goes on to land", f"step=ci state=done -- {note}" in out.splitlines()
              and land_line(out).startswith("step=land state=done -- landed host:feat/x as 0.44.0")
              and first == "step=ci state=stop", out)
    for name, cfg, why in (("run list", {"runs": "fail"}, "gh run failed: HTTP 502: Bad Gateway"),
                           ("pr checks", {"checks": "fail"}, "gh pr failed: HTTP 502: Bad Gateway")):
        repo, env = ready(base / name.replace(" ", "-"), [])
        set_cfg(env, **cfg)
        rc, out = run(repo, env, "close", "P1")
        check(f"pr (gh error, {name}): the ci stop names gh's why and fix gh, never a watch that cannot wait",
              f"stop=ci do=host:feat/x: its CI could not be read ({why}): fix gh; then sikstack close P1" in out.splitlines()
              and land_line(out) == "step=land state=due", out)


def workflow(repo, on: str) -> None:
    """feat/x takes a workflow file starting on `on`, pushed."""
    write(repo, ".github/workflows/ci.yml", f"name: smoke\non:\n  {on}:\njobs:\n  a:\n    runs-on: x\n")
    commit(repo, f"ci: on {on}")
    git(repo, "push", "-q", "origin", "HEAD")


def forget(env) -> None:
    """The stub's log so far gone, so its `late` runs count from the next call."""
    (Path(env["PATH"].split(os.pathsep, 1)[0]) / "gh.log").unlink()


def case_hand(base):
    past = runs_of((2, "b" * 40, "smoke", "pull_request", "completed", "success", "feat/other"))
    for on in ("workflow_dispatch", "pull_request"):
        repo, env = ready(base / on, past)
        set_keys(env, api={})
        workflow(repo, on)
        assert run(repo, env, "pr", "record", "P1", "--url", f"{URL}1")[0] == 0
        rc, out = run(repo, env, "close", "P1")
        if on == "pull_request":
            check("hand (pull_request): a workflow that names pull_request still stops at ci, naming when it clears",
                  "step=ci state=stop" in out.splitlines() and "this stop clears at" in out, out)
            continue
        check("hand (workflow_dispatch): past pull_request runs, no workflow that starts on a pull request: ci is done at once, "
              "saying so, and the close lands", "step=ci state=done -- host:feat/x none (no workflow starts on a pull request: "
              in out and land_line(out).startswith("step=land state=done -- landed host:feat/x as 0.44.0"), out)


def case_again(base):
    os.environ["SIKSTACK_TEST_TIME_SCALE"] = ENV["SIKSTACK_TEST_TIME_SCALE"] = "0.5"  # 30 s to find it in, 2.5 s a look
    elsewhere = runs_of((2, "b" * 40, "smoke", "pull_request", "completed", "success", "feat/other"))
    repo, env = ready(base / "flip", elsewhere, {"updatedAt": ago(0)}, old=True)
    entry_set(repo, state="draft", ready_at=None)
    set_keys(env, late=runs_of((9, "refs/heads/feat/x", "smoke", "pull_request", "in_progress", None, "feat/x")))
    forget(env)
    rc, dry = run(repo, env, "close", "P1", "--dry-run")
    check("again (dry run): it looks once, no wait and no line", "step=ci state=stop" in dry.splitlines()
          and "no run on its tip" in dry and "looking again" not in dry, dry)
    forget(env)
    rc, out = run(repo, env, "close", "P1")
    tip = git(repo, "rev-parse", "HEAD")
    check("again (flip): a run listed seconds after the Ready flip is found by the same close: one ci: line, then the stop "
          "naming that run's watch", sum(ln.startswith("ci: ") and "looking again" in ln for ln in out.splitlines()) == 1
          and f"stop=ci do=host:feat/x: smoke in_progress on its tip {tip[:7]} (run 9): gh run watch 9 --exit-status; " in out
          and "no run on its tip" not in out, out)

    b = base / "push"
    repo, env = ready(b, [])
    main_commit(b / "other", "web.txt", True)
    head = git(repo, "rev-parse", "HEAD")
    prs = f"{URL}1"
    cfg = json.loads((b / "gh/prs.json").read_text(encoding="utf-8"))
    cfg["prs"][prs]["stale"] = {"head": head, "views": 1}
    cfg["runs"] = runs_of((2, "b" * 40, "smoke", "pull_request", "completed", "success", "feat/other"))
    cfg["late"] = runs_of((9, "refs/heads/feat/x", "smoke", "pull_request", "in_progress", None, "feat/x"))
    (b / "gh/prs.json").write_text(json.dumps(cfg), encoding="utf-8")
    entry_set(repo, updated_at=ago(700), ready_at=ago(700), ci="none")
    forget(env)
    rc, out = run(repo, env, "pr", "land", prs)
    tip = git(b / "origin.git", "rev-parse", "feat/x")
    looks = [ln for ln in out.splitlines() if "looking again" in ln]
    check("again (push): GitHub serving the old head after the landing's push, then listing no run, is looked at again: one "
          "land: line, then the stop naming the pushed tip's run; main untouched", rc == 1 and tip != head and len(looks) == 1
          and looks[0].startswith(f"land: GitHub does not read {prs}'s head at the pushed {tip[:7]} yet")
          and f"(run 9): gh run watch 9 --exit-status" in out and "GitHub reads its head at" not in out, out)


def main_runs(*tip) -> list:
    """Main's earlier tip ran ci (push), publish (workflow_run) and a deploy (workflow_dispatch), all green; `tip`
    `(id, workflow, event, status, conclusion)` on main's tip."""
    return runs_of(*((i, "refs/heads/main", wf, ev, st, co, "main") for i, wf, ev, st, co in tip),
                   (1, EARLIER, "ci", "push", "completed", "success", "main"),
                   (2, EARLIER, "publish", "workflow_run", "completed", "success", "main"),
                   (3, EARLIER, "deploy", "workflow_dispatch", "completed", "success", "main"))


def case_main(base):
    repo, env = ready(base / "stops", [])
    set_cfg(env, checks=None)
    tip = origin_main(base / "stops")
    clears = int(git(base / "stops/origin.git", "log", "-1", "--format=%ct", tip)) + 600
    clears = datetime.fromtimestamp(math.ceil(clears / 60) * 60).astimezone().isoformat(timespec="minutes")  # rounded up
    rerun_land, rerun_close = f"; then sikstack pr land {URL}1", "; then sikstack close P1"
    crowd = [(100 + i, "uptime" if i % 2 else "deploy", "schedule" if i % 2 else "workflow_dispatch", "completed",
              "success") for i in range(70)]
    for name, runs, says in (
            ("queued", main_runs((11, "ci", "push", "queued", None)), "ci queued (run 11): gh run watch 11 --exit-status"),
            ("in progress", main_runs((12, "ci", "push", "in_progress", None)),
             "ci in_progress (run 12): gh run watch 12 --exit-status"),
            ("not started", main_runs((13, "ci", "push", "completed", "success")),
             f"publish not started yet on {tip[:7]} (main's earlier tip ran it): read it (gh run list --commit {tip} "
             f"--repo acme/rel); a `paths:` filter or `[skip ci]` may skip it on this commit: this stop clears at "
             f"{clears} (10 min after its commit)"),
            ("failed", main_runs((14, "ci", "push", "completed", "failure"), (15, "publish", "workflow_run", "completed",
                                                                               "success")),
             "ci failure (run 14): gh run view 14 --log-failed"),
            ("failed behind 70 schedule and dispatch runs", main_runs(*crowd, (14, "ci", "push", "completed", "failure")),
             "ci failure (run 14): gh run view 14 --log-failed"),
            ("gh error", "fail", "main's runs could not be read (gh run failed: HTTP 502: Bad Gateway): fix gh")):
        set_cfg(env, runs=runs)
        for how in ("pr land", "close"):
            rc, out = run(repo, env, *(["pr", "land", f"{URL}1"] if how == "pr land" else ["close", "P1"]))
            line = next((ln for ln in out.splitlines() if ln.startswith("stop=land do=")), "")
            check(f"main ({name}, {how}): main's tip unconfirmed stops before any push to main, naming the run and its "
                  "command, then the rerun; main's ref unchanged, no pending record",
                  line.startswith(f"stop=land do=main's tip {tip[:7]} is not confirmed green yet, so nothing was pushed "
                                  f"to main") and says in line
                  and line.endswith(rerun_land if how == "pr land" else rerun_close)
                  and (rc == 1 if how == "pr land" else land_line(out) == "step=land state=stop")
                  and origin_main(base / "stops") == tip and not pending(repo), out)
    set_cfg(env, runs=main_runs((21, "ci", "push", "completed", "success"), (22, "publish", "workflow_run", "completed",
                                                                            "success"),
                                (23, "deploy", "workflow_dispatch", "in_progress", None)))
    rc, out = run(repo, env, "close", "P1")
    check("main (green): the set main's earlier tip ran is green on its tip, a workflow_dispatch deploy still running "
          "is never waited on, and the close lands", land_line(out).startswith("step=land state=done -- landed host:feat/x as 0.44.0")
          and origin_main(base / "stops") != tip, out)
    repo, env = ready(base / "bound", [])
    set_cfg(env, checks=None, runs=main_runs((31, "ci", "push", "completed", "success")))
    other = base / "bound/other"
    git(other, "pull", "-q", "--ff-only", "origin", "main")
    write(other, "main.txt", "main moved\n")
    ENV["GIT_COMMITTER_DATE"] = OLD
    try:
        commit(other, "fix: main, committed long ago")
    finally:
        ENV.pop("GIT_COMMITTER_DATE", None)
    git(other, "push", "-q", "origin", "main")
    tip = origin_main(base / "bound")
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    note = (f"land: publish never started on main's tip {tip[:7]} (10 min since its commit): not waited on")
    check("main (bound): a workflow of the set not started 10 min after main's tip's committer date is not waited on "
          "(one land: line) and it lands", rc == 0 and note in out.splitlines() and "landed=host:feat/x" in out, out)


def case_push(base):
    for where in ("worktree", "temporary"):
        b = base / where
        repo, env = ready(b, [])
        if where == "temporary":
            git(repo, "switch", "-q", "main")
        other, head = b / "other", git(repo, "rev-parse", "refs/heads/feat/x")
        prs = runs_of((7, head, "smoke", "pull_request", "completed", "success", "feat/x"))
        git(other, "pull", "-q", "--ff-only", "origin", "main")
        write(other, "web.txt", "main moved\n")
        commit(other, "fix: main moved")
        git(other, "push", "-q", "origin", "main")
        tip = origin_main(b)
        refs = lambda: (git(b / "origin.git", "rev-parse", "feat/x"), git(repo, "rev-parse", "refs/heads/feat/x"),
                        json.loads((repo / ".sikstack/works/phases/active/P1/phase.json").read_text(
                            encoding="utf-8"))["pr"]["branches"][0]["head"], origin_main(b))
        set_cfg(env, runs=prs + runs_of((40, tip, "ci", "push", "in_progress", None, "main"),
                                        (1, EARLIER, "ci", "push", "completed", "success", "main")))
        rc, out = run(repo, env, "close", "P1")
        check(f"push ({where}): a land stop on main's tip pushes nothing: origin's feat/x and main, the local branch and "
              "the entry's head unchanged", land_line(out) == "step=land state=stop" and refs() == (head, head, head, tip)
              and "nothing was pushed to main or the PR branch" in out, out)
        set_cfg(env, runs=prs + runs_of((40, tip, "ci", "push", "completed", "success", "main"),
                                        (1, EARLIER, "ci", "push", "completed", "success", "main")))
        rc, out = run(repo, env, "close", "P1")
        carrier = git(b / "origin.git", "rev-parse", "feat/x")
        check(f"push ({where}): main green, the rerun reads the head unchanged and its CI as before (no wait), pushes the "
              "combined tip (its settle merge) to the PR branch and stops on that run (P155: no commit lands unchecked)",
              "step=reread state=done -- unchanged since pr record read it" in out.splitlines()
              and "step=ci state=done -- host:feat/x none" in out.splitlines() and land_line(out) == "step=land state=stop"
              and carrier != head and "waits on its carrier" in out and origin_main(b) == tip, out)
        set_cfg(env, runs=prs + runs_of((8, carrier, "smoke", "pull_request", "completed", "success", "feat/x"),
                                        (40, tip, "ci", "push", "completed", "success", "main"),
                                        (1, EARLIER, "ci", "push", "completed", "success", "main")))
        rc, out = run(repo, env, "close", "P1")
        check(f"push ({where}): once the run on the combined tip is green the rerun lands it",
              "step=reread state=done -- unchanged since pr record read it" in out.splitlines()
              and land_line(out).startswith("step=land state=done -- landed host:feat/x as 0.44.0")
              and origin_main(b) == carrier, out)
    for name, how in (("up to date", "pr land"), ("merged", "pr land"), ("merged", "close")):
        b = base / f"retry-{name.replace(' ', '-')}-{how.replace(' ', '-')}"
        repo, env = ready(b, [])
        m0, other, head0 = origin_main(b), b / "other", git(b / "origin.git", "rev-parse", "feat/x")
        git(other, "pull", "-q", "--ff-only", "origin", "main")
        if name == "merged":  # main moved (green) before the land: try 1's settle makes a real merge and pushes it
            m0 = main_commit(other, "web0.txt", True)
        m1 = main_commit(other, "web.txt", False)
        runs = runs_of((2, m1, "ci", "push", "in_progress", None, "main"), (1, m0, "ci", "push", "completed", "success",
                                                                            "main"))
        set_cfg(env, checks=None, runs=runs)
        rc, out = run(repo, env, *(["pr", "land", f"{URL}1"] if how == "pr land" else ["close", "P1"]), patch="race",
                      arg=json.dumps({"argv": ["git", "-C", str(other), "push", "-q", "origin", "HEAD:main"],
                                      "cwd": str(other)}))
        h1, stop = git(b / "origin.git", "rev-parse", "feat/x"), next((ln for ln in out.splitlines() if ln.startswith("stop=")), "")
        said = ("nothing was pushed to main or the PR branch" if name == "up to date" else "nothing was pushed to main; this "
                f"landing pushed its settle onto a confirmed main tip to the PR branch feat/x at {h1[:7]}")
        check(f"push (retry, try 1 {name}, {how}): main moved after try 1's fetch: try 2 stops on the moved tip, saying "
              "what this landing pushed" + ("" if name == "up to date" else ": the PR branch's new head, origin's feat/x")
              + (" and the entry's recorded head" if how == "close" else ""),
              "(try 2 of 3)" in out and stop.startswith(f"stop=land do=main's tip {m1[:7]} is not confirmed green yet, so "
                                                        f"{said} (") and (h1 == head0) == (name == "up to date")
              and not is_ancestor(b, m1, "feat/x") and is_ancestor(b, m0, "feat/x") and origin_main(b) == m1
              and (how != "close" or entry_head(repo) == h1), out)
        if how == "close":  # the rerun once main is green: its reread reads the head the engine recorded unchanged
            set_cfg(env, runs=runs_of((2, m1, "ci", "push", "completed", "success", "main"), *runs[1:]))
            rc, out = run(repo, env, "close", "P1")
            check("push (retry, close): main green, the rerun reads the head that stop named unchanged and lands",
                  "step=reread state=done -- unchanged since pr record read it" in out.splitlines()
                  and land_line(out).startswith("step=land state=done -- landed host:feat/x as 0.44.0"), out)


def main_commit(other, name, push) -> str:
    """A commit on main in the clone `other` (pushed when `push`): its sha."""
    write(other, name, f"main moved: {name}\n")
    commit(other, f"fix: main moved ({name})")
    if push:
        git(other, "push", "-q", "origin", "HEAD:main")
    return git(other, "rev-parse", "HEAD")


def is_ancestor(b, sha, ref) -> bool:
    return git(b / "origin.git", "merge-base", sha, ref) == sha


def entry_head(repo) -> str:
    return json.loads((repo / ".sikstack/works/phases/active/P1/phase.json").read_text(encoding="utf-8"))["pr"]["branches"][0]["head"]


def case_window(base):
    """M4: a fetch in another worktree moves origin/main between the confirm and the settle (`between`); the landing
    merges only the tip it confirmed, by sha, and that tip is the merge's first parent."""
    for where, state, at in (("worktree", "in_progress", 1), ("temporary", "in_progress", 1), ("worktree", "success", 1),
                             ("temporary", "success", 1), ("worktree", "in_progress", 2), ("worktree", "success", 2)):
        b = base / f"{where}-{state}-{at}"
        repo, env = ready(b, [])
        if where == "temporary":
            git(repo, "switch", "-q", "main")
        other = b / "other"
        git(other, "pull", "-q", "--ff-only", "origin", "main")
        m0 = origin_main(b)
        ok = ("completed", "success")
        moves = {}
        if at == 2:  # try 2's window: another machine lands m1 (green) during try 1, then the fetch moves origin/main to m2
            m1 = main_commit(other, "web1.txt", False)
            moves["1"] = [["git", "-C", str(other), "push", "-q", "origin", f"{m1}:refs/heads/main"]]
            runs_1 = [(3, m1, "ci", "push", *ok, "main")]
        else:
            m1, runs_1 = m0, []
        moved = main_commit(other, "web.txt", False)
        moves[str(at)] = moves.get(str(at), []) + [["git", "-C", str(other), "push", "-q", "origin", "HEAD:main"],
                                                    ["git", "-C", str(repo), "fetch", "-q", "origin", "main"]]
        set_cfg(env, checks=None, runs=runs_of((4, moved, "ci", "push", *(ok if state == "success" else (state, None)), "main"),
                                               *runs_1, (1, m0, "ci", "push", *ok, "main"),
                                               (0, EARLIER, "ci", "push", *ok, "main")))
        before = git(b / "origin.git", "rev-list", "--first-parent", "main").split()
        rc, out = run(repo, env, "pr", "land", f"{URL}1", patch="between", arg=json.dumps(moves))
        tip, label = origin_main(b), f"window ({where}, try {at}, the moved tip {state})"
        if state == "in_progress":
            check(f"{label}: the tip that moved after the confirm is never merged: the next try confirms it and stops; "
                  "main holds no landing", rc == 1 and f"(try {at + 1} of 3)" in out and tip == moved
                  and f"stop=land do=main's tip {moved[:7]} is not confirmed green yet" in out
                  and not is_ancestor(b, moved, "feat/x") and is_ancestor(b, m1, "feat/x"), out)
            continue
        fp = git(b / "origin.git", "rev-list", "--first-parent", "main").split()
        check(f"{label}: it lands onto a tip it confirmed: the merge's first parent is the moved tip (confirmed on try "
              f"{at + 1}), and main's first-parent history keeps every tip main had", rc == 0 and "landed=host:feat/x" in out
              and git(b / "origin.git", "rev-parse", "main^1") == moved and all(s in fp for s in [*before, m1, moved]), out)


CASES = (("pr", case_pr), ("hand", case_hand), ("again", case_again), ("main", case_main),
         ("push", case_push), ("window", case_window))

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
