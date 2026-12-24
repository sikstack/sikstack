"""The recipes a skill names as one command, which a test runs as written. Stdlib only, no workspace and no engine:
adapter.py runs them before the engine import. The first two were once shell steps an agent took by hand.

- `keep-read <file> <phase folder>`: a code reader's output, kept in the phase. `<file>` is the reader's findings file
  (`<tmp>/code-read-<sha7>.md` in its own `mktemp -d` folder, the probes in `repro/` beside it). It copies the file
  to `<phase>/topics/<name>.md` and the probes to `<phase>/topics/repro/<stem>/` (`<stem>`: the name less `.md`),
  unnested. A read at a stem already kept replaces it whole: the old probes folder moves into a new folder inside
  `<tmp>`, so no probe of the earlier read is left. A missing or empty file is a failed read: exit 1, nothing written.
  Then `<tmp>` is deleted, only when it is a `sikstack-read-*` folder directly under the temp root (symlinks resolved)
  and all it holds was copied: any file or link beside `<file>` and `repro/`, at any depth, keeps the whole folder (an
  empty subfolder does not). One that took an earlier read's place is left too, and one that is, or holds, a git
  worktree is left to `git worktree remove`, so no registration is left without its folder; every folder left is named
  with why. Run by read-code and review-phase; tests/repro_copy_test.py (smoke Test 56).
- `contract-patch --repo <repo> --slice-dir <slice folder> <path>...`: a slice's uncommitted edits to the named paths
  (repo-relative; a folder names the files under it), saved as `contract.patch` in the slice folder (taken: the next
  free `contract-<n>.patch`), then those paths alone restored to HEAD. The change is what `git status` reports for
  the named paths (renames off), so skip-worktree bits, `core.ignorecase` and symlinks are read as git reads them;
  it walks no tree of its own. The patch is HEAD to those paths in a copy of the real index with git's changed
  paths added, checked to rebuild that state from HEAD before anything is written or restored. Restore: a reported
  path HEAD has is restored from HEAD; one HEAD lacks leaves the index and the tree. "restored to HEAD" only when
  their `git status` is then empty, else exit 1 naming what is left. Refused, nothing written or restored: a path
  lexically outside the repo (exit 2), an unmerged path (exit 1), one side of an exact staged move whose other side
  is not named (exit 2, naming it). No change in the named paths: nothing written, exit 0. Run by do-whole-phase's
  `reference/ground.md`; tests/contract_patch_test.py (smoke Test 94).
- `run-agent <agent> …`: one headless run of a reader or a design agent (adapter_run_agent.py); tests/run_agent_test.py
  (smoke Test 114)."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import adapter_run_agent

# The harness that called: each adapter sets its own name before it runs a recipe.
CALLER = "claude_code"

KEEP_READ_HELP = ("Keep a code reader's output in the phase, no workspace needed: copy <file> (its findings file) to "
                  "<phase folder>/topics/<name>.md and the repro/ folder beside it to topics/repro/<stem>/, unnested; a "
                  "read at a stem already kept replaces its probes whole (the old folder moves into <file>'s own "
                  "folder). Then <file>'s folder is deleted when it is a sikstack-read-* folder directly under the temp "
                  "root, replaced no earlier read and holds no other file and no git worktree; else it stays, whole, named "
                  "with why. A missing or empty <file> is a failed read: exit 1, nothing written or deleted")
CONTRACT_PATCH_HELP = ("Save what git status reports for the named paths (repo-relative, new files included; both "
                       "sides of an exact staged move, else refused) as contract.patch in its slice folder (taken: "
                       "contract-<n>.patch), checked to rebuild them from HEAD, then restore those paths alone to HEAD, "
                       "index and tree; 'restored to HEAD' only when their git status is then empty, else exit 1; no "
                       "change in them: nothing written, exit 0")


def keep_read_add_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("file", help="the reader's findings file, <tmp>/code-read-<sha7>.md, its probes in <tmp>/repro/")
    p.add_argument("phase", help="the phase folder (holds topics/)")


def _left_why(folder: Path, src: Path, replaced: bool):
    """Why keep-read leaves the reader's `folder` (resolved) on disk, or None: it may be deleted."""
    if not folder.name.startswith("sikstack-read-") or str(folder.parent) not in {
            os.path.realpath(root) for root in (tempfile.gettempdir(), "/tmp")}:
        return "no sikstack-read-* folder directly under the temp root"
    why = ["it took the earlier read this one replaced"] if replaced else []
    trees = {str(f) for f in folder.rglob(".git") if f.is_file()}
    other = []  # what was not copied: every file and link but src, repro/ and a worktree's .git; an unreadable folder too
    for at, dirs, files in os.walk(folder, onerror=lambda e: other.append(e.filename)):
        if at == str(folder):
            dirs[:] = [d for d in dirs if d != "repro"]
        paths = [os.path.join(at, n) for n in files + dirs]
        other += [p for p in paths if (os.path.islink(p) or not os.path.isdir(p)) and p != str(src) and p not in trees]
    if other:
        names = sorted(os.path.relpath(p, folder) for p in other)
        more = f" and {len(names) - 3} more" if len(names) > 3 else ""
        why.append(f"it holds what was not kept: {', '.join(names[:3])}{more}")
    if trees:
        why.append("a git worktree: remove it with git -C <repo> worktree remove --force <folder>")
    return "; ".join(why) or None


