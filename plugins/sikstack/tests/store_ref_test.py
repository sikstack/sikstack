#!/usr/bin/env python3
"""Shared-store ref isolation, removed-worktree R0/R1 and tip hints, ref-only pull/precheck hints,
and stacked `--base` re-recording on scratch repos and stub `gh`:
removed-wt-r0, ref-only-fetch, stack-rerecord.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh Test 109, or alone:

    python3 plugins/sikstack/tests/store_ref_test.py [<plugin folder>] [<case>...]"""
from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from base_in_check import check, commit, ENV, git, sik, write  # noqa: E402
from close_scope_test import (  # noqa: E402
    _commit_if_dirty, _gh_view, _make_multi, _ok, _prep_review, _py,
    _rjson, _start_wt, _wjson, _write_pass_record, _write_simple_gh,
)
from land_test import run, run_cases  # noqa: E402


def case_removed_wt_r0(base: Path) -> None:
    """C01 + C06 + 8c4f911/C01,C02 + 6f88eb2/C02: removing an in-set repo worktree keeps `repo_anchors.<repo>`,
    enforces R0/R1 and `pr_draft=due`, uses resolvable `tip_ref` (`origin/<branch>` / none), refuses store
    pseudo-refs, and rejects chained tracking expressions like `trk@{u}@{u}`."""
    host, app, _ = _make_multi(base / "rmwt-r0", with_origin=True)
    wt = _start_wt(host, "RmWT R0", "--repo", "app=feat/app")
    write(wt / "app", "feature.txt", "unreviewed product\n")
    commit(wt / "app", "feat: unreviewed")
    git(wt / "app", "push", "-qu", "origin", "feat/app")
    feat_sha = git(wt / "app", "rev-parse", "HEAD")
    git(app, "worktree", "remove", str(wt / "app"))
    wt_pdir = _prep_review(wt)
    _ok(host, "gate", "P1", "waive", "--note", "toy")
    _ok(host, "slice", "status", "P1.DECOMP", "done")

    rc_wt_rev, out_wt_rev = sik(wt, "review", "P1", "--verdict", "pass")
    rc_host_rev, out_host_rev = sik(host, "review", "P1", "--verdict", "pass")
    check("removed-wt-r0: both in-worktree and default-checkout review --verdict pass enforce R0 on a removed "
          "in-set repo worktree (never bypassing pass_record)",
          rc_wt_rev != 0 and "R0: no topics/review-record.json" in out_wt_rev
          and rc_host_rev != 0 and "R0: no topics/review-record.json" in out_host_rev,
          f"wt({rc_wt_rev}):\n{out_wt_rev}\n--\nhost({rc_host_rev}):\n{out_host_rev}")

    # Once review-record.json covers the branch tip: in-worktree pass freezes repo_anchors.app via shared store,
    # prints pr_draft=due, and close stops on unrecorded PR; store_only never hints or resolves HEAD.
    _write_pass_record(wt_pdir, feat_sha, repo="app")
    rc_pass, out_pass = sik(wt, "review", "P1", "--verdict", "pass")
    pj_after = _rjson(wt_pdir / "phase.json")
    anchor_after = (pj_after.get("repo_anchors") or {}).get("app") or {}
    rc_wt_close, out_wt_close = run(wt, ENV, "close", "P1")
    check("removed-wt-r0 (valid pass record): in-worktree pass freezes repo_anchors.app (review_pass/review_base), "
          "prints pr_draft=due, and close stops on unrecorded PR",
          rc_pass == 0 and anchor_after.get("review_pass") == feat_sha and bool(anchor_after.get("review_base"))
          and "advice: pr_draft=due" in out_pass
          and rc_wt_close == 0 and "step=reread state=stop" in out_wt_close.splitlines(),
          f"pass({rc_pass}):\n{out_pass}\nanchors={pj_after.get('repo_anchors')}\nclose:\n{out_wt_close}")

    write(app, "unrelated_main.txt", "other stream\n")
    commit(app, "feat: unrelated main")
    main_sha = git(app, "rev-parse", "HEAD")
    git(app, "reset", "--hard", "HEAD")  # writes ORIG_HEAD in store
    git(app, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    git(app, "tag", "v1", feat_sha)
    for r in ("refs/bisect/bad", "refs/worktree/other", "refs/rewritten/x"):
        git(app, "update-ref", r, "HEAD")
    gd = app / ".git"  # a7ce968/C02: per-worktree gitdir state files outside _STORE_HEAD_REFS
    for rel in ("MERGE_AUTOSTASH", "BISECT_EXPECTED_REV", "rebase-merge/onto", "sequencer/head"):
        (gd / rel).parent.mkdir(parents=True, exist_ok=True)
        (gd / rel).write_text(main_sha + "\n", encoding="utf-8")
    for br in ("rebase-merge/onto", "sequencer/head", "rebase-merge/onlywt", "config", "index", "description", "main-worktree/HEAD"):
        git(app, "branch", br, feat_sha)
    sc, sca = (lambda *a: sik(wt, "phase", "scope", "P1", *a)), (lambda *a: sik(wt, "phase", "scope", "P1", "--repo", "app", *a))
    rc_sc1, out_sc1 = sc()
    rc_hh, out_hh = sca("--head", "HEAD")
    bad_refs = [sca("--head", r)[0] for r in (
        "HEAD~1", "ORIG_HEAD", "head", "head~0", "main-worktree/HEAD", "refs/bisect/bad", "refs/worktree/other",
        "refs/rewritten/x", "bisect/bad", "worktree/other", "rewritten/x", "MERGE_AUTOSTASH", "BISECT_EXPECTED_REV",
        "rebase-merge/onto", "sequencer/head")] + [sca("--base", r)[0] for r in ("HEAD", "ORIG_HEAD", "rebase-merge/onto")]
    good_refs = [sca("--head", r, "--json") for r in (
        "feat/app", "refs/heads/rebase-merge/onto", "refs/heads/main-worktree/HEAD", feat_sha[:7],
        "heads/feat/app", "tags/v1", "remotes/origin/feat/app", "config", "index", "description",
        "feat/app@{upstream}", "feat/app@{u}", "feat/app@{push}")]
    rc_bo, _ = sca("--base", "origin")
    wt_st, wt_ot = base / "rmwt-st", base / "rmwt-ot"
    git(app, "worktree", "add", "-q", "-b", "st-br", str(wt_st), main_sha)
    git(app, "worktree", "add", "-q", "-b", "ot-br", str(wt_ot), main_sha)
    (ow := gd / "worktrees/rmwt-st/rebase-merge/onlywt").parent.mkdir(parents=True, exist_ok=True)
    ow.write_text(main_sha + "\n", encoding="utf-8")
    for br in ("worktrees/rmwt-ot/HEAD", "worktrees/cleanup", "trk", "trk_sub", "trk_ch"):
        git(app, "branch", br, feat_sha)
    for sym in ("refs/worktree/sym", "refs/bisect/sym", "refs/heads/evil_sym", "refs/heads/col", "refs/remotes/origin/trk"):
        git(app, "symbolic-ref", sym, "HEAD")
    git(app, "symbolic-ref", "refs/worktree/hop", "refs/heads/main")
    git(app, "symbolic-ref", "refs/heads/evil_wt", "refs/worktree/hop")
    git(app, "tag", "col", feat_sha)
    git(app, "tag", "trk_sub", feat_sha)
    git(app, "tag", "release", feat_sha)
    git(app, "branch", "release", main_sha)
    lw_p = _py(
        f"import hashlib, os, shutil, subprocess; from pathlib import Path; from wf_repo_base import _resolve_store_ref as r\n"
        f"a, s, f, m, wd = Path({str(app)!r}), Path({str(wt_st)!r}), {feat_sha!r}, {main_sha!r}, Path({str(base / 'old-git')!r})\n"
        f"g = lambda *k: subprocess.run(['git', *k], cwd=a, check=True, stdout=subprocess.DEVNULL)\n"
        f"for q in ('@@{{0}}', '@@{{1}}', '@@{{u}}', 'worktree/sym', 'bisect/sym', 'evil_sym', 'refs/heads/evil_sym', 'col@{{0}}'):\n"
        f"    assert r(q, a) == (None, True), (q, r(q, a))\n"
        f"g('config', 'branch.trk.remote', '.'); g('config', 'branch.trk.merge', 'HEAD'); g('config', 'push.default', 'upstream')\n"
        f"assert r('trk@{{u}}', a) == (None, True) and r('trk@{{push}}', a) == (None, True)\n"
        f"g('config', 'branch.trk.merge', 'refs/worktree/other'); assert r('trk@{{u}}', a) == (None, True)\n"
        f"g('config', 'branch.trk.remote', 'origin'); g('config', 'branch.trk.merge', 'refs/heads/trk'); g('config', 'push.default', 'current')\n"
        f"assert r('trk@{{push}}', a) == (None, True)\n"
        f"g('config', 'branch.trk_sub.remote', '.'); g('config', 'branch.trk_sub.merge', 'refs/heads/main')\n"
        f"g('config', 'branch.trk_ch.remote', '.'); g('config', 'branch.trk_ch.merge', 'trk_sub')\n"
        f"for q in ('trk_ch@{{u}}@{{u}}', 'trk_ch@{{u}}@{{push}}', 'trk_ch@{{u}}@{{upstream}}', 'trk_ch@{{u}}@{{U}}', 'trk_ch@{{push}}@{{u}}'):\n"
        f"    assert r(q, a) == (None, False), (q, r(q, a))\n"
        f"assert r('trk_sub@{{u}}', a) == (m, False) and r('trk_ch@{{u}}', a) == (f, False)\n"
        f"p = next(f[:k] for k in range(4, 9) if subprocess.run(['git', 'rev-parse', '-q', '--verify', f[:k]+'^{{commit}}'], cwd=a, capture_output=True, text=True).stdout.strip() == f)\n"
        f"b = next(c for i in range(2_000_000) for c in (f'col-{{i}}\\n'.encode(),) if hashlib.sha1(f'blob {{len(c)}}\\0'.encode() + c).hexdigest().startswith(p))\n"
        f"subprocess.run(['git', 'hash-object', '-w', '--stdin'], cwd=a, input=b, check=True, stdout=subprocess.DEVNULL)\n"
        f"assert r(p, a) == (f, False) and r('release', a) == (f, False)\n"
        f"assert r('worktrees/cleanup', a) == (f, False) and r('worktrees/nonexistent', a) == (None, False)\n"
        f"assert r('worktrees/rmwt-ot/HEAD', s) == (None, True) and r('refs/heads/worktrees/rmwt-ot/HEAD', s) == (f, False)\n"
        f"wd.mkdir(); wg = wd / 'git'; wg.write_text('#!/bin/sh\\ncase \"$1 $2\" in \"symbolic-ref --no-recurse\"|\"show-ref --exists\") exit 129;; esac\\nexec \"'+shutil.which('git')+'\" \"$@\"\\n')\n"
        f"wg.chmod(0o755); os.environ['PATH'] = f'{{wd}}:{{os.environ[\"PATH\"]}}'\n"
        f"for q in ('evil_sym', 'refs/heads/evil_sym', 'evil_wt', 'refs/heads/evil_wt'): assert r(q, a) == (None, True), q\n"
        f"assert r('rebase-merge/onto', s) == (None, True) and r('sequencer/head', s) == (None, True) and r('rebase-merge/onlywt', s) == (f, False)\n",
        wt)
    ok_files = {f["path"] for f in (json.loads(good_refs[0][1]).get("files", []) if good_refs[0][0] == 0 else [])}
    good_ok = all(rc == 0 and json.loads(o)["repos"][0]["head"] == feat_sha for rc, o in good_refs)
    check("removed-wt-r0 (store_only allowlist): refuses per-worktree/shadowed refs, rejects chained tracking refs, accepts shared refs & hex",
          rc_sc1 == 0 and "--repo app --head feat/app" in out_sc1 and "--repo app --head HEAD" not in out_sc1
          and rc_hh != 0 and "--head feat/app" in out_hh and all(r != 0 for r in bad_refs)
          and good_ok and rc_bo == 0 and lw_p.returncode == 0
          and "app/feature.txt" in ok_files and "app/unrelated_main.txt" not in ok_files,
          f"sc1:{out_sc1}\nhh:{out_hh}\nbad={bad_refs}\ngood={[(r, o[:60]) for r, o in good_refs]}\nbo={rc_bo} lw={lw_p.stderr}")

    # 8c4f911/C01 + a8a48f6/C01 + a7ce968/C02: origin/<b>, none when gone, qualified refs/heads/ for shadowed/pseudo names.
    git(app, "branch", "-D", "feat/app")
    rc_sr, out_sr = sc()
    rc_rf, out_rf = sca("--head", "origin/feat/app")
    rc_rh, out_rh = sca("--head", "HEAD")
    git(app, "update-ref", "-d", "refs/remotes/origin/feat/app")
    rc_sn, out_sn = sc()
    rc_nh, out_nh = sca("--head", "HEAD")
    git(app, "branch", "auto_merge", feat_sha)
    pjp = wt_pdir / "phase.json"

    def _tip_sc(br: str) -> tuple[int, str]:
        pj_after["execution"]["repos"]["app"]["branch"] = br
        _wjson(pjp, pj_after)
        return sc()

    rc_am, out_am = _tip_sc("auto_merge")
    rc_amf, _ = sca("--head", "refs/heads/auto_merge")
    rc_rm, out_rm = _tip_sc("rebase-merge/onto")
    rc_cf, out_cf = _tip_sc("config")
    rc_mw, out_mw = _tip_sc("main-worktree/HEAD")
    pj_after["execution"]["repos"]["app"]["branch"] = "feat/app"
    _wjson(pjp, pj_after)
    git(app, "branch", "feat/app", feat_sha)
    check("removed-wt-r0 (tip_ref): origin/<b>, none when gone, short config, refs/heads/ for shadowed/pseudo",
          rc_sr == 0 and "--repo app --head origin/feat/app" in out_sr and rc_rf == 0
          and rc_rh != 0 and "pass --head origin/feat/app" in out_rh
          and rc_sn == 0 and "to read to the tip" not in out_sn and rc_nh != 0 and "pass --head <commit>" in out_nh
          and rc_am == 0 and "--repo app --head refs/heads/auto_merge" in out_am and rc_amf == 0
          and rc_rm == 0 and "--repo app --head refs/heads/rebase-merge/onto" in out_rm
          and rc_cf == 0 and "--repo app --head config" in out_cf
          and rc_mw == 0 and "--repo app --head refs/heads/main-worktree/HEAD" in out_mw,
          f"sr:{out_sr}\nrf:{out_rf}\nrh:{out_rh}\nsn:{out_sn}\nnh:{out_nh}\nam:{out_am}\nrm:{out_rm}\ncf:{out_cf}\nmw:{out_mw}")

    _ok(wt, "pr", "record", "P1", "--waive", "--note", "unmerged: feat/app. local")
    assert run(wt, ENV, "close", "P1")[0] == 0
    git(host / ".sikstack", "checkout", "--", ".")
    rc_td, out_td = run(host, ENV, "close", "P1")
    rc_pt, out_pt = sik(host, "phase", "scope", "P1", "--json")
    pt_files = {f["path"] for f in (json.loads(out_pt).get("files", []) if rc_pt == 0 else [])}
    check("removed-wt-r0 (post-teardown frozen scope / C02): frozen review_pass/review_base preserves app/feature.txt "
          "and excludes unrelated main commits after teardown",
          rc_td == 0 and "step=teardown state=done" in out_td.splitlines()
          and rc_pt == 0 and "app/feature.txt" in pt_files and "app/unrelated_main.txt" not in pt_files,
          f"td:\n{out_td}\npt({rc_pt}):\n{out_pt}")


def case_ref_only_fetch(base: Path) -> None:
    """C02: when a PR branch is not checked out in any worktree, `_close_new_commits` and `wf_land.precheck`
    emit `git -C <path> fetch origin <branch>:<branch>` (never `merge --ff-only origin/<branch>`), and
    executing that emitted command updates only `refs/heads/<branch>` without moving `main`."""
    host, app, origin_app = _make_multi(base / "ref-fetch", with_origin=True)
    assert origin_app is not None
    main_before = git(app, "rev-parse", "HEAD")
    gh_state = base / "ref-fetch-gh.json"
    gh_env = _write_simple_gh(base / "ref-fetch-gh", gh_state)
    _ok(host, "pr", "team", "--repo", "app", "--record", "team", "--evidence", "test")
    _commit_if_dirty(host / ".sikstack", "chore: team")
    wt = _start_wt(host, "RefFetch", "--repo", "app=feat/app")

    write(wt / "app", "feat.txt", "v1\n")
    commit(wt / "app", "feat: v1")
    git(wt / "app", "push", "-qu", "origin", "feat/app")
    sha1 = git(wt / "app", "rev-parse", "HEAD")
    _ok(wt, "pr", "branch", "P1", "--repo", "app", "--name", "feat/app")
    _prep_review(wt, sha1)

    url = "https://github.com/acme/app/pull/1"
    gh_state.write_text(_gh_view(url, sha1), encoding="utf-8")
    assert run(wt, gh_env, "pr", "record", "P1", "--repo", "app", "--branch", "feat/app", "--url", url)[0] == 0
    _ok(wt, "review", "P1", "--verdict", "pass")
    git(app, "worktree", "remove", str(wt / "app"))

    peer = base / "ref-fetch-peer"
    git(base, "clone", "-q", "-b", "feat/app", str(origin_app), str(peer))
    write(peer, "feat.txt", "v2\n")
    commit(peer, "feat: v2")
    git(peer, "push", "-q", "origin", "feat/app")
    sha2 = git(peer, "rev-parse", "HEAD")

    gh_state.write_text(_gh_view(url, sha2, updated="2026-12-11T10:00:00Z"), encoding="utf-8")
    rc_c, out_c = run(wt, gh_env, "close", "P1")
    m = re.search(r"new commits on it: (git -C [^\n;]+ fetch origin feat/app:feat/app)", out_c)
    ran_ok = False
    if m:
        p = subprocess.run(shlex.split(m.group(1)), cwd=str(wt), env=ENV, capture_output=True, text=True)
        ran_ok = p.returncode == 0
    check("ref-only-fetch (close reread): emits `git -C <path> fetch origin feat/app:feat/app` (never merge --ff-only), "
          "and running it fast-forwards only refs/heads/feat/app while leaving main untouched",
          rc_c == 0 and m is not None and "merge --ff-only" not in out_c and ran_ok
          and git(app, "branch", "--show-current") == "main"
          and git(app, "rev-parse", "HEAD") == main_before
          and git(app, "rev-parse", "refs/heads/feat/app") == sha2,
          out_c)

    # Also check wf_land.precheck directly when local branch diverges from PR head and is not checked out.
    git(app, "update-ref", "refs/heads/feat/app", sha1)
    # Create a third commit on local feat/app not on sha2 so `not _is_ancestor(app, local, sha2)` triggers precheck.
    tmp_wt = base / "ref-fetch-div"
    git(app, "worktree", "add", "-q", str(tmp_wt), "feat/app")
    write(tmp_wt, "local_only.txt", "div\n")
    commit(tmp_wt, "feat: local diverged")
    git(app, "worktree", "remove", str(tmp_wt))
    probe = _py(f"import wf_land; wf_land.precheck({str(app)!r}, {url!r}, 'main')", wt, gh_env)
    probe_out = probe.stdout + probe.stderr
    check("ref-only-fetch (wf_land.precheck): emits `fetch origin feat/app:feat/app` (never `merge --ff-only`) when "
          "branch is not checked out in any worktree",
          probe.returncode != 0 and "fetch origin feat/app:feat/app" in probe_out and "merge --ff-only" not in probe_out,
          probe_out)

    # Prunable worktree (deleted on disk without `git worktree prune`): both close reread and wf_land.precheck
    # emit `git -C <app> worktree prune; git -C <app> fetch origin feat/app:feat/app` and both succeed in sh.
    git(app, "update-ref", "refs/heads/feat/app", sha1)
    git(app, "worktree", "add", "-q", str(wt / "app"), "feat/app")
    shutil.rmtree(wt / "app")
    rc_cp, out_cp = run(wt, gh_env, "close", "P1")
    mp1 = re.search(r"new commits on it: (.+?) \(a non-fast-forward stops\)", out_cp)
    run_p1 = subprocess.run(["/bin/sh", "-c", mp1.group(1)], cwd=str(wt), env=ENV, capture_output=True, text=True) if mp1 else None

    git(app, "update-ref", "refs/heads/feat/app", sha1)
    git(app, "worktree", "add", "-q", str(wt / "app"), "feat/app")
    shutil.rmtree(wt / "app")
    write(peer, "feat.txt", "v3\n")
    commit(peer, "feat: v3")
    git(peer, "push", "-q", "origin", "feat/app")
    sha3 = git(peer, "rev-parse", "HEAD")
    gh_state.write_text(_gh_view(url, sha3, updated="2026-12-11T11:00:00Z"), encoding="utf-8")
    probe2 = _py(f"import wf_land; wf_land.precheck({str(app)!r}, {url!r}, 'main')", wt, gh_env)
    mp2 = re.search(r"LandStop:.*or take the PR's \((.+?)\), then rerun", probe2.stdout + probe2.stderr)
    run_p2 = subprocess.run(["/bin/sh", "-c", mp2.group(1)], cwd=str(wt), env=ENV, capture_output=True, text=True) if mp2 else None
    check("ref-only-fetch (prunable worktree / C03): both close reread and wf_land.precheck prune and ref-only fetch, "
          "succeeding in /bin/sh without touching main",
          rc_cp == 0 and mp1 is not None and "worktree prune" in mp1.group(1) and "merge --ff-only" not in mp1.group(1)
          and run_p1 is not None and run_p1.returncode == 0
          and mp2 is not None and "worktree prune" in mp2.group(1) and "merge --ff-only" not in mp2.group(1)
          and run_p2 is not None and run_p2.returncode == 0
          and git(app, "rev-parse", "refs/heads/feat/app") == sha3 and git(app, "rev-parse", "HEAD") == main_before,
          f"cp:\n{out_cp}\np1={run_p1 and (run_p1.returncode, run_p1.stderr)}\n"
          f"p2_out={probe2.stdout + probe2.stderr}\np2={run_p2 and (run_p2.returncode, run_p2.stderr)}")

    # 8c4f911/C04 (locked missing worktree): unlocks before pruning and ref-only fetch succeeds in /bin/sh.
    git(app, "update-ref", "refs/heads/feat/app", sha1)
    git(app, "worktree", "add", "-q", str(wt / "app"), "feat/app")
    git(app, "worktree", "lock", str(wt / "app"))
    shutil.rmtree(wt / "app")
    rc_lk, out_lk = run(wt, gh_env, "close", "P1")
    mlk = re.search(r"new commits on it: (.+?) \(a non-fast-forward stops\)", out_lk)
    run_lk = subprocess.run(["/bin/sh", "-c", mlk.group(1)], cwd=str(wt), env=ENV, capture_output=True, text=True) if mlk else None
    check("ref-only-fetch (locked missing worktree / 8c4f911 C04): emits worktree unlock + prune + fetch and succeeds",
          rc_lk == 0 and mlk is not None and "worktree unlock" in mlk.group(1) and "worktree prune" in mlk.group(1)
          and run_lk is not None and run_lk.returncode == 0 and git(app, "rev-parse", "refs/heads/feat/app") == sha3,
          f"lk:\n{out_lk}\nrun={run_lk and (run_lk.returncode, run_lk.stderr)}")

    # 8c4f911/C03 (prunable worktree in pr check): pr_check_self falls back to live checkout path + checkout hint.
    h3, a3, _ = _make_multi(base / "pr-check-prunable")
    write(a3, "plugins/sikstack/.claude-plugin/plugin.json", '{"name": "sikstack", "version": "0.1.0"}\n')
    write(a3, "plugins/sikstack/scripts/wf_pr_check.py", "# v1\n")
    write(a3, "plugins/sikstack/scripts/workflow.py", "print('stub')\n")
    commit(a3, "chore: plugin files")
    w3 = _start_wt(h3, "PrCheckPrunable", "--repo", "app=feat/app")
    write(w3 / "app", "plugins/sikstack/scripts/wf_pr_check.py", "# v2\n")
    commit(w3 / "app", "fix: pr check rule")
    _ok(w3, "pr", "branch", "P1", "--repo", "app", "--name", "feat/app")
    shutil.rmtree(w3 / "app")
    _, out_pchk = sik(w3, "pr", "check", "P1", "--repo", "app")
    self_ln = next((ln for ln in out_pchk.splitlines() if "pr_check_self=" in ln), "")
    m_py = re.search(r"python3\s+(\S+)", self_ln)
    check("pr_check_self (prunable worktree / 8c4f911 C03): targets existing main checkout script with checkout hint",
          bool(m_py) and Path(m_py.group(1).strip("'\"")).exists() and "(check feat/app out there first)" in self_ln,
          out_pchk)


def case_stack_rerecord(base: Path) -> None:
    """C03: `pr branch <P> --repo <name> --name <branch> --base <default>` succeeds via shared store for an
    already-recorded stacked PR when its repo worktree was removed, while cutting a new branch still refuses."""
    host, app, _ = _make_multi(base / "stack-rerecord")
    wt = _start_wt(host, "Stack", "--repo", "app=feat/app-1")
    write(wt / "app", "one.txt", "1\n")
    commit(wt / "app", "feat: one")
    _ok(wt, "pr", "branch", "P1", "--repo", "app", "--name", "feat/app-1")
    _ok(wt, "pr", "branch", "P1", "--repo", "app", "--name", "feat/app-2", "--base", "feat/app-1")
    write(wt / "app", "two.txt", "2\n")
    commit(wt / "app", "feat: two")
    pj_path = wt / ".sikstack/works/phases/active/P1/phase.json"
    pj = _rjson(pj_path)
    pj["pr"]["branches"][0]["state"] = "merged"
    _wjson(pj_path, pj)
    git(app, "merge", "--no-ff", "-qm", "merge feat/app-1", "feat/app-1")
    git(app, "worktree", "remove", str(wt / "app"))

    rc_next, out_next = sik(wt, "next")
    rc_rr, out_rr = sik(wt, "pr", "branch", "P1", "--repo", "app", "--name", "feat/app-2", "--base", "main")
    rc_new, out_new = sik(wt, "pr", "branch", "P1", "--repo", "app", "--name", "feat/brand-new", "--base", "main")
    pj_after = _rjson(pj_path)
    rec_base = next((b.get("base") for b in pj_after["pr"]["branches"] if b.get("branch") == "feat/app-2"), None)
    check("stack-rerecord: emitted `pr branch --base main` re-records already-recorded stacked branch on removed "
          "worktree without switching main, while a brand-new branch still refuses",
          rc_next == 0 and "pr branch P1 --repo app --name feat/app-2 --base main" in out_next
          and rc_rr == 0 and rec_base == "main" and "no switch; nothing moved" in out_rr
          and rc_new != 0 and git(app, "branch", "--show-current") == "main",
          f"next:\n{out_next}\nrerecord({rc_rr}):\n{out_rr}\nnew({rc_new}):\n{out_new}")


CASES = (
    ("removed-wt-r0", case_removed_wt_r0),
    ("ref-only-fetch", case_ref_only_fetch),
    ("stack-rerecord", case_stack_rerecord),
)

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
