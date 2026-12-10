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
- the branch's changelog entry text (a dependency at the release's number): byte-for-byte, only its heading renamed.

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 55, or alone:

    python3 plugins/sikstack/tests/base_in_test.py [<plugin folder>]
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
ENG = PLUGIN / "scripts" / "workflow.py"
FAILS = []
ENV = {}

PLUGIN_JSON = "rel/.claude-plugin/plugin.json"
CHANGELOG = "rel/CHANGELOG.md"
CHANGELOG_TEXT = """# Changelog

The releases, newest first.

## 0.1.0 — 2026-12-01

- First.
- Older bullet.
"""


def check(name, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond else f" -- {detail}"))
    if not cond:
        FAILS.append(name)


def git(cwd, *args, ok=True):
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    if ok and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} in {cwd}: {proc.stderr or proc.stdout}")
    return proc.stdout.strip()


def sik(cwd, *args):
    proc = subprocess.run([sys.executable, str(ENG), *args], cwd=str(cwd), capture_output=True, text=True, env=ENV)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def read(root, rel):
    return (Path(root) / rel).read_text(encoding="utf-8")


def set_version(root, rel, version):
    data = json.loads(read(root, rel))
    data["version"] = version
    write(root, rel, json.dumps(data, indent=2) + "\n")


def add_entry(root, rel, heading, *bullets):
    """Put a `## <heading>` entry above the changelog's newest one."""
    text = read(root, rel)
    at = text.index("\n## ") + 1
    write(root, rel, text[:at] + f"## {heading}\n\n" + "".join(f"- {b}\n" for b in bullets) + "\n" + text[at:])


def commit(root, msg):
    git(root, "add", "-A")
    git(root, "commit", "-qm", msg)


def headings(root, rel=CHANGELOG):
    return re.findall(r"^## (.+)$", read(root, rel), re.M)


def entry_of(root, heading, rel=CHANGELOG):
    text = read(root, rel)
    start = text.index(f"## {heading}\n")
    nxt = text.find("\n## ", start + 1)
    return text[start:] if nxt < 0 else text[start:nxt + 1]


def version(root, rel=PLUGIN_JSON):
    return json.loads(read(root, rel))["version"]


def make(base: Path, two=False):
    """A product repo `repo` with a sikstack workspace, a recorded PR branch feat/x cut from origin/main, and `other`:
    a second clone that moves main on the shared origin."""
    origin, repo, other = base / "origin.git", base / "repo", base / "other"
    base.mkdir(parents=True, exist_ok=True)
    git(base, "init", "-q", "--bare", "-b", "main", str(origin))
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    write(repo, PLUGIN_JSON, json.dumps({"name": "rel", "version": "0.1.0", "keywords": ["a"]}, indent=2) + "\n")
    write(repo, CHANGELOG, CHANGELOG_TEXT)
    write(repo, "rel/notes.txt", "pins\n")
    write(repo, "app.txt", "line1\nline2\nline3\n")
    if two:
        write(repo, "rel2/package.json", json.dumps({"name": "rel2", "version": "1.0.0"}, indent=2) + "\n")
        write(repo, "rel2/CHANGELOG.md", "# Changelog\n\n## 1.0.0 — 2026-11-01\n\n- One.\n")
    commit(repo, "chore: start")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "-u", "origin", "main")
    rc, out = sik(repo, "init")
    assert rc == 0, out
    rc, out = sik(repo, "phase", "new", "--phase", "P1", "--name", "Base in probe", "--objective", "toy")
    assert rc == 0, out
    rc, out = sik(repo, "pr", "branch", "P1", "--name", "feat/x")
    assert rc == 0, out
    git(base, "clone", "-q", str(origin), str(other))
    return repo, other


def push_base(other, msg):
    commit(other, msg)
    git(other, "push", "-q", "origin", "main")


def clean(repo):
    """True when the tree holds no tracked change and no merge is in progress."""
    gd = Path(git(repo, "rev-parse", "--absolute-git-dir"))
    return git(repo, "status", "--porcelain", "--untracked-files=no") == "" and not (gd / "MERGE_HEAD").exists()


def merged_from_base(repo):
    parents = git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()
    return len(parents) == 3 and parents[2] == git(repo, "rev-parse", "origin/main")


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


def wbytes(root, rel, data: bytes):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def rbytes(root, rel):
    return (Path(root) / rel).read_bytes()


def tree_bytes(root, rels):
    return {r: rbytes(root, r) for r in rels}


def share(repo, other, msg):
    """Commit the branch's change onto main too (pushed), and bring `other` to it: the merge-base holds it."""
    commit(repo, msg)
    git(repo, "push", "-q", "origin", "HEAD:main")
    git(other, "pull", "-q", "--ff-only", "origin", "main")


def bump_bytes(repo, other, nl: bytes):
    """Both sides at 0.2.0 by byte edits (keeping each file's encoding and line endings), each with its own entry."""
    for side, who in ((repo, b"Branch"), (other, b"Base")):
        wbytes(side, PLUGIN_JSON, rbytes(side, PLUGIN_JSON).replace(b'"0.1.0"', b'"0.2.0"'))
        wbytes(side, CHANGELOG, rbytes(side, CHANGELOG).replace(b"## 0.1.0", b"## 0.2.0" + nl + nl + b"- " + who
                                                                + b" feature." + nl + nl + b"## 0.1.0", 1))
    commit(repo, "feat: branch")
    push_base(other, "feat: base")
    git(repo, "fetch", "-q", "origin")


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


