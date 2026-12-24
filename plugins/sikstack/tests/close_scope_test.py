#!/usr/bin/env python3
"""Multi-repo close scope, unrecorded-PR guards, pre-merge solo landing verification, and what a close still owes
(wf_close_owed) on scratch repos and stub `gh`: unrecorded-pr, merge-first-solo, waived-unmerged, gate-owed.

- waived-unmerged: a waived PR's recorded branch its base lacks stops the close at `land`, before the teardown, naming the
  branch and its commit count; a merge, a squash or a rebase landing goes on, the base editing its lines since or not, and
  so does the stop's own command, the waive's note opening with `unmerged: <branch>`, the one form that counts; part of
  the work landed, or more of it after the landing, stops; a branch gone, or with no commit of its own, is no stop;
  origin's copy counts, with an older one here or none; a repo or a branch that cannot be read, an origin that cannot be
  fetched and a git with no `merge-tree --write-tree` never read merged by it; a set torn down by hand is read as before;
- gate-owed: text under a review's `## Gate sections (written at merge)` stops the close at `check`, after the teardown,
  on every run until the section leaves result.md, a heading with nothing under it being text; a bare "None" under the
  title or under each heading, a title with nothing after it and no section do not.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh Test 109, or alone:

    python3 plugins/sikstack/tests/close_scope_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from base_in_check import check, commit, ENV, git, sik, write  # noqa: E402
from land_test import run, run_cases  # noqa: E402


SCRIPTS = str(Path(__file__).resolve().parent.parent / "scripts")


def _ok(cwd: Path, *args: str) -> None:
    assert sik(cwd, *args)[0] == 0


def _rjson(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def _wjson(p: Path, data: dict) -> None:
    p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _py(code: str, cwd: Path, env: dict = ENV) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", f"import sys; sys.path.insert(0, {SCRIPTS!r})\n{code}"],
        cwd=str(cwd), env=env, capture_output=True, text=True,
    )


def stop_line(out: str) -> str:
    return next((ln for ln in out.splitlines() if ln.startswith("stop=")), "")


def _commit_if_dirty(cwd: Path, msg: str) -> None:
    if git(cwd, "status", "--porcelain"):
        git(cwd, "add", "-A")
        git(cwd, "commit", "-qm", msg)


def _write_pass_record(pdir: Path, head: str, repo: str = "host") -> None:
    topics = pdir / "topics"
    topics.mkdir(parents=True, exist_ok=True)
    name = f"code-read-{repo}.md" if repo != "host" else "code-read.md"
    (topics / name).write_text("# Code Read\n\nNo findings.\n", encoding="utf-8")
    (topics / "review-record.json").write_text(json.dumps({
        "heads": {repo: head}, "rulings": [],
        "code_reader": {"files": [{"path": f"topics/{name}", "repo": repo, "head": head}]},
    }, indent=2) + "\n", encoding="utf-8")


def _make_multi(root: Path, with_origin: bool = False) -> tuple[Path, Path, Path | None]:
    app = root / "app"
    origin_app = root.parent / f"{root.name}-origin-app.git" if with_origin else None
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    git(root, "commit", "--allow-empty", "-qm", "chore: init multi-repo host")
    if origin_app is not None:
        git(root.parent, "init", "--bare", "-q", "-b", "main", str(origin_app))
    app.mkdir()
    git(app, "init", "-q", "-b", "main")
    if origin_app is not None:
        git(app, "remote", "add", "origin", str(origin_app))
    write(app, "app.txt", "v1\n")
    commit(app, "chore: init app")
    if origin_app is not None:
        git(app, "push", "-qu", "origin", "main")
    exclude = root / ".git/info/exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    with exclude.open("a", encoding="utf-8") as fh:
        fh.write("\n/app/\n")
    _ok(root, "init")
    _ok(root, "repo", "add", "app", "--name", "app", "--default-branch", "main")
    _commit_if_dirty(root / ".sikstack", "chore: register app")
    return root, app, origin_app


def _gh_view(url: str, head: str, state: str = "OPEN", merge_sha: str | None = None,
             title: str = "Feat", updated: str = "2026-12-11T09:00:00Z") -> str:
    return json.dumps({url: {
        "state": state, "isDraft": False, "number": 1, "url": url, "title": title,
        "headRefName": "feat/app", "headRefOid": head, "updatedAt": updated,
        "comments": [], "mergeCommit": ({"oid": merge_sha} if merge_sha else None),
        "mergedAt": ("2026-12-11T09:05:00Z" if merge_sha else None),
        "baseRefName": "main", "mergeable": "MERGEABLE", "reviewDecision": None,
    }})


def _start_wt(host: Path, name: str, *extra: str) -> Path:
    _ok(host, "phase", "new", "--phase", "P1", "--name", name, "--objective", "toy")
    _commit_if_dirty(host / ".sikstack", "chore: P1")
    _ok(host, "worktree", "start", "P1", "--host-branch", "feat/p1", *extra)
    return Path(_rjson(host / ".sikstack/works/phases/active/P1/phase.json")["execution"]["host_worktree"])


def _prep_review(wt: Path, sha: str | None = None, repo: str = "app") -> Path:
    pdir = wt / ".sikstack/works/phases/active/P1"
    if sha:
        _write_pass_record(pdir, sha, repo=repo)
    (pdir / "slices/P1.REVIEW/result.md").write_text("- status: done\n", encoding="utf-8")
    _ok(wt, "gate", "P1", "waive", "--note", "toy")
    _ok(wt, "slice", "status", "P1.DECOMP", "done")
    _ok(wt, "slice", "status", "P1.REVIEW", "in_progress")
    return pdir


def _write_simple_gh(gh_dir: Path, state_file: Path) -> dict:
    gh_dir.mkdir(parents=True, exist_ok=True)
    gh = gh_dir / "gh"
    gh.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        f"cfg = json.load(open({str(state_file)!r}))\n"
        "args = sys.argv[1:]\n"
        "if args[:2] == ['pr', 'view']:\n"
        "    print(json.dumps(cfg[args[2]]))\n"
        "    sys.exit(0)\n"
        "if args[:2] in (['pr', 'checks'], ['run', 'list']):\n"
        "    print('[]')\n"
        "    sys.exit(0)\n"
        "if args[:2] == ['api', 'graphql']:\n"
        "    print(json.dumps({'data': {'repository': {'pullRequest': {'timelineItems': {'nodes': []}}}}}))\n"
        "    sys.exit(0)\n"
        "sys.exit(1)\n",
        encoding="utf-8",
    )
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    return {**ENV, "PATH": f"{gh_dir}{os.pathsep}{ENV.get('PATH', '')}"}


def _make_single(root: Path, name: str) -> Path:
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    write(root, "app.txt", "base\n")
    commit(root, "chore: init")
    _ok(root, "init")
    _commit_if_dirty(root / ".sikstack", "chore: install")
    _ok(root, "phase", "new", "--phase", "P1", "--name", name, "--objective", "toy")
    return root


def case_unrecorded_pr(base: Path) -> None:
    # (a) Passed non-worktree phase with committed product files and no PR branch stops at reread (never close=done).
    host = _make_single(base / "unrec-plain", "Unrecorded")
    write(host, "p1.txt", "product\n")
    commit(host, "feat: product")
    _prep_review(host, git(host, "rev-parse", "HEAD"), repo="host")
    _ok(host, "review", "P1", "--verdict", "pass")
    _commit_if_dirty(host / ".sikstack", "chore: pass")
    rc_u, out_u = run(host, ENV, "close", "P1")
    do_u = stop_line(out_u)
    check("unrecorded-pr (passed non-worktree): close stops at reread naming pr branch and pr record --waive",
          rc_u == 0 and "step=reread state=stop" in out_u.splitlines() and "close=done" not in out_u.splitlines()
          and "sikstack pr branch P1 --name <branch>" in do_u
          and 'sikstack pr record P1 --waive --note "why"' in do_u
          and "; then sikstack close P1" in do_u, out_u)
    _ok(host, "pr", "record", "P1", "--waive", "--note", "no PR")
    _commit_if_dirty(host / ".sikstack", "chore: waive")
    rc_w, out_w = run(host, ENV, "close", "P1")
    check("unrecorded-pr (waived): once waived, close skips reread as no PR and finishes close=done",
          rc_w == 0 and "step=reread state=skipped -- no PR" in out_w.splitlines()
          and "close=done" in out_w.splitlines(), out_w)

    # (b) Pre-pass required-gate phase with committed product files reaches step=pass (R0 refusal when record
    # missing), and once pass succeeds stops at ready instead of finishing close=done.
    host_r = _make_single(base / "unrec-req", "Req")
    _ok(host_r, "gate", "P1", "require")
    _ok(host_r, "slice", "status", "P1.DECOMP", "done")
    write(host_r, "p1.txt", "product\n")
    commit(host_r, "feat: product")
    pdir_r = host_r / ".sikstack/works/phases/active/P1"
    head_r = git(host_r, "rev-parse", "HEAD")
    _write_pass_record(pdir_r, head_r)
    _ok(host_r, "gate", "P1", "open", "--walkthrough", "walk")
    _ok(host_r, "gate", "P1", "clear", "--words", "accept")
    (pdir_r / "topics/review-record.json").unlink()
    rc_r0, out_r0 = run(host_r, ENV, "close", "P1")
    check("unrecorded-pr (pre-pass required gate, missing record): close reaches step=pass and stops on R0",
          rc_r0 == 0 and "step=pass state=stop" in out_r0.splitlines()
          and "R0: no topics/review-record.json" in stop_line(out_r0), out_r0)
    _write_pass_record(pdir_r, head_r)
    rc_r1, out_r1 = run(host_r, ENV, "close", "P1")
    do_r1 = stop_line(out_r1)
    check("unrecorded-pr (pre-pass required gate, record holds): close records pass then stops at ready, never close=done",
          rc_r1 == 0 and any(ln.startswith("step=pass state=done") for ln in out_r1.splitlines())
          and "step=ready state=stop" in out_r1.splitlines() and "close=done" not in out_r1.splitlines()
          and "sikstack pr branch P1 --name <branch>" in do_r1, out_r1)

    # (c) Worktree phase with committed product files and no PR branch: default checkout refuses merge before touching HEAD.
    host_wt = _make_single(base / "unrec-wt", "Unrec WT")
    _commit_if_dirty(host_wt / ".sikstack", "chore: P1")
    _ok(host_wt, "worktree", "start", "P1", "--host-branch", "feat/p1")
    wt = Path(_rjson(host_wt / ".sikstack/works/phases/active/P1/phase.json")["execution"]["host_worktree"])
    write(wt, "p1.txt", "product\n")
    commit(wt, "feat: product")
    _prep_review(wt, git(wt, "rev-parse", "HEAD"), repo="host")
    _ok(wt, "review", "P1", "--verdict", "pass")
    _commit_if_dirty(wt / ".sikstack", "chore: pass on branch")
    rc_in, out_in = run(wt, ENV, "close", "P1")
    ws_head0 = git(host_wt / ".sikstack", "rev-parse", "HEAD")
    rc_hdry, out_hdry = run(host_wt, ENV, "close", "P1", "--dry-run")
    rc_hreal, out_hreal = run(host_wt, ENV, "close", "P1")
    ws_head1 = git(host_wt / ".sikstack", "rev-parse", "HEAD")
    check("unrecorded-pr (worktree default checkout): close stops at reread in wt and refuses merge from default checkout "
          "(both --dry-run and real) without moving HEAD",
          rc_in == 0 and "step=reread state=stop" in out_in.splitlines()
          and rc_hdry == 0 and "step=merge state=stop" in out_hdry.splitlines()
          and not any(ln.startswith("step=merge state=due") for ln in out_hdry.splitlines())
          and rc_hreal == 0 and "step=merge state=stop" in out_hreal.splitlines()
          and ws_head1 == ws_head0,
          out_in + "\n--\n" + out_hdry + "\n--\n" + out_hreal)

    # (d) Multi-repo worktree workflow-only phase: an out-of-set repo advancing on main never blocks close or rotate.
    mhost1, mapp1, _ = _make_multi(base / "unrec-multi-out")
    mwt1 = _start_wt(mhost1, "Docs Only")
    write(mapp1, "other.txt", "other stream work\n")
    commit(mapp1, "feat: unrelated app change")
    _prep_review(mwt1)
    _ok(mwt1, "review", "P1", "--verdict", "pass")
    rc_mw1, out_mw1 = run(mwt1, ENV, "close", "P1")
    rc_mh1, out_mh1 = run(mhost1, ENV, "close", "P1")
    _commit_if_dirty(mhost1 / ".sikstack", "chore: close P1")
    rc_mh2, out_mh2 = run(mhost1, ENV, "close", "P1")
    rc_rot, out_rot = run(mhost1, ENV, "phase", "rotate")
    check("unrecorded-pr (multi-repo worktree, out-of-set repo advances): default-checkout close merges, tears down, "
          "and finishes close=done, and phase rotate archives cleanly",
          rc_mw1 == 0 and "step=reread state=skipped -- no PR" in out_mw1.splitlines()
          and rc_mh1 == 0 and any(ln.startswith("step=merge state=done") for ln in out_mh1.splitlines())
          and "step=teardown state=done" in out_mh1.splitlines()
          and "step=reread state=stop" not in out_mh1.splitlines()
          and rc_mh2 == 0 and "close=done" in out_mh2.splitlines()
          and rc_rot == 0 and "rotate=archive" in out_rot.splitlines() and "- P1:" in out_rot,
          out_mw1 + "\n--\n" + out_mh1 + "\n--\n" + out_mh2 + "\n--\n" + out_rot)

    # (e) Multi-repo worktree with an in-set repo added via worktree add-repo (review_pass=None) holding
    # unrecorded product commits: default-checkout close stops at merge and leaves workspace HEAD untouched.
    mhost2, _mapp2, _ = _make_multi(base / "unrec-multi-in")
    mwt2 = _start_wt(mhost2, "Multi In")
    _prep_review(mwt2)
    _ok(mwt2, "review", "P1", "--verdict", "pass")
    _commit_if_dirty(mwt2 / ".sikstack", "chore: pass")
    _ok(mwt2, "worktree", "add-repo", "P1", "--repo", "app=feat/app", "--repo-base", "main")
    write(mwt2 / "app", "feature.txt", "unrecorded product commit\n")
    commit(mwt2 / "app", "feat: unrecorded product file")
    rc_mw2, out_mw2 = run(mwt2, ENV, "close", "P1")
    mws0 = git(mhost2 / ".sikstack", "rev-parse", "HEAD")
    rc_mdry, out_mdry = run(mhost2, ENV, "close", "P1", "--dry-run")
    rc_mreal, out_mreal = run(mhost2, ENV, "close", "P1")
    mws1 = git(mhost2 / ".sikstack", "rev-parse", "HEAD")
    check("unrecorded-pr (multi-repo worktree, add-repo review_pass=None): default-checkout close refuses merge "
          "(both --dry-run and real) without moving HEAD",
          rc_mw2 == 0 and "step=reread state=stop" in out_mw2.splitlines()
          and rc_mdry == 0 and "step=merge state=stop" in out_mdry.splitlines()
          and not any(ln.startswith("step=merge state=due") for ln in out_mdry.splitlines())
          and rc_mreal == 0 and "step=merge state=stop" in out_mreal.splitlines()
          and mws1 == mws0,
          out_mw2 + "\n--\n" + out_mdry + "\n--\n" + out_mreal)

    # (f) Multi-repo worktree whose in-set repo worktree folder was already removed on disk: default-checkout
    # close reads committed range from shared store and refuses merge for unrecorded committed product files.
    mhost3, mapp3, _ = _make_multi(base / "unrec-multi-rmwt")
    mwt3 = _start_wt(mhost3, "Removed WT", "--repo", "app=feat/app")
    write(mwt3 / "app", "feature.txt", "unrecorded product\n")
    commit(mwt3 / "app", "feat: product")
    _prep_review(mwt3, git(mwt3 / "app", "rev-parse", "HEAD"))
    _ok(mwt3, "review", "P1", "--verdict", "pass")
    _commit_if_dirty(mwt3 / ".sikstack", "chore: pass")
    git(mapp3, "worktree", "remove", str(mwt3 / "app"))
    mws3_0 = git(mhost3 / ".sikstack", "rev-parse", "HEAD")
    rc_rmwt, out_rmwt = run(mhost3, ENV, "close", "P1")
    mws3_1 = git(mhost3 / ".sikstack", "rev-parse", "HEAD")
    check("unrecorded-pr (multi-repo worktree, removed repo worktree folder): default-checkout close refuses merge "
          "without moving HEAD",
          rc_rmwt == 0 and "step=merge state=stop" in out_rmwt.splitlines()
          and not any(ln.startswith("step=merge state=done") for ln in out_rmwt.splitlines())
          and mws3_1 == mws3_0, out_rmwt)

    # (g) Single-repo nested worktree with host_anchors.review_pass=null (valid per check): default-checkout close
    # diffs host_branch instead of main (both blocking unrecorded commits and allowing workflow-only closes).
    def _single_null_rp(tag: str, product: bool, advance_main: bool) -> tuple[int, str, bool]:
        sh = _make_single(base / f"unrec-single-null-{tag}", "Null RP")
        _commit_if_dirty(sh / ".sikstack", "chore: P1")
        _ok(sh, "worktree", "start", "P1", "--host-branch", "feat/p1")
        swt = Path(_rjson(sh / ".sikstack/works/phases/active/P1/phase.json")["execution"]["host_worktree"])
        sha = None
        if product:
            write(swt, "p1.txt", "unrecorded\n")
            commit(swt, "feat: product")
            sha = git(swt, "rev-parse", "HEAD")
        if advance_main:
            write(sh, "other.txt", "main commit\n")
            commit(sh, "feat: unrelated main")
        spdir = _prep_review(swt, sha, repo="host")
        _ok(swt, "review", "P1", "--verdict", "pass")
        pj = _rjson(spdir / "phase.json")
        pj["host_anchors"]["review_pass"] = None
        _wjson(spdir / "phase.json", pj)
        _ok(swt, "check")
        _commit_if_dirty(swt / ".sikstack", "chore: pass null rp")
        ws0 = git(sh / ".sikstack", "rev-parse", "HEAD")
        rc_s, out_s = run(sh, ENV, "close", "P1")
        return rc_s, out_s, git(sh / ".sikstack", "rev-parse", "HEAD") == ws0

    rc_na, out_na, unmoved_na = _single_null_rp("prod", product=True, advance_main=False)
    rc_nb, out_nb, _ = _single_null_rp("docs", product=False, advance_main=True)
    check("unrecorded-pr (single-repo worktree, review_pass=null): measures host_branch — stops on unrecorded "
          "product commit and merges workflow-only branch when main advanced",
          rc_na == 0 and "step=merge state=stop" in out_na.splitlines() and unmoved_na
          and rc_nb == 0 and "step=merge state=stop" not in out_nb.splitlines()
          and any(ln.startswith("step=merge state=done") for ln in out_nb.splitlines()),
          out_na + "\n--\n" + out_nb)

    # (h) Multi-repo worktree with repo_anchors.<repo>.review_pass=null and removed repo worktree folder:
    # default-checkout close diffs execution.repos.<repo>.branch explicitly (never main checkout HEAD).
    def _multi_null_rp(tag: str, product: bool, advance_main: bool) -> tuple[int, str, bool]:
        mh, mapp, _ = _make_multi(base / f"unrec-multi-null-{tag}")
        mwt = _start_wt(mh, "Null RP Multi", "--repo", "app=feat/app")
        sha = None
        if product:
            write(mwt / "app", "feature.txt", "unrecorded\n")
            commit(mwt / "app", "feat: product")
            sha = git(mwt / "app", "rev-parse", "HEAD")
        if advance_main:
            write(mapp, "unrelated_main.txt", "main\n")
            commit(mapp, "feat: unrelated main")
        mpdir = _prep_review(mwt, sha)
        _ok(mwt, "review", "P1", "--verdict", "pass")
        pj = _rjson(mpdir / "phase.json")
        pj["repo_anchors"]["app"]["review_pass"] = None
        _wjson(mpdir / "phase.json", pj)
        _ok(mwt, "check")
        _commit_if_dirty(mwt / ".sikstack", "chore: pass null rp")
        git(mapp, "worktree", "remove", str(mwt / "app"))
        ws0 = git(mh / ".sikstack", "rev-parse", "HEAD")
        rc_m, out_m = run(mh, ENV, "close", "P1")
        return rc_m, out_m, git(mh / ".sikstack", "rev-parse", "HEAD") == ws0

    rc_mna, out_mna, unmoved_mna = _multi_null_rp("prod", product=True, advance_main=False)
    rc_mnb, out_mnb, _ = _multi_null_rp("docs", product=False, advance_main=True)
    check("unrecorded-pr (multi-repo worktree, review_pass=null, removed repo worktree): measures repo branch — "
          "stops on unrecorded product commit and merges workflow-only branch when main advanced",
          rc_mna == 0 and "step=merge state=stop" in out_mna.splitlines() and unmoved_mna
          and rc_mnb == 0 and "step=merge state=stop" not in out_mnb.splitlines()
          and any(ln.startswith("step=merge state=done") for ln in out_mnb.splitlines()),
          out_mna + "\n--\n" + out_mnb)

    # (i) Removed in-set repo worktree isolation: default-checkout phase scope, pr branch and _freeze_repo_anchors
    # must never fall through to the repo's main checkout.
    mh_iso, mapp_iso, _ = _make_multi(base / "unrec-multi-iso")
    mwt_iso = _start_wt(mh_iso, "RmWT Iso", "--repo", "app=feat/app")
    write(mwt_iso / "app", "feat.txt", "p1\n")
    commit(mwt_iso / "app", "feat: p1")
    feat_sha = git(mwt_iso / "app", "rev-parse", "HEAD")
    write(mapp_iso, "main_other.txt", "other\n")
    commit(mapp_iso, "feat: unrelated main")
    main_sha = git(mapp_iso, "rev-parse", "HEAD")
    write(mapp_iso, "main_dirty.txt", "wip\n")
    git(mapp_iso, "worktree", "remove", str(mwt_iso / "app"))

    rc_isc, out_isc = sik(mh_iso, "phase", "scope", "P1", "--json")
    isc = json.loads(out_isc) if rc_isc == 0 else {}
    rc_ibr, out_ibr = sik(mh_iso, "pr", "branch", "P1", "--repo", "app", "--name", "feat/hijack-rmwt")
    pj_iso_path = mh_iso / ".sikstack/works/phases/active/P1/phase.json"
    pj_iso = _rjson(pj_iso_path)
    pj_iso.pop("pass_record", None)
    _wjson(pj_iso_path, pj_iso)
    _ok(mh_iso, "gate", "P1", "waive", "--note", "toy")
    _ok(mh_iso, "slice", "status", "P1.DECOMP", "done")
    _ok(mh_iso, "review", "P1", "--verdict", "pass")
    rp_iso = ((_rjson(pj_iso_path).get("repo_anchors") or {}).get("app") or {}).get("review_pass")
    check("removed in-set repo worktree isolation: default-checkout scope, pr branch and _freeze_repo_anchors "
          "never read or mutate main checkout",
          rc_isc == 0
          and "app/feat.txt" in {f["path"] for f in isc.get("files", [])}
          and "app/main_other.txt" not in {f["path"] for f in isc.get("files", [])}
          and "app/main_dirty.txt" not in {f["path"] for f in isc.get("uncommitted", [])}
          and rc_ibr != 0 and git(mapp_iso, "branch", "--show-current") == "main"
          and rp_iso == feat_sha,
          f"scope={out_isc}\nbranch={out_ibr}\nrp={rp_iso} feat={feat_sha} main={main_sha}")


def case_merge_first_solo(base: Path) -> None:
    """`_close_merge_first`: checks merge guards before verifying pending solo landing records (`Nothing was touched`),
    reads 3-way merge-base ownership precedence, and reloads `NESTED` after merging so post-merge ff sees solo."""
    url = "https://github.com/acme/app/pull/1"

    def _pending(p: Path, merge_sha: str, ver: str) -> None:
        p.write_text(json.dumps({
            "number": 1, "url": url, "base": "main", "merge": merge_sha, "pid": 1, "host": "test",
            "at": "2026-12-11T10:00:00Z", "pairs": [{"version_file": "v.json", "changelog": "CHANGELOG.md", "new": ver}],
        }), encoding="utf-8")

    def _setup(tag: str, name: str, pre_mode: str | None, main_mode: str | None, wt_mode: str | None):
        h, a, o = _make_multi(base / tag, with_origin=True)
        assert o is not None
        write(a, "v.json", '{"version": "1.0.0"}\n')
        write(a, "CHANGELOG.md", "# Changelog\n\n## 1.0.0 — 2026-12-11\n\n- Release.\n")
        commit(a, "chore: release 1.0.0")
        git(a, "push", "-q", "origin", "main")
        if pre_mode:
            _ok(h, "pr", "team", "--repo", "app", "--record", pre_mode, "--evidence", "t0")
            _commit_if_dirty(h / ".sikstack", f"chore: {pre_mode} t0")
        w = _start_wt(h, name, "--repo", "app=feat/app")
        if main_mode:
            _ok(h, "pr", "team", "--repo", "app", "--record", main_mode, "--evidence", "t1")
            _commit_if_dirty(h / ".sikstack", f"chore: {main_mode} t1")
        if wt_mode:
            _ok(w, "pr", "team", "--repo", "app", "--record", wt_mode, "--evidence", "wt")
        write(w / "app", "feat.txt", "feat\n")
        commit(w / "app", "feat: change")
        git(w / "app", "push", "-qu", "origin", "feat/app")
        sha = git(w / "app", "rev-parse", "HEAD")
        pr = base / f"{tag}-peer"
        git(base, "clone", "-q", "-b", "main", str(o), str(pr))
        git(pr, "fetch", "-q", "origin", "feat/app")
        git(pr, "merge", "--no-ff", "-qm", "merge feat/app", "origin/feat/app")
        msha = git(pr, "rev-parse", "HEAD")
        git(pr, "push", "-q", "origin", "main")
        _ok(w, "pr", "branch", "P1", "--repo", "app", "--name", "feat/app")
        _prep_review(w, sha)
        gs = base / f"{tag}-gh.json"
        ge = _write_simple_gh(base / f"{tag}-gh", gs)
        gs.write_text(_gh_view(url, sha, state="MERGED", merge_sha=msha, title=name), encoding="utf-8")
        assert run(w, ge, "pr", "record", "P1", "--repo", "app", "--branch", "feat/app", "--url", url)[0] == 0
        _ok(w, "review", "P1", "--verdict", "pass")
        _commit_if_dirty(w / ".sikstack", "chore: pass on branch")
        gd = Path(git(a, "rev-parse", "--git-common-dir"))
        gd = gd if gd.is_absolute() else (a / gd).resolve()
        return h, a, ge, msha, gd / "sikstack-land.1.pending"

    host, app, gh_env, merge_sha, pending = _setup("merge-first-solo", "SoloBranch", None, None, "solo")

    # (a) C05: valid pending record stays untouched when default checkout is on a non-default branch ("Nothing was touched").
    _pending(pending, merge_sha, "1.0.0")
    ws_branch = git(host / ".sikstack", "branch", "--show-current")
    git(host / ".sikstack", "switch", "-q", "-c", "other-branch")
    rc_off, out_off = run(host, gh_env, "close", "P1")
    check("merge-first-solo (guard order / C05): non-default branch stops at merge with 'Nothing was touched' and "
          "leaves valid pending landing record untouched on disk",
          rc_off == 0 and "step=merge state=stop" in out_off.splitlines()
          and "Nothing was touched" in out_off and pending.exists(), out_off)
    git(host / ".sikstack", "switch", "-q", ws_branch)

    # (b) C04 pre-merge: failing pending record stops at land BEFORE merging, reading solo from the phase branch.
    _pending(pending, merge_sha, "9.9.9")
    ws0 = git(host / ".sikstack", "rev-parse", "HEAD")
    rc_fail, out_fail = run(host, gh_env, "close", "P1")
    ws1 = git(host / ".sikstack", "rev-parse", "HEAD")
    check("merge-first-solo (phase-branch solo / C04): failing pending record stops at land before merging even "
          "when solo mode is only committed on the phase branch",
          rc_fail == 0 and "step=land state=stop" in out_fail.splitlines()
          and ws1 == ws0 and pending.exists(), out_fail)

    # (c) C04 post-merge NESTED reload: once pending record is valid, close verifies it, merges, reloads NESTED,
    # tears down, and fast-forwards host/app's main because post-merge NESTED now sees solo.
    _pending(pending, merge_sha, "1.0.0")
    rc_ok, out_ok = run(host, gh_env, "close", "P1")
    check("merge-first-solo (post-merge NESTED reload): close verifies & drops pending record, merges, reloads "
          "NESTED, tears down, and fast-forwards clean default app:main",
          rc_ok == 0 and any(ln.startswith("step=merge state=done") for ln in out_ok.splitlines())
          and "step=teardown state=done" in out_ok.splitlines()
          and not pending.exists()
          and "close: fast-forwarded app:main" in out_ok
          and git(app, "rev-parse", "main") == merge_sha, out_ok)

    # (d) 8276e45/C01: 3-way merge-base ownership precedence — when main switches app team->solo after fork while
    # the phase branch leaves .agentic-nested.json untouched, _close_merge_first honors main's solo mode pre-merge.
    h2, _a2, ge2, ms2, pend2 = _setup("merge-first-3way", "TeamToSolo", "team", "solo", None)
    _pending(pend2, ms2, "9.9.9")
    w2_0 = git(h2 / ".sikstack", "rev-parse", "HEAD")
    rc_3w, out_3w = run(h2, ge2, "close", "P1")
    w2_1 = git(h2 / ".sikstack", "rev-parse", "HEAD")
    pr3 = _py(
        "from wf_pr_rules import pr_team_mode_merged as m\n"
        "mk = lambda own, extra=0: {'repos': [{'name': 'app'}, {'name': 'other'}], 'extra': extra, 'pr_rules': {'decided': [], 'ownership': "
        "[{'repo': r, 'mode': md, 'evidence': 'e', 'at': '2026-01-01T00:00:00Z'} for r, md in own]}}\n"
        "assert m('app', mk([('app', 'solo')]), mk([('app', 'solo')]), mk([('app', 'team')])) == 'team'\n"
        "assert m('app', mk([(None, 'team')]), mk([(None, 'team')]), mk([(None, 'team'), ('app', 'solo')])) == 'solo'\n"
        "assert m('app', mk([('app', 'team')], 1), mk([('app', 'team')]), mk([('app', 'solo')], 2)) == 'solo'\n"
        "assert m('app', mk([('app', 'solo')], 1), mk([('app', 'team')]), mk([('app', 'team')], 2)) == 'solo'\n"
        "assert m('app', mk([('app', 'solo')]), mk([]), mk([])) == 'solo'\n"
        "assert m('app', mk([]), mk([('app', 'solo')]), mk([('app', 'solo')])) is None\n"
        "assert m('app', mk([(None, 'team')]), mk([(None, 'solo')]), mk([(None, 'solo'), ('app', 'solo')])) == 'solo'\n"
        "assert m('app', mk([(None, 'team')]), mk([(None, 'team'), ('app', 'solo')]), mk([(None, 'team'), ('app', 'solo'), ('other', 'team')])) == 'team'\n",
        h2)
    check("merge-first-solo (3-way ownership precedence / C01): main team->solo beats stale branch_marker pre-merge, "
          "and pr_team_mode_merged handles solo->team, null override, and both-sides edits",
          rc_3w == 0 and "step=land state=stop" in out_3w.splitlines() and w2_1 == w2_0 and pr3.returncode == 0,
          f"close:\n{out_3w}\npr3({pr3.returncode}): {pr3.stderr}")


def _step(out: str, name: str) -> str:
    return next((ln[len(f"step={name} state="):] for ln in out.splitlines() if ln.startswith(f"step={name} state=")), "")


def _stop_command(out: str) -> list:
    """The stop's own `sikstack pr record ... --waive --note "..."`, as a shell would split it."""
    return shlex.split(re.search(r'sikstack (pr record \S+ --waive --note "[^"]*")', stop_line(out)).group(1))