def cmd_keep_read(args) -> int:
    src, phase = Path(args.file).resolve(), Path(args.phase).resolve()
    if not phase.is_dir():
        print(f"keep_read=failed: no phase folder {phase}")
        return 2
    if src.suffix != ".md" or not src.is_file() or src.stat().st_size == 0:
        kept = f"; topics/{src.name} is there from an earlier keep" if (phase / "topics" / src.name).is_file() else ""
        print(f"keep_read=failed: {args.file} is missing or empty (a failed read: dispatch it once more{kept})")
        return 1
    topics = phase / "topics"
    if src.parent == topics or topics in src.parents:
        print(f"keep_read=failed: {args.file} is already in the phase's topics/ (pass the reader's own output path)")
        return 2
    stem = src.stem
    topics.mkdir(exist_ok=True)
    dest = topics / "repro" / stem
    replaced, had_probes = (topics / src.name).exists(), dest.exists()
    shutil.copyfile(src, topics / src.name)
    if had_probes:  # the earlier read at this stem goes whole, into the reader's own temp folder
        shutil.move(str(dest), str(Path(tempfile.mkdtemp(prefix="replaced-", dir=src.parent)) / stem))
    probes = src.parent / "repro"
    n = 0
    if probes.is_dir():
        dest.parent.mkdir(exist_ok=True)
        shutil.copytree(probes, dest, symlinks=True)
        n = sum(1 for f in dest.rglob("*") if f.is_file())
    left = _left_why(src.parent, src, replaced or had_probes)
    if left is None:
        try:
            shutil.rmtree(src.parent)
        except OSError as exc:  # the read is kept: a folder that will not go fails nothing
            left = str(exc)
    print(f"kept=topics/{src.name} probes={n} at topics/repro/{stem}/ replaced={'yes' if replaced or had_probes else 'no'} "
          + (f"folder=left {src.parent} ({left})" if left else "folder=deleted"))
    return 0


def contract_patch_add_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--repo", default=".", help="the product repo's checkout (default: here)")
    p.add_argument("--slice-dir", required=True, help="the slice folder the patch is written to")
    p.add_argument("paths", nargs="+", help="the slice's own files, repo-relative (its files_changed)")


def _git(repo: str, *argv: str, data: bytes | None = None, index: str | None = None) -> subprocess.CompletedProcess:
    """git with every pathspec literal; `index`: a scratch index file instead of the checkout's."""
    env = {**os.environ, "GIT_INDEX_FILE": index} if index else None
    return subprocess.run(["git", "--literal-pathspecs", "-C", repo, *argv], input=data, capture_output=True, env=env)


def _names(out: bytes) -> list:
    return [n for n in out.decode("utf-8", "surrogateescape").split("\0") if n]


def _lexical(root: Path, p: str) -> str | None:
    """The named path itself, repo-relative, never followed through a symlink (git stores a symlink as a blob, so a
    link is saved and restored as the link); None when it is lexically outside the repo. An absolute path's folders
    are resolved (a /tmp-style alias of the checkout), never its last part."""
    if os.path.isabs(p):
        n = os.path.normpath(p)
        if Path(n).resolve() == root:
            return "."
        p = os.path.relpath(os.path.join(os.path.realpath(os.path.dirname(n)), os.path.basename(n)), root)
    n = os.path.normpath(p)
    if n == ".." or n.startswith("../") or os.path.isabs(n):
        return None
    return Path(n).as_posix()


def _status(repo: str, spec: list) -> list:
    """`git status --porcelain` of the named paths, one `XY path` per changed path (a rename as its two sides)."""
    out = _git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames", *spec).stdout
    return _names(out)