def lockfile(v):
    return json.dumps({"name": "web", "version": v, "lockfileVersion": 3, "requires": True,
                       "packages": {"": {"name": "web", "version": v}}}, indent=2) + "\n"


def lockfile_dep(v):
    """A lock file whose dependency `foo` sits at 1.1.0: its `"version": "1.1.0",` line is byte-equal to the package's
    own `packages[""]` line once the package is at 1.1.0."""
    return json.dumps({"name": "web", "version": v, "lockfileVersion": 3, "requires": True,
                       "packages": {"": {"name": "web", "version": v, "dependencies": {"foo": "^1.1.0"}},
                                    "node_modules/foo": {"version": "1.1.0",
                                                         "resolved": "https://registry.example/foo-1.1.0.tgz"}}},
                      indent=2) + "\n"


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


def guard(repo, cmd):
    """The guard hook's decision on one Bash command run in `repo`: "deny" or "allow"."""
    hook = {"session_id": "t", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd},
            "cwd": str(repo)}
    proc = subprocess.run([sys.executable, str(PLUGIN / "hooks" / "guard.py")], input=json.dumps(hook),
                          capture_output=True, text=True, env=ENV, cwd=str(repo))
    return "deny" if '"deny"' in proc.stdout else "allow"


def merges_clean(repo, ours, theirs):
    return subprocess.run(["git", "merge-tree", "--write-tree", ours, theirs], cwd=str(repo), capture_output=True,
                          text=True, env=ENV).returncode == 0


def case_land(base):
    """Finding 19 case 3: the base moves after the pass, while the gate waits; at `land`, as close.md says, `pr base-in`
    runs first where the branch is checked out, a merged result is pushed (the guard holds nothing after the pass) and
    re-recorded, and the branch then merges clean into the base. The base moved with a release clash, moved plainly,
    did not move, and moved with a real conflict (aborted clean: merged by hand). The guard's allow is checked against
    its deny of the same push with the pass not yet recorded, so a guard that holds nothing fails here."""
    close = (PLUGIN / "skills/pr/reference/close.md").read_text(encoding="utf-8")
    land = next((ln for ln in close.splitlines() if ln.startswith("- **`land`** (a solo repo):")), "")
    check("close.md's land step (a solo repo's; a team repo's reads skipped) takes the base in first: base-in where "
          "checked out, a merged result pushed, re-recorded, its CI read; a hand merge then the same",
          "`pr base-in` first, where checked out" in land and "`result=merged` is pushed" in land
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
        # The control: the same push with the pass not yet recorded (the merged tip has no read) is held.
        held = dict(data, review=dict(data["review"], status="pending"))
        (pdir / "phase.json").write_text(json.dumps(held, indent=2) + "\n", encoding="utf-8")
        denied = guard(repo, "git push origin feat/x")
        (pdir / "phase.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        allowed = guard(repo, "git push origin feat/x")
        git(repo, "push", "-q", "origin", "feat/x")
        rc2, out2 = sik(repo, "pr", "record", "P1", "--url", "https://example.invalid/pr/1")
        git(repo, "fetch", "-q", "origin")
        want = "0.3.0" if name == "clash" else "0.2.0"
        check(f"land, the base moved ({name}) after the pass: base-in merges (version {want}), the guard allows the push "
              "(and denies it with the pass not recorded), "
              "pr record --url rc 0, and the pushed branch merges clean into the base"
              + (" (it did not before the base-in)" if name == "clash" else ""),
              rc0 == 0 and rc == 0 and "result=merged" in out and version(repo) == want and merged_from_base(repo)
              and denied == "deny" and allowed == "allow" and rc2 == 0 and git(repo, "rev-parse", "origin/feat/x") == git(repo, "rev-parse", "HEAD")
              and merges_clean(repo, "origin/feat/x", "origin/main") and (stale is False if name == "clash" else True),
              f"rc={rc} out={out} guard={denied}->{allowed} record={rc2} {out2} stale_clean={stale}")


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="base-in-test-"))
    try:
        home = base / "home"
        home.mkdir()
        (home / "gitconfig").write_text("[user]\n\temail = smoke@example.invalid\n\tname = smoke\n[init]\n\tdefaultBranch = main\n")
        ENV.update({k: v for k, v in os.environ.items() if k not in ("SIKSTACK_ROOT", "WORKFLOW_CMD", "CLAUDE_PLUGIN_DATA", "GIT_DIR", "GIT_WORK_TREE")})
        ENV.update(GIT_CONFIG_GLOBAL=str(home / "gitconfig"), GIT_CONFIG_NOSYSTEM="1", SIKSTACK_NO_OFFER="1",
                   CLAUDE_CONFIG_DIR=str(home / "claude"), PYTHONDONTWRITEBYTECODE="1")
        for name, fn in (("same", case_same_version), ("above", case_base_above), ("below", case_branch_above),
                         ("conflict", case_real_conflict), ("dirty", case_dirty), ("two", case_two_folders),
                         ("uptodate", case_up_to_date), ("latin1", case_not_utf8_release),
                         ("vendor", case_pr_check_vendor), ("crlf", case_crlf_release), ("mentions", case_odd_mentions),
                         ("npm", case_npm), ("exception", case_exception_mid_merge),
                         ("lock", case_lock_and_equal_line), ("twosettle", case_two_settle), ("land", case_land)):
            d = base / name
            d.mkdir()
            try:
                fn(d)
            except Exception as exc:  # noqa: BLE001 - a broken setup is a failed case, never a crash
                check(f"case {name} ran", False, repr(exc))
        return 1 if FAILS else 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
