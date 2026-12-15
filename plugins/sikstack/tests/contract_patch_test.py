#!/usr/bin/env python3
"""The save-and-restore of a slice's edits on a `contract:` return: the `sikstack-adapter contract-patch ...` command
that do-whole-phase's `reference/ground.md` names, read from it and run as written (`<repo>` a scratch repo,
`<slice folder>` a scratch slice folder, `<its files>` the slice's files) through the plugin's bin/:

- fresh: a modified, a deleted, a binary, an untracked (in a new folder), a staged-new and a spaced file are saved in
  `contract.patch` and restored to HEAD (the new ones gone from the tree, the index and their empty folder), while a
  modified, an untracked and a staged file the slice did not name keep every byte and their index state; the patch
  applied back gives the slice's edits byte for byte;
- a second run: no change left, so nothing is written, exit 0, and the patch is the same;
- a name already taken: new edits go to `contract-2.patch`, `contract.patch` untouched;
- a path outside the repo (absolute, or relative and climbing out): exit 2, nothing written or restored;
- symlinks, acted on as named and never through: a retargeted, a new and an outward-pointing link are saved and
  restored as links (the patch gives them back), and naming an unchanged link leaves its target's foreign edit in
  the tree and out of the patch;
- the state table, generated: for a path HEAD has and one it lacks, every index state (as HEAD, changed, deleted or
  absent, intent-to-add) by every tree state (as HEAD, changed, deleted, recreated or untracked, an exec bit, a
  link); then a staged rename with both sides named (with an edit, a shim at the old path unstaged or staged), an
  unstaged `mv`, a staged copy, a case-only rename, `git rm` then recreate, `git rm --cached` with and without an
  edit, a folder named, a folder turned into a file; what git alone sees: a new file like one someone else edited
  (staged, unstaged) or `git rm`ed, saved alone; a sparse (skip-worktree) file under a named folder, left out; a
  folder or file spelled in another case on disk (a case-insensitive file system), saved and restored. Only one side
  of an exact staged move named is refused (exit 2), nothing written or restored; a restore the tree cannot take (a
  read-only folder, a path under an unnamed file) exits 1 naming what is left. Each case checks the exit and line,
  `git status` after (empty when it says restored), the unnamed paths untouched, and the patch applied to a clean
  HEAD checkout giving the slice's state of the named paths (a move gives the move; a case-only rename on a
  case-insensitive file system, which `git apply` cannot carry in a tree, by its index).

Each check prints PASS or FAIL; the exit is 1 when any failed. Run by smoke.sh's Test 94, or alone:

    python3 plugins/sikstack/tests/contract_patch_test.py [<plugin folder>]"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]).resolve()
SKILL = "skills/do-whole-phase/reference/ground.md"
ENV = {**os.environ, "PATH": f"{PLUGIN / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@example.invalid"}
FAILED = []


def check(name: str, ok: bool, detail="") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + ("" if ok else f"\n  {detail}"))
    if not ok:
        FAILED.append(name)


def git(repo: Path, *argv: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *argv], capture_output=True, text=True, env=ENV, check=True).stdout


def snapshot(repo: Path) -> dict:
    """Every file under the repo but .git, by its bytes."""
    return {p.relative_to(repo).as_posix(): p.read_bytes() for p in sorted(repo.rglob("*"))
            if p.is_file() and ".git" not in p.relative_to(repo).parts}


def main() -> int:
    flat = " ".join((PLUGIN / SKILL).read_text(encoding="utf-8").split())
    cmd = next((c for c in re.findall(r"`([^`]+)`", flat) if c.startswith("sikstack-adapter contract-patch ")), "")
    check(f"{SKILL}: names `sikstack-adapter contract-patch` with <repo>, <slice folder> and <its files>",
          all(x in cmd for x in ("<repo>", "<slice folder>", "<its files>")), cmd)
    if not cmd:
        return 1
    tmp = Path(tempfile.mkdtemp())
    try:
        repo, sl = tmp / "repo", tmp / "slice"
        repo.mkdir()
        git(repo, "init", "-q")
        for rel, data in (("a.txt", b"a\n"), ("b.txt", b"b\n"), ("dir/c.bin", bytes(range(256))), ("other.txt", b"o\n"),
                          ("staged-other.txt", b"so\n")):
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_bytes(data)
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "base")
        head = snapshot(repo)

        def run(files) -> subprocess.CompletedProcess:
            c = (cmd.replace("<repo>", shlex.quote(str(repo))).replace("<slice folder>", shlex.quote(str(sl)))
                 .replace("<its files>", " ".join(shlex.quote(f) for f in files)))
            return subprocess.run(["bash", "-c", c], cwd=tmp, capture_output=True, text=True, env=ENV)

        # the slice's edits
        (repo / "a.txt").write_bytes(b"a\nslice\n")
        (repo / "b.txt").unlink()
        (repo / "dir/c.bin").write_bytes(bytes(range(255, -1, -1)))
        (repo / "new/deep").mkdir(parents=True)
        (repo / "new/deep/n.txt").write_bytes(b"new\n")
        (repo / "s.txt").write_bytes(b"staged new\n")
        git(repo, "add", "s.txt")
        (repo / "sp ace.txt").write_bytes(b"spaced\n")
        files = ["a.txt", "b.txt", "dir/c.bin", "new/deep/n.txt", "s.txt", "sp ace.txt"]
        slice_edits = {k: v for k, v in snapshot(repo).items() if k in files}
        # what the slice did not make
        (repo / "other.txt").write_bytes(b"o\noperator\n")
        (repo / "u.txt").write_bytes(b"untracked\n")
        (repo / "staged-other.txt").write_bytes(b"so\nstaged\n")
        git(repo, "add", "staged-other.txt")
        theirs = {k: snapshot(repo)[k] for k in ("other.txt", "u.txt", "staged-other.txt")}

        p = run(files)
        patch = sl / "contract.patch"
        check("fresh: exits 0 and prints the patch's path", p.returncode == 0 and f"contract_patch={patch}" in p.stdout, (p.returncode, p.stdout, p.stderr))
        now = snapshot(repo)
        check("fresh: the named files are back at HEAD, the new ones gone",
              all(now.get(f) == head.get(f) for f in files) and not (repo / "new").exists(), sorted(f for f in files if now.get(f) != head.get(f)))
        check("fresh: the files it did not name keep every byte", all(now.get(k) == v for k, v in theirs.items()))
        status = sorted(git(repo, "status", "--porcelain").splitlines())
        check("fresh: the index holds only what the slice did not make (staged-other.txt staged, other.txt modified, u.txt untracked)",
              status == [" M other.txt", "?? u.txt", "M  staged-other.txt"], status)
        saved = patch.read_bytes() if patch.is_file() else b""
        # the patch applied back gives the slice's edits, byte for byte
        a = subprocess.run(["git", "-C", str(repo), "apply", "--binary", str(patch)], capture_output=True, text=True, env=ENV)
        back = snapshot(repo)
        check("fresh: the patch applied back gives the slice's edits byte for byte",
              a.returncode == 0 and all(back.get(f) == slice_edits.get(f) for f in files), (a.stderr, sorted(f for f in files if back.get(f) != slice_edits.get(f))))
        # restore again for the next cases (the same command)
        run(files)
        (sl / "contract-2.patch").unlink(missing_ok=True)

        p = run(files)
        check("second run: no change left: exit 0, nothing written, the patch the same",
              p.returncode == 0 and "contract_patch=none" in p.stdout and patch.read_bytes() == saved
              and sorted(x.name for x in sl.iterdir()) == ["contract.patch"], (p.stdout, sorted(x.name for x in sl.iterdir())))

        (repo / "a.txt").write_bytes(b"a\nagain\n")
        p = run(files)
        check("a name already taken: contract-2.patch, contract.patch untouched",
              p.returncode == 0 and (sl / "contract-2.patch").is_file() and patch.read_bytes() == saved
              and snapshot(repo).get("a.txt") == head["a.txt"], (p.stdout, p.stderr))

        (repo / "a.txt").write_bytes(b"a\nthird\n")
        before = snapshot(repo)
        p = run(["a.txt", str(tmp / "elsewhere.txt")])
        check("a path outside the repo: exit 2, nothing written or restored",
              p.returncode == 2 and snapshot(repo) == before and not (sl / "contract-3.patch").exists(), (p.returncode, p.stdout))
        p = run(["a.txt", "dir/../../elsewhere.txt"])
        check("a relative path that climbs out of the repo: exit 2, nothing written or restored",
              p.returncode == 2 and snapshot(repo) == before and not (sl / "contract-3.patch").exists(), (p.returncode, p.stdout))

        # symlinks: the path named is acted on as the link itself, never through it (git stores a link as a blob)
        repo, sl = tmp / "links", tmp / "links-slice"
        repo.mkdir()
        git(repo, "init", "-q")
        for rel, data in (("a.txt", b"a\n"), ("b.txt", b"b\n"), ("target.txt", b"head\n")):
            (repo / rel).write_bytes(data)
        for name, to in (("link", "a.txt"), ("alias", "target.txt"), ("out", "a.txt")):
            os.symlink(to, repo / name)
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "base")
        (repo / "link").unlink()
        os.symlink("b.txt", repo / "link")  # retargeted
        os.symlink("a.txt", repo / "newlink")  # new
        (repo / "out").unlink()
        os.symlink("../../outside.txt", repo / "out")  # retargeted out of the repo: the link is still inside
        (repo / "target.txt").write_bytes(b"someone else's edit\n")  # the unchanged alias's target, not the slice's

        def links() -> dict:
            return {n: os.readlink(repo / n) if (repo / n).is_symlink() else None for n in ("link", "newlink", "out", "alias")}

        edited = links()
        p = run(["link", "newlink", "out", "alias"])
        patch = sl / "contract.patch"
        check("symlinks: a retargeted, a new and an outward link named are saved and restored as links",
              p.returncode == 0 and patch.is_file()
              and links() == {"link": "a.txt", "newlink": None, "out": "a.txt", "alias": "target.txt"}
              and not (repo / "newlink").exists() and not (repo / "newlink").is_symlink(), (p.returncode, p.stdout, links()))
        check("symlinks: naming an unchanged link leaves its target's edit in place and out of the patch",
              (repo / "target.txt").read_bytes() == b"someone else's edit\n"
              and b"target.txt" not in (patch.read_bytes() if patch.is_file() else b"target.txt"), (repo / "target.txt").read_bytes())
        a = subprocess.run(["git", "-C", str(repo), "apply", "--binary", str(patch)], capture_output=True, text=True, env=ENV)
        check("symlinks: the patch applied back gives the slice's links", a.returncode == 0 and links() == edited, (a.stderr, links()))
        p = run(["alias"])
        check("symlinks: an unchanged link alone: nothing written, its target untouched",
              p.returncode == 0 and "contract_patch=none" in p.stdout and (repo / "target.txt").read_bytes() == b"someone else's edit\n",
              (p.returncode, p.stdout))

        state_table(cmd, tmp)
    finally:
        for d, _, _ in os.walk(tmp):  # the read-only folder case's folder, writable again so it can go
            os.chmod(d, 0o755)
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"contract patch: {len(FAILED)} failed")
    return 1 if FAILED else 0


HEAD_FILES = {"p.txt": b"head\n", "a.txt": b"one\ntwo\nthree\nfour\nfive\n", "ro/x.txt": b"ro\n", "dir/keep.txt": b"k\n",
              "pkg/a.txt": b"a\n", "pkg/s.txt": b"sparse\n", "docs/a.md": b"doc\n"}
P, Q = "p.txt", "new/deep/q.txt"  # a path HEAD has, and one it lacks (in a folder HEAD lacks)
CONTENT = {"H": b"head\n", "X": b"staged\n", "Y": b"tree\n"}


def tree(repo: Path) -> dict:
    """Every file and link under the repo but .git: a link by its target, a file by its bytes and exec bit."""
    out = {}
    for d, dirs, files in os.walk(repo):
        dirs[:] = [x for x in dirs if not (d == str(repo) and x == ".git")]
        for n in files + [x for x in dirs if os.path.islink(os.path.join(d, x))]:
            f = os.path.join(d, n)
            key = Path(f).relative_to(repo).as_posix()
            out[key] = ("link", os.readlink(f)) if os.path.islink(f) else (Path(f).read_bytes(), os.access(f, os.X_OK))
    return out


def put(repo: Path, f: str, how: str) -> None:
    """The tree holds `f` as `how`: none (no file), H, X or Y (those bytes), H+x (HEAD's bytes, executable), link."""
    path = repo / f
    if path.is_symlink() or path.exists():
        path.unlink()
    if how == "none":
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if how == "link":
        os.symlink("p.txt", path)
        return
    path.write_bytes(CONTENT[how.split("+")[0]])
    os.chmod(path, 0o755 if how.endswith("+x") else 0o644)


def stage(repo: Path, f: str, index: str) -> None:
    """The index holds `f` as `index`: H (as HEAD), X (changed, staged), none (deleted, or absent), ita (git add -N)."""
    if index == "H":
        return
    if f in HEAD_FILES:
        git(repo, "rm", "-q", "--cached", "--", f)
    if index in ("X", "ita"):
        put(repo, f, "X")
        git(repo, "add", *(["-N"] if index == "ita" else []), "--", f)


def table_cases(case_insensitive: bool) -> list:
    """(name, setup, named, outcome): the state table, every index state by every tree state for a path HEAD has and
    one it lacks, then the states two paths make together. outcome: restored (exit 0, "restored to HEAD"), none
    (exit 0, nothing to do), refused (exit 2: name the other side; nothing written or restored), left (exit 1, what
    is left named). A fifth item, "index": the patch is checked by `git apply --cached` (a tree cannot take it)."""
    cases = []
    for f, indexes, trees in ((P, ("H", "X", "none", "ita"), ("H", "X", "Y", "none", "H+x", "link")),
                              (Q, ("none", "X", "ita"), ("X", "Y", "none", "link"))):
        for i in indexes:
            for t in trees:
                at_head = (i, t) == (("H", "H") if f == P else ("none", "none"))
                cases.append((f"{f} index={i} tree={t}", lambda r, f=f, i=i, t=t: (stage(r, f, i), put(r, f, t)),
                              [f], "none" if at_head else "restored"))

    def mv(r, staged=True, edit=False, shim=None):
        if staged:
            git(r, "mv", "a.txt", "b.txt")
        else:
            (r / "a.txt").rename(r / "b.txt")
        if edit:
            with open(r / "b.txt", "ab") as fh:
                fh.write(b"six\n")
        if shim:
            (r / "a.txt").write_bytes(b"from b import *\n")
            if shim == "staged":
                git(r, "add", "a.txt")

    def copy(r):
        (r / "c.txt").write_bytes(HEAD_FILES["a.txt"])
        (r / "a.txt").write_bytes(HEAD_FILES["a.txt"] + b"six\n")
        git(r, "add", "a.txt", "c.txt")

    def like(r, theirs):  # the slice's new c.txt resembles a.txt, which someone else changed
        if theirs == "rm":
            git(r, "rm", "-q", "a.txt")
        elif theirs == "deleted":  # deleted, not staged; the slice's copy is exact
            (r / "a.txt").unlink()
        else:
            (r / "a.txt").write_bytes(HEAD_FILES["a.txt"] + b"operator\n")
        (r / "c.txt").write_bytes(HEAD_FILES["a.txt"] + (b"" if theirs == "deleted" else b"slice\n"))
        git(r, "add", *(["a.txt"] if theirs == "staged" else []), *(["-N"] if theirs in ("unstaged", "deleted") else []), "c.txt")

    def sparse(r):  # what a sparse checkout does to pkg/s.txt
        git(r, "update-index", "--skip-worktree", "pkg/s.txt")
        (r / "pkg/s.txt").unlink()
        put(r, "pkg/a.txt", "Y")

    def respell(r, old, new, edit):  # the disk spells a tracked name in another case; git (core.ignorecase) does not
        (r / old).rename(r / "respelled")
        (r / "respelled").rename(r / new)
        with open(r / edit, "ab") as fh:
            fh.write(b"slice\n")

    def readonly(r):
        (r / "ro/x.txt").unlink()
        os.chmod(r / "ro", 0o555)

    def dir_to_file(r):
        (r / "dir/keep.txt").unlink()
        (r / "dir").rmdir()
        (r / "dir").write_bytes(b"a file now\n")

    cases += [
        ("a staged rename (git mv), both named", mv, ["a.txt", "b.txt"], "restored"),
        ("a staged rename with an edit after the move, both named", lambda r: mv(r, edit=True), ["a.txt", "b.txt"], "restored"),
        ("an unstaged mv, both named", lambda r: mv(r, staged=False, edit=True), ["a.txt", "b.txt"], "restored"),
        ("a staged rename with an unstaged shim at the old path, both named", lambda r: mv(r, shim="unstaged"), ["a.txt", "b.txt"], "restored"),
        ("a staged rename with a staged shim at the old path, both named", lambda r: mv(r, shim="staged"), ["a.txt", "b.txt"], "restored"),
        ("a staged rename, only the new path named", lambda r: mv(r, edit=True), ["b.txt"], "refused"),
        ("a staged rename, only the old path named", mv, ["a.txt"], "refused"),
        ("a staged rename with an unstaged shim, only the old path named", lambda r: mv(r, shim="unstaged"), ["a.txt"], "refused"),
        ("a staged rename with its edit staged, only the new path named: saved as that side",
         lambda r: (mv(r, edit=True), git(r, "add", "b.txt")), ["b.txt"], "restored"),
        ("a staged copy (its source edited), only the copy named: saved alone", copy, ["c.txt"], "restored"),
        ("a staged copy (its source edited), both named", copy, ["a.txt", "c.txt"], "restored"),
        ("a new file like one someone else edited and staged: saved alone", lambda r: like(r, "staged"), ["c.txt"], "restored"),
        ("a new file (git add -N) like one someone else edited, unstaged: saved alone", lambda r: like(r, "unstaged"), ["c.txt"], "restored"),
        ("a new file like one someone else git rm'd: saved alone", lambda r: like(r, "rm"), ["c.txt"], "restored"),
        ("a new file (git add -N) the same as one someone else deleted, unstaged: saved alone", lambda r: like(r, "deleted"),
         ["c.txt"], "restored"),
        ("a sparse (skip-worktree) file under a named folder: left out", sparse, ["pkg"], "restored"),
        # a case-insensitive file system: git apply cannot carry a case-only rename in a tree, only in an index
        ("a case-only rename (git mv a.txt A.txt), both named", lambda r: git(r, "mv", "a.txt", "A.txt"), ["a.txt", "A.txt"],
         "restored", *(["index"] if case_insensitive else [])),
        ("git rm, then the file recreated", lambda r: (git(r, "rm", "-q", "p.txt"), put(r, "p.txt", "Y")), ["p.txt"], "restored"),
        ("git rm --cached, no edit", lambda r: git(r, "rm", "-q", "--cached", "p.txt"), ["p.txt"], "restored"),
        ("git rm --cached, with an edit", lambda r: (git(r, "rm", "-q", "--cached", "p.txt"), put(r, "p.txt", "Y")), ["p.txt"], "restored"),
        ("a folder named: its new files", lambda r: put(r, Q, "X"), ["new"], "restored"),
        ("a folder HEAD has turned into a file, the file named and the folder's file too", dir_to_file, ["dir", "dir/keep.txt"], "restored"),
        ("a folder HEAD has turned into a file, only the folder's file named: the file kept", dir_to_file, ["dir/keep.txt"], "left"),
    ]
    if case_insensitive:
        cases += [("a folder spelled in another case on disk, a file under it edited",
                   lambda r: respell(r, "docs", "Docs", "Docs/a.md"), ["docs/a.md"], "restored"),
                  ("a file spelled in another case on disk, edited", lambda r: respell(r, "a.txt", "A.txt", "A.txt"),
                   ["a.txt"], "restored")]
    if os.geteuid() != 0:  # root writes through a read-only folder
        cases.append(("a deletion in a folder made read-only: the checkout cannot write it back", readonly, ["ro/x.txt"], "left"))
    return cases


def state_table(cmd: str, tmp: Path) -> None:
    """Each table case in one repo, reset between cases, and its patch applied in a clean clone of HEAD."""
    repo, clean = tmp / "table", tmp / "table-clean"
    repo.mkdir()
    git(repo, "init", "-q")
    for rel, data in HEAD_FILES.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes(data)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    git(tmp, "clone", "-q", str(repo), str(clean))
    head = tree(repo)
    (tmp / "case-probe").write_bytes(b"")
    case_insensitive = (tmp / "CASE-PROBE").exists()
    fold = str.casefold if case_insensitive else str  # such a file system cannot tell two spellings apart
    for n, (name, setup, named, outcome, *how) in enumerate(table_cases(case_insensitive)):
        sl = tmp / f"table-slice-{n}"
        setup(repo)
        sparse = {ln[2:] for ln in git(repo, "ls-files", "-t").splitlines() if ln.startswith("S ")}

        def mine(f, named=named, sparse=sparse) -> bool:  # the slice's: a named path, not a sparse one git skips
            return f not in sparse and any(fold(f) == fold(x) or fold(f).startswith(fold(x) + "/") for x in named)

        def part(d: dict, want: bool, fs=False) -> dict:
            return {(k if fs else fold(k)): v for k, v in d.items() if mine(k) == want}

        def others_index() -> list:
            return [ln for ln in git(repo, "ls-files", "-s").splitlines() if not mine(ln.split("\t", 1)[1])]

        before, index_before, others_before = tree(repo), git(repo, "ls-files", "-s"), others_index()
        status_before = git(repo, "status", "--porcelain", "--untracked-files=all", "--", *named)
        c = (cmd.replace("<repo>", shlex.quote(str(repo))).replace("<slice folder>", shlex.quote(str(sl)))
             .replace("<its files>", " ".join(shlex.quote(f) for f in named)))
        p = subprocess.run(["bash", "-c", c], cwd=tmp, capture_output=True, text=True, env=ENV)
        status = git(repo, "status", "--porcelain", "--untracked-files=all", "--", *named)
        patch = sl / "contract.patch"
        after = tree(repo)
        untouched = part(after, False) == part(before, False) and others_index() == others_before
        wrote = part(before, True, fs=True) != part(head, True, fs=True)  # the slice's paths differ from HEAD
        if outcome in ("restored", "none"):
            said = "restored to HEAD" if outcome == "restored" else "contract_patch=none"
            check(f"table: {name}: exit 0, says {said!r}, nothing left in git status, the rest untouched",
                  p.returncode == 0 and said in p.stdout and status == "" and untouched
                  and {fold(k): v for k, v in after.items()} == {**part(head, True), **part(before, False)},
                  (p.returncode, p.stdout, status))
        elif outcome == "refused":
            check(f"table: {name}: refused (exit 2), nothing written or restored",
                  p.returncode == 2 and "refused" in p.stdout and not sl.exists() and after == before
                  and git(repo, "ls-files", "-s") == index_before and status == status_before, (p.returncode, p.stdout, status))
        else:
            check(f"table: {name}: exit 1, names what is left, never 'restored to HEAD', the rest untouched",
                  p.returncode == 1 and "restore=failed: left" in p.stdout and "restored to HEAD" not in p.stdout
                  and status != "" and untouched, (p.returncode, p.stdout, status))
        if outcome != "refused":
            check(f"table: {name}: a patch written exactly when the named paths differ from HEAD",
                  patch.is_file() == wrote and (wrote or "nothing written" in p.stdout), (wrote, p.stdout))
        if patch.is_file() and how == ["index"]:
            a = subprocess.run(["git", "-C", str(clean), "apply", "--cached", "--binary", str(patch)], capture_output=True, text=True, env=ENV)
            check(f"table: {name}: the patch applied to a clean HEAD index gives the slice's index",
                  a.returncode == 0 and git(clean, "ls-files", "-s") == index_before, (a.stderr, git(clean, "ls-files", "-s")))
        elif patch.is_file():
            a = subprocess.run(["git", "-C", str(clean), "apply", "--binary", str(patch)], capture_output=True, text=True, env=ENV)
            want = {**part(before, True), **part(head, False)}
            got = {fold(k): v for k, v in tree(clean).items()}
            check(f"table: {name}: the patch applied to a clean HEAD checkout gives the slice's named paths",
                  a.returncode == 0 and got == want, (a.stderr, sorted(set(got.items()) ^ set(want.items()))))
        git(clean, "reset", "-q", "--hard")
        git(clean, "clean", "-fdq")
        if (repo / "ro").is_dir():
            os.chmod(repo / "ro", 0o755)
        git(repo, "read-tree", "HEAD")  # drops skip-worktree bits
        git(repo, "reset", "-q", "--hard")
        git(repo, "clean", "-fdq")
        for top in {f.split("/")[0] for f in HEAD_FILES}:  # a name the disk spells in another case, spelled back
            other = next((x for x in os.listdir(repo) if x != top and x.casefold() == top.casefold()), None)
            if other and top not in os.listdir(repo):
                (repo / other).rename(repo / "respelled")
                (repo / "respelled").rename(repo / top)


if __name__ == "__main__":
    raise SystemExit(main())
