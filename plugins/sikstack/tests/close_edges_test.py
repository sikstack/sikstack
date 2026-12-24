#!/usr/bin/env python3
"""Close, CI pending details, land stops, the unopened branch, and cleanup fast-forward edges on scratch repos and stub
`gh` (nothing leaves this machine):

- pending-ci: `close --help` names both Ready-flip reads (`gh run list --commit <tip>` with `createdAt`,
  `ReadyForReviewEvent`), and `close`'s `ci` stop prints every non-empty pending detail (registered Ready runs with
  `gh run watch <id> --exit-status`, pending check names, `_fresh` running runs (their watch too), and `no run on its tip`);
- land-stops: every `land` stop in `close` (`hand` stops, both real and `--dry-run`, and mid-loop `LandStop`s after
  an earlier PR landed) lists the PRs landed (or that would land) in the same run;
- unopened: `close` on a cleared gate with a branch that has no PR stops at `reread` with the draft's push, create and
  record (the pass still due), the same line once the base moved; those commands pass the guard and the close walks on
  to `close=done`, a phase holding an older engine's `previews` and one whose plain PR opened before the pass alike;
  `close.md`'s `land` includes `result=conflicts` beside `result=aborted`;
- cleanup-ff: `close.md` (*Clean up before the commit*) fast-forwards a clean default checkout before `git branch -d`;
  `close` fast-forwards a clean default checkout on `<default>` to `origin/<default>` (`--ff-only`) after solo landing /
  teardown (so `git branch -d` succeeds), leaves `--dry-run` untouched, and skips with a note when dirty or on another
  branch;
- series: with more than one PR left to land, `close` reads `Part k/n` in each body's first line: it lists the lower part
  first whatever the recorded order, across repos too, and lands no part, by the engine or by hand, while a lower one is
  open (a team's included); bodies stating no order are said to hold it, a body that cannot be read stops, and a stack
  whose bodies contradict it never waits on itself;
- no-product: a phase whose repos hold no product file passes over an undeclared gate and closes to `close=done`, on this
  checkout and in a worktree; the pass's one line names each repo and branch read and each registered repo not read, so a
  commit on a branch not checked out, or in a repo outside the set, is never denied; a product file, committed or not, a recorded PR branch,
  or a scope that was not read (each named) keeps the refusal, nothing written; a declared gate binds as ever.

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
    add_entry, CHANGELOG, check, commit, ENV, git, make, PLUGIN, PLUGIN_JSON, set_version, sik, write,
)
from land_test import bump, closable, land_line, main_version, run, run_cases, solo, stub, URL  # noqa: E402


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
    want_c = (f"stop=ci do=host:feat/x: sikstack in_progress on its tip {tip[:7]} (run 55): "
              f"gh run watch 55 --exit-status; gh pr checks {URL}1 --watch --fail-fast "
              f"(pending or unread); then sikstack close P1")
    check("pending-ci (fresh running run): close's ci stop prints the running run and its gh run watch before gh pr checks --watch",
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


def _guard(cwd, command: str) -> str:
    event = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(cwd), "tool_input": {"command": command}}
    out = subprocess.run([sys.executable, str(PLUGIN / "hooks/guard.py")], input=json.dumps(event), env=ENV,
                         capture_output=True, text=True).stdout
    return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out.strip() else "pass"


def _cleared(base: Path, name: str):
    """P1 on feat/x with a release bump, read at its tip and never pushed, its required gate cleared; and its stub gh."""
    repo, other = make(base / name, start="0.43.0")
    env = stub(base / name, base / name / "origin.git", {1: ("feat/x", "feat: branch")})
    solo(repo, env)
    set_version(repo, PLUGIN_JSON, "0.44.0")
    add_entry(repo, CHANGELOG, "0.44.0 — 2026-12-11", "Branch.")
    commit(repo, "feat: branch")
    pdir = repo / ".sikstack/works/phases/active/P1"
    write(pdir, "topics/review-record.json", json.dumps({
        "kind": "review", "heads": {"host": git(repo, "rev-parse", "HEAD")},
        "code_reader": {"skipped": 'operator: "test"'}, "rulings": []}, indent=2))
    write(pdir, "slices/P1.REVIEW/result.md", "ok\n")
    for args in (("gate", "P1", "require"), ("slice", "finish", "P1.DECOMP", "--outcome", "cut"), ("slice", "start", "P1.REVIEW"),
                 ("gate", "P1", "open", "--walkthrough", "walk"), ("gate", "P1", "clear", "--words", "accept")):
        rc, out = sik(repo, *args)
        assert rc == 0, out
    return repo, other, env, pdir


def _to_done(repo, env) -> list:
    """`close` run until it is done, each stop's step met as its line says: the Ready flip, the one workflow commit."""
    stops = []
    for _ in range(4):
        rc, out = run(repo, env, "close", "P1")
        stops.append(stop_line(out) or out.splitlines()[-1])
        if rc or "stop=" not in stops[-1]:
            break
        if stops[-1].startswith("stop=ready do=gh pr ready"):
            _set_view(env, isDraft=False)
        git(repo / ".sikstack", "add", "-A")
        git(repo / ".sikstack", "commit", "-q", "--allow-empty", "-m", "chore: close")
    return stops


