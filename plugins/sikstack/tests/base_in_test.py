#!/usr/bin/env python3
"""`sikstack pr base-in`: a phase branch takes its base in, and a release-version clash settles itself. Each case is a
scratch repo with a local bare origin (nothing leaves this machine): a release folder (a JSON version file beside a
CHANGELOG.md of `## <semver>` entries) bumped on the branch while the base publishes too.

- base and branch both at X: the branch becomes the next minor above X, its entry above the base's, every other file
  as git merged it (a version mention outside the two release files is the author's), the merge is committed, rc 0
  (and pr check names the clash as info first);
- the base above the branch: the same, above the base;
- the branch already above the base: a plain merge, the version unchanged (the entries in version order);
- a real conflict elsewhere beside a settling release: in a persistent checkout, the release pair is settled and staged
  and only the non-release conflict stays unmerged (result=conflicts, rc 1; resolving and committing keeps the settled
  version); in a temporary worktree or leave_conflicts=False, the numbering prints and the merge aborts clean; a
  conflict inside the changelog's older entries (alone or beside another conflict) aborts clean, the file listed;
- uncommitted tracked changes: refused before anything;
- two release folders, only one touched by the branch: only that one moves; both touched (and the second one
  conflicting): nothing settled -- the merge aborted clean, the folders named, a re-run not refused; the second
  folder's own conflict with only the first settling: first settled and staged, only the second folder's changelog left
  in conflict (result=conflicts, merge --abort restores every byte);
- nothing new on the base: up to date, nothing committed;
- a release file that is not UTF-8 with LF endings (latin-1, CRLF): never settled, the merge aborted clean, its bytes
  unchanged, rc 1; pr check over non-UTF-8 changelogs and JSON prints its lines and no release_clash= line;
- mentions the branch added in Korean-named, spaced, latin-1 and CRLF files, a lock file whose dependency sits at the
  package's version, a line equal to one the branch added: every byte as git merged it;
- npm's package.json beside package-lock.json: one candidate, the lock file never written; two JSON files at the
  newest version: aborted with a line naming both and --release;
- an exception after the merge started: the merge aborted clean.
- the branch's changelog entry text (a dependency at the release's number): byte-for-byte, only its heading renamed;
- the rule (0.51.0): the branch's bump level from its merge-base applied to the base's version, every time -- a
  reserved 0.49.0 lands 0.45.0 over main 0.44.0, a patch 0.43.1 lands 0.44.1, a major beside the base's lands the next
  major, pr check's release_clash= line names the new number; a lowered version refused with why; a reservation with
  main unmoved renumbered in one commit.

Near the cap (0.55.0) is tests/base_in_cap_test.py's, the base moving after the pass tests/base_in_land_test.py's,
both on `run_cases`. Each check prints PASS or FAIL; the exit is 1
when any failed (its helpers: tests/base_in_check.py). Run by smoke.sh's Test 55, or alone:

    python3 plugins/sikstack/tests/base_in_test.py [<plugin folder>] [<case>...]
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # base_in_check leaves no tests/__pycache__ behind
from base_in_check import (  # noqa: E402
    add_entry, bump_bytes, CHANGELOG, check, clean, commit, ENG, entry_of, ENV, git, headings,
    lockfile, lockfile_dep, make, merged_from_base, PLUGIN_JSON, push_base, rbytes, read,
    set_version, share, sik, tree_bytes, version, wbytes, write,
)
from base_in_check import run_cases as shared_run_cases  # noqa: E402


def case_same_version(base):
    repo, other = make(base)
    set_version(repo, PLUGIN_JSON, "0.2.0")
    add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature, since 0.2.0.")
    write(repo, "rel/notes.txt", "pins\nbranch pins 0.2.0\n")
    write(repo, "app.txt", "line1\nline2 branch\nline3\n")
    commit(repo, "feat: branch")
    set_version(other, PLUGIN_JSON, "0.2.0")
    add_entry(other, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
    write(other, "base.txt", "from the base\n")
    push_base(other, "feat: base")
    git(repo, "fetch", "-q", "origin")
    crc, cout = sik(repo, "pr", "check", "P1")
    check("pr check names a release clash with the base as info, never a fail",
          "release_clash=rel/.claude-plugin/plugin.json branch=0.2.0 base=0.2.0" in cout and "pr base-in P1" in cout
          and "pr_check=fail" not in cout, cout)
    head0 = git(repo, "rev-parse", "HEAD")
    rc, out = sik(repo, "pr", "base-in", "P1")
    cl = read(repo, CHANGELOG)
    check("both at 0.2.0: the branch becomes 0.3.0 (the next minor above the base), merge committed, rc 0",
          rc == 0 and version(repo) == "0.3.0" and merged_from_base(repo) and git(repo, "rev-parse", "HEAD^1") == head0
          and clean(repo) and "result=merged" in out and "version=0.2.0->0.3.0" in out, f"rc={rc} out={out}")
    check("both at 0.2.0: the branch's entry sits above the base's under 0.3.0 (its heading alone renamed: its text's "
          "\"since 0.2.0\" is the author's), every other line kept",
          headings(repo) == ["0.3.0 — 2026-12-10", "0.2.0 — 2026-12-09", "0.1.0 — 2026-12-01"]
          and entry_of(repo, "0.3.0 — 2026-12-10") == "## 0.3.0 — 2026-12-10\n\n- Branch feature, since 0.2.0.\n\n"
          and "- Base feature.\n" in entry_of(repo, "0.2.0 — 2026-12-09")
          and cl.startswith("# Changelog\n\nThe releases, newest first.\n\n## 0.3.0") and "- Older bullet.\n" in cl
          and "<<<<<<<" not in cl, cl)
    check("both at 0.2.0: only the two release files settle -- a mention the branch added elsewhere stays as written",
          read(repo, "rel/notes.txt") == "pins\nbranch pins 0.2.0\n" and "mentions=" not in out and read(repo, "app.txt") == "line1\nline2 branch\nline3\n"
          and read(repo, "base.txt") == "from the base\n"
          and json.loads(read(repo, PLUGIN_JSON))["keywords"] == ["a"], read(repo, "rel/notes.txt"))
    msg = git(repo, "log", "-1", "--format=%B")
    check("the merge commit keeps git's own message (no workspace words, no `# Conflicts:` comment lines)",
          msg.startswith("Merge ") and "P1" not in msg and "#" not in msg, msg)


def case_base_above(base):
    repo, other = make(base)
    set_version(repo, PLUGIN_JSON, "0.2.0")
    add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
    commit(repo, "feat: branch")
    set_version(other, PLUGIN_JSON, "0.3.0")
    add_entry(other, CHANGELOG, "0.2.0 — 2026-12-08", "Base one.")
    add_entry(other, CHANGELOG, "0.3.0 — 2026-12-09", "Base two.")
    push_base(other, "feat: base")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check("the base above the branch (0.3.0 over 0.2.0): the branch becomes 0.4.0, its entry on top",
          rc == 0 and version(repo) == "0.4.0" and merged_from_base(repo) and clean(repo)
          and headings(repo) == ["0.4.0 — 2026-12-10", "0.3.0 — 2026-12-09", "0.2.0 — 2026-12-08", "0.1.0 — 2026-12-01"],
          f"rc={rc} out={out} headings={headings(repo)}")


def case_branch_above(base):
    repo, other = make(base)
    set_version(repo, PLUGIN_JSON, "0.3.0")
    add_entry(repo, CHANGELOG, "0.3.0 — 2026-12-10", "Branch feature, 0.3.0.")
    write(repo, "rel/notes.txt", "pins 0.3.0\n")
    commit(repo, "feat: branch")
    set_version(other, PLUGIN_JSON, "0.2.0")
    add_entry(other, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
    push_base(other, "feat: base")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check("the branch already above the base (0.3.0 over 0.2.0): merged, the version unchanged, the entries in version order",
          rc == 0 and version(repo) == "0.3.0" and merged_from_base(repo) and clean(repo) and "version=0.3.0 (kept)" in out
          and headings(repo) == ["0.3.0 — 2026-12-10", "0.2.0 — 2026-12-09", "0.1.0 — 2026-12-01"]
          and read(repo, "rel/notes.txt") == "pins 0.3.0\n", f"rc={rc} out={out} headings={headings(repo)}")
    # The base moved only elsewhere: a plain merge, nothing about the release changes.
    repo2, other2 = make(base / "plain")
    set_version(repo2, PLUGIN_JSON, "0.2.0")
    add_entry(repo2, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
    commit(repo2, "feat: branch")
    before = read(repo2, CHANGELOG)
    write(other2, "app.txt", "line1\nline2\nline3 base\n")
    push_base(other2, "fix: base")
    rc, out = sik(repo2, "pr", "base-in", "P1")
    check("the base moved only elsewhere: a plain merge, the branch's version and changelog untouched",
          rc == 0 and version(repo2) == "0.2.0" and read(repo2, CHANGELOG) == before and merged_from_base(repo2)
          and read(repo2, "app.txt") == "line1\nline2\nline3 base\n" and clean(repo2), f"rc={rc} out={out}")


def case_real_conflict(base):
    repo, other = make(base)
    set_version(repo, PLUGIN_JSON, "0.2.0")
    add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
    write(repo, "app.txt", "line1\nline2 branch\nline3\n")
    commit(repo, "feat: branch")
    set_version(other, PLUGIN_JSON, "0.2.0")
    add_entry(other, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
    write(other, "app.txt", "line1\nline2 base\nline3\n")
    push_base(other, "feat: base")
    head0 = git(repo, "rev-parse", "HEAD")
    rc, out = sik(repo, "pr", "base-in", "P1")
    gd = Path(git(repo, "rev-parse", "--absolute-git-dir"))
    unmerged = git(repo, "diff", "--name-only", "--diff-filter=U").splitlines()
    staged = set(git(repo, "diff", "--cached", "--name-only").splitlines())
    check("a real conflict elsewhere beside a release clash in a persistent checkout: release pair settled and staged "
          "(0.3.0), only app.txt left unmerged, HEAD unmoved, result=conflicts, rc 1",
          rc == 1 and git(repo, "rev-parse", "HEAD") == head0 and (gd / "MERGE_HEAD").exists() and not clean(repo)
          and "release=rel version_file=rel/.claude-plugin/plugin.json base_version=0.2.0 version=0.2.0->0.3.0" in out
          and "conflict=app.txt" in out
          and "result=conflicts -- settled the release files; 1 other file(s) conflict (merge left in progress): "
              "resolve each, git add, then git commit --no-edit --cleanup=strip (or git merge --abort to drop it)" in out
          and unmerged == ["app.txt"] and {PLUGIN_JSON, CHANGELOG}.issubset(staged)
          and version(repo) == "0.3.0"
          and headings(repo) == ["0.3.0 — 2026-12-10", "0.2.0 — 2026-12-09", "0.1.0 — 2026-12-01"]
          and "<<<<<<<" not in read(repo, CHANGELOG), f"rc={rc} unmerged={unmerged} staged={staged} out={out}")
    # Resolving the non-release conflict and committing keeps the settled release version and clean merge message.
    write(repo, "app.txt", "line1\nline2 both\nline3\n")
    git(repo, "add", "app.txt")
    git(repo, "commit", "--no-edit", "--cleanup=strip", "-q")
    msg = git(repo, "log", "-1", "--format=%B")
    check("after resolving app.txt, git add, and git commit --no-edit --cleanup=strip: merge retains settled 0.3.0 and "
          "clean changelog and merge message",
          merged_from_base(repo) and git(repo, "rev-parse", "HEAD^1") == head0 and clean(repo)
          and version(repo) == "0.3.0" and read(repo, "app.txt") == "line1\nline2 both\nline3\n"
          and headings(repo) == ["0.3.0 — 2026-12-10", "0.2.0 — 2026-12-09", "0.1.0 — 2026-12-01"]
          and msg.startswith("Merge ") and "#" not in msg, f"msg={msg!r} headings={headings(repo)}")
    # A conflict inside the changelog's older entries is a real one too (even beside another file conflict): aborted clean.
    for sub, with_app in (("older", False), ("older-and-app", True)):
        repo2, other2 = make(base / sub)
        set_version(repo2, PLUGIN_JSON, "0.2.0")
        add_entry(repo2, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
        write(repo2, CHANGELOG, read(repo2, CHANGELOG).replace("- Older bullet.", "- Older bullet, as the branch says."))
        if with_app:
            write(repo2, "app.txt", "line1\nline2 branch\nline3\n")
        commit(repo2, "feat: branch")
        set_version(other2, PLUGIN_JSON, "0.2.0")
        add_entry(other2, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
        write(other2, CHANGELOG, read(other2, CHANGELOG).replace("- Older bullet.", "- Older bullet, as the base says."))
        if with_app:
            write(other2, "app.txt", "line1\nline2 base\nline3\n")
        push_base(other2, "feat: base")
        head0 = git(repo2, "rev-parse", "HEAD")
        rc, out = sik(repo2, "pr", "base-in", "P1")
        check(f"a conflict inside the changelog's older entries ({sub}): aborted, the tree clean, rc 1, the changelog listed",
              rc == 1 and git(repo2, "rev-parse", "HEAD") == head0 and clean(repo2) and "conflict=rel/CHANGELOG.md" in out
              and "result=aborted" in out and "older entries" in out and version(repo2) == "0.2.0", f"rc={rc} out={out}")


def case_conflict_checkouts(base):
    """Mixed release clash + real conflict across checkout modes: temporary worktree aborts clean while printing
    release numbering; existing non-temporary worktree settles the release pair in place; direct base_in default
    (leave_conflicts=False, as wf_land._settle calls it) prints numbering and aborts clean."""
    def setup_mixed(where):
        repo, other = make(where)
        set_version(repo, PLUGIN_JSON, "0.2.0")
        add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
        write(repo, "app.txt", "line1\nline2 branch\nline3\n")
        commit(repo, "feat: branch")
        set_version(other, PLUGIN_JSON, "0.2.0")
        add_entry(other, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
        write(other, "app.txt", "line1\nline2 base\nline3\n")
        push_base(other, "feat: base")
        return repo, other, git(repo, "rev-parse", "HEAD")

    # (1) Temporary worktree (feat/x checked out nowhere): prints numbering, aborts clean, removes worktree.
    repo, _other, head0 = setup_mixed(base / "tmp")
    git(repo, "switch", "-q", "main")
    wt_before = git(repo, "worktree", "list", "--porcelain")
    rc, out = sik(repo, "pr", "base-in", "P1")
    wt_after = git(repo, "worktree", "list", "--porcelain")
    tmp_line = next((ln for ln in out.splitlines() if ln.startswith("base_in_checkout=")
                     and ln.endswith("-- a temporary worktree, removed after")), "")
    tmp_path = tmp_line.split("=", 1)[1].split(" -- ", 1)[0] if tmp_line else ""
    check("temporary worktree on mixed conflict: prints release numbering (0.2.0->0.3.0), aborts clean, removes worktree",
          rc == 1 and bool(tmp_path) and not Path(tmp_path).exists() and wt_before == wt_after
          and git(repo, "rev-parse", "feat/x") == head0 and clean(repo)
          and "release=rel version_file=rel/.claude-plugin/plugin.json base_version=0.2.0 version=0.2.0->0.3.0" in out
          and "conflict=app.txt" in out and "result=aborted" in out
          and f"base_in_checkout={tmp_path} was removed: to resolve it by hand" in out, f"rc={rc} out={out}")

    # (2) Existing non-temporary worktree holding feat/x: settles release pair in place there (result=conflicts).
    repo2, _other2, head0 = setup_mixed(base / "existing")
    git(repo2, "switch", "-q", "main")
    wt = base / "existing-wt"
    git(repo2, "worktree", "add", "-q", str(wt), "feat/x")
    rc, out = sik(repo2, "pr", "base-in", "P1")
    gd = Path(git(wt, "rev-parse", "--absolute-git-dir"))
    unmerged = git(wt, "diff", "--name-only", "--diff-filter=U").splitlines()
    check("existing non-temporary worktree on mixed conflict: settles release pair in place (0.3.0), leaves app.txt "
          "unmerged, result=conflicts, rc 1",
          rc == 1 and wt.is_dir() and "the worktree holding feat/x" in out and "was removed" not in out
          and "release=rel version_file=rel/.claude-plugin/plugin.json base_version=0.2.0 version=0.2.0->0.3.0" in out
          and "conflict=app.txt" in out and "result=conflicts -- settled the release files; 1 other file(s) conflict" in out
          and (gd / "MERGE_HEAD").exists() and unmerged == ["app.txt"] and version(wt) == "0.3.0"
          and headings(wt) == ["0.3.0 — 2026-12-10", "0.2.0 — 2026-12-09", "0.1.0 — 2026-12-01"], f"rc={rc} out={out}")
    git(wt, "merge", "--abort")
    check("git merge --abort in that worktree cleanly drops the in-progress merge",
          clean(wt) and git(wt, "rev-parse", "HEAD") == head0 and version(wt) == "0.2.0", git(wt, "status", "--porcelain"))

    # (3) Direct base_in default (leave_conflicts=False, as wf_land._settle calls it): prints numbering, aborts clean.
    repo3, _other3, head0 = setup_mixed(base / "default")
    git(repo3, "fetch", "-q", "origin")
    probe = ("import json, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import wf_pr_record\n"
             "code, info = wf_pr_record.base_in(Path(sys.argv[2]), None, 'host', 'feat/x', 'main', [], fetch=False)\n"
             "print('INFO=' + json.dumps({'code': code, 'result': info['result']}))\n")
    proc = subprocess.run([sys.executable, "-c", probe, str(ENG.parent), str(repo3)], cwd=str(repo3),
                          capture_output=True, text=True, env=ENV)
    out3 = (proc.stdout + proc.stderr).strip()
    check("base_in default (leave_conflicts=False, wf_land._settle contract): prints release numbering, aborts clean, "
          "returns (1, result='aborted')",
          proc.returncode == 0 and clean(repo3) and git(repo3, "rev-parse", "HEAD") == head0 and version(repo3) == "0.2.0"
          and "release=rel version_file=rel/.claude-plugin/plugin.json base_version=0.2.0 version=0.2.0->0.3.0" in out3
          and "conflict=app.txt" in out3 and "result=aborted" in out3
          and 'INFO={"code": 1, "result": "aborted"}' in out3, f"rc={proc.returncode} out={out3}")


def case_dirty(base):
    repo, other = make(base)
    set_version(repo, PLUGIN_JSON, "0.2.0")
    add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
    commit(repo, "feat: branch")
    set_version(other, PLUGIN_JSON, "0.2.0")
    add_entry(other, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
    push_base(other, "feat: base")
    write(repo, "app.txt", "line1\nline2 not yet committed\nline3\n")
    head0 = git(repo, "rev-parse", "HEAD")
    rc, out = sik(repo, "pr", "base-in", "P1")
    gd = Path(git(repo, "rev-parse", "--absolute-git-dir"))
    check("uncommitted tracked changes: refused before anything (no fetch, no merge; the change still there)",
          rc == 1 and "uncommitted tracked changes" in out and "app.txt" in out and git(repo, "rev-parse", "HEAD") == head0
          and read(repo, "app.txt") == "line1\nline2 not yet committed\nline3\n" and not (gd / "MERGE_HEAD").exists()
          and git(repo, "rev-parse", "origin/main") != git(other, "rev-parse", "HEAD"), f"rc={rc} out={out}")


def case_two_folders(base):
    repo, other = make(base, two=True)
    set_version(repo, PLUGIN_JSON, "0.2.0")
    add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
    commit(repo, "feat: branch")
    set_version(other, PLUGIN_JSON, "0.2.0")
    add_entry(other, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
    set_version(other, "rel2/package.json", "1.1.0")
    add_entry(other, "rel2/CHANGELOG.md", "1.1.0 — 2026-12-09", "Base two.")
    push_base(other, "feat: base")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check("two release folders, the branch touched one: only it moves (rel 0.3.0); the other keeps the base's 1.1.0",
          rc == 0 and version(repo) == "0.3.0" and version(repo, "rel2/package.json") == "1.1.0"
          and read(repo, "rel2/CHANGELOG.md") == read(other, "rel2/CHANGELOG.md") and clean(repo) and merged_from_base(repo)
          and "release=rel2" not in out, f"rc={rc} out={out}")


def case_up_to_date(base):
    repo, _other = make(base)
    set_version(repo, PLUGIN_JSON, "0.2.0")
    add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
    commit(repo, "feat: branch")
    head0 = git(repo, "rev-parse", "HEAD")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check("nothing new on the base: up to date, nothing committed, rc 0",
          rc == 0 and "result=up-to-date" in out and git(repo, "rev-parse", "HEAD") == head0 and clean(repo), f"rc={rc} out={out}")


def case_not_utf8_release(base):
    """A latin-1 changelog: no release is detected there, so the clash is a conflict pr base-in does not settle; named
    with --release, the same. pr check over it prints its lines."""
    repo, other = make(base)
    wbytes(repo, CHANGELOG, rbytes(repo, CHANGELOG).replace(b"- Older bullet.", b"- Caf\xe9 bullet."))
    share(repo, other, "chore: latin-1 changelog")
    bump_bytes(repo, other, b"\n")
    _crc, cout = sik(repo, "pr", "check", "P1")
    check("pr check over a latin-1 release changelog: no traceback, its pr_check= lines, no release_clash= line",
          "Traceback" not in cout and "pr_check=" in cout and "release_clash=" not in cout, cout)
    files = [PLUGIN_JSON, CHANGELOG, "rel/notes.txt", "app.txt"]
    before, head0 = tree_bytes(repo, files), git(repo, "rev-parse", "HEAD")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check("a latin-1 changelog, both at 0.2.0: never settled -- aborted clean, HEAD unmoved, its bytes unchanged, rc 1, "
          "the file listed with why", rc == 1 and "Traceback" not in out and clean(repo) and git(repo, "rev-parse", "HEAD") == head0
          and tree_bytes(repo, files) == before and "conflict=rel/CHANGELOG.md" in out and "result=aborted" in out
          and "not UTF-8" in out, f"rc={rc} out={out}")
    rc, out = sik(repo, "pr", "base-in", "P1", "--release", f"{PLUGIN_JSON}:{CHANGELOG}")
    check("the same named with --release: aborted clean, the changelog listed as not UTF-8, rc 1",
          rc == 1 and "Traceback" not in out and clean(repo) and git(repo, "rev-parse", "HEAD") == head0
          and tree_bytes(repo, files) == before and "conflict=rel/CHANGELOG.md" in out and "not UTF-8" in out, f"rc={rc} out={out}")


def case_pr_check_vendor(base):
    """pr check in a repo tracking non-UTF-8 text beside changelogs that are no release of its own (vendored code)."""
    repo, _other = make(base)
    wbytes(repo, "vendor/oldlib/CHANGELOG.md", b"# Changes\n\n## 1.0.0\n\n- Ren\xe9.\n")
    wbytes(repo, "vendor/oldlib/package.json", b'{"version": "1.0.0", "author": "Ren\xe9"}\n')
    wbytes(repo, "vendor/other/CHANGELOG.md", b"# Changes\n\n## 2.0.0\n\n- Fine.\n")
    wbytes(repo, "vendor/other/meta.json", b'{"version": "2.0.0", "by": "\xe9"}\n')
    commit(repo, "feat: vendored")
    rc, out = sik(repo, "pr", "check", "P1")
    verdicts = [ln for ln in out.splitlines() if ln in ("pr_check=ok", "pr_check=warn", "pr_check=fail")]
    check("pr check over vendored non-UTF-8 changelogs and JSON: no traceback, its pr_check= verdict printed",
          "Traceback" not in out and len(verdicts) == 1 and "release_clash=" not in out, f"rc={rc} out={out}")


def case_crlf_release(base):
    """CRLF release files: never settled -- aborted clean, every byte as it was."""
    repo, other = make(base)
    for rel in (PLUGIN_JSON, CHANGELOG):
        wbytes(repo, rel, rbytes(repo, rel).replace(b"\n", b"\r\n"))
    share(repo, other, "chore: crlf")
    bump_bytes(repo, other, b"\r\n")
    _crc, cout = sik(repo, "pr", "check", "P1")
    check("pr check over a CRLF release: no release_clash= line (pr base-in does not settle it), no traceback",
          "Traceback" not in cout and "pr_check=" in cout and "release_clash=" not in cout, cout)
    files = [PLUGIN_JSON, CHANGELOG, "rel/notes.txt", "app.txt"]
    before, head0 = tree_bytes(repo, files), git(repo, "rev-parse", "HEAD")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check("CRLF release files, both at 0.2.0: never settled -- aborted clean, HEAD unmoved, every byte unchanged, rc 1, "
          "the file listed with why", rc == 1 and clean(repo) and git(repo, "rev-parse", "HEAD") == head0
          and tree_bytes(repo, files) == before and "result=aborted" in out and "conflict=rel/" in out and "CRLF" in out,
          f"rc={rc} out={out}")


def case_odd_mentions(base):
    """Mentions the branch added in files git quotes or pads (Korean, a space), a latin-1 file and a CRLF file: never
    rewritten, every byte as the branch wrote it."""
    repo, other = make(base)
    wbytes(repo, "rel/crlf.txt", b"crlf\r\n")
    wbytes(repo, "rel/legacy.txt", b"caf\xe9\n")
    share(repo, other, "chore: more files")
    set_version(repo, PLUGIN_JSON, "0.2.0")
    add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
    write(repo, "rel/안내.md", "안내 since 0.2.0\n")
    write(repo, "rel/two words.md", "spaced since 0.2.0\n")
    wbytes(repo, "rel/crlf.txt", b"crlf\r\nsince 0.2.0\r\n")
    wbytes(repo, "rel/legacy.txt", b"caf\xe9\ncaf\xe9 since 0.2.0\n")
    commit(repo, "feat: branch")
    rels = ("rel/안내.md", "rel/two words.md", "rel/crlf.txt", "rel/legacy.txt")
    before = tree_bytes(repo, rels)
    set_version(other, PLUGIN_JSON, "0.2.0")
    add_entry(other, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
    push_base(other, "feat: base")
    rc, out = sik(repo, "pr", "base-in", "P1")
    got = tree_bytes(repo, rels)
    check("mentions in a Korean-named, a spaced, a CRLF and a latin-1 file: never rewritten, every byte as the branch "
          "wrote it; the release still settles to 0.3.0", rc == 0 and version(repo) == "0.3.0" and clean(repo)
          and "mentions=" not in out and got == before, f"rc={rc} out={out} got={got}")


def case_lock_and_equal_line(base):
    """Finding 18: a lock file whose dependency is locked at the package's version, and a file holding (from the
    merge-base) a line equal to one the branch adds: both byte-unchanged by the settle."""
    repo, other = make(base)
    write(repo, "web/package.json", json.dumps({"name": "web", "version": "1.0.0", "dependencies": {"foo": "^1.1.0"}},
                                               indent=2) + "\n")
    write(repo, "web/package-lock.json", lockfile_dep("1.0.0"))
    write(repo, "web/CHANGELOG.md", "# Changelog\n\n## 1.0.0\n\n- One.\n")
    write(repo, "web/docs.md", "foo works since 1.1.0\n")
    share(repo, other, "chore: web")
    for side, who in ((repo, "Branch"), (other, "Base")):
        set_version(side, "web/package.json", "1.1.0")
        write(side, "web/package-lock.json", lockfile_dep("1.1.0"))
        add_entry(side, "web/CHANGELOG.md", "1.1.0", f"{who} web.")
    # S9: the branch's entry names its dependency at the release's own number; only its heading is renamed.
    write(repo, "web/CHANGELOG.md", read(repo, "web/CHANGELOG.md").replace("- Branch web.\n",
                                                                         "- Upgrades foo to 1.1.0 (foo@1.1.0).\n- Branch web.\n", 1))
    write(repo, "web/docs.md", "foo works since 1.1.0\nweb itself since 1.1.0\nfoo works since 1.1.0\n")
    commit(repo, "feat: branch web")
    push_base(other, "feat: base web")
    rels = ("web/package-lock.json", "web/docs.md")
    before = tree_bytes(repo, rels)
    rc, out = sik(repo, "pr", "base-in", "P1")
    lk = json.loads(read(repo, "web/package-lock.json"))
    check("a lock file with a dependency at the package's version, and a line equal to one the branch added: both files "
          "byte-unchanged by the settle (foo stays 1.1.0); package.json settles to 1.2.0",
          rc == 0 and version(repo, "web/package.json") == "1.2.0" and tree_bytes(repo, rels) == before
          and lk["packages"]["node_modules/foo"]["version"] == "1.1.0" and clean(repo) and merged_from_base(repo),
          f"rc={rc} out={out} lock={lk.get('packages')} docs={read(repo, 'web/docs.md')!r}")
    check("the branch's changelog entry naming a dependency at the release's number (foo@1.1.0): only its heading is "
          "renamed (## 1.1.0 -> ## 1.2.0), its text byte-for-byte as written",
          rc == 0 and entry_of(repo, "1.2.0", "web/CHANGELOG.md")
          == "## 1.2.0\n\n- Upgrades foo to 1.1.0 (foo@1.1.0).\n- Branch web.\n\n"
          and headings(repo, "web/CHANGELOG.md") == ["1.2.0", "1.1.0", "1.0.0"], read(repo, "web/CHANGELOG.md"))


def case_two_settle(base):
    """Finding 14 case 7: two release folders that both need settling -- nothing is settled, the merge aborts clean
    naming both, and a re-run is not refused for changes the engine made; the same when the second one conflicts."""
    for name, conflict in (("plain", False), ("second-conflicts", True)):
        repo, other = make(base / name, two=True)
        set_version(repo, PLUGIN_JSON, "0.2.0")
        add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
        write(repo, "rel/notes.txt", "pins\nsince 0.2.0\n")
        set_version(repo, "rel2/package.json", "1.1.0")
        add_entry(repo, "rel2/CHANGELOG.md", "1.1.0 — 2026-12-10", "Branch two.")
        if conflict:
            write(repo, "rel2/CHANGELOG.md", read(repo, "rel2/CHANGELOG.md").replace("- One.", "- One, as the branch says."))
        commit(repo, "feat: branch")
        set_version(other, PLUGIN_JSON, "0.2.0")
        add_entry(other, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
        set_version(other, "rel2/package.json", "1.1.0")
        add_entry(other, "rel2/CHANGELOG.md", "1.1.0 — 2026-12-09", "Base two.")
        if conflict:
            write(other, "rel2/CHANGELOG.md", read(other, "rel2/CHANGELOG.md").replace("- One.", "- One, as the base says."))
        push_base(other, "feat: base")
        git(repo, "fetch", "-q", "origin")
        files = [PLUGIN_JSON, CHANGELOG, "rel/notes.txt", "rel2/package.json", "rel2/CHANGELOG.md", "app.txt"]
        before, head0 = tree_bytes(repo, files), git(repo, "rev-parse", "HEAD")
        rc, out = sik(repo, "pr", "base-in", "P1")
        rc2, out2 = sik(repo, "pr", "base-in", "P1")
        check(f"two release folders both to settle ({name}): aborted, the tree clean, HEAD unmoved, every byte unchanged, "
              "both folders named, rc 1; the re-run is not refused for uncommitted changes",
              rc == 1 and "result=aborted" in out and "(rel, rel2)" in out and "TREE NOT CLEAN" not in out
              and clean(repo) and git(repo, "rev-parse", "HEAD") == head0 and tree_bytes(repo, files) == before
              and rc2 == 1 and "result=aborted" in out2 and "uncommitted tracked changes" not in out2 and clean(repo),
              f"rc={rc} out={out} rc2={rc2} out2={out2} status={git(repo, 'status', '--porcelain')}")
    # Only rel settles; rel2's older entry conflicts (its version untouched by the branch): rel settles and stages,
    # leaving only rel2/CHANGELOG.md unmerged (result=conflicts), and git merge --abort restores every byte.
    repo, other = make(base / "second-only", two=True)
    set_version(repo, PLUGIN_JSON, "0.2.0")
    add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
    write(repo, "rel2/CHANGELOG.md", read(repo, "rel2/CHANGELOG.md").replace("- One.", "- One, as the branch says."))
    commit(repo, "feat: branch")
    set_version(other, PLUGIN_JSON, "0.2.0")
    add_entry(other, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
    write(other, "rel2/CHANGELOG.md", read(other, "rel2/CHANGELOG.md").replace("- One.", "- One, as the base says."))
    push_base(other, "feat: base")
    git(repo, "fetch", "-q", "origin")
    files = [PLUGIN_JSON, CHANGELOG, "rel2/CHANGELOG.md"]
    before, head0 = tree_bytes(repo, files), git(repo, "rev-parse", "HEAD")
    rc, out = sik(repo, "pr", "base-in", "P1")
    unmerged = git(repo, "diff", "--name-only", "--diff-filter=U").splitlines()
    check("one folder to settle, the other folder's changelog in conflict: first settled (0.3.0), only the second "
          "folder's changelog left unmerged (result=conflicts)",
          rc == 1 and "version=0.2.0->0.3.0" in out and "conflict=rel2/CHANGELOG.md" in out
          and "result=conflicts" in out and version(repo) == "0.3.0" and unmerged == ["rel2/CHANGELOG.md"]
          and git(repo, "rev-parse", "HEAD") == head0, f"rc={rc} unmerged={unmerged} out={out}")
    git(repo, "merge", "--abort")
    check("one folder to settle, second folder's changelog in conflict: git merge --abort restores every byte",
          clean(repo) and git(repo, "rev-parse", "HEAD") == head0 and tree_bytes(repo, files) == before,
          git(repo, "status", "--porcelain"))


def case_npm(base):
    """npm's layout: package.json beside package-lock.json (the same top-level version) and a CHANGELOG.md."""
    repo, other = make(base)
    write(repo, "web/package.json", json.dumps({"name": "web", "version": "1.0.0", "private": True}, indent=2) + "\n")
    write(repo, "web/package-lock.json", lockfile("1.0.0"))
    write(repo, "web/CHANGELOG.md", "# Changelog\n\n## 1.0.0\n\n- One.\n")
    share(repo, other, "chore: web")
    for side, who in ((repo, "Branch"), (other, "Base")):
        set_version(side, "web/package.json", "1.1.0")
        write(side, "web/package-lock.json", lockfile("1.1.0"))
        add_entry(side, "web/CHANGELOG.md", "1.1.0", f"{who} web.")
    commit(repo, "feat: branch web")
    push_base(other, "feat: base web")
    lock0 = rbytes(repo, "web/package-lock.json")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check("package.json beside package-lock.json: one candidate, settled to 1.2.0, the lock file never written",
          rc == 0 and version(repo, "web/package.json") == "1.2.0" and rbytes(repo, "web/package-lock.json") == lock0
          and clean(repo) and "version_file=web/package.json" in out
          and headings(repo, "web/CHANGELOG.md") == ["1.2.0", "1.1.0", "1.0.0"], f"rc={rc} out={out}")
    # Two JSON files at the changelog's newest version: no release there; the abort says why and names --release.
    repo2, other2 = make(base / "two")
    write(repo2, "lib/a.json", json.dumps({"version": "1.0.0"}) + "\n")
    write(repo2, "lib/b.json", json.dumps({"version": "1.0.0"}) + "\n")
    write(repo2, "lib/CHANGELOG.md", "# Changelog\n\n## 1.0.0\n\n- One.\n")
    share(repo2, other2, "chore: lib")
    for side, who in ((repo2, "Branch"), (other2, "Base")):
        set_version(side, "lib/a.json", "1.1.0")
        set_version(side, "lib/b.json", "1.1.0")
        add_entry(side, "lib/CHANGELOG.md", "1.1.0", f"{who} lib.")
    commit(repo2, "feat: branch lib")
    push_base(other2, "feat: base lib")
    head0 = git(repo2, "rev-parse", "HEAD")
    rc, out = sik(repo2, "pr", "base-in", "P1")
    check("an ambiguous folder (two JSON files at its newest version): aborted clean, the line names both and --release",
          rc == 1 and clean(repo2) and git(repo2, "rev-parse", "HEAD") == head0 and "conflict=lib/CHANGELOG.md" in out
          and "lib/a.json" in out and "lib/b.json" in out and "--release" in out, f"rc={rc} out={out}")


