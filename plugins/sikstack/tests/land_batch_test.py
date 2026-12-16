#!/usr/bin/env python3
"""The batch landing (P155, wf_land_batch): solo PRs accepted together land on main as one batch, on one tree a run
checked. Each case is a scratch repo (sikstack init) with a local bare origin and the landing tests' stub `gh`
(tests/land_stub.py) behind a thin wrapper that reads a PR's checks by its head: a head in `green` passes, one in
`red` fails, any other is pending (no run has finished on it); nothing leaves this machine.

- two-members, join-during-wait: two PRs each moving the release, main moved under them, closed in two sessions: the
  first close builds the combined tip on main's confirmed tip, pushes it to its own PR branch (the carrier) and stops on
  that run, main unchanged; the second close joins it (its settle on the first's merge, numbered above it, the carrier
  now its branch) and stops too; once the carrier's run reads green the first session's rerun moves main to it by one
  fast-forward push: both PRs read merged, no record, queue entry or batch file left;
- first-parent: main's first parents read the old tip, merge 1, merge 2; publish-read: the publish workflow's gate
  (tests/publish_gate_test.py's runner) on the pushed tip publishes, and that tip names the last member's version;
- second-session: the second session's close then reads land done by the verify, with no second landing or push;
- already-checked: a PR whose settle makes no commit lands at once on its own green run, nothing pushed to its branch;
- member-unchecked: such a PR whose own run is pending stops before any push; main-unconfirmed: main's tip with a run
  in progress stops before any push; carrier-red: a failed carrier run stops naming it and the batch's PRs, main
  untouched;
- main-moved: main moved between the read and the push: the landing re-reads main and rebuilds on it, the first
  combined tip kept reachable, and lands; late-arrival: a PR queued after the batch was read lands in the next batch;
- verify-miss: a member GitHub never reads merged after the push is a stop naming it, its pending record kept;
- changes-requested: a PR whose reviewDecision reads CHANGES_REQUESTED never lands (a stop naming phase reopen); a
  queued member that gets one is left out of the batch with a line naming it.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test mm4, or alone:

    python3 plugins/sikstack/tests/land_batch_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from base_in_check import check, ENV, FAILS, git, PLUGIN, sik  # noqa: E402
from land_test import closable, land_line, run, run_cases, solo, stub as base_stub, URL  # noqa: E402

REL = "plugins/sikstack"  # the publish gate reads this folder's plugin.json
PJ, CL = f"{REL}/.claude-plugin/plugin.json", f"{REL}/CHANGELOG.md"
WRAP = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
D = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
cfg = json.load(open(os.path.join(D, "prs.json")))
pr = cfg["prs"].get(args[2]) if len(args) > 2 else None
if args[:2] == ["pr", "checks"] and pr and "green" in cfg:
    with open(os.path.join(D, "gh.log"), "a") as f:
        f.write(" ".join(args) + "\n")
    p = subprocess.run(["git", "--git-dir", cfg["origin"], "rev-parse", "refs/heads/" + pr["branch"]],
                       capture_output=True, text=True)
    head = p.stdout.strip()
    bucket = "pass" if head in cfg["green"] else "fail" if head in cfg.get("red", []) else "pending"
    print(json.dumps([{"name": "ci", "bucket": bucket}])); sys.exit(8 if bucket == "pending" else 0)
os.execv(sys.executable, [sys.executable, os.path.join(D, "gh-base"), *args])
'''


def write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def commit(root, msg):
    git(root, "add", "-A")
    git(root, "commit", "-qm", msg)


def make(base: Path):
    """A product repo with a sikstack workspace (main at 0.43.0 on a local bare origin) and `other`, a clone that moves
    main."""
    origin, repo, other = base / "origin.git", base / "repo", base / "other"
    base.mkdir(parents=True, exist_ok=True)
    git(base, "init", "-q", "--bare", "-b", "main", str(origin))
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    write(repo, PJ, json.dumps({"name": "rel", "version": "0.43.0"}, indent=2) + "\n")
    write(repo, CL, "# Changelog\n\n## 0.43.0 — 2026-12-01\n\n- First.\n")
    write(repo, "app.txt", "one\n")
    commit(repo, "chore: start")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "-u", "origin", "main")
    for args in (("init",), ("phase", "new", "--phase", "P1", "--name", "One", "--objective", "toy")):
        rc, out = sik(repo, *args)
        assert rc == 0, out
    git(base, "clone", "-q", str(origin), str(other))
    return repo, other


def phase(repo, p, branch, text, start="origin/main"):
    """Phase `p` (P1 exists) with its PR branch cut from `start`, bumped to 0.44.0 and pushed: the head."""
    if p != "P1":
        assert sik(repo, "phase", "new", "--phase", p, "--name", f"Phase {p}", "--objective", "toy")[0] == 0
    git(repo, "switch", "-q", "-c", branch, start)
    assert sik(repo, "pr", "branch", p, "--name", branch)[0] == 0
    data = json.loads((repo / PJ).read_text(encoding="utf-8"))
    write(repo, PJ, json.dumps(dict(data, version="0.44.0"), indent=2) + "\n")
    cl = (repo / CL).read_text(encoding="utf-8")
    at = cl.index("\n## ") + 1
    write(repo, CL, cl[:at] + f"## 0.44.0 — 2026-12-15\n\n- {text}\n\n" + cl[at:])
    write(repo, f"{branch.replace('/', '-')}.txt", f"{text}\n")
    commit(repo, f"feat: {text}")
    git(repo, "push", "-q", "-u", "origin", branch)
    return git(repo, "rev-parse", "HEAD")


def move_main(other, name="hand.txt"):
    git(other, "pull", "-q", "--ff-only", "origin", "main")
    write(other, name, "moved\n")
    commit(other, f"docs: {name}")
    git(other, "push", "-q", "origin", "HEAD:main")
    return git(other, "rev-parse", "HEAD")


def stub(base, prs: dict, green=None, runs=()):
    """The stub gh for `prs` ({number: (branch, title)}); `green` (a list) turns on the by-head checks."""
    env = base_stub(base, base / "origin.git", prs, runs=runs)
    d = Path(env["PATH"].split(os.pathsep, 1)[0])
    (d / "gh").rename(d / "gh-base")
    (d / "gh").write_text(WRAP, encoding="utf-8")
    (d / "gh").chmod(0o755)
    if green is not None:
        cfg(env, green=list(green), red=[])
    return env


def cfg(env, **changes):
    at = Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json"
    data = json.loads(at.read_text(encoding="utf-8"))
    for k, v in changes.items():
        if k == "view":
            n, view = v
            data["prs"][f"{URL}{n}"]["view"] = view
        else:
            data[k] = v
    at.write_text(json.dumps(data), encoding="utf-8")


def green(env, *shas):
    at = Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json"
    data = json.loads(at.read_text(encoding="utf-8"))
    cfg(env, green=data.get("green", []) + list(shas))


def origin(base, ref):
    return git(base / "origin.git", "rev-parse", ref)


def version_at(base, rev):
    return json.loads(git(base / "origin.git", "show", f"{rev}:{PJ}"))["version"]


def ancestor(base, a, b) -> bool:
    return subprocess.run(["git", "--git-dir", str(base / "origin.git"), "merge-base", "--is-ancestor", a, b],
                          env=ENV).returncode == 0


def files(repo, pattern):
    return sorted((repo / ".git").glob(pattern))


def leftovers(repo):
    return files(repo, "sikstack-land.*.pending") + files(repo, "sikstack-land.*.queued") + files(repo, "sikstack-land.*.batch")


def stop_line(out):
    return next((ln for ln in out.splitlines() if ln.startswith("stop=land do=")), "")


def gh_writes(env):
    log = Path(env["PATH"].split(os.pathsep, 1)[0]) / "gh.log"
    return [ln for ln in (log.read_text().splitlines() if log.exists() else []) if ln.startswith(("pr merge", "pr ready"))]


def case_two_members(base):
    repo, other = make(base)
    h1 = phase(repo, "P1", "feat/x", "Branch one.")
    h2 = phase(repo, "P2", "feat/y", "Branch two.")
    main0 = move_main(other)
    env = stub(base, {1: ("feat/x", "feat: one"), 2: ("feat/y", "feat: two")}, green=[h1, h2])
    solo(repo, env)
    closable(repo, env, "P1", 1)
    closable(repo, env, "P2", 2)
    rc, out1 = run(repo, env, "close", "P1")
    c1 = origin(base, "feat/x")
    batch = files(repo, "sikstack-land.*.batch")
    check("two-members: the first close builds the combined tip on main's tip (its merge's first parent main, its "
          "second the settled head), pushes it to its own PR branch (the carrier) and stops on that run; main unchanged",
          land_line(out1) == "step=land state=stop" and "waits on its carrier" in stop_line(out1)
          and origin(base, "main") == main0 and c1 != h1 and git(base / "origin.git", "rev-parse", f"{c1}^1") == main0
          and len(batch) == 1 and version_at(base, c1) == "0.44.0", out1)
    rc, out2 = run(repo, env, "close", "P2")
    c2 = origin(base, "feat/y")
    rec = json.loads(batch[0].read_text(encoding="utf-8")) if batch else {}
    check("join-during-wait: the second close, arriving while the batch waits, rebuilds it on the same main tip and joins "
          "(its merge on the first's combined tip, numbered 0.45.0 above it), pushes the new combined tip to its own "
          "branch (now the carrier) and stops on that run; main unchanged",
          land_line(out2) == "step=land state=stop" and origin(base, "main") == main0
          and git(base / "origin.git", "rev-parse", f"{c2}^1") == c1 and version_at(base, c2) == "0.45.0"
          and [m["number"] for m in rec.get("members", [])] == [1, 2] and rec.get("main") == main0
          and rec.get("tip") == c2, out2)
    rc, out3 = run(repo, env, "close", "P1")
    check("two-members: while the carrier's run is pending, a rerun of the first close stops on it again (its reread "
          "and ci steps read the pushed head as the batch's), main unchanged",
          "step=reread state=done -- unchanged since pr record read it" in out3.splitlines()
          and land_line(out3) == "step=land state=stop" and "waits on its carrier" in out3 and origin(base, "main") == main0,
          out3)
    rc, out3b = run(repo, env, "close", "P2")
    check("two-members: the carrier's own close rerun reads its PR's own release (the head it was queued with, not the "
          "other member's commits on its branch) and stops on the carrier's run too, main unchanged",
          "step=reread state=done -- unchanged since pr record read it" in out3b.splitlines()
          and land_line(out3b) == "step=land state=stop" and "waits on its carrier" in out3b
          and origin(base, "main") == main0, out3b)
    green(env, c2)
    rc, out4 = run(repo, env, "close", "P1")
    views = [json.loads(subprocess.run(["gh", "pr", "view", f"{URL}{n}", "--json", "state"], capture_output=True,
                                       text=True, env=env).stdout)["state"] for n in (1, 2)]
    check("two-members: once the carrier's run reads green on the recorded combined tip and main is unchanged, the rerun "
          "moves main to it by one fast-forward push; both PRs read merged; no pending record, queue entry or batch "
          "file is left",
          land_line(out4).startswith("step=land state=done -- landed host:feat/x as 0.44.0")
          and origin(base, "main") == c2 and views == ["MERGED", "MERGED"] and not leftovers(repo)
          and files(repo, "sikstack-land.*.landed"), out4)
    fp = git(base / "origin.git", "log", "--first-parent", "--format=%H", "-3", "main").splitlines()
    check("first-parent: main's first parents read the old tip, merge 1, merge 2 (no new merge at the push)",
          fp == [c2, c1, main0], f"{fp} {[c2, c1, main0]}")
    check_publish(base, c2, c1)
    rc, out5 = run(repo, env, "close", "P2")
    check("second-session: the second session's close, whose PR the batch landed, reads land done by the verify: no "
          "second landing, no push and no GitHub write",
          land_line(out5).startswith("step=land state=done") and origin(base, "main") == c2 and not gh_writes(env), out5)


def check_publish(base, tip, before):
    sys.argv[1:2] = [str(PLUGIN)]
    import publish_gate_test  # noqa: E402 -- its runner reads the workflow from the plugin's repo
    if not publish_gate_test.WORKFLOW.is_file():
        print("SKIP: publish-read (no .github/ two folders up: the public tree)")
        return
    rc, pub, out = publish_gate_test.gate(base / "origin.git", tip)
    check("publish-read: the publish gate on the pushed tip publishes, and that tip names the last member's version "
          "(0.45.0, its first parent the first member's 0.44.0)",
          rc == 0 and pub == "true" and version_at(base, tip) == "0.45.0" and version_at(base, before) == "0.44.0", out)


def case_already_checked(base):
    repo, _other = make(base)
    h1 = phase(repo, "P1", "feat/x", "Branch one.")
    env = stub(base, {1: ("feat/x", "feat: one")}, green=[])
    solo(repo, env)
    main0 = origin(base, "main")
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    check("member-unchecked: a PR whose own run is pending (pr land reads it) stops before anything is pushed: main, its "
          "branch and the batch untouched",
          rc == 1 and "own tip" in out and "reads pending" in out and origin(base, "main") == main0
          and origin(base, "feat/x") == h1 and not files(repo, "sikstack-land.*.batch"), out)
    green(env, h1)
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    tip = origin(base, "main")
    check("already-checked: a PR whose settle makes no commit (it holds main and its number) lands at once on its own "
          "green run: nothing pushed to its branch, main's new merge holding its head as second parent",
          rc == 0 and "landed=host:feat/x version=0.44.0" in out and origin(base, "feat/x") == h1
          and git(base / "origin.git", "rev-parse", f"{tip}^1") == main0
          and git(base / "origin.git", "rev-parse", f"{tip}^2") == h1 and "combined tip" not in out
          and not leftovers(repo), out)


def case_main_unconfirmed(base):
    repo, other = make(base)
    h1 = phase(repo, "P1", "feat/x", "Branch one.")
    main0 = move_main(other)
    runs = [dict(databaseId=7, headSha="refs/heads/main", headBranch="main", event="push", workflowName="ci",
                 status="in_progress", conclusion=None)]
    env = stub(base, {1: ("feat/x", "feat: one")}, green=[h1], runs=runs)
    solo(repo, env)
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    check("main-unconfirmed: main's tip with a run in progress stops before anything is pushed (naming the run), main and "
          "the PR branch unchanged",
          rc == 1 and "is not confirmed green yet" in out and "run 7" in out and origin(base, "main") == main0
          and origin(base, "feat/x") == h1, out)


def case_carrier_red(base):
    repo, other = make(base)
    h1 = phase(repo, "P1", "feat/x", "Branch one.")
    h2 = phase(repo, "P2", "feat/y", "Branch two.")
    main0 = move_main(other)
    env = stub(base, {1: ("feat/x", "feat: one"), 2: ("feat/y", "feat: two")}, green=[h1, h2])
    solo(repo, env)
    run(repo, env, "pr", "land", f"{URL}1")
    run(repo, env, "pr", "land", f"{URL}2")
    cfg(env, red=[origin(base, "feat/y")])
    rc, out = run(repo, env, "pr", "land", f"{URL}1")
    do = stop_line(out)
    check("carrier-red: a failed carrier run stops naming it and every member of the batch; main untouched",
          rc == 1 and "carrier run failed" in do and f"{URL}1" in do and f"{URL}2" in do and "phase reopen" in do
          and origin(base, "main") == main0, out)


def case_main_moved(base):
    repo, other = make(base)
    h1 = phase(repo, "P1", "feat/x", "Branch one.")
    main0 = move_main(other)
    env = stub(base, {1: ("feat/x", "feat: one")})  # every head reads green: the carrier's run on its tip at once
    solo(repo, env)
    git(other, "pull", "-q", "--ff-only", "origin", "main")
    write(other, "race.txt", "raced\n")
    commit(other, "docs: a race")
    spec = json.dumps({"argv": ["git", "-C", str(other), "push", "-q", "origin", "HEAD:main"], "cwd": str(other)})
    rc, out = run(repo, env, "pr", "land", f"{URL}1", patch="race", arg=spec)
    tip, raced = origin(base, "main"), git(other, "rev-parse", "HEAD")
    first = next((ln.split("combined tip ")[1].split(" ")[0] for ln in out.splitlines() if "pushed the combined tip" in ln), "")
    held = bool(first) and ancestor(base, first, tip)
    check("main-moved: main moved between the read and the push: the push is refused, the landing re-reads main and "
          "rebuilds on it (numbered 0.44.0 on the moved tip), keeps its first combined tip reachable (the PR branch "
          "pushed before) and lands",
          rc == 0 and "moved since the fetch" in out and "landed=host:feat/x version=0.44.0" in out
          and ancestor(base, raced, tip) and held
          and origin(base, "feat/x") == tip and h1 != tip and main0 != tip and not leftovers(repo), out)


def case_late_arrival(base):
    repo, other = make(base)
    phase(repo, "P1", "feat/x", "Branch one.")
    h2 = phase(repo, "P2", "feat/y", "Branch two.")
    move_main(other)
    env = stub(base, {1: ("feat/x", "feat: one"), 2: ("feat/y", "feat: two")})
    solo(repo, env)
    q = {"number": 2, "url": f"{URL}2", "branch": "feat/y", "base": "main", "head": h2, "declared": [], "ci": "green",
         "at": "2026-12-15T23:59:59+09:00"}
    at = repo / ".git" / "sikstack-land.2.queued"
    code = f"import json,pathlib; pathlib.Path({str(at)!r}).write_text(json.dumps({q!r}))"
    spec = json.dumps({"argv": [sys.executable, "-c", code], "cwd": str(repo)})
    rc, out = run(repo, env, "pr", "land", f"{URL}1", patch="race", arg=spec)
    first = origin(base, "main")
    check("late-arrival: a PR queued after the batch was read is not in it: the batch lands its own PR only, the late "
          "one stays queued and open",
          rc == 0 and "landed=host:feat/x version=0.44.0" in out and at.is_file() and origin(base, "feat/y") == h2, out)
    rc, out2 = run(repo, env, "pr", "land", f"{URL}2")
    check("late-arrival: it lands in the next batch, numbered 0.45.0 above the first",
          rc == 0 and "landed=host:feat/y version=0.45.0" in out2
          and git(base / "origin.git", "rev-parse", f"{origin(base, 'main')}^1") == first and not leftovers(repo), out2)


def case_verify_miss(base):
    repo, other = make(base)
    h1 = phase(repo, "P1", "feat/x", "Branch one.")
    h2 = phase(repo, "P2", "feat/y", "Branch two.")
    move_main(other)
    env = stub(base, {1: ("feat/x", "feat: one"), 2: ("feat/y", "feat: two")}, green=[h1, h2])
    solo(repo, env)
    run(repo, env, "pr", "land", f"{URL}1")
    run(repo, env, "pr", "land", f"{URL}2")
    green(env, origin(base, "feat/y"))
    cfg(env, view=(1, {"state": "OPEN"}))  # GitHub never reads PR 1 merged
    rc, out = run(repo, env, "pr", "land", f"{URL}2")
    do = stop_line(out)
    check("verify-miss: after the push each member is verified merged; one GitHub never reads merged is a stop naming "
          "it, its pending record kept",
          rc == 1 and f"GitHub still reads {URL}1 OPEN" in do and origin(base, "main") == origin(base, "feat/y")
          and files(repo, "sikstack-land.1.pending"), out)


def case_changes_requested(base):
    repo, other = make(base)
    h1 = phase(repo, "P1", "feat/x", "Branch one.")
    h2 = phase(repo, "P2", "feat/y", "Branch two.")
    main0 = move_main(other)
    env = stub(base, {1: ("feat/x", "feat: one"), 2: ("feat/y", "feat: two")}, green=[h1, h2])
    solo(repo, env)
    closable(repo, env, "P2", 2)
    cfg(env, view=(2, {"reviewDecision": "CHANGES_REQUESTED"}))
    rc, out = run(repo, env, "close", "P2")
    check("changes-requested: a PR whose reviewDecision reads CHANGES_REQUESTED after Ready never lands: the close stops "
          "at land naming it and phase reopen P2, nothing pushed, nothing queued",
          land_line(out) == "step=land state=stop" and "CHANGES_REQUESTED" in stop_line(out)
          and "phase reopen P2 --note" in stop_line(out) and origin(base, "main") == main0
          and origin(base, "feat/y") == h2 and not files(repo, "sikstack-land.*.queued"), out)
    cfg(env, view=(2, {}))
    run(repo, env, "pr", "land", f"{URL}1")  # PR 1 queued, its batch waiting on its carrier
    cfg(env, view=(1, {"reviewDecision": "CHANGES_REQUESTED"}))
    rc, out = run(repo, env, "pr", "land", f"{URL}2")
    rec = files(repo, "sikstack-land.*.batch")
    members = [m["number"] for m in json.loads(rec[0].read_text(encoding="utf-8"))["members"]] if rec else []
    check("changes-requested: a queued member that gets one is left out of the batch with a line naming it and phase "
          "reopen; the batch is rebuilt without it",
          f"land: {URL}1 is left out of this batch: {URL}1 reads CHANGES_REQUESTED" in out and "phase reopen" in out
          and members == [2] and origin(base, "main") == main0 and not files(repo, "sikstack-land.1.queued"), out)


CASES = [("two-members", case_two_members), ("already-checked", case_already_checked),
         ("main-unconfirmed", case_main_unconfirmed), ("carrier-red", case_carrier_red), ("main-moved", case_main_moved),
         ("late-arrival", case_late_arrival), ("verify-miss", case_verify_miss), ("changes-requested", case_changes_requested)]


if __name__ == "__main__":
    code = run_cases(CASES)
    print(f"land batch: {len(FAILS)} failed")
    raise SystemExit(code)