def _set_view(env, **view) -> None:
    prs = json.loads(_gh_cfg(env).read_text(encoding="utf-8"))["prs"]
    prs[f"{URL}1"]["view"] = view
    _set_prs(env, prs=prs)


def case_unopened(base: Path) -> None:
    close_md = (PLUGIN / "skills/pr/reference/close.md").read_text(encoding="utf-8")
    land_ln = next((ln for ln in close_md.splitlines() if ln.startswith("- **`land`** (a solo repo):")), "")
    check("unopened (close.md): land includes `result=conflicts` beside `result=aborted`: merge by hand, then the same.",
          "`result=conflicts`" in land_ln and "`result=aborted`: merge by hand, then the same." in land_ln, land_ln)

    repo, other, env, pdir = _cleared(base, "draft")
    pj = json.loads((pdir / "phase.json").read_text(encoding="utf-8"))
    pj["previews"] = [{"repo": None, "branch": "feat/x", "path": "topics/gone.md", "head": "0" * 40}]
    write(pdir, "phase.json", json.dumps(pj, indent=2) + "\n")
    exact = ("stop=reread do=host:feat/x has no PR (pr skill: Open the drafts; a phase that needs none: sikstack pr record "
             "P1 --waive --note \"why\"): push it (git push -u origin feat/x, never --force), open it (gh pr create --draft "
             "--base main --head feat/x --title \"<title>\" --body-file "
             f"{(pdir / 'topics/pr-body.md').resolve()}), then sikstack pr record P1 --branch feat/x --url <url>; then sikstack close P1")
    rc0, out0 = run(repo, env, "close", "P1")
    git(other, "pull", "-q", "--ff-only", "origin", "main")
    write(other, "other.txt", "main moved\n")
    commit(other, "fix: main moved")
    git(other, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin", "main")
    rc1, out1 = run(repo, env, "close", "P1")
    check("unopened: close on a cleared gate stops at reread with the draft's push, create and record, the pass still due; "
          "the same line once the base moved", rc0 == rc1 == 0 and stop_line(out0) == stop_line(out1) == exact
          and "step=pass state=due" in out1.splitlines(), f"{out0}\n--\n{out1}")
    push, create = "git push -u origin feat/x", 'gh pr create --draft --base main --head feat/x --title "One" --body-file b.md'
    held = [_guard(repo, c) for c in (push, create, create.replace("--draft ", ""))]
    git(repo, *push.split()[1:])
    _set_view(env, isDraft=True)
    rc2, out2 = run(repo, env, "pr", "record", "P1", "--branch", "feat/x", "--url", f"{URL}1")
    held.append(_guard(repo, f"gh pr ready {URL}1"))  # recorded, not passed yet
    stops = _to_done(repo, env)
    check("unopened (an older engine's previews in the phase, the base moved): the printed push and draft pass the guard, a "
          "plain create does not, nor Ready once it is recorded; close records the pass, stops at Ready, lands and reads close=done",
          held == ["pass", "pass", "deny", "deny"] and rc2 == 0 and stops[0].startswith(f"stop=ready do=gh pr ready {URL}1")
          and stops[-1] == "close=done" and main_version(repo) == "0.44.0", f"{held} {out2} {stops}")

    repo, _other, env, pdir = _cleared(base, "plain")
    git(repo, "push", "-q", "-u", "origin", "feat/x")
    rc3, out3 = run(repo, env, "pr", "record", "P1", "--branch", "feat/x", "--url", f"{URL}1")
    stops = _to_done(repo, env)
    check("a phase whose plain PR is open before the pass closes with no Ready stop", rc3 == 0 and stops[-1] == "close=done"
          and not any("ready" in s for s in stops) and main_version(repo) == "0.44.0", f"{out3} {stops}")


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


def _series(base: Path, name: str, parts: dict):
    """A solo repo with P1 done and two PRs recorded, the release one (feat/x, #1) first, then feat/hand (#2), each body
    opening with `parts[n]`."""
    repo, other = make(base / name, start="0.43.0")
    bump(repo, "0.44.0", "Release PR.")
    git(repo, "switch", "-q", "main")
    assert sik(repo, "pr", "branch", "P1", "--name", "feat/hand")[0] == 0
    write(repo, "hand.txt", "no release bump\n")
    commit(repo, "chore: hand change")
    git(repo, "push", "-q", "-u", "origin", "feat/hand")
    git(repo, "switch", "-q", "main")
    env = stub(base / name, base / name / "origin.git", {1: ("feat/x", "feat: rel"), 2: ("feat/hand", "chore: hand")})
    cfg = json.loads(_gh_cfg(env).read_text(encoding="utf-8"))
    for n, first in parts.items():
        cfg["prs"][f"{URL}{n}"]["view"] = {"body": f"\n{first}\r\n\n**Asked:** x"}
    _gh_cfg(env).write_text(json.dumps(cfg), encoding="utf-8")
    solo(repo, env)
    assert sik(repo, "gate", "P1", "waive", "--note", "toy")[0] == 0
    pj = repo / ".sikstack/works/phases/active/P1/phase.json"
    d = json.loads(pj.read_text(encoding="utf-8"))
    d.update(status="done", review=dict(d.get("review") or {}, status="pass"))
    pj.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    for n, b in ((1, "feat/x"), (2, "feat/hand")):
        assert run(repo, env, "pr", "record", "P1", "--branch", b, "--url", f"{URL}{n}")[0] == 0
    return repo, other, env


def case_series(base: Path) -> None:
    # (a) The release PR is part 2 and recorded first: the engine holds it back while part 1, a hand landing, is open.
    repo, other, env = _series(base, "held", {1: "> Part 2/2 of toy · merges after rel#2", 2: "> **Part 1/2** of toy"})
    dry, out = run(repo, env, "close", "P1", "--dry-run")[1], run(repo, env, "close", "P1")[1]
    want = "host:feat/x is Part 2/2: it waits for host:feat/hand to land"
    held = main_version(repo)
    git(other, "fetch", "-q", "origin")
    git(other, "switch", "-qC", "main", "origin/main")
    git(other, "merge", "-q", "--no-ff", "-m", "Merge pull request #2 from acme/feat/hand", "origin/feat/hand")
    git(other, "push", "-q", "origin", "main")
    after = run(repo, env, "close", "P1")[1]
    check("series (engine landing): part 2, recorded first, is never landed while part 1 is open, on a dry run too; once part "
          "1 reads merged the same close lands it",
          all(stop_line(o).startswith("stop=land do=") and want in stop_line(o) and "landed host:feat/x" not in o
              and "would land host:feat/x" not in o for o in (dry, out)) and "do=land host:feat/hand by" in stop_line(out)
          and held == "0.43.0" and "landed host:feat/x as 0.44.0" in after and main_version(repo) == "0.44.0",
          "\n--\n".join((dry, out, held, after)))

    # (b) The release PR is part 1: the engine lands it, then part 2 is the one left.
    repo, _other, env = _series(base, "first", {1: "> Part 1/2 of toy", 2: "> Part 2/2 of toy"})
    dry, out = run(repo, env, "close", "P1", "--dry-run")[1], run(repo, env, "close", "P1")[1]
    check("series (part 1 by the engine): it lands, then the stop names part 2 to land by hand; the dry run says the same",
          stop_line(out).startswith("stop=land do=landed host:feat/x as 0.44.0") and "; land host:feat/hand by" in stop_line(out)
          and "it waits for" not in out + dry and stop_line(dry).startswith("stop=land do=would land host:feat/x"),
          dry + "\n--\n" + out)

    # (c) Two hand landings in two repos, the first a later part; no order stated; a team's part 1; an unread body.
    host = base / "two"
    host.mkdir()
    git(host, "init", "-q", "-b", "main")
    git(host, "commit", "-q", "--allow-empty", "-m", "chore: host")
    assert sik(host, "init")[0] == 0
    views, heads = {}, {}
    with (host / ".git/info/exclude").open("a", encoding="utf-8") as fh:
        fh.write("\n/web/\n/api/\n")
    for n, name in ((1, "web"), (2, "api")):
        at, url = host / name, f"https://github.com/acme/{name}/pull/{n}"
        git(base, "init", "-q", "--bare", "-b", "main", str(base / f"{name}.git"))
        at.mkdir()
        git(at, "init", "-q", "-b", "main")
        write(at, "a.txt", "a\n")
        commit(at, "chore: init")
        git(at, "remote", "add", "origin", str(base / f"{name}.git"))
        git(at, "push", "-qu", "origin", "main")
        assert sik(host, "repo", "add", name, "--name", name, "--default-branch", "main")[0] == 0
        git(at, "switch", "-qc", f"feat/{name}")
        write(at, "b.txt", "b\n")
        commit(at, "feat: b")
        git(at, "push", "-qu", "origin", f"feat/{name}")
        heads[name] = git(at, "rev-parse", "HEAD")
        views[url] = {"state": "OPEN", "isDraft": False, "number": n, "url": url, "title": name, "headRefName": f"feat/{name}",
                      "headRefOid": heads[name], "updatedAt": "2026-12-11T09:00:00Z", "comments": [], "mergeCommit": None,
                      "mergedAt": None, "baseRefName": "main", "mergeable": "MERGEABLE", "reviewDecision": None}
    gh = base / "two-gh"
    gh.mkdir()
    (gh / "gh").write_text("#!/usr/bin/env python3\nimport json, os, sys\n"
                           "a, v = sys.argv[1:], json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'v.json')))\n"
                           "if a[:2] == ['pr', 'view'] and not (a[-1] == 'body' and v[a[2]].get('body') == 'fail'):\n"
                           "    print(json.dumps({k: v[a[2]].get(k) for k in a[a.index('--json') + 1].split(',')}))\n"
                           "elif a[:2] == ['pr', 'checks']:\n    print('[{\"name\": \"ci\", \"bucket\": \"pass\"}]')\n"
                           "elif a[:2] == ['run', 'list']:\n    print('[]')\n"
                           "else:\n    print('HTTP 502', file=sys.stderr); sys.exit(1)\n", encoding="utf-8")
    (gh / "gh").chmod(0o755)
    env = dict(ENV, PATH=f"{gh}{os.pathsep}{ENV.get('PATH', '')}")

    def bodies(web: str, api: str) -> None:
        for (url, view), body in zip(views.items(), (web, api)):
            view["body"] = body
        (gh / "v.json").write_text(json.dumps(views), encoding="utf-8")

    bodies("", "")
    assert sik(host, "phase", "new", "--phase", "P1", "--name", "Two", "--objective", "toy")[0] == 0
    for name in ("web", "api"):
        assert run(host, env, "pr", "team", "--repo", name, "--record", "solo", "--evidence", "one")[0] == 0
        assert sik(host, "pr", "branch", "P1", "--repo", name, "--name", f"feat/{name}")[0] == 0
    assert sik(host, "gate", "P1", "waive", "--note", "toy")[0] == 0
    pj = host / ".sikstack/works/phases/active/P1/phase.json"
    d = json.loads(pj.read_text(encoding="utf-8"))
    d.update(status="done", review=dict(d.get("review") or {}, status="pass"))
    pj.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    for (url, _v), name in zip(views.items(), ("web", "api")):
        assert run(host, env, "pr", "record", "P1", "--repo", name, "--branch", f"feat/{name}", "--url", url)[0] == 0
    none = stop_line(run(host, env, "close", "P1")[1])
    bodies("> Part 2/2 of toy · merges after api#2", "> Part 1/2 of toy")
    both = stop_line(run(host, env, "close", "P1")[1])
    assert run(host, env, "pr", "team", "--repo", "api", "--record", "team", "--evidence", "many")[0] == 0
    team = stop_line(run(host, env, "close", "P1")[1])
    bodies("fail", "> Part 1/2 of toy")
    unread = stop_line(run(host, env, "close", "P1")[1])
    check("series (two repos, recorded in the other order): the land stop lists part 1 (api) first and says to land them in "
          "this order; with no order stated it says to read it in the bodies",
          0 < both.find("land api:feat/api by") < both.find("land web:feat/web by") and "land them in this order" in both
          and none.startswith("stop=land do=land web:feat/web") and "read the order in the bodies" in none, f"{none}\n{both}")
    check("series (a team's part 1 open): part 2 waits for it; a body that cannot be read stops the land step",
          team == "stop=land do=web:feat/web is Part 2/2: it waits for api:feat/api to land; then sikstack close P1"
          and unread.startswith("stop=land do=web:feat/web's body") and "could not be read" in unread, f"{team}\n{unread}")

    # (d) A stack whose bodies contradict it: the lower branch says part 3, the upper part 1, another repo's part 2.
    code = ("import wf_close_owed as o\n"
            "low, up, web = ({'url': u, 'branch': u} for u in ('low', 'up', 'web'))\n"
            "body = {'low': 'Part 3/3', 'up': 'Part 1/3', 'web': 'Part 2/3'}\n"
            "o._pr_entry_path = lambda e, d: None\n"
            "o._gh = lambda argv, cwd=None: ('{\"body\": \"> %s\"}' % body[argv[2]], None)\n"
            "s = o.Series([low, up, web], {}, lambda e: low if e is up else None)\n"
            "assert [s.key(e) for e in (low, up, web)] == [3, 3, 2] and not s.holds(web, []) and s.holds(low, []) and s.holds(up, [])\n"
            "assert o.Series([low], {}, lambda e: None).parts == {}\n")
    got = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(PLUGIN / 'scripts')!r})\n{code}"],
                         cwd=str(host), env=env, capture_output=True, text=True)
    check("series (contradicted by a stack): an upper branch ranks no lower than the one it is stacked on, so something can "
          "always land; one PR left reads no body", got.returncode == 0, got.stderr)