def cmd_contract_patch(args) -> int:
    top = _git(args.repo, "rev-parse", "--show-toplevel")
    if top.returncode or _git(args.repo, "rev-parse", "-q", "--verify", "HEAD^{commit}").returncode:
        print(f"contract_patch=failed: {args.repo} is no git checkout with a commit")
        return 2
    root = Path(top.stdout.decode().strip()).resolve()
    rel = []
    for p in args.paths:
        r = _lexical(root, p)
        if r is None:
            print(f"contract_patch=failed: {p} is outside the repo {root}")
            return 2
        rel.append(r)
    repo, spec = str(root), ["--", *rel]
    nothing = "; nothing written or restored"
    z = lambda fs: b"".join(f.encode("utf-8", "surrogateescape") + b"\0" for f in fs)  # noqa: E731
    named = lambda f: any(r == "." or f == r or f.startswith(r + "/") for r in rel)  # noqa: E731
    # The slice's change is what git reports for the named paths: no walk of the tree, no similarity guess.
    entries = [(e[:2], e[3:]) for e in _status(repo, spec)]
    unmerged = [u.partition("\t")[2] for u in _names(_git(repo, "ls-files", "-z", "-u", *spec).stdout)]
    if unmerged:
        print(f"contract_patch=refused: {unmerged[0]} is unmerged in the index{nothing}")
        return 1
    if not entries:
        print("contract_patch=none: no change in the named paths, nothing written")
        return 0
    # Half of an exact staged move is no restorable state: its other side stays moved and the patch would be half.
    toks = _names(_git(repo, "diff-index", "--cached", "-M100%", "--name-status", "-z", "HEAD").stdout)
    i = 0
    while i < len(toks):
        a, b = toks[i + 1], toks[i + 2] if toks[i][0] == "R" else ""
        if b and named(a) != named(b):
            print(f"contract_patch=refused: {a if named(a) else b} is one side of a staged move ({a} -> {b}) whose "
                  f"other side {b if named(a) else a} is not named: name both sides{nothing}")
            return 2
        i += 3 if b else 2
    changed = sorted({f for _, f in entries})
    head = set(_names(_git(repo, "ls-tree", "-r", "-z", "--name-only", "HEAD", *spec).stdout))
    # The patch: HEAD to a copy of the real index (skip-worktree bits carry) with every path git says the tree
    # changed added, checked to rebuild that state of the named paths from HEAD before anything is written or restored.
    with tempfile.TemporaryDirectory(prefix="contract-patch-") as tmp:
        want, back = os.path.join(tmp, "want"), os.path.join(tmp, "back")
        real = os.path.join(repo, _git(repo, "rev-parse", "--git-path", "index").stdout.decode().strip())
        if os.path.isfile(real):
            shutil.copyfile(real, want)
        steps = [_git(repo, "read-tree", "HEAD", index=back)]
        tree_side = sorted({f for xy, f in entries if xy[1] != " "})
        if tree_side:
            steps.append(_git(repo, "add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul", data=z(tree_side), index=want))
        diff = _git(repo, "diff-index", "--cached", "-p", "--binary", "--no-renames", "HEAD", *spec, index=want)
        steps.append(diff)
        if diff.stdout:
            steps.append(_git(repo, "apply", "--cached", "--binary", "--whitespace=nowarn", "-", data=diff.stdout, index=back))
        lists = [_git(repo, "ls-files", "-s", "-z", *spec, index=i) for i in (want, back)]
        bad = next((s for s in [*steps, *lists] if s.returncode), None)
        if bad is not None or lists[0].stdout != lists[1].stdout:
            why = bad.stderr.decode(errors="replace").strip() if bad is not None else "the indexes differ"
            print(f"contract_patch=failed: the patch does not rebuild the named paths from HEAD ({why or 'git failed'}){nothing}")
            return 1
    out = None
    if diff.stdout:
        slice_dir = Path(args.slice_dir)
        slice_dir.mkdir(parents=True, exist_ok=True)
        out, n = slice_dir / "contract.patch", 2
        while out.exists():  # a name already taken: an earlier return's patch stays
            out, n = slice_dir / f"contract-{n}.patch", n + 1
        out.write_bytes(diff.stdout)
    # Restore: the index from HEAD; a path HEAD lacks leaves the tree where git sees it there; a path HEAD has is
    # written back, over a file git reports changed (-f), never over anything where git reports it deleted.
    _git(repo, "reset", "-q", "HEAD", "--pathspec-from-file=-", "--pathspec-file-nul", data=z(changed))
    for f in sorted({f for xy, f in entries if f not in head and xy[1] != "D"}):
        path = root / f
        try:
            path.unlink()
            parent = path.parent
            while parent != root and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent
        except OSError:
            pass  # what is left shows in the status below
    kept = [f for f in changed if f in head]
    having = [(e[:2], e[3:]) for e in _status(repo, ["--", *kept])] if kept else []
    for force, fs in ((["-f"], [f for xy, f in having if xy[1] in "MT"]), ([], [f for xy, f in having if xy[1] == "D"])):
        if fs:
            _git(repo, "checkout-index", *force, "-z", "--stdin", data=z(fs))
    said = f"contract_patch={out}" if out else "contract_patch=none: the tree held no change in the named paths, nothing written;"
    left = _status(repo, spec)
    if left:
        print(f"{said} restore=failed: left {', '.join(left)}")
        return 1
    print(f"{said} files={len(changed)} new={len(set(changed) - head)} restored to HEAD")
    return 0


RECIPES = {"keep-read": (KEEP_READ_HELP, keep_read_add_args, cmd_keep_read),
           "contract-patch": (CONTRACT_PATCH_HELP, contract_patch_add_args, cmd_contract_patch),
           "run-agent": (adapter_run_agent.RUN_AGENT_HELP, adapter_run_agent.run_agent_add_args,
                         adapter_run_agent.cmd_run_agent)}


def run_recipe(name: str, argv: list) -> int:
    help_, add, cmd = RECIPES[name]
    p = argparse.ArgumentParser(prog=f"sikstack-adapter {name}", description=help_)
    add(p)
    return cmd(p.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(run_recipe(sys.argv[1], sys.argv[2:]))
