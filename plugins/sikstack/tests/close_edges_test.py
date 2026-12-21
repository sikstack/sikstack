#!/usr/bin/env python3
"""Close, CI pending details, land stops, post-accept order, and cleanup fast-forward edges on scratch repos and stub
`gh` (nothing leaves this machine):

- pending-ci: `close --help` names both Ready-flip reads (`gh run list --commit <tip>` with `createdAt`,
  `ReadyForReviewEvent`), and `close`'s `ci` stop prints every non-empty pending detail (registered Ready runs with
  `gh run watch <id> --exit-status`, pending check names, `_fresh` running runs, and `no run on its tip`);
- land-stops: every `land` stop in `close` (`hand` stops, both real and `--dry-run`, and mid-loop `LandStop`s after
  an earlier PR landed) lists the PRs landed (or that would land) in the same run;
- post-accept: `_close_open_line` leaves the exact `MATCH` line untouched when the local base is an ancestor, and
  appends the explicit pass-first order when the local base moved ahead; `close.md` states the pass-first order under
  *Open on the word* and includes `result=conflicts` beside `result=aborted` under `land`;
- cleanup-ff: `close.md` (*Clean up before the commit*) fast-forwards a clean default checkout before `git branch -d`;
  `close` fast-forwards a clean default checkout on `<default>` to `origin/<default>` (`--ff-only`) after solo landing /
  teardown (so `git branch -d` succeeds), leaves `--dry-run` untouched, and skips with a note when dirty or on another
  branch.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 109, or alone:

    python3 plugins/sikstack/tests/close_edges_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from base_in_check import (  # noqa: E402
    add_entry, CHANGELOG, check, commit, ENG, ENV, git, make, PLUGIN, PLUGIN_JSON, set_version, sik, write,
)
from land_test import bump, closable, land_line, run, run_cases, solo, stub, URL  # noqa: E402


def iso(ago: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))


def stop_line(out: str) -> str:
    return next((ln for ln in out.splitlines() if ln.startswith("stop=")), "")


def _gh_cfg(env: dict) -> Path:
    return Path(env["PATH"].split(os.pathsep, 1)[0]) / "prs.json"


def _set_prs(env: dict, **updates) -> None:
    p = _gh_cfg(env)
    data = json.loads(p.read_text(encoding="utf-8"))
    data.update(updates)
    p.write_text(json.dumps(data), encoding="utf-8")


def _write_ready_flip_stub(gh_dir: Path, origin: Path) -> None:
    """A stub `gh` supporting `pr view`, `pr checks`, `run list` (with createdAt), and `api graphql`."""
    gh_dir.mkdir(exist_ok=True)
    code = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
D, args = os.path.dirname(os.path.abspath(__file__)), sys.argv[1:]
cfg = json.load(open(os.path.join(D, "prs.json")))
opt = lambda k: args[args.index(k) + 1] if k in args else None
def g(*a):
    return subprocess.run(["git", "--git-dir", cfg["origin"], *a], capture_output=True, text=True)
def sha(ref):
    p = g("rev-parse", "-q", "--verify", ref + "^{commit}")
    return p.stdout.strip() if p.returncode == 0 else None
if args[:2] == ["pr", "view"]:
    pr = cfg["prs"][args[2]]
    head = sha("refs/heads/" + pr["branch"])
    view = {"state": "OPEN", "isDraft": False, "number": pr["number"], "url": pr["url"],
            "title": pr["title"], "headRefName": pr["branch"], "headRefOid": head,
            "headRepositoryOwner": {"id": "O_x", "login": "acme"}, "baseRefName": pr["base"],
            "mergeCommit": None, "mergedAt": None, "updatedAt": cfg.get("updatedAt", "2026-12-11T09:00:00Z"),
            "comments": [], "reviewDecision": None, "mergeable": "MERGEABLE"}
    fields = opt("--json").split(",") if "--json" in args else list(view)
    print(json.dumps({k: view.get(k) for k in fields}))
elif args[:2] == ["pr", "checks"]:
    if cfg.get("no_checks"):
        print("no checks reported on the branch", file=sys.stderr); sys.exit(1)
    checks = cfg.get("checks", [])
    print(json.dumps(checks))
    sys.exit(8 if any(c.get("bucket") == "pending" for c in checks) else 0)
elif args[:2] == ["run", "list"]:
    runs = cfg.get("runs", [])
    if opt("--commit"):
        runs = [r for r in runs if r.get("headSha") == opt("--commit")]
    if opt("--branch"):
        runs = [r for r in runs if r.get("headBranch") in (None, opt("--branch"))]
    fields = opt("--json").split(",")
    print(json.dumps([{k: r.get(k) for k in fields} for r in runs]))
elif args[:2] == ["api", "graphql"]:
    f = cfg.get("flip")
    print(json.dumps({"data": {"repository": {"pullRequest": {"timelineItems": {
        "nodes": [{"createdAt": f}] if f else []}}}}}))
else:
    print("stub: refused " + " ".join(args), file=sys.stderr); sys.exit(9)
'''
    (gh_dir / "gh").write_text(code, encoding="utf-8")
    (gh_dir / "gh").chmod(0o755)


def case_pending_ci(base: Path) -> None:
    repo, _other = make(base / "ci", start="0.43.0")
    rc_h, help_out = run(repo, ENV, "close", "--help")
    check("pending-ci (help): `sikstack close --help` names both Ready-flip reads (gh run list --commit <tip> with "
          "createdAt, ReadyForReviewEvent)",
          rc_h == 0 and "gh run list --commit <tip>" in help_out and "createdAt" in help_out
          and "ReadyForReviewEvent" in help_out, help_out)

    (repo / ".github/workflows").mkdir(parents=True, exist_ok=True)
    (repo / ".github/workflows/ci.yml").write_text(
        "name: sikstack\non:\n  pull_request:\n    types: [opened, synchronize, reopened, ready_for_review]\n",
        encoding="utf-8",
    )
    bump(repo, "0.44.0", "Branch one.")
    tip = git(repo, "rev-parse", "HEAD")
    gh_dir = base / "ci/gh"
    _write_ready_flip_stub(gh_dir, base / "ci/origin.git")
    env = dict(ENV, PATH=f"{gh_dir}{os.pathsep}{ENV.get('PATH', '')}")
    prs = {f"{URL}1": {"number": 1, "url": f"{URL}1", "branch": "feat/x", "base": "main", "title": "feat: one"}}
    (gh_dir / "prs.json").write_text(json.dumps({
        "origin": str(base / "ci/origin.git"), "prs": prs, "updatedAt": iso(60), "checks": [{"name": "ci", "bucket": "pass"}],
        "runs": [], "flip": iso(60),
    }), encoding="utf-8")
    solo(repo, env)
    closable(repo, env, "P1", 1)
    pj = repo / ".sikstack/works/phases/active/P1/phase.json"

    def stamp_flipped() -> None:
        d = json.loads(pj.read_text(encoding="utf-8"))
        e = d["pr"]["branches"][0]
        e["opened_at"] = iso(7200)
        e["ready_at"] = iso(30)
        e["updated_at"] = iso(7200)
        pj.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")

    # (a) Registered Ready run in progress while checks still read the draft run's green checks.
    stamp_flipped()
    _set_prs(env, no_checks=False, checks=[{"name": "sikstack", "bucket": "pass"}], runs=[
        {"databaseId": 1, "headSha": tip, "status": "completed", "conclusion": "success",
         "event": "pull_request", "workflowName": "sikstack", "createdAt": iso(900)},
        {"databaseId": 42, "headSha": tip, "status": "in_progress", "conclusion": None,
         "event": "pull_request", "workflowName": "sikstack", "createdAt": iso(20)},
    ])
    rc_a, out_a = run(repo, env, "close", "P1")
    do_a = stop_line(out_a)
    want_a = (f"stop=ci do=host:feat/x: sikstack in_progress on its tip {tip[:7]} (run 42): "
              f"gh run watch 42 --exit-status; gh pr checks {URL}1 --watch --fail-fast (pending or unread); "
              f"then sikstack close P1")
    check("pending-ci (registered Ready run): close's ci stop prints the registered run and gh run watch <id> --exit-status",
          rc_a == 0 and "step=ci state=stop" in out_a.splitlines() and do_a == want_a, out_a)

    # (b) Pending check names from `gh pr checks`.
    _set_prs(env, no_checks=False, checks=[{"name": "smoke (1)", "bucket": "pending"},
                                           {"name": "smoke (2)", "bucket": "pending"}], runs=[])
    rc_b, out_b = run(repo, env, "close", "P1")
    do_b = stop_line(out_b)
    want_b = (f"stop=ci do=host:feat/x: smoke (1), smoke (2); gh pr checks {URL}1 --watch --fail-fast "
              f"(pending or unread); then sikstack close P1")
    check("pending-ci (pending checks): close's ci stop prints the pending check names before gh pr checks --watch",
          rc_b == 0 and "step=ci state=stop" in out_b.splitlines() and do_b == want_b, out_b)

    # (c) `_fresh` running run (no checks reported yet, run in progress on tip).
    _set_prs(env, no_checks=True, checks=[], runs=[
        {"databaseId": 55, "headSha": tip, "headBranch": "feat/x", "status": "in_progress", "conclusion": None,
         "event": "pull_request", "workflowName": "sikstack", "createdAt": iso(15)},
    ])
    rc_c, out_c = run(repo, env, "close", "P1")
    do_c = stop_line(out_c)
    want_c = (f"stop=ci do=host:feat/x: sikstack in_progress; gh pr checks {URL}1 --watch --fail-fast "
              f"(pending or unread); then sikstack close P1")
    check("pending-ci (fresh running run): close's ci stop prints the running workflow detail before gh pr checks --watch",
          rc_c == 0 and "step=ci state=stop" in out_c.splitlines() and do_c == want_c, out_c)

    # (d) `no run on its tip` keeps the exact existing `a run GitHub lists before then is waited on:` phrasing.
    stamp_flipped()
    _set_prs(env, no_checks=False, checks=[{"name": "sikstack", "bucket": "pass"}], runs=[
        {"databaseId": 1, "headSha": tip, "status": "completed", "conclusion": "success",
         "event": "pull_request", "workflowName": "sikstack", "createdAt": iso(900)},
    ], flip=iso(60))
    rc_d, out_d = run(repo, env, "close", "P1")
    do_d = stop_line(out_d)
    check("pending-ci (runless tip): close's ci stop keeps `a run GitHub lists before then is waited on:` for no-run details",
          rc_d == 0 and "step=ci state=stop" in out_d.splitlines()
          and f"host:feat/x: no run on its tip {tip[:7]} since its Ready flip at " in do_d
          and f"; a run GitHub lists before then is waited on: gh pr checks {URL}1 --watch --fail-fast (pending or unread)" in do_d,
          out_d)


def case_land_stops(base: Path) -> None:
    # (a, b) Solo release PR + hand-landed PR on one phase: both --dry-run and real stop list `landed`.
    repo, _other = make(base / "hand", start="0.43.0")
    bump(repo, "0.44.0", "Release PR.")
    git(repo, "switch", "-q", "main")
    assert sik(repo, "pr", "branch", "P1", "--name", "feat/hand")[0] == 0
    write(repo, "hand.txt", "no release bump\n")
    commit(repo, "chore: hand change")
    git(repo, "push", "-q", "-u", "origin", "feat/hand")
    env = stub(base / "hand", base / "hand/origin.git", {1: ("feat/x", "feat: rel"), 2: ("feat/hand", "chore: hand")})
    solo(repo, env)
    assert sik(repo, "gate", "P1", "waive", "--note", "toy")[0] == 0
    pj = repo / ".sikstack/works/phases/active/P1/phase.json"
    d = json.loads(pj.read_text(encoding="utf-8"))
    d.update(status="done", review=dict(d.get("review") or {}, status="pass"))
    pj.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    assert run(repo, env, "pr", "record", "P1", "--branch", "feat/x", "--url", f"{URL}1")[0] == 0
    assert run(repo, env, "pr", "record", "P1", "--branch", "feat/hand", "--url", f"{URL}2")[0] == 0

    rc_dry, out_dry = run(repo, env, "close", "P1", "--dry-run")
    do_dry = stop_line(out_dry)
    check("land-stops (dry hand stop): close --dry-run lists the PR that would land before the hand-landed PR's stop",
          rc_dry == 0 and land_line(out_dry) == "step=land state=stop"
          and do_dry.startswith("stop=land do=would land host:feat/x (its branch moved a release), numbered above its base; "
                                "would read the head rule for host:feat/hand"), out_dry)

    rc_real, out_real = run(repo, env, "close", "P1")
    do_real = stop_line(out_real)
    check("land-stops (real hand stop): close lists the PR it just landed before the hand-landed PR's stop",
          rc_real == 0 and land_line(out_real) == "step=land state=stop"
          and do_real.startswith("stop=land do=landed host:feat/x as 0.44.0 (merge ")
          and "; land host:feat/hand by its repo's custom " in do_real, out_real)

    # (c) Mid-loop LandStop after PR #1 landed: PR #2 has a lowered version + matching changelog entry so
    # wf_land.moved_releases is truthy and wf_land_batch.land raises LandStop; PR #1's clean main still fast-forwards.
    repo2, _other2 = make(base / "midloop", start="0.43.0")
    bump(repo2, "0.44.0", "Release PR one.")
    git(repo2, "switch", "-q", "main")
    assert sik(repo2, "pr", "branch", "P1", "--name", "feat/bad")[0] == 0
    set_version(repo2, PLUGIN_JSON, "0.1.0")
    add_entry(repo2, CHANGELOG, "0.1.0 — 2026-12-12", "Lowered version.")
    commit(repo2, "chore: lowered version")
    git(repo2, "push", "-q", "-u", "origin", "feat/bad")
    git(repo2, "switch", "-q", "main")
    env2 = stub(base / "midloop", base / "midloop/origin.git",
                {1: ("feat/x", "feat: rel1"), 2: ("feat/bad", "chore: bad")})
    solo(repo2, env2)
    assert sik(repo2, "gate", "P1", "waive", "--note", "toy")[0] == 0
    pj2 = repo2 / ".sikstack/works/phases/active/P1/phase.json"
    d2 = json.loads(pj2.read_text(encoding="utf-8"))
    d2.update(status="done", review=dict(d2.get("review") or {}, status="pass"))
    pj2.write_text(json.dumps(d2, indent=2) + "\n", encoding="utf-8")
    assert run(repo2, env2, "pr", "record", "P1", "--branch", "feat/x", "--url", f"{URL}1")[0] == 0
    assert run(repo2, env2, "pr", "record", "P1", "--branch", "feat/bad", "--url", f"{URL}2")[0] == 0
    main2_before = git(repo2, "rev-parse", "main")
    rc_mid, out_mid = run(repo2, env2, "close", "P1")
    main2_after = git(repo2, "rev-parse", "main")
    origin2_after = git(base / "midloop/origin.git", "rev-parse", "main")
    do_mid = stop_line(out_mid)
    check("land-stops (mid-loop LandStop): a real LandStop on a later PR lists the earlier PR landed in the same run "
          "and still fast-forwards the clean default checkout",
          rc_mid == 0 and land_line(out_mid) == "step=land state=stop"
          and do_mid.startswith("stop=land do=landed host:feat/x as 0.44.0 (merge ")
          and "by its repo's custom" not in do_mid
          and "taking origin/main into feat/bad stopped" in do_mid
          and "not a major, minor or patch step" in do_mid
          and main2_after == origin2_after and main2_after != main2_before
          and f"close: fast-forwarded host:main ({main2_before[:7]}..{origin2_after[:7]})" in out_mid, out_mid)


def case_post_accept_order(base: Path) -> None:
    close_md = (PLUGIN / "skills/pr/reference/close.md").read_text(encoding="utf-8")
    open_sec = close_md.split("\n## Open on the word\n", 1)[1].split("\n## ", 1)[0]
    land_ln = next((ln for ln in close_md.splitlines() if ln.startswith("- **`land`** (a solo repo):")), "")
    check("post-accept (close.md): Open on the word states the pass-first order when base moved; land includes `result=conflicts` "
          "while preserving `result=aborted`: merge by hand, then the same.",
          "moved after accept" in open_sec and "Never hand-merge `<base>` before `pass`" in open_sec
          and "`result=conflicts`" in land_ln and "`result=aborted`: merge by hand, then the same." in land_ln,
          open_sec + "\n---\n" + land_ln)

    repo, other = make(base / "order", start="0.43.0")
    assert sik(repo, "gate", "P1", "require")[0] == 0
    assert sik(repo, "slice", "finish", "P1.DECOMP", "--outcome", "cut")[0] == 0
    write(repo, "app.txt", "branch change\n")
    commit(repo, "feat: branch")
    tip = git(repo, "rev-parse", "HEAD")
    pdir = repo / ".sikstack/works/phases/active/P1"
    (pdir / "topics").mkdir(exist_ok=True)
    (pdir / "topics/review-record.json").write_text(json.dumps({
        "kind": "review", "heads": {"host": tip}, "code_reader": {"skipped": 'operator: "test"'},
        "rulings": [], "surfaces": [], "unchanged": [], "claims": [],
    }, indent=2), encoding="utf-8")
    body = pdir / "topics/pr-body.md"
    body.write_text("## Summary\n\nBranch change.\n\n## Review\n\nCheck.\n\n## What is changed\n\nOne.\n\n"
                    "## Why\n\nNeed.\n\n## Related issue\n\nNone.\n", encoding="utf-8")
    env = dict(ENV, XDG_CONFIG_HOME=str(base / "order/empty-xdg"))
    assert run(repo, env, "pr", "preview", "P1", "--branch", "feat/x", "--title", "Branch change")[0] == 0
    assert sik(repo, "slice", "start", "P1.REVIEW")[0] == 0
    (pdir / "slices/P1.REVIEW/result.md").write_text("ok\n", encoding="utf-8")
    rc_go, out_go = sik(repo, "gate", "P1", "open", "--walkthrough", "walk")
    assert rc_go == 0, out_go
    rc_gc, out_gc = sik(repo, "gate", "P1", "clear", "--words", "accept")
    assert rc_gc == 0, out_gc

    # (a) Base has not moved: exact MATCH line untouched.
    rc0, out0 = run(repo, env, "close", "P1")
    do0 = stop_line(out0)
    bf = str(body.resolve())
    exact = (f"stop=reread do=host:feat/x matches its preview: on the operator's word (pr skill: Open on the word), "
             f"push it (git push -u origin feat/x, never --force), open it (gh pr create --base main --head feat/x "
             f"--title 'Branch change' --body-file {bf}: a plain PR, never a draft), then sikstack pr record P1 "
             f"--branch feat/x --url <url>; then sikstack close P1")
    check("post-accept (base unmoved): exact MATCH line is untouched when origin/main is an ancestor of the reviewed tip",
          rc0 == 0 and do0 == exact, out0)

    # (b) Base moves ahead (with a conflicting change on main), fetched locally.
    git(other, "pull", "-q", "--ff-only", "origin", "main")
    write(other, "app.txt", "main conflicting change\n")
    commit(other, "fix: main moved")
    git(other, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin", "main")

    rc1, out1 = run(repo, env, "close", "P1")
    do1 = stop_line(out1)
    check("post-accept (base moved): close keeps reread before pass and appends pass-first order naming pr base-in after pass "
          "and never hand-merging before pass",
          rc1 == 0 and "step=reread state=stop" in out1.splitlines() and "step=pass state=due" in out1.splitlines()
          and "origin/main moved ahead of this reviewed tip" in do1
          and "open and record the PR at this reviewed tip first" in do1
          and "records pass while R0 holds" in do1
          and "sikstack pr base-in P1 --branch feat/x after pass lifts R0" in do1
          and "never merge main by hand before pass" in do1, out1)

    # (c) Already passed (waived gate) with base moved ahead: omits the pre-pass / R0 ordering clause.
    repo_w, other_w = make(base / "order-passed", start="0.43.0")
    assert sik(repo_w, "gate", "P1", "waive", "--note", "toy")[0] == 0
    assert sik(repo_w, "slice", "finish", "P1.DECOMP", "--outcome", "cut")[0] == 0
    write(repo_w, "app.txt", "branch change\n")
    commit(repo_w, "feat: branch")
    tip_w = git(repo_w, "rev-parse", "HEAD")
    pdir_w = repo_w / ".sikstack/works/phases/active/P1"
    (pdir_w / "topics").mkdir(exist_ok=True)
    (pdir_w / "topics/review-record.json").write_text(json.dumps({
        "kind": "review", "heads": {"host": tip_w}, "code_reader": {"skipped": 'operator: "test"'},
        "rulings": [], "surfaces": [], "unchanged": [], "claims": [],
    }, indent=2), encoding="utf-8")
    body_w = pdir_w / "topics/pr-body.md"
    body_w.write_text("## Summary\n\nBranch.\n\n## Review\n\nCheck.\n\n## What is changed\n\nOne.\n\n"
                      "## Why\n\nNeed.\n\n## Related issue\n\nNone.\n", encoding="utf-8")
    env_w = dict(ENV, XDG_CONFIG_HOME=str(base / "order-passed/empty-xdg"))
    assert run(repo_w, env_w, "pr", "preview", "P1", "--branch", "feat/x", "--title", "Branch")[0] == 0
    assert sik(repo_w, "slice", "start", "P1.REVIEW")[0] == 0
    (pdir_w / "slices/P1.REVIEW/result.md").write_text("ok\n", encoding="utf-8")
    assert sik(repo_w, "review", "P1", "--verdict", "pass")[0] == 0
    git(other_w, "pull", "-q", "--ff-only", "origin", "main")
    write(other_w, "other.txt", "main moved\n")
    commit(other_w, "fix: main moved")
    git(other_w, "push", "-q", "origin", "main")
    git(repo_w, "fetch", "-q", "origin", "main")
    rc_w, out_w = run(repo_w, env_w, "close", "P1")
    do_w = stop_line(out_w)
    check("post-accept (already passed): reread stop omits the pre-pass/R0 ordering note once pass is recorded",
          rc_w == 0 and "step=reread state=stop" in out_w.splitlines() and "step=pass state=done" in out_w.splitlines()
          and "matches its preview:" in do_w
          and "records pass while R0 holds" not in do_w and "after pass lifts R0" not in do_w, out_w)


def _setup_worktree_solo(base: Path, name: str):
    """Single-repo nested host with bare origin and a worktree phase P2 on feat/wt bumping 0.43.0 -> 0.44.0."""
    repo, _other = make(base / name, start="0.43.0")
    git(repo, "switch", "-q", "main")
    git(repo, "branch", "-D", "-q", "feat/x")
    env = stub(base / name, base / name / "origin.git", {1: ("feat/wt", "feat: wt")})
    solo(repo, env)
    # Clean phase P2 with its own worktree on feat/wt
    assert sik(repo, "phase", "new", "--phase", "P2", "--name", "Wt", "--objective", "toy")[0] == 0
    assert sik(repo, "gate", "P2", "waive", "--note", "toy")[0] == 0
    git(repo / ".sikstack", "add", "-A")
    git(repo / ".sikstack", "commit", "-qm", "chore: p2")
    assert sik(repo, "worktree", "start", "P2", "--host-branch", "feat/wt")[0] == 0
    wt = next((repo / ".claude/worktrees").glob("P2-*"))
    assert sik(wt, "pr", "branch", "P2", "--name", "feat/wt")[0] == 0
    bump(wt, "0.44.0", "Worktree release.")
    pj = wt / ".sikstack/works/phases/active/P2/phase.json"
    d = json.loads(pj.read_text(encoding="utf-8"))
    d.update(status="done", review=dict(d.get("review") or {}, status="pass"))
    pj.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    assert run(wt, env, "pr", "record", "P2", "--branch", "feat/wt", "--url", f"{URL}1")[0] == 0
    return repo, wt, env


def case_cleanup_ff(base: Path) -> None:
    close_md = (PLUGIN / "skills/pr/reference/close.md").read_text(encoding="utf-8")
    merged_ln = next((ln for ln in close_md.splitlines() if ln.startswith("- **Merged head branches:**")), "")
    check("cleanup-ff (close.md): Clean up / Merged head branches brings a clean default checkout up to origin with "
          "--ff-only before git branch -d and never touches a dirty checkout",
          "git fetch origin <default>" in merged_ln and "git merge --ff-only origin/<default>" in merged_ln
          and "never touch a dirty checkout" in merged_ln and "git branch -d <b>" in merged_ln, merged_ln)

    # (a) Clean default checkout on main during worktree solo close: fast-forwarded, then git branch -d succeeds.
    repo, wt, env = _setup_worktree_solo(base, "clean")
    main0 = git(repo, "rev-parse", "main")
    rc_dry, out_dry = run(wt, env, "close", "P2", "--dry-run")
    check("cleanup-ff (dry-run): close --dry-run does not fast-forward main or print a fast-forward note",
          rc_dry == 0 and git(repo, "rev-parse", "main") == main0 and "fast-forward" not in out_dry, out_dry)

    rc_wt, out_wt = run(wt, env, "close", "P2")
    main1 = git(base / "clean/origin.git", "rev-parse", "main")
    # Finish in default checkout (merge + teardown), then test `git branch -d feat/wt`.
    rc_main, out_main = run(repo, env, "close", "P2")
    del_proc = subprocess.run(["git", "-C", str(repo), "branch", "-d", "feat/wt"], capture_output=True, text=True, env=ENV)
    check("cleanup-ff (clean default checkout): close fast-forwards clean default main to origin/main (--ff-only), prints a "
          "note, and git branch -d on the merged branch succeeds after teardown",
          rc_wt == 0 and f"close: fast-forwarded host:main ({main0[:7]}..{main1[:7]})" in out_wt
          and git(repo, "rev-parse", "main") == main1 and rc_main == 0
          and "step=teardown state=done" in out_main.splitlines()
          and del_proc.returncode == 0, out_wt + "\n--\n" + out_main + "\n--\n" + del_proc.stdout + del_proc.stderr)

    # (b) Already merged on origin before close (e.g. hand-landed): clean default checkout still fast-forwards.
    repo_h, other_h = make(base / "handff", start="0.43.0")
    write(repo_h, "app.txt", "hand landed\n")
    commit(repo_h, "feat: hand")
    git(repo_h, "push", "-q", "-u", "origin", "feat/x")
    env_h = stub(base / "handff", base / "handff/origin.git", {1: ("feat/x", "feat: hand")})
    solo(repo_h, env_h)
    closable(repo_h, env_h, "P1", 1)
    # Merge on origin from `other_h` (simulating GitHub merge), switch default checkout back to main (still behind).
    git(other_h, "fetch", "-q", "origin")
    git(other_h, "merge", "-q", "--no-ff", "origin/feat/x", "-m", "Merge pull request #1 from acme/feat/x")
    git(other_h, "push", "-q", "origin", "main")
    git(repo_h, "switch", "-q", "main")
    main_h0 = git(repo_h, "rev-parse", "main")
    main_h1 = git(base / "handff/origin.git", "rev-parse", "main")
    rc_hdry, out_hdry = run(repo_h, env_h, "close", "P1", "--dry-run")
    rc_h, out_h = run(repo_h, env_h, "close", "P1")
    del_h = subprocess.run(["git", "-C", str(repo_h), "branch", "-d", "feat/x"], capture_output=True, text=True, env=ENV)
    check("cleanup-ff (already merged on origin): close fetches and fast-forwards clean default main (not on --dry-run), "
          "prints a note, and git branch -d succeeds",
          rc_hdry == 0 and "fast-forward" not in out_hdry
          and rc_h == 0 and f"close: fast-forwarded host:main ({main_h0[:7]}..{main_h1[:7]})" in out_h
          and git(repo_h, "rev-parse", "main") == main_h1 and del_h.returncode == 0,
          out_hdry + "\n--\n" + out_h + "\n--\n" + del_h.stderr)

    # (c) Dirty default checkout on main: skipped with note, tree untouched, main unmoved.
    repo_d, wt_d, env_d = _setup_worktree_solo(base, "dirty")
    main_d0 = git(repo_d, "rev-parse", "main")
    write(repo_d, "dirty.txt", "operator work\n")
    rc_d, out_d = run(wt_d, env_d, "close", "P2")
    check("cleanup-ff (dirty default checkout): close skips fast-forwarding with a note and leaves dirty main untouched",
          rc_d == 0 and "close: skipped fast-forwarding host:main" in out_d and "uncommitted changes" in out_d
          and git(repo_d, "rev-parse", "main") == main_d0
          and (repo_d / "dirty.txt").read_text(encoding="utf-8") == "operator work\n", out_d)

    # (d) Default checkout on another branch: skipped with note, branch and main untouched.
    repo_b, wt_b, env_b = _setup_worktree_solo(base, "otherbranch")
    main_b0 = git(repo_b, "rev-parse", "main")
    git(repo_b, "switch", "-q", "-c", "work/other")
    rc_b, out_b = run(wt_b, env_b, "close", "P2")
    check("cleanup-ff (default checkout on another branch): close skips fast-forwarding with a note and does not switch",
          rc_b == 0 and "close: skipped fast-forwarding host:main" in out_b
          and "checkout is on work/other, not main" in out_b
          and git(repo_b, "rev-parse", "--abbrev-ref", "HEAD") == "work/other"
          and git(repo_b, "rev-parse", "main") == main_b0, out_b)

    # (e) Non-worktree externally-merged solo PR while checkout stays on the PR branch: fetches and prints skip note.
    repo_e, other_e = make(base / "handff-on-branch", start="0.43.0")
    write(repo_e, "app.txt", "hand landed\n")
    commit(repo_e, "feat: hand")
    git(repo_e, "push", "-q", "-u", "origin", "feat/x")
    env_e = stub(base / "handff-on-branch", base / "handff-on-branch/origin.git", {1: ("feat/x", "feat: hand")})
    solo(repo_e, env_e)
    closable(repo_e, env_e, "P1", 1)
    assert sik(repo_e, "slice", "status", "P1.DECOMP", "done")[0] == 0
    assert sik(repo_e, "slice", "status", "P1.REVIEW", "done")[0] == 0
    git(other_e, "fetch", "-q", "origin")
    git(other_e, "merge", "-q", "--no-ff", "origin/feat/x", "-m", "Merge pull request #1 from acme/feat/x")
    git(other_e, "push", "-q", "origin", "main")
    main_e0 = git(repo_e, "rev-parse", "main")
    rc_e, out_e = run(repo_e, env_e, "close", "P1")
    check("cleanup-ff (non-worktree externally merged on PR branch): close fetches origin/main and prints the skip note",
          rc_e == 0 and "step=check state=done" in out_e.splitlines()
          and "close: skipped fast-forwarding host:main" in out_e
          and "checkout is on feat/x, not main" in out_e
          and git(repo_e, "rev-parse", "--abbrev-ref", "HEAD") == "feat/x"
          and git(repo_e, "rev-parse", "main") == main_e0, out_e)


CASES = (
    ("pending-ci", case_pending_ci),
    ("land-stops", case_land_stops),
    ("post-accept", case_post_accept_order),
    ("cleanup-ff", case_cleanup_ff),
)

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