def _research(root: Path, app: bool = False) -> Path:
    """A host with a workspace and the phase P1, all committed, and P1's phase.json: a product repo with one file, or
    (`app`) a multi-repo host, which tracks nothing, with that file in its registered repo app."""
    repo = root / "app" if app else root
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    write(repo, "a.txt", "v1\n")
    commit(repo, "chore: start")
    if app:
        git(root, "init", "-q", "-b", "main")
        git(root, "commit", "-q", "--allow-empty", "-m", "chore: start the host")
    assert sik(root, "init")[0] == 0
    assert not app or (sik(root, "repo", "add", "app")[0] == 0 and sik(root, "init")[0] == 0)  # init excludes app/
    assert sik(root, "phase", "new", "--phase", "P1", "--name", "Research", "--objective", "answer")[0] == 0
    commit(root / ".sikstack", "chore: p1")
    return root / ".sikstack/works/phases/active/P1/phase.json"


def _steps(out: str) -> dict:
    return dict(ln[5:].split(" state=", 1) for ln in out.splitlines() if ln.startswith("step="))


def case_no_product(base: Path) -> None:
    def line(read):
        return f"acceptance: no product file found in {read} -- pass recorded with no gate"

    gate = "skipped -- none declared: the pass found no product file where it read"
    closing = "close P1: refused -- with the gate undeclared the close needs the review's pass first"

    # On this checkout, a product commit on a branch nobody recorded: the pass, the close's one commit, close=done.
    repo = base / "here"
    _research(repo)
    git(repo, "switch", "-qc", "feat/hand")
    write(repo, "new.txt", "x\n")
    commit(repo, "feat: by hand")
    git(repo, "switch", "-q", "main")
    sik(repo, "slice", "finish", "P1.DECOMP", "--outcome", "cut")
    early = sik(repo, "close", "P1")
    rc, out = sik(repo, "review", "P1", "--verdict", "pass")
    first = sik(repo, "close", "P1")[1]
    commit(repo / ".sikstack", "chore: close")
    last = sik(repo, "close", "P1")[1]
    check("no-product: on this checkout an undeclared gate lets the pass through with one line naming the branch it read, a "
          "product commit on another branch not denied, and the close stops only for its one commit before close=done",
          early[0] == 1 and early[1].startswith(closing) and rc == 0 and out.splitlines()[0] == line("the host on main")
          and stop_line(first).startswith("stop=commit ") and last.splitlines()[-1] == "close=done"
          and _steps(last)["gate"] == gate, "\n--\n".join((early[1], out, first, last)))

    # On a multi-repo host's own checkout: every repo is read, and named.
    repo = base / "all"
    _research(repo, app=True)
    rc, out = sik(repo, "review", "P1", "--verdict", "pass")
    check("no-product: on a multi-repo host the line names each repo it read and its branch",
          rc == 0 and out.splitlines()[0] == line("the host on main, app on main"), out)

    # In a worktree of a multi-repo host: a repo outside the set is another stream's, a commit there and its edits alike.
    repo = base / "multi"
    _research(repo, app=True)
    started = sik(repo, "worktree", "start", "P1", "--host-branch", "notes/answer")
    write(repo, "app/new.txt", "x\n")
    commit(repo / "app", "feat: outside the set")
    write(repo, "app/a.txt", "another stream's edit\n")
    from_main = sik(repo, "review", "P1", "--verdict", "pass")
    wt = next((repo / ".claude/worktrees").glob("P1-*"))
    sik(wt, "slice", "finish", "P1.DECOMP", "--outcome", "cut")
    rc, out = sik(wt, "review", "P1", "--verdict", "pass")
    in_wt = sik(wt, "close", "P1")[1]
    merged = sik(repo, "close", "P1")[1]
    if git(repo / ".sikstack", "status", "--porcelain"):
        commit(repo / ".sikstack", "chore: close")
    last = sik(repo, "close", "P1")[1]
    check("no-product: a worktree phase passes in its worktree only, a repo outside its set, committed to and dirty, named "
          "as not read, and closes there and in the main checkout to close=done",
          started[0] == 0 and from_main[0] == 1 and "not in this checkout" in from_main[1]
          and rc == 0 and out.splitlines()[0] == line("the host on notes/answer; not read: app (not in this worktree set)")
          and _steps(last)["gate"] == gate and stop_line(in_wt).startswith("stop=merge ")
          and _steps(merged)["merge"].startswith("done") and _steps(merged)["teardown"].startswith("done")
          and last.splitlines()[-1] == "close=done" and not wt.exists(),
          "\n--\n".join((started[1], from_main[1], out, in_wt, merged, last)))

    # Kept refusals: a product file, and every scope that was not read. Each names its reason and writes nothing.
    def edit(pj: Path, change) -> None:
        d = json.loads(pj.read_text(encoding="utf-8"))
        change(d)
        pj.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")

    def committed(root, pj):
        write(root, "new.txt", "x\n")
        commit(root, "feat: x")

    def in_app(root, pj):
        write(root, "app/new.txt", "x\n")
        commit(root / "app", "feat: x")

    bad = "0" * 39 + "1"
    single = {
        "a committed file": (committed, "1 changed product file(s) in the host: new.txt)"),
        "an untracked file": (lambda r, pj: write(r, "new.txt", "x\n"), "1 uncommitted product file(s) in the host: new.txt)"),
        "five untracked files": (lambda r, pj: [write(r, f"메모/{f}.md", "x\n") for f in ("a b", "c", "d", "e", "f")],
                                 "5 uncommitted product file(s) in the host: 메모/a b.md, 메모/c.md, 메모/d.md and 2 more)"),
        "a recorded PR branch": (lambda r, pj: sik(r, "pr", "branch", "P1", "--name", "feat/x"), "it records the PR branch host:feat/x"),
        "no anchor": (lambda r, pj: edit(pj, lambda d: d.pop("host_anchors")), "phase scope finds no base for the host"),
        "an anchor that is no commit": (lambda r, pj: edit(pj, lambda d: d["host_anchors"].update(created=bad)),
                                        "phase scope finds no base for the host"),
        "a git read that fails": (lambda r, pj: (r / ".git/index").write_bytes(b"broken"), "git could not read the host: "),
    }
    multi = {
        "a commit in a repo": (in_app, "1 changed product file(s) in app: new.txt)"),
        "a repo with no anchor": (lambda r, pj: edit(pj, lambda d: d["repo_anchors"].pop("app")), "phase scope finds no base for app"),
        "a repo that is gone": (lambda r, pj: (r / "app").rename(r.parent / "gone"), "phase scope could not read app: app/ is missing"),
        "a repo on another branch": (lambda r, pj: git(r / "app", "switch", "-qc", "feat/other"), "app is not on main, the branch the phase recorded"),
    }
    wrong = []
    for n, (name, (act, why)) in enumerate([*single.items(), *multi.items()]):
        root = base / f"kept-{n}"
        pj = _research(root, app=name in multi)
        act(root, pj)
        was = pj.read_bytes()
        rc, out = sik(root, "review", "P1", "--verdict", "pass")
        crc, cout = sik(root, "close", "P1")
        if not (rc == 1 and why in out and "sikstack gate P1 require" in out and crc == 1 and "the acceptance gate is undeclared" in cout
                and why in cout and pj.read_bytes() == was):
            wrong.append(f"{name}: {out} // {cout}")
    check("no-product: a product file, committed or not, a recorded PR branch, a missing or dead anchor, a repo gone, on "
          "another branch or that git cannot read each keep the undeclared gate's refusal at the pass and the close, named, "
          "nothing written", not wrong, "\n--\n".join(wrong))

    # An outside write's gate: declared, it binds though the phase holds no product file.
    repo = base / "gated"
    _research(repo)
    sik(repo, "slice", "finish", "P1.DECOMP", "--outcome", "cut")
    assert sik(repo, "gate", "P1", "require")[0] == 0
    r1 = sik(repo, "review", "P1", "--verdict", "pass")
    o = sik(repo, "gate", "P1", "open", "--walkthrough", "send to the thread: hello")
    r2 = sik(repo, "review", "P1", "--verdict", "pass")
    c0 = sik(repo, "close", "P1")
    sik(repo, "gate", "P1", "clear", "--words", "send it")
    c1 = sik(repo, "close", "P1")
    check("no-product: a required gate refuses the pass and the close until it is opened and cleared with the operator's words",
          r1[0] == 1 and o[0] == 0 and r2[0] == 1 and c0[0] == 1 and "not cleared with the operator's words" in c0[1]
          and c1[0] == 0 and _steps(c1[1])["pass"].startswith("done") and stop_line(c1[1]).startswith("stop=commit "),
          "\n--\n".join((r1[1], o[1], r2[1], c0[1], c1[1])))


CASES = (
    ("pending-ci", case_pending_ci),
    ("land-stops", case_land_stops),
    ("unopened", case_unopened),
    ("cleanup-ff", case_cleanup_ff),
    ("series", case_series),
    ("no-product", case_no_product),
)

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