def case_exception_mid_merge(base):
    """Any exception after git merge started aborts it: the engine run with wf_release.resolve made to raise."""
    repo, other = make(base)
    set_version(repo, PLUGIN_JSON, "0.2.0")
    add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
    commit(repo, "feat: branch")
    set_version(other, PLUGIN_JSON, "0.2.0")
    add_entry(other, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
    push_base(other, "feat: base")
    head0 = git(repo, "rev-parse", "HEAD")
    boom = ("import runpy, sys; sys.path.insert(0, sys.argv[1]); import wf_release\n"
            "def boom(*a, **k): raise RuntimeError('boom')\n"
            "wf_release.resolve = boom; sys.argv = sys.argv[2:]\n"
            "runpy.run_path(sys.argv[0], run_name='__main__')\n")
    proc = subprocess.run([sys.executable, "-c", boom, str(ENG.parent), str(ENG), "pr", "base-in", "P1"], cwd=str(repo),
                          capture_output=True, text=True, env=ENV)
    out = (proc.stdout + proc.stderr).strip()
    check("an exception after the merge started: the merge aborted, the tree clean, HEAD unmoved, rc 1",
          proc.returncode == 1 and clean(repo) and git(repo, "rev-parse", "HEAD") == head0 and "result=aborted" in out
          and "boom" in out, f"rc={proc.returncode} out={out}")


def case_rule(base):
    """0.51.0: the number is the branch's bump level (from its merge-base) applied to the base's version, every time.
    From main 0.43.0: a reserved 0.49.0 against main 0.44.0 lands 0.45.0 (the gap closes), a patch 0.43.1 lands 0.44.1
    (never promoted), a major beside the base's major lands the next major; a lowered version is refused with why,
    nothing changed; a reservation with main unmoved is renumbered in one commit (then up to date). A pre-release or a
    two-entry branch, kept as before 0.51.0: land_test.py's hand case."""
    for name, mine, main_v, want in (("gap", "0.49.0", "0.44.0", "0.45.0"), ("patch", "0.43.1", "0.44.0", "0.44.1"),
                                     ("major", "1.0.0", "1.0.0", "2.0.0")):
        repo, other = make(base / name, start="0.43.0")
        set_version(repo, PLUGIN_JSON, mine)
        add_entry(repo, CHANGELOG, f"{mine} — 2026-12-11", f"Branch feature, since {mine}.")
        commit(repo, "feat: branch")
        set_version(other, PLUGIN_JSON, main_v)
        add_entry(other, CHANGELOG, f"{main_v} — 2026-12-10", "Landed first.")
        push_base(other, "Merge pull request #1 from o/feat/first")
        git(repo, "fetch", "-q", "origin")
        _crc, cout = sik(repo, "pr", "check", "P1")
        rc, out = sik(repo, "pr", "base-in", "P1")
        check(f"the rule ({name}): main 0.43.0 -> {main_v}, the branch at {mine} becomes {want} (version={mine}->{want}), "
              f"its entry's text byte-unchanged under the new heading; pr check names the renumber",
              rc == 0 and f"version={mine}->{want}" in out and version(repo) == want and merged_from_base(repo) and clean(repo)
              and entry_of(repo, f"{want} — 2026-12-11") == f"## {want} — 2026-12-11\n\n- Branch feature, since {mine}.\n\n"
              and headings(repo)[:2] == [f"{want} — 2026-12-11", f"{main_v} — 2026-12-10"]
              and f"release_clash={PLUGIN_JSON} branch={mine} base={main_v} new={want} status=info" in cout,
              f"rc={rc} out={out} headings={headings(repo)} check={cout}")
    repo, other = make(base / "lower", start="0.43.0")
    set_version(repo, PLUGIN_JSON, "0.42.0")
    add_entry(repo, CHANGELOG, "0.42.0 — 2026-12-11", "Branch feature.")
    commit(repo, "feat: branch")
    set_version(other, PLUGIN_JSON, "0.44.0")
    add_entry(other, CHANGELOG, "0.44.0 — 2026-12-10", "Landed first.")
    push_base(other, "feat: base")
    files = [PLUGIN_JSON, CHANGELOG, "app.txt"]
    before, head0 = tree_bytes(repo, files), git(repo, "rev-parse", "HEAD")
    rc, out = sik(repo, "pr", "base-in", "P1")
    check("the rule (lower): a branch at 0.42.0 is refused with why (no guess), nothing changed, rc 1",
          rc == 1 and "result=refused" in out and "not a major, minor or patch step" in out and "number it by hand" in out
          and clean(repo) and git(repo, "rev-parse", "HEAD") == head0 and tree_bytes(repo, files) == before, f"rc={rc} out={out}")
    repo, _other = make(base / "reserved", start="0.43.0")
    set_version(repo, PLUGIN_JSON, "0.49.0")
    add_entry(repo, CHANGELOG, "0.49.0 — 2026-12-11", "Reserved feature.")
    write(repo, "rel/notes.txt", "pins\nsince 0.49.0\n")
    commit(repo, "feat: branch")
    head0 = git(repo, "rev-parse", "HEAD")
    rc, out = sik(repo, "pr", "base-in", "P1")
    rc2, out2 = sik(repo, "pr", "base-in", "P1")
    check("the rule (reserved, main unmoved at 0.43.0): the branch's 0.49.0 is renumbered 0.44.0 in one commit of its two "
          "release files (chore(release): 0.44.0), a mention elsewhere untouched; a second base-in is up to date",
          rc == 0 and "result=renumbered" in out and "version=0.49.0->0.44.0" in out and version(repo) == "0.44.0"
          and git(repo, "rev-parse", "HEAD^") == head0 and git(repo, "log", "-1", "--format=%s") == "chore(release): 0.44.0"
          and sorted(git(repo, "show", "--name-only", "--format=", "HEAD").split()) == sorted([PLUGIN_JSON, CHANGELOG])
          and headings(repo)[0] == "0.44.0 — 2026-12-11" and read(repo, "rel/notes.txt") == "pins\nsince 0.49.0\n"
          and clean(repo) and rc2 == 0 and "result=up-to-date" in out2, f"rc={rc} out={out} / rc2={rc2} out2={out2}")


def case_stale_holder(base):
    """a8a48f6/C03 + a7ce968/C01: wf_tmp_checkout shares _live_worktree/_stale_worktree_prune with wf_merge:
    any non-live registered worktree (missing folder OR .git-less dir, unlocked OR locked) is unlocked & pruned by
    holder() (leaving any .git-less folder on disk untouched) so checkout() opens a clean temporary worktree."""
    import shutil
    host = base / "host"
    app = host / "app"
    host.mkdir()
    git(host, "init", "-q", "-b", "main")
    git(host, "commit", "--allow-empty", "-qm", "init host")
    app.mkdir()
    git(app, "init", "-q", "-b", "main")
    write(app, "a.txt", "v1\n")
    commit(app, "init app")
    assert sik(host, "init")[0] == 0
    wt_empty = host / "wt_empty"
    git(app, "worktree", "add", "-q", "-b", "feat/empty", str(wt_empty))
    (wt_empty / ".git").unlink()
    wt_locked_empty = host / "wt_locked_empty"
    git(app, "worktree", "add", "-q", "-b", "feat/locked-empty", str(wt_locked_empty))
    git(app, "worktree", "lock", str(wt_locked_empty))
    (wt_locked_empty / ".git").unlink()
    wt_locked = base / "wt_locked"
    git(app, "worktree", "add", "-q", "-b", "feat/locked", str(wt_locked))
    git(app, "worktree", "lock", str(wt_locked))
    shutil.rmtree(wt_locked)
    probe = (
        "import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path\n"
        "import wf_tmp_checkout, wf_merge\n"
        "assert wf_merge._live_worktree is wf_tmp_checkout._live_worktree\n"
        "assert wf_merge._stale_worktree_prune is wf_tmp_checkout._stale_worktree_prune\n"
        "p = Path(sys.argv[2])\n"
        "for br in ('feat/empty', 'feat/locked-empty', 'feat/locked'):\n"
        "    with wf_tmp_checkout.checkout(p, br) as w:\n"
        "        assert w.is_dir() and (w / '.git').exists() and wf_tmp_checkout.temporary(w)\n"
        "    assert not w.exists()\n"
    )
    proc = subprocess.run([sys.executable, "-c", probe, str(ENG.parent), str(app)], cwd=str(host),
                          capture_output=True, text=True, env=ENV)
    check("wf_tmp_checkout.holder/checkout: unlocks & prunes unlocked/locked .git-less and missing worktrees, single source",
          proc.returncode == 0 and wt_empty.is_dir() and wt_locked_empty.is_dir(),
          f"rc={proc.returncode} out={proc.stdout} err={proc.stderr}")


def run_cases(cases, prefix="base-in-test-") -> int:
    """Run `cases` (`(name, fn)`; the ones named after the plugin folder in argv, else all) by base_in_check's
    `run_cases`: each case in its own process and folder, under a private git config; exit 1 when any check failed.
    base_in_cap_test.py and base_in_land_test.py run their own."""
    return shared_run_cases(cases, prefix)


CASES = (("same", case_same_version), ("above", case_base_above), ("below", case_branch_above),
         ("conflict", case_real_conflict), ("conflict_wt", case_conflict_checkouts), ("dirty", case_dirty),
         ("two", case_two_folders), ("uptodate", case_up_to_date), ("latin1", case_not_utf8_release),
         ("vendor", case_pr_check_vendor), ("crlf", case_crlf_release), ("mentions", case_odd_mentions),
         ("npm", case_npm), ("exception", case_exception_mid_merge),
         ("lock", case_lock_and_equal_line), ("twosettle", case_two_settle), ("rule", case_rule),
         ("stale_holder", case_stale_holder))

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
