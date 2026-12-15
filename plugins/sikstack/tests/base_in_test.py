#!/usr/bin/env python3
"""`sikstack pr base-in`: a phase branch takes its base in, and a release-version clash settles itself. Each case is a
scratch repo with a local bare origin (nothing leaves this machine): a release folder (a JSON version file beside a
CHANGELOG.md of `## <semver>` entries) bumped on the branch while the base publishes too.

- base and branch both at X: the branch becomes the next minor above X, its entry above the base's, every other file
  as git merged it (a version mention outside the two release files is the author's), the merge is committed, rc 0
  (and pr check names the clash as info first);
- the base above the branch: the same, above the base;
- the branch already above the base: a plain merge, the version unchanged (the entries in version order);
- a real conflict elsewhere, and one inside the changelog's older entries: the merge aborted, the tree clean, rc 1, the
  files listed;
- uncommitted tracked changes: refused before anything;
- two release folders, only one touched by the branch: only that one moves; both touched (and the second one
  conflicting): nothing settled -- the merge aborted clean, the folders named, a re-run not refused; the second
  folder's own conflict with only the first settling: aborted clean;
- nothing new on the base: up to date, nothing committed;
- a release file that is not UTF-8 with LF endings (latin-1, CRLF): never settled, the merge aborted clean, its bytes
  unchanged, rc 1; pr check over non-UTF-8 changelogs and JSON prints its lines and no release_clash= line;
- mentions the branch added in Korean-named, spaced, latin-1 and CRLF files, a lock file whose dependency sits at the
  package's version, a line equal to one the branch added: every byte as git merged it;
- npm's package.json beside package-lock.json: one candidate, the lock file never written; two JSON files at the
  newest version: aborted with a line naming both and --release;
- an exception after the merge started: the merge aborted clean.
- the base moving after the pass, at a solo repo's `land` as close.md says: base-in first; a release clash and a plain
  move merged, pushed with the guard's allow (the same push denied before the pass) and re-recorded, the branch then
  merging clean into the base; no move up to date; a real conflict aborted clean;
- the branch's changelog entry text (a dependency at the release's number): byte-for-byte, only its heading renamed;
- the rule (0.51.0): the branch's bump level from its merge-base applied to the base's version, every time -- a
  reserved 0.49.0 lands 0.45.0 over main 0.44.0, a patch 0.43.1 lands 0.44.1, a major beside the base's lands the next
  major, pr check's release_clash= line names the new number; a lowered version refused with why; a reservation with
  main unmoved renumbered in one commit.

Near the cap (0.55.0) is tests/base_in_cap_test.py's, on `run_cases`. Each check prints PASS or FAIL; the exit is 1
when any failed (its helpers: tests/base_in_check.py). Run by smoke.sh's Test 55, or alone:

    python3 plugins/sikstack/tests/base_in_test.py [<plugin folder>] [<case>...]
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # base_in_check leaves no tests/__pycache__ behind
from base_in_check import (  # noqa: E402
    add_entry, bump_bytes, CHANGELOG, check, clean, commit, ENG, entry_of, ENV, FAILS, git, guard, headings,
    lockfile, lockfile_dep, make, merged_from_base, merges_clean, PLUGIN, PLUGIN_JSON, push_base, rbytes, read,
    set_version, share, sik, tree_bytes, version, wbytes, write,
)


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
    check("a real conflict elsewhere: the merge aborted, the tree clean, HEAD unmoved, rc 1, the file listed",
          rc == 1 and git(repo, "rev-parse", "HEAD") == head0 and clean(repo) and "conflict=app.txt" in out
          and "result=aborted" in out and version(repo) == "0.2.0", f"rc={rc} out={out}")
    # A conflict inside the changelog's older entries is a real one too.
    repo2, other2 = make(base / "older")
    set_version(repo2, PLUGIN_JSON, "0.2.0")
    add_entry(repo2, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
    write(repo2, CHANGELOG, read(repo2, CHANGELOG).replace("- Older bullet.", "- Older bullet, as the branch says."))
    commit(repo2, "feat: branch")
    set_version(other2, PLUGIN_JSON, "0.2.0")
    add_entry(other2, CHANGELOG, "0.2.0 — 2026-12-09", "Base feature.")
    write(other2, CHANGELOG, read(other2, CHANGELOG).replace("- Older bullet.", "- Older bullet, as the base says."))
    push_base(other2, "feat: base")
    head0 = git(repo2, "rev-parse", "HEAD")
    rc, out = sik(repo2, "pr", "base-in", "P1")
    check("a conflict inside the changelog's older entries: aborted, the tree clean, rc 1, the changelog listed",
          rc == 1 and git(repo2, "rev-parse", "HEAD") == head0 and clean(repo2) and "conflict=rel/CHANGELOG.md" in out
          and "older entries" in out, f"rc={rc} out={out}")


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
    # Only rel settles; rel2's older entry conflicts (its version untouched by the branch): aborted before any write.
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
    check("one folder to settle, the other folder's changelog in conflict: aborted clean, its file listed, bytes unchanged",
          rc == 1 and "conflict=rel2/CHANGELOG.md" in out and clean(repo) and git(repo, "rev-parse", "HEAD") == head0
          and tree_bytes(repo, files) == before, f"rc={rc} out={out}")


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


def case_land(base):
    """Finding 19 case 3: the base moves after the pass, while the gate waits; at `land`, as close.md says, `pr base-in`
    runs first where the branch is checked out, a merged result is pushed (the guard holds nothing after the pass) and
    re-recorded, and the branch then merges clean into the base. The base moved with a release clash, moved plainly,
    did not move, and moved with a real conflict (aborted clean: merged by hand). The guard's allow is checked against
    the same push with the pass not yet recorded: denied after the clash (the renumbered release changed the phase's own
    diff), so a guard that holds nothing fails here, and allowed after the plain merge (the read still holds R0)."""
    close = (PLUGIN / "skills/pr/reference/close.md").read_text(encoding="utf-8")
    land = next((ln for ln in close.splitlines() if ln.startswith("- **`land`** (a solo repo):")), "")
    check("close.md's land step (a solo repo's; a team repo's reads skipped): the engine's landing checked by main's push "
          "CI; a hand landing takes the base in first: base-in where checked out, a merged result pushed, re-recorded, "
          "its CI read; a hand merge then the same",
          "`close` lands a branch whose release the engine numbers" in land and "main's push CI checks the combined tree" in land
          and "Any other PR lands by hand: `pr base-in` first, where checked out" in land and "`result=merged` is pushed" in land
          and "`pr record --url`" in land and "its CI read" in land
          and "`result=aborted`: merge by hand, then the same." in land
          and "A team repo's `land` reads `skipped` (the team merges)" in land, land)
    for name in ("clash", "plain", "unmoved", "aborted"):
        repo, other = make(base / name)
        pdir = next((repo / ".sikstack/works/phases/active").glob("P1*"))
        set_version(repo, PLUGIN_JSON, "0.2.0")
        add_entry(repo, CHANGELOG, "0.2.0 — 2026-12-10", "Branch feature.")
        write(repo, "app.txt", "line1\nline2 branch\nline3\n")
        commit(repo, "feat: branch")
        # Before the review: base in (nothing new), the read at the tip, the draft pushed and recorded, then the pass.
        sik(repo, "pr", "base-in", "P1")
        tip = git(repo, "rev-parse", "HEAD")
        (pdir / "topics").mkdir(exist_ok=True)
        (pdir / "topics/review-record.json").write_text(json.dumps({
            "kind": "read", "heads": {"host": tip}, "code_reader": {"skipped": 'operator: "test"'},
            "rulings": [], "surfaces": [], "unchanged": [], "claims": []}, indent=2))
        git(repo, "push", "-q", "-u", "origin", "feat/x")
        rc0, out0 = sik(repo, "pr", "record", "P1", "--url", "https://example.invalid/pr/1")
        data = json.loads((pdir / "phase.json").read_text(encoding="utf-8"))
        data["review"] = dict(data.get("review") or {}, status="pass")
        (pdir / "phase.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        # The gate waits; the base moves.
        if name == "clash":
            set_version(other, PLUGIN_JSON, "0.2.0")
            add_entry(other, CHANGELOG, "0.2.0 — 2026-12-11", "Base feature.")
            push_base(other, "feat: base releases 0.2.0")
        elif name == "plain":
            write(other, "base.txt", "from the base\n")
            push_base(other, "fix: base")
        elif name == "aborted":
            write(other, "app.txt", "line1\nline2 base\nline3\n")
            push_base(other, "fix: base")
        git(repo, "fetch", "-q", "origin")
        stale = merges_clean(repo, "origin/feat/x", "origin/main")
        # land: pr base-in first.
        rc, out = sik(repo, "pr", "base-in", "P1")
        if name == "unmoved":
            check("land, the base not moved: base-in is up to date, nothing to push (the remote branch is the tip)",
                  rc0 == 0 and rc == 0 and "result=up-to-date" in out and git(repo, "rev-parse", "HEAD") == tip
                  and git(repo, "rev-parse", "origin/feat/x") == tip and clean(repo), f"rc={rc} out={out}")
            continue
        if name == "aborted":
            check("land, the base moved with a real conflict: base-in aborts clean (merge by hand), HEAD unmoved, rc 1",
                  rc == 1 and "result=aborted" in out and "conflict=app.txt" in out and clean(repo)
                  and git(repo, "rev-parse", "HEAD") == tip, f"rc={rc} out={out}")
            continue
        # The control: the same push with the pass not yet recorded. A clean merge (plain) keeps the phase's own diff,
        # so the read of the old tip still holds R0 and the push passes; a merge that renumbers the release (clash)
        # changes it, so the merged tip has no read and is held.
        held = dict(data, review=dict(data["review"], status="pending"))
        (pdir / "phase.json").write_text(json.dumps(held, indent=2) + "\n", encoding="utf-8")
        pending = guard(repo, "git push origin feat/x")
        (pdir / "phase.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        allowed = guard(repo, "git push origin feat/x")
        git(repo, "push", "-q", "origin", "feat/x")
        rc2, out2 = sik(repo, "pr", "record", "P1", "--url", "https://example.invalid/pr/1")
        git(repo, "fetch", "-q", "origin")
        want, want_pending = ("0.3.0", "deny") if name == "clash" else ("0.2.0", "allow")
        check(f"land, the base moved ({name}) after the pass: base-in merges (version {want}), the guard allows the push "
              + ("(and denies it with the pass not recorded: the renumbered release changed the phase's own diff), "
                 if name == "clash" else "(and allows it with the pass not recorded: the clean merge kept the read current), ")
              + "pr record --url rc 0, and the pushed branch merges clean into the base"
              + (" (it did not before the base-in)" if name == "clash" else ""),
              rc0 == 0 and rc == 0 and "result=merged" in out and version(repo) == want and merged_from_base(repo)
              and pending == want_pending and allowed == "allow" and rc2 == 0 and git(repo, "rev-parse", "origin/feat/x") == git(repo, "rev-parse", "HEAD")
              and merges_clean(repo, "origin/feat/x", "origin/main") and (stale is False if name == "clash" else True),
              f"rc={rc} out={out} guard={pending}->{allowed} record={rc2} {out2} stale_clean={stale}")


def run_cases(cases, prefix="base-in-test-") -> int:
    """Run `cases` (`(name, fn)`; the ones named after the plugin folder in argv, else all), each in its own folder of
    one temp dir under a private git config: exit 1 when any check failed. tests/base_in_cap_test.py runs its own."""
    base = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        home = base / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   CLAUDE_CONFIG_DIR=str(home / "claude"), PYTHONDONTWRITEBYTECODE="1")
        for name, fn in cases:
            if sys.argv[2:] and name not in sys.argv[2:]:
                continue
            d = base / name
            d.mkdir()
            try:
                fn(d)
            except Exception as exc:  # noqa: BLE001 - a broken setup is a failed case, never a crash
                check(f"case {name} ran", False, repr(exc))
        return 1 if FAILS else 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


CASES = (("same", case_same_version), ("above", case_base_above), ("below", case_branch_above),
         ("conflict", case_real_conflict), ("dirty", case_dirty), ("two", case_two_folders),
         ("uptodate", case_up_to_date), ("latin1", case_not_utf8_release),
         ("vendor", case_pr_check_vendor), ("crlf", case_crlf_release), ("mentions", case_odd_mentions),
         ("npm", case_npm), ("exception", case_exception_mid_merge),
         ("lock", case_lock_and_equal_line), ("twosettle", case_two_settle), ("rule", case_rule),
         ("land", case_land))

if __name__ == "__main__":
    raise SystemExit(run_cases(CASES))