def _to_end(host: Path, env: dict = ENV) -> str:
    """`close` in `host`, past its one commit stop: the last run's output."""
    out = run(host, env, "close", "P1")[1]
    if stop_line(out).startswith("stop=commit"):
        _commit_if_dirty(host / ".sikstack", "chore: close P1")
        out = run(host, env, "close", "P1")[1]
    return out


def case_waived_unmerged(base: Path) -> None:
    # (a) A worktree phase of a multi-repo host, 3 commits on app's branch, the PR waived.
    host, _app, _origin = _make_multi(base / "waived-wt", with_origin=True)
    wt = _start_wt(host, "Waived", "--repo", "app=feat/app")
    for n in (1, 2, 3):
        write(wt / "app", f"f{n}.txt", f"{n}\n")
        commit(wt / "app", f"feat: {n}")
    _ok(wt, "pr", "branch", "P1", "--repo", "app", "--name", "feat/app")
    _prep_review(wt, git(wt / "app", "rev-parse", "HEAD"))
    _ok(wt, "pr", "record", "P1", "--waive", "--note", "no PR yet: feat/app must be merged by hand")
    _ok(wt, "review", "P1", "--verdict", "pass")
    out_dry = run(wt, ENV, "close", "P1", "--dry-run")[1]
    out = run(wt, ENV, "close", "P1")[1]
    check("waived-unmerged (worktree phase): close, and its dry run, stop at land before the teardown, naming app:feat/app "
          "and its 3 commits; a note saying feat/app must be merged is no word that it is not, and the host's branch with no "
          "commit is not named",
          all(_step(o, "land") == "stop" and _step(o, "teardown") == "due" and "close=done" not in o
              and "app:feat/app has 3 commits origin/main lacks" in stop_line(o) and "host:feat/p1" not in o
              for o in (out, out_dry)), out + "\n--\n" + out_dry)
    words = _stop_command(out)
    rc = sik(wt, *words)[0]
    out_wt = run(wt, ENV, "close", "P1")[1]
    out_end = _to_end(host)
    check("waived-unmerged (the stop's own command): run as printed it lets the close go on to close=done, the land step "
          "saying what stays unmerged",
          rc == 0 and words[-1].startswith("unmerged: feat/app. <") and _step(out_wt, "merge") == "stop"
          and "left unmerged on the waive's note: app:feat/app has 3 commits" in _step(out_wt, "land")
          and "close=done" in out_end.splitlines() and not wt.exists(), out_wt + "\n--\n" + out_end)

    # (b) No worktree, a one-repo host with an origin: each landing, and the branches that are no stop.
    one = _make_single(base / "waived-one", "One")
    origin = base / "waived-one.git"
    git(base, "clone", "-q", "--bare", str(one), str(origin))
    git(one, "remote", "add", "origin", str(origin))
    git(one, "fetch", "-q", "origin")
    start = git(one, "rev-parse", "main")
    _ok(one, "pr", "branch", "P1", "--name", "feat/x")
    for n in (1, 2, 3):
        write(one, f"f{n}.txt", f"{n}\n")
        commit(one, f"feat: {n}")
    git(one, "switch", "-qc", "feat/y")
    git(one, "switch", "-q", "main")
    _prep_review(one, git(one, "rev-parse", "feat/x"), repo="host")
    _ok(one, "pr", "record", "P1", "--waive", "--note", "no PR")
    git(one, "switch", "-q", "feat/x")  # a pass is taken only where the recorded branch's work is
    _ok(one, "review", "P1", "--verdict", "pass")
    git(one, "switch", "-q", "main")
    _commit_if_dirty(one / ".sikstack", "chore: pass")
    out0 = run(one, ENV, "close", "P1")[1]
    peer = base / "waived-one-peer"
    git(base, "clone", "-q", str(origin), str(peer))
    git(peer, "fetch", "-q", str(one), "feat/x:feat/x")

    def landing(kind: str) -> None:
        git(peer, "switch", "-qC", "main", start)
        write(peer, "other.txt", f"{kind}\n")
        commit(peer, "feat: another change")
        if kind == "merge":
            git(peer, "merge", "-q", "--no-ff", "-m", "merge feat/x", "feat/x")
        elif kind == "squash":
            git(peer, "merge", "-q", "--squash", "feat/x")
            commit(peer, "feat: all three")
        else:
            picks = git(peer, "rev-list", "--reverse", f"{start}..feat/x").split()
            git(peer, "cherry-pick", *(picks[:1] if kind == "first" else picks))
        write(peer, "f1.txt", "later work on the same line\n")
        commit(peer, "feat: later")
        git(peer, "push", "-qf", "origin", "main")

    ends = {}
    for kind in ("merge", "squash", "rebase"):
        landing(kind)
        before = git(one, "rev-parse", "origin/main")
        dry = run(one, ENV, "close", "P1", "--dry-run")[1]
        ends[kind] = (git(one, "rev-parse", "origin/main") == before, _step(dry, "land"), _to_end(one))
        git(peer, "push", "-qf", "origin", f"{start}:main")
        git(one, "fetch", "-q", "origin")
    check("waived-unmerged (no worktree): stopped with 3 commits, then a merge, a squash and a rebase landing each fetched and "
          "read merged (close=done), the base having edited its line since; the dry run fetches nothing and still stops",
          "host:feat/x has 3 commits origin/main lacks" in stop_line(out0)
          and all(kept and dry == "stop" and "close=done" in end.splitlines() for kept, dry, end in ends.values()),
          f"{out0}\n--\n{ends}")

    landing("first")
    out_1st = run(one, ENV, "close", "P1")[1]
    landing("squash")
    pj, x = one / ".sikstack/works/phases/active/P1/phase.json", git(one, "rev-parse", "feat/x")
    was = _rjson(pj)
    was["pr"]["branches"][0].update(url="https://github.com/acme/toy/pull/1", opened_at="2026-12-11T10:00:00Z", state="merged")
    kept = pj.read_text(encoding="utf-8")
    _wjson(pj, was)
    git(one, "switch", "-q", "feat/x")
    write(one, "f4.txt", "4\n")
    commit(one, "feat: 4")
    git(one, "switch", "-q", "main")
    out_4th = run(one, ENV, "close", "P1")[1]
    git(one, "branch", "-qf", "feat/x", x)
    pj.write_text(kept, encoding="utf-8")
    check("waived-unmerged (part of it landed): the first of three commits landed, and a commit made after the landing of an "
          "entry recorded merged, each stop",
          all("host:feat/x has " in stop_line(o) and _step(o, "land") == "stop" for o in (out_1st, out_4th)),
          out_1st + "\n--\n" + out_4th)

    # (c) A git older than 2.38: the ancestor test alone. A merge reads merged, a squash does not.
    real, old = shutil.which("git"), base / "old-git"
    old.mkdir()
    (old / "git").write_text(f'#!/bin/sh\n[ "$1" = merge-tree ] && {{ echo "usage: git merge-tree" >&2; exit 129; }}\nexec "{real}" "$@"\n')
    (old / "git").chmod(0o755)
    env = {**ENV, "PATH": f"{old}{os.pathsep}{ENV.get('PATH') or os.environ['PATH']}"}
    landing("squash")
    out_sq = run(one, env, "close", "P1")[1]
    landing("merge")
    out_mg = run(one, env, "close", "P1")[1]
    check("waived-unmerged (an older git): with no merge-tree --write-tree a squash stops and a merge commit goes on",
          _step(out_sq, "land") == "stop" and "close=done" in out_mg.splitlines(), out_sq + "\n--\n" + out_mg)

    # (d) An origin that cannot be fetched says so; a stacked branch is named beside its lower one; gone or empty: no stop.
    git(peer, "push", "-qf", "origin", f"{start}:main")
    git(one, "fetch", "-q", "origin")
    git(one, "remote", "set-url", "origin", str(base / "nowhere.git"))
    out_off = run(one, ENV, "close", "P1")[1]
    git(one, "remote", "set-url", "origin", str(origin))
    git(one, "push", "-q", "origin", "feat/x")
    write(one, "y.txt", "y\n")
    git(one, "switch", "-q", "feat/y")
    commit(one, "feat: y")
    _ok(one, "pr", "branch", "P1", "--name", "feat/y", "--base", "feat/x")
    git(one, "switch", "-q", "main")
    out_st = run(one, ENV, "close", "P1")[1]
    _ok(one, "pr", "record", "P1", "--waive", "--note", "unmerged: feat/y. keep it")
    out_1of2 = run(one, ENV, "close", "P1")[1]
    _ok(one, *_stop_command(out_1of2))
    out_both = run(one, ENV, "close", "P1")[1]
    _ok(one, "pr", "record", "P1", "--waive", "--note", "no PR")
    git(one, "branch", "-qf", "feat/x", start)  # an older copy, then none
    git(one, "update-ref", "-d", "refs/remotes/origin/feat/x")
    outs = [run(one, ENV, "close", "P1")[1]]
    git(one, "branch", "-qD", "feat/x")
    git(one, "update-ref", "-d", "refs/remotes/origin/feat/x")
    git(one, "config", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main")  # a single-branch clone's
    outs.append(run(one, ENV, "close", "P1", "--dry-run")[1])
    for url in (base / "nowhere.git", origin):
        git(one, "remote", "set-url", "origin", str(url))
        outs.append(run(one, ENV, "close", "P1")[1])
    unread = "could not be read from origin ("
    check("waived-unmerged (origin's copy): with an older copy here, or none, its 3 commits stop; a dry run and an origin that "
          "cannot be reached say it could not be read",
          all(f"host:feat/x {said}" in stop_line(o) for o, said in zip(outs, (
              "has 3 commits", f"{unread}a dry run fetches nothing", f"{unread}git fetch origin failed: ", "has 3 commits"))),
          "\n--\n".join(outs))
    git(peer, "push", "-q", "origin", ":feat/x")  # deleted on GitHub: this checkout's origin/feat/x is stale
    git(one, "branch", "-qf", "feat/y", start)
    stale = subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/remotes/origin/feat/x"], cwd=one, capture_output=True).returncode
    out_gone = _to_end(one)
    check("waived-unmerged (edges): a failed fetch is named in the stop; a stacked branch counts its own commit over its "
          "base; a branch deleted here and on origin, its stale origin copy left, and one with no commit of its own are no stop; a note leaving one of "
          "two unmerged stops for the other, and that stop's command keeps both",
          "as last fetched; git fetch origin failed" in stop_line(out_off) and _step(out_off, "land") == "stop"
          and "host:feat/x has 3 commits origin/main lacks" in stop_line(out_st)
          and "host:feat/y has 1 commit origin/feat/x lacks" in stop_line(out_st) and "unmerged: feat/x, feat/y. <" in out_st
          and "host:feat/x has" in stop_line(out_1of2) and "host:feat/y has" not in stop_line(out_1of2)
          and all(f"host:feat/{b} has" in _step(out_both, "land") for b in "xy") and _step(out_both, "land").startswith("skipped")
          and stale == 0 and "close=done" in out_gone.splitlines(), "\n--\n".join((out_off, out_st, out_1of2, out_both, out_gone)))

    forms = {"unmerged: feat/x": ["feat/x"], "unmerged: feat/x, app:feat/y.1. 그대로 둬, feat/z": ["feat/x", "app:feat/y.1"],
             "unmerged: feat/x\nas they said": ["feat/x"], "": [], "no PR": [], "feat/x": [], "feat/x stays unmerged": [],
             "still unmerged: feat/x": [], "merge it. unmerged: feat/x": []}
    got = _py(f"from wf_close_owed import _left_unmerged as n\nfor t, want in {forms!r}.items(): assert n(t) == want, (t, n(t))\n"
              "assert 'feat/x' not in n('unmerged: feat/x until the release, then merged') + n('unmerged: feat/x-2, old/feat/x')\n", one)
    check("waived-unmerged (the note): only the list that opens it after `unmerged:` counts, each branch whole, up to a period "
          "or a line's end", got.returncode == 0, got.stderr)

    # (e) A repo whose checkout is gone never reads merged, and the stop's own command still goes on.
    host3, app3, _ = _make_multi(base / "waived-gone")
    _ok(host3, "phase", "new", "--phase", "P1", "--name", "Gone", "--objective", "toy")
    _ok(host3, "pr", "branch", "P1", "--repo", "app", "--name", "feat/app")
    write(app3, "a.txt", "a\n")
    commit(app3, "feat: a")
    _prep_review(host3, git(app3, "rev-parse", "HEAD"))
    _ok(host3, "pr", "record", "P1", "--waive", "--note", "no PR")
    _ok(host3, "review", "P1", "--verdict", "pass")
    app3.rename(base / "moved-app")
    out_un = run(host3, ENV, "close", "P1")[1]
    rc_un = sik(host3, *_stop_command(out_un))[0] if _step(out_un, "land") == "stop" else 1
    out_un2 = run(host3, ENV, "close", "P1")[1]
    check("waived-unmerged (unreadable repo): the stop says app:feat/app could not be read, never that it is merged; its "
          "command takes the close past land",
          "app:feat/app could not be read" in stop_line(out_un) and rc_un == 0 and _step(out_un2, "land").startswith("skipped"),
          out_un + "\n--\n" + out_un2)

    # (f) The set torn down by hand before the close: two repos' branches of one name, recorded only in the set.
    host4, _app4, _ = _make_multi(base / "waived-torn", with_origin=True)
    wt4 = _start_wt(host4, "Torn", "--repo", "app=feat/p1")
    write(wt4 / "app", "a.txt", "a\n")
    commit(wt4 / "app", "feat: a")
    _prep_review(wt4, git(wt4 / "app", "rev-parse", "HEAD"))
    _ok(wt4, "pr", "record", "P1", "--waive", "--note", "unmerged: feat/p1. which one?")
    _ok(wt4, "review", "P1", "--verdict", "pass")
    write(wt4, "h.txt", "h\n")
    git(wt4, "add", "h.txt")
    git(wt4, "commit", "-qm", "feat: one of the host's own")
    _commit_if_dirty(wt4 / ".sikstack", "chore: pass")
    phase_branch = git(wt4 / ".sikstack", "branch", "--show-current")
    _commit_if_dirty(host4 / ".sikstack", "chore: state")
    git(host4 / ".sikstack", "merge", "-q", "--no-edit", "-X", "theirs", phase_branch)
    _ok(host4, "worktree", "teardown", "P1")
    out_torn = _to_end(host4)
    _ok(host4, *_stop_command(out_torn))
    out_left = _to_end(host4)
    git(host4 / "app", "push", "-q", "origin", "feat/p1:main")
    out_one = _to_end(host4)
    _ok(host4, "pr", "record", "P1", "--waive", "--note", "no PR")
    git(host4, "merge", "-q", "--ff-only", "feat/p1")
    out_since = _to_end(host4)
    check("waived-unmerged (torn down first): the branches only the removed set recorded still stop, a bare feat/p1 being no word "
          "on either repo's; the stop's command, app's merge after it, and the host's with no word left each end in close=done",
          not wt4.exists() and all(t in stop_line(out_torn) for t in ("app:feat/p1 has 1 commit origin/main lacks", "host:feat/p1 has 1 commit"))
          and all(f"unmerged: {t}, " in stop_line(out_torn) or f", {t}. <" in stop_line(out_torn) for t in ("app:feat/p1", "host:feat/p1"))
          and [[f"{r}:feat/p1 has" in _step(o, "land") for r in ("app", "host")] for o in (out_left, out_one, out_since)]
          == [[True, True], [False, True], [False, False]]
          and all("close=done" in o.splitlines() for o in (out_left, out_one, out_since)),
          "\n--\n".join((out_torn, out_left, out_one, out_since)))


GATE = "## Gate sections (written at merge)"
GATE_FORMS = (  # (what, result.md's end, owed)
    ("text", f"{GATE}\n\n- [ ] a check\n", True),
    ("text under headings of its own", f"{GATE}\n\n### qa.md\nNone.\n\n### operations.md\n- a line\n", True),
    ("the doc's own heading under it", f"{GATE}\n\n## Regression Checklist\n- [ ] a check\n", True),
    ("a fenced block", f"{GATE}\n```\n## Operator Runtime\n- a line\n```\n", True),
    ("a level-3 title", "### Gate sections (written at merge)\n- a line\n", True),
    ("None for one doc", f"{GATE}\n\nNone for operations.md. For qa.md:\n\n- [ ] a check\n", True),
    ("None, then a paragraph", f"{GATE}\n\nNone.\n\n- [ ] a check\n", True),
    ("None, then an item", f"{GATE}\n\n- None: no path changed\n- [ ] a check\n", True),
    ("None and a reason", f"{GATE}\n\nNone: the gate is waived.\n", True),
    ("text in a heading", f"{GATE}\n\n### Operator Runtime: the port is 8080\n", True),
    ("a one-line span above", f"```sikstack check```\n\n{GATE}\n\n- [ ] a check\n", True),
    ("list items' fences around it", f"- ```sh\n  x\n  ```\n\n{GATE}\n- a line\n\n## F\n- ```sh\n  x\n  ```\n", True),
    ("an open fence above", f"```sh\nx\n\n{GATE}\n- a line\n", True),
    ("an open fence above, one in it", f"```sh\nx\n\n{GATE}\n```sh\nx\n```\n", True),
    ("another doc's heading under it", f"{GATE}\n\n## Regression Checklist\nNone.\n\n## Decisions\n- a line\n", True),
    ("no section", "## Findings\n- text\n", False),
    ("an empty one, last", f"## Findings\n- text\n\n{GATE}\n", False),
    ("None, bare", f"{GATE}\n\nNone\n\n---\n\n## Findings\n- text\n", False),
    ("None under each heading", f"{GATE}\n### qa.md\n- None.\n### operations.md\n**None**\n\n## Findings\n- text\n", False),
    ("a title quoted in a fence", f"```\n{GATE}\n- a line\n```\n", False),
)


def case_gate_owed(base: Path) -> None:
    host = _make_single(base / "gate", "Gate")
    _commit_if_dirty(host / ".sikstack", "chore: P1")
    got = _py("import json, wf_close_owed\n"
              f"print(json.dumps([wf_close_owed._gate_owed(t) for _n, t, _o in {GATE_FORMS!r}]))", host)
    read = json.loads(got.stdout) if got.returncode == 0 else []
    wrong = [n for (n, _t, owed), one in zip(GATE_FORMS, read) if one is not owed]
    check(f"gate-owed (forms): each of {len(GATE_FORMS)} result.md endings reads as owed or not", len(read) == len(GATE_FORMS)
          and not wrong, f"{wrong} {got.stderr}")

    # A worktree phase in local mode: the stop comes after the teardown and before the one commit, on every run.
    _ok(host, "worktree", "start", "P1", "--host-branch", "feat/p1")
    wt = Path(_rjson(host / ".sikstack/works/phases/active/P1/phase.json")["execution"]["host_worktree"])
    pdir = _prep_review(wt)
    rel = "works/phases/active/P1/slices/P1.REVIEW/result.md"
    text = "- status: done\n\n"
    (pdir / "slices/P1.REVIEW/result.md").write_text(f"{text}{GATE}\n\n### qa.md\n- [ ] the check\n", encoding="utf-8")
    _ok(wt, "pr", "record", "P1", "--waive", "--note", "no PR")
    _ok(wt, "review", "P1", "--verdict", "pass")
    out_wt = run(wt, ENV, "close", "P1")[1]
    out_dry = run(host, ENV, "close", "P1", "--dry-run")[1]
    out1 = run(host, ENV, "close", "P1")[1]
    out2 = run(host, ENV, "close", "P1")[1]
    out_dry2 = run(host, ENV, "close", "P1", "--dry-run")[1]
    check("gate-owed (local mode): after the merge and the teardown the close stops at check, naming the result.md and "
          "docs/current, on each run (a dry run says it would), never close=done",
          _step(out_wt, "merge") == "stop" and _step(out_dry, "merge").startswith("due")
          and _step(out1, "teardown").startswith("done") and not wt.exists()
          and all(_step(o, "check") == "stop" and _step(o, "commit") == "due" and f".sikstack/{rel}" in stop_line(o)
                  and ".sikstack/docs/current/" in stop_line(o) for o in (out1, out2))
          and "would stop: " in _step(out_dry2, "check"), "\n--\n".join((out_wt, out_dry, out1, out2, out_dry2)))
    with (host / ".sikstack/docs/current/qa.md").open("a", encoding="utf-8") as f:
        f.write("- [ ] the check\n")
    (host / ".sikstack" / rel).write_text(text, encoding="utf-8")
    out3 = run(host, ENV, "close", "P1")[1]
    dirty = git(host / ".sikstack", "status", "--porcelain")
    out4 = _to_end(host)
    check("gate-owed (local mode): the text moved into the docs and the section out of result.md, the close stops for its one "
          "commit, which holds both, then reads close=done",
          _step(out3, "check").startswith("done") and stop_line(out3).startswith("stop=commit")
          and "docs/current/qa.md" in dirty and rel in dirty and "close=done" in out4.splitlines(),
          "\n--\n".join((out3, dirty, out4)))


CASES = (
    ("unrecorded-pr", case_unrecorded_pr),
    ("merge-first-solo", case_merge_first_solo),
    ("waived-unmerged", case_waived_unmerged),
    ("gate-owed", case_gate_owed),
)

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
