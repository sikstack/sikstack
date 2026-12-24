#!/usr/bin/env python3
"""Multi-repo close scope, unrecorded-PR guards, and pre-merge solo landing verification on scratch repos
and stub `gh`: unrecorded-pr, merge-first-solo.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh Test 109, or alone:

    python3 plugins/sikstack/tests/close_scope_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import json
import os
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


CASES = (
    ("unrecorded-pr", case_unrecorded_pr),
    ("merge-first-solo", case_merge_first_solo),
)

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
